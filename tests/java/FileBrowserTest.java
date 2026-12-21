package com.limelight.control;

import com.limelight.control.FileTransfer.Entry;
import com.limelight.control.FileTransfer.Location;
import com.limelight.control.FileTransfer.Page;
import com.limelight.control.FileTransfer.Problem;
import com.limelight.control.FileTransfer.Protocol;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.lang.reflect.Field;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.List;

import static com.limelight.control.FileTransferTest.check;
import static com.limelight.control.FileTransferTest.rejected;

/** Pure JVM, recorded frames only. No discovery, authentication, TLS, provider or filesystem. */
public final class FileBrowserTest {
    static final String END="{\"type\":\"end\",\"more\":false}";
    static final String TRANSFER="{\"type\":\"root\",\"id\":\"transfer\",\"name\":\"传输目录\",\"writable\":true}";
    static final String WIN="{\"type\":\"root\",\"id\":\"V\",\"name\":\"V:\\\\\",\"writable\":true}";
    static final String MAC="{\"type\":\"root\",\"id\":\"mac_1\",\"name\":\"本地卷\",\"writable\":false}";
    static final String ROOTS="{\"type\":\"roots\"}";

    static byte[] frames(String... messages) throws IOException {
        ByteArrayOutputStream bytes=new ByteArrayOutputStream();
        DataOutputStream out=new DataOutputStream(bytes);
        for (String message:messages) {
            byte[] payload=message.getBytes(StandardCharsets.UTF_8);
            out.writeInt(payload.length+1);
            out.write('J');
            out.write(payload);
        }
        return bytes.toByteArray();
    }

    static void set(FileTransfer session,String name,Object value) throws Exception {
        Field field=FileTransfer.class.getDeclaredField(name);
        field.setAccessible(true);
        field.set(session,value);
    }

    static FileTransfer channel(ByteArrayOutputStream wire,byte[] responses) throws Exception {
        FileTransfer session=new FileTransfer();
        session.protocol=Protocol.V2;
        session.writable=true;
        session.device=true;
        set(session,"in",new DataInputStream(new ByteArrayInputStream(responses)));
        set(session,"out",new DataOutputStream(wire));
        return session;
    }

    static FileTransfer channel(String... responses) throws Exception {
        return channel(new ByteArrayOutputStream(),frames(responses));
    }

    static void locations() throws Exception {
        // File permission is set by the host. A phone must never be able to ask for a wider grant.
        for (var method:FileTransfer.class.getDeclaredMethods())
            if ("requestAccess".equals(method.getName())) throw new AssertionError("Remote permission request API still present");

        ByteArrayOutputStream wire=new ByteArrayOutputStream();
        for (boolean write:List.of(false,true)) {
            wire.reset();
            try (FileTransfer session=channel(wire,frames(TRANSFER,END))) {
                session.device=false;
                session.writable=write;
                Page available=FileBrowser.roots(session);
                check(available.files.size()==1 && available.files.get(0).root.writable==write);
                check(FileBrowser.canUpload(available,null)==write);
                String restricted=FileBrowser.browsingHint(Protocol.V2,available,null);
                check(restricted.contains("磁盘") && restricted.contains("授权"));
                if (!write) check(restricted.contains("只读") && !restricted.contains("上传"));
                check(Arrays.equals(wire.toByteArray(),frames(ROOTS)));
            }
            wire.reset();
            try (FileTransfer session=channel(wire,frames(TRANSFER,MAC,WIN,END))) {
                session.writable=write;
                Page available=FileBrowser.roots(session);
                check(available.files.size()==3 && available.files.get(0).root.id.equals("mac_1"));
                check(!available.files.get(0).root.writable && available.files.get(1).root.writable==write);
                check(available.files.get(2).root.id.equals("transfer"));
                check(Arrays.equals(wire.toByteArray(),frames(ROOTS)));
            }
        }
        for (String invalid:List.of("{\"type\":\"waiting\"}",
                "{\"type\":\"access\",\"result\":\"granted\",\"writable\":true}",WIN,END)) {
            wire.reset();
            try (FileTransfer session=channel(wire,frames(invalid,END))) {
                session.device=false;
                rejected("protocol",()->FileBrowser.roots(session));
                check(Arrays.equals(wire.toByteArray(),frames(ROOTS)));
            }
        }
        wire.reset();
        try (FileTransfer session=channel(wire,new byte[0])) {
            session.protocol=Protocol.V1;
            check(FileBrowser.roots(session).files.get(0).root==Location.TRANSFER);
            check(wire.size()==0);
        }
    }

