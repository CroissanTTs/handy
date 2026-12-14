package com.limelight.control;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.charset.StandardCharsets;
import java.security.KeyFactory;
import java.security.PrivateKey;
import java.security.Signature;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;
import java.security.spec.PKCS8EncodedKeySpec;
import java.util.Arrays;
import java.util.Collections;
import java.util.Random;

public final class FileTransferTest {
    static Path root;
    static int port;

    static X509Certificate certificate(String name) throws Exception {
        try (var stream = Files.newInputStream(root.resolve(name))) {
            return (X509Certificate)CertificateFactory.getInstance("X.509").generateCertificate(stream);
        }
    }

    static FileTransfer connect(FileTransfer.Protocol protocol) throws Exception {
        var transfer = new FileTransfer();
        PrivateKey key = KeyFactory.getInstance("RSA").generatePrivate(
                new PKCS8EncodedKeySpec(Files.readAllBytes(root.resolve("client.pk8"))));
        try {
            transfer.connect("127.0.0.1",port,certificate("host.der"),certificate("client.der"),key,protocol);
            return transfer;
        } catch (Exception e) {
            transfer.close();
            throw e;
        }
    }

    static FileTransfer connect() throws Exception {
        return connect(FileTransfer.Protocol.DETECT);
    }

    static FileTransfer connectPc() throws Exception {
        var transfer = new FileTransfer();
        var signing = KeyFactory.getInstance("Ed25519").generatePrivate(
                new PKCS8EncodedKeySpec(Files.readAllBytes(root.resolve("pc.pk8"))));
        String key = OfficeAuth.hex(Files.readAllBytes(root.resolve("pc.raw")));
        try {
            transfer.connectPc("127.0.0.1",port,certificate("host.der"),(host,nonce,codec)->{
                check("files-v2".equals(codec));
                Signature signature=Signature.getInstance("Ed25519");
                signature.initSign(signing);
                signature.update(("LRPC1\n"+host+"\n"+nonce+"\n"+codec+"\nHandy Android").getBytes(StandardCharsets.UTF_8));
                return "{\"type\":\"pc_auth\",\"name\":\"Handy Android\",\"key\":\""+key+
                        "\",\"signature\":\""+OfficeAuth.hex(signature.sign())+"\",\"codec\":\""+codec+"\"}";
            }, FileTransfer.Protocol.DETECT);
            return transfer;
        } catch (Exception error) {
            transfer.close();
            throw error;
        }
    }

    static void check(boolean value) {
        if (!value) throw new AssertionError();
    }

    interface Attempt { void run() throws Exception; }
    static void rejected(String code, Attempt attempt) throws Exception {
        try {
            attempt.run();
            throw new AssertionError("accepted "+code);
        } catch (FileTransfer.Problem expected) {
            check(code.equals(expected.getMessage()));
        }
    }

    static void paths() throws Exception {
        var drive = new FileTransfer.Location("V", "V:\\", true, Collections.emptyList());
        var folder = drive.child("工作 区").child("A 📸");
        check(folder.path.size()==2 && folder.parent().path.equals(Arrays.asList("工作 区")));
        check(drive.path.isEmpty() && folder.path.size()==2);
        check(folder.atDepth(0).path.isEmpty() && folder.atDepth(1).id.equals("V"));
        check(folder.breadcrumb().equals("V:\\  ›  工作 区  ›  A 📸"));
        rejected("invalid_path", ()->folder.atDepth(3));
        for (String invalid : new String[]{"", ".", "..", "a\\b", "a/b", "C:", "NUL.txt",
                "CoN .txt", "lpt²", ".LANREMOTE-tmp-x", "a.", "a ", "\0", "\ud800", "📷".repeat(128)}) {
            rejected("invalid_name", ()->drive.child(invalid));
        }
        rejected("invalid_path", ()->new FileTransfer.Location("C:", "x", true, Collections.emptyList()));
        rejected("invalid_path", ()->new FileTransfer.Location("V", "V", true, Collections.nCopies(65, "x")));
        rejected("invalid_path", ()->new FileTransfer.Location("V", "V", true,
                Collections.nCopies(11, "界".repeat(250))));
    }

