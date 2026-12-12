package com.limelight.control;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.KeyFactory;
import java.security.PrivateKey;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;
import java.security.spec.PKCS8EncodedKeySpec;
import java.util.Arrays;
import java.util.Random;

public final class FileTransferTest {
    static Path root;
    static int port;

    static X509Certificate certificate(String name) throws Exception {
        try (var stream = Files.newInputStream(root.resolve(name))) {
            return (X509Certificate)CertificateFactory.getInstance("X.509").generateCertificate(stream);
        }
    }

    static FileTransfer connect() throws Exception {
        var transfer = new FileTransfer();
        PrivateKey key = KeyFactory.getInstance("RSA").generatePrivate(
                new PKCS8EncodedKeySpec(Files.readAllBytes(root.resolve("client.pk8"))));
        try {
            transfer.connect("127.0.0.1",port,certificate("host.der"),certificate("client.der"),key);
            return transfer;
        } catch (Exception e) {
            transfer.close();
            throw e;
        }
    }

    public static void main(String[] args) throws Exception {
        root=Path.of(args[0]);
        port=Integer.parseInt(args[1]);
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
