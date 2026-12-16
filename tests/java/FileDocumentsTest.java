package com.limelight.control;

import android.content.ClipData;
import android.content.ContentResolver;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.os.CancellationSignal;

import java.io.ByteArrayOutputStream;
import java.io.ByteArrayInputStream;
import java.io.DataOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Arrays;
import java.util.List;

import static com.limelight.control.FileBrowserTest.channel;
import static com.limelight.control.FileBrowserTest.frames;
import static com.limelight.control.FileTransferTest.check;
import static com.limelight.control.FileTransferTest.rejected;

public final class FileDocumentsTest {
    static final Uri TREE=new Uri("folder"), LOCAL=new Uri("source"), NEW=new Uri("output");
    static final byte[] BYTES="合成".getBytes(StandardCharsets.UTF_8);
    static final String NAME="测试.txt", NUMBERED="测试 (1).txt";

    static final class Provider extends ContentResolver {
        String mode="";
        int writes,deletes;
        ByteArrayOutputStream data=new ByteArrayOutputStream();

        public Cursor query(Uri uri,String[] columns,String a,String[] b,String c,CancellationSignal signal) {
            if (signal!=null) signal.throwIfCanceled();
            return switch (uri.id()) {
                case "folder" -> new Cursor(columns,new Object[]{"dir",mode.equals("read_only")?0:1,"本机目录"});
                case "children" -> new Cursor(columns,new Object[]{"existing",NAME});
                case "existing" -> new Cursor(columns,new Object[]{NUMBERED,0L});
                case "source" -> new Cursor(columns,new Object[]{NAME,null});
                case "output" -> mode.equals("unknown")?null:new Cursor(columns,new Object[]{NUMBERED,0L});
                default -> throw new AssertionError(uri);
            };
        }
        public Uri create(String name) {
            check(name.equals(NUMBERED));
            return switch (mode) {
                case "collision" -> new Uri("existing");
                case "wrong_tree" -> new Uri("content","test","elsewhere","other");
                case "wrong_provider" -> new Uri("content","other","folder","other");
                default -> NEW;
            };
        }
        public boolean delete(Uri uri) {
            check(uri.equals(NEW));
            deletes++;
            if (mode.equals("delete_denied")) throw new SecurityException("local document");
            return !mode.equals("no_delete");
        }
        public OutputStream openOutputStream(Uri uri,String write) {
            check(uri.equals(NEW) && "w".equals(write));
            writes++;
            return data;
        }
        public InputStream openInputStream(Uri uri) {
            check(uri.equals(LOCAL));
            return new ByteArrayInputStream(BYTES) {
                @Override public void close() throws IOException { throw new IOException("provider close failed"); }
            };
        }
    }

    static FileTransfer download(boolean valid) throws Exception {
        ByteArrayOutputStream tape=new ByteArrayOutputStream();
        DataOutputStream out=new DataOutputStream(tape);
        out.write(frames("{\"type\":\"download\",\"size\":"+BYTES.length+"}"));
        out.writeInt(BYTES.length);
        out.write(BYTES);
        out.writeInt(0);
        String hash=valid?OfficeAuth.hex(MessageDigest.getInstance("SHA-256").digest(BYTES)):"bad";
        out.write(frames("{\"type\":\"finish\",\"size\":"+BYTES.length+",\"sha256\":\""+hash+"\"}"));
        return channel(new ByteArrayOutputStream(),tape.toByteArray());
    }