    static void browse() throws Exception {
        FileTransfer.Location drive;
        try (var transfer = connect()) {
            check(transfer.device && transfer.writable && transfer.protocol == FileTransfer.Protocol.V2);
            var roots = transfer.roots();
            check(roots.files.size()==2 && !roots.more);
            drive = roots.files.get(1).root;
            check(drive.id.equals("V") && drive.writable && drive.path.isEmpty());
        }
        var nested = drive.child("工作 区");
        try (var transfer = connect(FileTransfer.Protocol.V2)) {
            var page = transfer.list(drive,0);
            check(page.files.size()==64 && page.more && page.files.get(0).directory);
            check(page.files.get(0).name.equals("工作 区"));
        }
        try (var transfer = connect(FileTransfer.Protocol.V2)) {
            var page = transfer.list(drive,64);
            check(page.files.size()==1 && !page.more && !page.files.get(0).directory);
        }
        byte[] original = new byte[65539];
        new Random(77).nextBytes(original);
        String saved;
        try (var transfer = connect(FileTransfer.Protocol.V2)) {
            saved=transfer.upload(nested,new ByteArrayInputStream(original),"A 📸.txt",-1,(n,total)->{});
            check(saved.equals("A 📸 (1).txt"));
        }
        try (var transfer = connect(FileTransfer.Protocol.V2)) {
            var copy=new ByteArrayOutputStream();
            transfer.download(nested,new FileTransfer.Entry(saved,original.length),copy,(n,total)->{});
            check(Arrays.equals(copy.toByteArray(),original));
        }
    }

    static void scenario(String mode) throws Exception {
        switch (mode) {
            case "parallel":
            case "parallelRevoke": {
                var target = new FileTransfer.Location("V", "测试卷", true, Collections.singletonList("工作 区"));
                var mobile = new byte[65539];
                Arrays.fill(mobile,(byte)77);
                try (var transfer=connect()) {
                    if ("parallelRevoke".equals(mode)) {
                        rejected("authorization",()->transfer.upload(target,new ByteArrayInputStream(mobile),
                                "same.bin",mobile.length,(n,t)->{}));
                        break;
                    }
                    String result=transfer.upload(target,new ByteArrayInputStream(mobile),"same.bin",mobile.length,(n,t)->{});
                    check("same (1).bin".equals(result) || "same (2).bin".equals(result));
                }
                try (var transfer=connect()) {
                    var sink=new ByteArrayOutputStream();
                    transfer.download(target,new FileTransfer.Entry("same.bin",8),sink,(n,t)->{});
                    check(Arrays.equals(sink.toByteArray(),"original".getBytes(StandardCharsets.US_ASCII)));
                }
                break;
            }
            case "pcBrowse":
                FileTransfer.Location root;
                try (var transfer = connectPc()) {
                    var page=transfer.roots();
                    check(page.files.size()==1 && page.files.get(0).root.id.startsWith("mac_"));
                    root=page.files.get(0).root;
                }
                try (var transfer = connectPc()) {
                    var page=transfer.list(root,0);
                    check(page.files.get(0).directory && page.files.get(0).name.equals("工作 区"));
                }
                var directory=root.child("工作 区");
                byte[] data=new byte[65539];
                new Random(88).nextBytes(data);
                String saved;
                try (var transfer = connectPc()) {
                    long[] last={-1,-1};
                    saved=transfer.upload(directory,new ByteArrayInputStream(data),"A 📸.txt",-1,
                            (n,t)->{ last[0]=n; last[1]=t; });
                    check(last[0]==data.length && last[1]==data.length);
                    check(saved.equals("A 📸 (1).txt"));
                }
                try (var transfer = connectPc()) {
                    var bytes=new ByteArrayOutputStream();
                    transfer.download(directory,new FileTransfer.Entry(saved,data.length),bytes,(n,t)->{});
                    check(Arrays.equals(data,bytes.toByteArray()));
                }
                break;
            case "pcNoFallback": rejected("upgrade",FileTransferTest::connectPc); break;
            case "pcDenied": rejected("authorization",FileTransferTest::connectPc); break;
            case "pcStorageError":
                try (var transfer = connectPc()) {
                    rejected("storage_error",()->transfer.list(0));
                }
                break;
            case "pcBadPin":
                try { connectPc().close(); throw new AssertionError("Unbound host"); }
                catch (java.security.GeneralSecurityException expected) { }
                break;
            case "pcReadOnly":
                try (var transfer = connectPc()) {
                    rejected("read_only",()->transfer.upload(new ByteArrayInputStream(new byte[0]),"x",0,(n,t)->{}));
                }
                break;
            case "browse": browse(); break;
            case "transferOnly":
                try (var transfer = connect()) {
                    check(transfer.protocol==FileTransfer.Protocol.V2 && !transfer.device);
                    var roots=transfer.roots();
                    check(roots.files.size()==1 && "transfer".equals(roots.files.get(0).root.id));
                }
                break;
            case "legacy":
                try (var transfer = connect()) {
                    check(transfer.protocol==FileTransfer.Protocol.V1 && !transfer.device);
                    check(transfer.list(0).files.isEmpty());
                }
                try (var transfer = connect(FileTransfer.Protocol.V1)) {
                    rejected("root_unavailable", () -> transfer.list(FileTransfer.Location.TRANSFER.child("folder"),0));
                }
                break;
            case "denied": rejected("authorization", FileTransferTest::connect); break;
            case "noFallback": rejected("upgrade", ()->connect(FileTransfer.Protocol.V2)); break;
            case "readOnly":
                try (var transfer = connect()) {
                    check(!transfer.writable);
                    rejected("read_only", ()->transfer.upload(new ByteArrayInputStream(new byte[0]),"x",0,(n,t)->{}));
                }
                break;
            case "lateError":
                try (var transfer = connect()) {
                    rejected("upgrade", ()->transfer.upload(new ByteArrayInputStream(new byte[0]),"x",0,(n,t)->{}));
                }
                break;
            case "declinedFinish":
                try (var transfer = connect()) {
                    rejected("checksum", ()->transfer.upload(new ByteArrayInputStream(new byte[0]),"x",0,(n,t)->{}));
                }
                break;
            case "invalidReceipt":
            case "wrongReceipt":
            case "unconfirmed":
                try (var transfer = connect()) {
                    rejected("upload_unconfirmed", ()->transfer.upload(new ByteArrayInputStream(new byte[0]),"x",0,(n,t)->{}));
                }
                break;
            case "badPage":
                try (var transfer = connect()) { rejected("protocol", ()->transfer.list(0)); }
                break;
            case "badName":
                try (var transfer = connect()) { rejected("invalid_name", ()->transfer.list(0)); }
                break;
            default: throw new AssertionError(mode);
        }
    }

