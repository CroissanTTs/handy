package com.limelight.control;

import android.content.ClipData;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.KeyFactory;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;
import java.security.spec.PKCS8EncodedKeySpec;
import java.util.concurrent.atomic.AtomicInteger;

/** Disposable TLS peer. No Android services, real text, or recorded identities. */
public final class MobileSyncTest {
    private static X509Certificate cert(Path file) throws Exception {
        try (var in=Files.newInputStream(file)) {
            return (X509Certificate)CertificateFactory.getInstance("X.509").generateCertificate(in);
        }
    }
    public static void main(String[] args) throws Exception {
        Path root=Path.of(args[0]);
        var client=cert(root.resolve("client.der"));
        var host=cert(root.resolve("host.der"));
        var key=KeyFactory.getInstance("RSA").generatePrivate(new PKCS8EncodedKeySpec(Files.readAllBytes(root.resolve("client.pk8"))));
        int port=Integer.parseInt(args[1]);
        String session=args[2];
        try(FileTransfer out=new FileTransfer()) {
            String result=out.output("127.0.0.1",port,host,client,key,session,"测试🙂","<b>测试🙂</b>",true);
            if(!"copied".equals(result))throw new AssertionError("Missing batch fallback receipt");
        }
        AtomicInteger count=new AtomicInteger();
        var link=new MobileSyncLink();
        // The Android platform here consists solely of the test's in-memory classes.
        var activity=new android.app.Activity();
        var os=activity.os;
        var sent=new AtomicInteger();
        var board=new MobileClipboard(activity,new MobileClipboard.Listener(){
            public boolean active(){return count.get()==2||count.get()==3;}
            public void issue(String message){throw new AssertionError("Unexpected issue");}
            public void changed(String text,String html){
                if(sent.incrementAndGet()>2||!link.offer(text,html))throw new AssertionError("Echo or stale change");
            }
        });
        os.copy(ClipData.newPlainText("fixture","before"));
        if(link.offer("old","")) throw new AssertionError("Sent before permission");
        link.run("127.0.0.1",port,host,client,key,session,new MobileSyncLink.Listener(){
            public void status(String value) {
                switch(value) {
                case "waiting":
                    if(!count.compareAndSet(0,1)) throw new AssertionError();
                    break;
                case "ready":
                    if(!count.compareAndSet(1,2)||!board.start()||os.reads!=0||sent.get()!=0)
                        throw new AssertionError("Pre-grant copy");
                    os.copy(ClipData.newHtmlText("fixture","中文🙂","<i>中文🙂</i>"));
                    os.notifyChange();
                    if(sent.get()!=1)throw new AssertionError("Duplicate clipboard notification");
                    break;
                case "denied":
                    if(!count.compareAndSet(3,4)) throw new AssertionError();
                    board.stop();
                    os.copy(ClipData.newPlainText("fixture","late"));
                    if(os.hook!=null || sent.get()!=2)throw new AssertionError("Unauthorized listener");
                    break;
                default: throw new AssertionError("Unexpected sync state "+value);
                }
            }
            public void received(String text,String html) {
                if(!"来回剪贴板🙂".equals(text) || !"<b>来回剪贴板🙂</b>".equals(html) ||
                        !count.compareAndSet(2,3)||!board.receive(text,html))throw new AssertionError();
                os.notifyChange();
                var paste=os.getPrimaryClip().getItemAt(0);
                if(!text.contentEquals(paste.getText())||!html.equals(paste.getHtmlText())||
                        os.writes!=1||sent.get()!=1)throw new AssertionError("Missing remote copy or echo");
                os.copy(ClipData.newPlainText("fixture","done"));
            }
        });
        link.close();
        if(count.get()!=4 || link.offer("late","")) throw new AssertionError("Stale sender");
        System.out.println("OK");
    }
}