    public static void main(String[] args) throws Exception {
        check(FileDocuments.selected(new Intent(LOCAL,new ClipData(LOCAL,NEW,LOCAL))).equals(List.of(LOCAL,NEW)));
        rejected("phone_storage",()->FileDocuments.selected(new Intent(null,null)));
        rejected("phone_storage",()->FileDocuments.selected(new Intent(null,
                new ClipData(LOCAL,new Uri("file","test","folder","x")))));
        FileTransfer.Location folder=new FileTransfer.Location("V","模拟卷",true,List.of("收件箱"));
        FileBrowser.Download remote=new FileBrowser.Download(folder,new FileTransfer.Entry(NAME,BYTES.length));
        Provider provider=new Provider();
        FileDocuments documents=new FileDocuments(provider);
        provider.mode="read_only";
        rejected("phone_folder",()->documents.new Folder(TREE));
        for (String failure:List.of("collision","wrong_tree","wrong_provider","unknown")) {
            provider.mode=failure;
            try (FileTransfer session=download(true)) {
                String code=switch (failure) {
                    case "collision" -> "destination_exists";
                    case "unknown" -> "cleanup_failed";
                    default -> "phone_folder";
                };
                rejected(code,()->documents.new Folder(TREE).download(session,remote,(done,size)->{}));
            }
        }
        check(provider.writes==0 && provider.deletes==0);
        provider.mode="";
        try (FileTransfer session=download(true)) {
            String saved=documents.new Folder(TREE).download(session,remote,(done,size)->{});
            check(NUMBERED.equals(saved) && Arrays.equals(provider.data.toByteArray(),BYTES));
            check(provider.writes==1 && provider.deletes==0);
        }
        for (String failure:List.of("bad_hash","no_delete","cancelled")) {
            provider.mode=failure;
            try (FileTransfer session=download(false)) {
                String code=switch (failure) {
                    case "bad_hash" -> "checksum";
                    case "no_delete" -> "cleanup_failed";
                    default -> "cancelled";
                };
                rejected(code,()->documents.new Folder(TREE).download(session,remote,(done,size)->{
                    if (failure.equals("cancelled")) session.abort();
                }));
            }
        }
        check(provider.writes==4 && provider.deletes==3);
        // A failed cleanup must remain reportable even when the batch is cancelled, and the
        // original rejection must still invalidate the remote location.
        for (String reason:List.of("authorization","root_unavailable","file_unavailable")) {
            String response=reason.equals("authorization")?"{\"type\":\"error\",\"code\":-2}":
                    "{\"type\":\"error\",\"code\":-7,\"message\":\""+reason+"\"}";
            for (String mode:List.of("","no_delete","delete_denied")) {
                if (mode.isEmpty() && reason.equals("file_unavailable")) continue;
                Provider local=new Provider();
                local.mode=mode;
                FileDocuments target=new FileDocuments(local);
                try (FileTransfer session=channel(response)) {
                    FileBrowser.Batch batch=new FileBrowser.Batch(2);
                    batch.run(index->target.new Folder(TREE).download(session,remote,(done,size)->{}),
                            ()->local.deletes>0 && mode.equals("delete_denied"));
                    check(local.deletes==1 && local.writes==1);
                    check(batch.failed()==1 && batch.skipped()==1);
                    Exception error=batch.results.get(0).error;
                    check(error instanceof FileTransfer.Problem);
                    if (mode.isEmpty()) check(reason.equals(error.getMessage()));
                    else {
                        check(batch.cancelled==mode.equals("delete_denied") && "cleanup_failed".equals(error.getMessage()));
                        check(error.getCause() instanceof FileTransfer.Problem);
                        check(reason.equals(error.getCause().getMessage()));
                    }
                }
            }
        }
        ByteArrayOutputStream wire=new ByteArrayOutputStream();
        try (FileTransfer session=channel(wire,frames("{\"type\":\"accept\"}",
                "{\"type\":\"saved\",\"name\":\""+NUMBERED+"\"}"))) {
            FileTransfer.Entry source=documents.source(LOCAL);
            check(source.size==-1 && source.name.equals(NAME));
            String saved=documents.upload(session,folder,LOCAL,source,(done,size)->{});
            check(NUMBERED.equals(saved));
            check(wire.toString(StandardCharsets.UTF_8).contains("\"root\":\"V\",\"path\":[\"收件箱\"]"));
        }
    }
}