    static void permissions() throws Exception {
        Page limited,devices,readOnly,mixed,volumes;
        try (FileTransfer session=channel(TRANSFER,END)) {
            session.device=false;
            limited=FileBrowser.roots(session);
        }
        try (FileTransfer session=channel(TRANSFER,WIN,END)) { devices=FileBrowser.roots(session); }
        try (FileTransfer session=channel(TRANSFER,WIN,END)) {
            session.writable=false;
            readOnly=FileBrowser.roots(session);
        }
        try (FileTransfer session=channel(TRANSFER,MAC,END)) { mixed=FileBrowser.roots(session); }
        try (FileTransfer session=channel(MAC,END)) { volumes=FileBrowser.roots(session); }
        Location transfer=limited.files.get(0).root, drive=devices.files.get(0).root.child("收件箱");
        check(!FileBrowser.hasDisks(limited) && FileBrowser.hasDisks(devices) && FileBrowser.hasDisks(volumes));
        String hint=FileBrowser.browsingHint(Protocol.V2,limited,null);
        check(hint.contains("文件访问") && hint.contains("本机") && hint.contains("刷新") && hint.contains("传输目录"));
        check(FileBrowser.browsingHint(Protocol.V1,limited,null).contains("旧版"));
        check(FileBrowser.canUpload(limited,transfer) && FileBrowser.canUpload(devices,drive));
        check(!FileBrowser.canUpload(limited,drive) && !FileBrowser.canUpload(volumes,transfer));
        check(!FileBrowser.canUpload(devices,new Location("V","别的卷",true,List.of())));
        check(!FileBrowser.canUpload(devices,FileBrowser.resolve(readOnly,drive)));
        check(FileBrowser.canUpload(mixed,null) && FileBrowser.canUpload(mixed,transfer));
        check(!FileBrowser.canUpload(mixed,mixed.files.get(0).root));
        for (Page page:List.of(readOnly,volumes)) {
            check(!FileBrowser.canUpload(page,null));
            String top=FileBrowser.browsingHint(Protocol.V2,page,null);
            check(top.contains("只读") && !top.contains("上传"));
            for (Entry entry:page.files) {
                String folder=FileBrowser.browsingHint(Protocol.V2,page,entry.root);
                check(folder.contains("只读") && !folder.contains("上传"));
            }
        }
        String onlyMac=FileBrowser.browsingHint(Protocol.V2,mixed,mixed.files.get(0).root);
        check(onlyMac.contains("只读") && !onlyMac.contains("上传"));
        check(!FileBrowser.browsingHint(Protocol.V2,mixed,null).contains("上传"));

        // Refresh must not carry an old write permission or substitute a new destination.
        Location changed=FileBrowser.resolve(readOnly,drive);
        check(!changed.writable && changed.path.equals(drive.path) && !FileBrowser.canUpload(readOnly,drive));
        rejected("root_unavailable",()->FileBrowser.resolve(limited,drive));
        ByteArrayOutputStream wire=new ByteArrayOutputStream();
        try (FileTransfer session=channel(wire,new byte[0])) {
            rejected("read_only",()->session.upload(changed,new ByteArrayInputStream(new byte[0]),
                    "空文件.txt",0,(a,b)->{}));
            check(wire.size()==0);
        }
    }

    static void selection() throws Exception {
        Page locations,limited;
        try (FileTransfer session=channel(TRANSFER,WIN,MAC,END)) { locations=FileBrowser.roots(session); }
        try (FileTransfer session=channel(TRANSFER,END)) {
            session.device=false;
            limited=FileBrowser.roots(session);
            check(limited.files.size()==1 && "transfer".equals(limited.files.get(0).root.id));
        }
        Location root=locations.files.get(0).root, mac=locations.files.get(1).root;
        check(root.id.equals("V") && mac.id.equals("mac_1") && !mac.writable);
        check("transfer".equals(locations.files.get(2).root.id));
        Location a=root.child("目录 A"), b=root.child("目录 B");
        rejected("root_unavailable",()->FileBrowser.resolve(limited,a));
        rejected("root_unavailable",()->FileBrowser.resolve(locations,new Location("V","另一个卷",true,List.of())));
        try (FileTransfer session=channel(WIN,END)) {
            session.writable=false;
            check(!FileBrowser.resolve(FileBrowser.roots(session),a).writable);
        }
        Page first=new Page(), second=new Page();
        first.files.add(new Entry("子文件夹",0,true,null));
        for (int i=1;i<64;i++) first.files.add(new Entry("照片 "+i+".png",i));
        second.files.add(new Entry("照片 64.png",64));
        second.files.add(new Entry("📃.txt",0));
        FileBrowser.Selection files=new FileBrowser.Selection();
        files.togglePage(a,first);
        check(files.size()==63 && files.allChecked(a,first));
        files.toggle(a,second.files.get(0));
        files.togglePage(a,second);
        check(files.size()==65 && files.allChecked(a,second));
        files.togglePage(a,first);
        check(files.size()==2 && !files.checked(a,first.files.get(0)));
        files.toggle(b,second.files.get(0));
        files.toggle(mac,second.files.get(0));
        files.toggle(Location.TRANSFER,second.files.get(0));
        check(files.size()==5);
        // A one-file picker survives Activity recreation without being inserted into multi-select.
        byte[] one=FileBrowser.Selection.save(List.of(new FileBrowser.Download(a,second.files.get(0))));
        FileBrowser.Selection restored=FileBrowser.Selection.restore(one);
        check(restored.size()==1 && restored.checked(a,second.files.get(0)) && files.size()==5);
        check(!restored.snapshot().get(0).folder.writable);
        byte[] state=files.save();
        files=FileBrowser.Selection.restore(state);
        check(files.size()==5 && files.allChecked(a,second) && files.checked(b,second.files.get(0)));
        check(files.snapshot().get(0).folder.path.equals(a.path) && !files.snapshot().get(0).folder.writable);
        List<FileBrowser.Download> snapshot=files.snapshot();
        files.remove(snapshot.get(1));
        check(snapshot.size()==5 && files.size()==4);
        Page changed=new Page();
        changed.files.add(new Entry("照片 64.png",65));
        files.reconcile(locations,b,changed);
        check(files.size()==3 && files.checked(a,second.files.get(0)) && !files.checked(b,second.files.get(0)));
        files.reconcile(limited,null,limited);
        check(files.size()==1 && files.checked(Location.TRANSFER,second.files.get(0)));
        try {
            FileBrowser.Selection.restore(Arrays.copyOf(state,state.length-1));
            throw new AssertionError("Truncated state restored");
        } catch (IOException expected) {}
        rejected("invalid_path",()->FileBrowser.Selection.restore(Arrays.copyOf(state,state.length+1)));
        for (int i=0;i<800;i++) files.toggle(a,new Entry("中".repeat(100)+i,0));
        check(files.save()==null && files.size()==801);
    }