    public static void main(String[] args) throws Exception {
        paths();
        if (args.length==0) return;
        root=Path.of(args[0]);
        port=Integer.parseInt(args[1]);
        if (args.length==3 && args[2].matches("[A-Za-z0-9_-]{43}")) {
            PrivateKey key = KeyFactory.getInstance("RSA").generatePrivate(
                    new PKCS8EncodedKeySpec(Files.readAllBytes(root.resolve("client.pk8"))));
            try (var channel=new FileTransfer()) {
                String result=channel.paste("127.0.0.1",port,certificate("host.der"),certificate("client.der"),
                        key,args[2],"手机🖋\n\t字","<p><strong>手机🖋</strong><br>字</p>");
                if (!"rich".equals(result)) throw new AssertionError(result);
            }
            return;
        }
        if (args.length==3) {
            scenario(args[2]);
            return;
        }
        for (int length : new int[]{0, 1048581}) {
            byte[] original = new byte[length];
            new Random(21).nextBytes(original);
            String name="文件 "+length+".dat";
            try (var transfer=connect()) {
                String saved = transfer.upload(new ByteArrayInputStream(original),name,length==0?0:-1,(n,total)->{});
                if (!name.equals(saved)) throw new AssertionError("wrong upload name");
            }
            FileTransfer.Entry entry;
            try (var transfer=connect()) {
                entry=transfer.list(0).files.stream().filter(f->name.equals(f.name)).findFirst().orElseThrow();
            }
            try (var transfer=connect()) {
                var copy=new ByteArrayOutputStream();
                transfer.download(entry,copy,(n,total)->{
                    if (total!=length || n>total) throw new AssertionError("bad progress");
                });
                if (!Arrays.equals(original,copy.toByteArray())) throw new AssertionError("round-trip mismatch");
            }
        }
    }
}