    static void names() throws Exception {
        FileBrowser.LocalNames names=new FileBrowser.LocalNames();
        names.remember("a","File.txt");
        check(names.available("file.txt").equals("file (1).txt"));
        rejected("destination_exists",()->names.claim("a","file (1).txt",0));
        rejected("destination_exists",()->names.claim("b","FILE.TXT",0));
        rejected("destination_exists",()->names.claim("b","file (1).txt",5));
        names.claim("b","file (1).txt",0);
        check(names.available("file.txt").equals("file (2).txt"));
        String longName=names.available("🌲".repeat(123)+".png");
        check(longName.endsWith(".png") && longName.getBytes(StandardCharsets.UTF_8).length<=255);
        names.claim("c",longName,-1);
        check(names.available("🌲".repeat(123)+".png").endsWith(" (1).png"));
    }

    static void batches() {
        for (String code:List.of("file_changed","file_unavailable","destination_exists","authorization","checksum")) {
            FileBrowser.Batch files=FileBrowser.Batch.downloads(3);
            files.run(i->{
                if (i==0) return "下载 (1).txt";
                if (i==1) throw new Problem(code);
                throw new AssertionError("Must not write a later download after failure");
            },()->false);
            check(!files.cancelled && files.succeeded==1 && files.failed()==1 && files.skipped()==1);
            check("下载 (1).txt".equals(files.results.get(0).saved));
        }
        FileBrowser.Batch cancelledDownloads=FileBrowser.Batch.downloads(3);
        cancelledDownloads.run(i->{
            if (i>0) throw new AssertionError("Must not write a later download after cancellation");
            return "完成.txt";
        },()->!cancelledDownloads.results.isEmpty());
        check(cancelledDownloads.cancelled && cancelledDownloads.succeeded==1 && cancelledDownloads.skipped()==2);
        FileBrowser.Batch mixed=new FileBrowser.Batch(4);
        mixed.run(i->{
            if (i==1) throw new Problem("file_changed");
            if (i==2) throw new Problem("upload_unconfirmed");
            return "收到 "+i;
        },()->false);
        check(mixed.succeeded==1 && mixed.failed()==2 && mixed.skipped()==1);
        check("收到 0".equals(mixed.results.get(0).saved));
        for (String fatal:List.of("authorization","root_unavailable","read_only","grant_changed","checksum","disk_full")) {
            FileBrowser.Batch batch=new FileBrowser.Batch(5);
            batch.run(i->{throw new Problem(fatal);},()->false);
            check(batch.failed()==1 && batch.skipped()==4);
        }
        for (String reason:List.of("cancelled","upload_unconfirmed","cleanup_failed")) {
            FileBrowser.Batch batch=new FileBrowser.Batch(3);
            boolean[] cancelled={false};
            batch.run(i->{
                if (i==0) return "已收";
                cancelled[0]=true;
                throw new Problem(reason);
            },()->cancelled[0]);
            check(batch.cancelled && batch.succeeded==1 && batch.skipped()+batch.failed()==2);
            check(batch.failed()==("cancelled".equals(reason)?0:1));
        }
        FileBrowser.Batch stopped=new FileBrowser.Batch(3);
        stopped.run(i->{throw new AssertionError("No retry after cancellation");},()->true);
        check(stopped.cancelled && stopped.skipped()==3);
    }

    public static void main(String[] args) throws Exception {
        locations();
        permissions();
        selection();
        names();
        batches();
    }
}
