package com.limelight.control;

import android.content.Context;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.security.GeneralSecurityException;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

/** Uses generated certificates, a temporary app directory and an isolated loopback host. */
public final class PcIdentityTest {
    interface Call { void invoke() throws Exception; }
    static void reject(Call call) throws Exception {
        try {call.invoke();throw new AssertionError("accepted invalid identity");}
        catch(IOException|GeneralSecurityException|IllegalArgumentException expected) {}
    }
    static void check(boolean value) { if(!value) throw new AssertionError(); }
    static X509Certificate pin(File dir,String name) throws Exception {
        try(FileInputStream file=new FileInputStream(new File(dir,name+".der"))) {
            return (X509Certificate)CertificateFactory.getInstance("X509").generateCertificate(file);
        }
    }
    private static final class Desktop implements OfficeConnection.Listener {
        final OfficeConnection channel;
        final OfficeFrameOrder order=new OfficeFrameOrder();
        final CountDownLatch closed=new CountDownLatch(1);
        final boolean controller;
        int frames,error;
        String failedStage,kind;
        Desktop(Context context,int port,PcIdentity.Entry peer,boolean controller) {
            this.controller=controller;
            order.enablePcVisuals();
            channel=new OfficeConnection(context,peer.host,peer.pin,this,
                    (raw,host,pin,notify)->OfficeChannel.connect(raw,host,pin,notify,port));
            channel.setPcPeer((fp,n,codec,session)->PcIdentity.open(context,peer.host,peer.pin,peer.client).auth(fp,n,codec,session));
            channel.setControllerOnly(controller);
            channel.deviceKind("fold");
        }
        public void onDeviceKind(String value) {
            check(kind==null);
            kind=value;
        }
        public void onReady(int w,int h) {
            check(kind!=null&&w==320&&h==200&&channel.isMacPeer());
            channel.sendUtf8Text("discard before ready");
        }
        public void onState(int w,int h,boolean display,boolean adapted,String reason) {
            check(display!=controller&&!adapted);
            if(controller)channel.sendMouseMove((short)5,(short)-8);
        }
        public void onFrame(OfficeFrame frame) {
            try {check(!controller&&order.accept(frame));}
            catch(IOException error){throw new AssertionError(error);}
            frames++;
            check(frame.jpeg==(frames==1));
            if(frames==2)check(frame.copies.size()==1&&frame.patches.get(0).width==7);
            channel.acknowledgeFrame(frame.sequence);
            if(frames==2) {
                channel.sendMouseAbsolute(299,104);
                channel.sendMouseButtonDown((byte)1);channel.sendMouseButtonUp((byte)1);
                channel.sendKeyboardInput((short)0x805b,(byte)3,(byte)0,(byte)0);
                channel.sendKeyboardInput((short)0x805b,(byte)4,(byte)0,(byte)0);
                channel.sendUtf8Text("模拟文本");
            }
        }
        public void onError(String stage,int code,String message) {failedStage=stage;error=code;}
        public void onClosed() {closed.countDown();}
        void verify(boolean split,boolean rejectSide) throws Exception {
            verify(split,rejectSide,"mac");
        }
        void verify(boolean split,boolean rejectSide,String expectedKind) throws Exception {
            channel.start();
            try {
                check(closed.await(8,TimeUnit.SECONDS));
                check(expectedKind.equals(kind));
                check(channel.isVersion4()==split&&!channel.isInputChannelReady());
                if(rejectSide)check("input".equals(failedStage)&&error==-1&&frames==0);
                else check(error==-6&&frames==(controller?0:2));
            } finally {channel.close();}
        }
    }
    public static void main(String[] args) throws Exception {
        File dir=new File(args[0]);
        Context context=new Context(dir);
        String address="127.0.0.1",mode=args[2];
        X509Certificate cert=pin(dir,"host"),other=pin(dir,"other");
        String fingerprint=OfficeAuth.fingerprint(cert);
        int port=Integer.parseInt(args[1]);
        String nonce=args[3];
        check("demo.local".equals(PcIdentity.addressOf(" DEMO.local:47993 ")));
        check("demo.local".equals(PcIdentity.addressOf("demo.local.")));
        check("100.88.1.2".equals(PcIdentity.addressOf("１００。８８．１。２：４７９９３")));
        reject(()->PcIdentity.addressOf("127。。0。01"));
        reject(()->PcIdentity.addressOf("100。88。1"));
        for(String unsafe:new String[]{"", "a:123", "1.2.3.555", "a.b\nx", "https://demo.local", "a:::", "a..b"})
            reject(()->PcIdentity.addressOf(unsafe));
        reject(()->PcIdentity.open(context,address,cert,"0".repeat(64)));
        check(PcIdentity.saved(context).isEmpty());
        PcPairing attempt=new PcPairing(context,address,port);
        Call pair=()->attempt.run(code->{
            check(PcIdentity.saved(context).isEmpty());
            System.out.println(code);
            if(mode.equals("cancel"))attempt.cancel();
            else attempt.approve();
        });
        if(!mode.equals("approved")&&!mode.equals("desktop")) {
            reject(pair);
            check(PcIdentity.saved(context).isEmpty());
            return;
        }
        pair.invoke();
        List<PcIdentity.Entry> list=PcIdentity.saved(context);
        check(list.size()==1);
        PcIdentity.Entry peer=list.get(0);
        String id=peer.client;
        check(id.matches("[0-9a-f]{64}")&&peer.host.equals(address)&&peer.pin.equals(cert));
        reject(()->PcIdentity.open(context,"other.local",cert,id));
        reject(()->PcIdentity.open(context,address,other,id));
        reject(()->PcIdentity.open(context,address,cert,"f".repeat(64)));
        PcIdentity saved=PcIdentity.open(context,address,cert,id);
        reject(()->saved.auth(OfficeAuth.fingerprint(other),nonce,"adaptive-v3"));
        reject(()->saved.auth(fingerprint,nonce+"A","adaptive-v3"));
        reject(()->saved.auth(fingerprint,nonce,"pair"));
        reject(()->saved.auth(fingerprint,nonce,"input-v1"));
        reject(()->saved.auth(fingerprint,nonce,"input-v1",nonce));
        reject(()->saved.auth(fingerprint,nonce,"input-v1",nonce+"A"));
        reject(()->saved.auth(fingerprint,nonce,"adaptive-v4",nonce));
        reject(()->saved.auth(fingerprint,nonce,"files-v2",nonce));
        System.out.println(saved.auth(fingerprint,nonce,"adaptive-v3"));
        System.out.println(saved.auth(fingerprint,nonce,"files-v2"));
        if(mode.equals("desktop")) {
            new Desktop(context,port,peer,false).verify(false,false);
            new Desktop(context,port,peer,false).verify(true,false);
            new Desktop(context,port,peer,true).verify(false,false);
            // The next input connection loses ALPN, then another one replaces the TLS certificate.
            for(int i=0;i<2;i++)new Desktop(context,port,peer,false).verify(true,true);
            new Desktop(context,port,peer,false).verify(true,false,"air");
            new Desktop(context,port,peer,true).verify(false,false,"air");
        }
        PcPairing changed=new PcPairing(context,address,port);
        reject(()->changed.run(code->{throw new AssertionError("displayed approval on replaced cert");}));
        check(PcIdentity.open(context,address,cert,id)!=null);
        PcIdentity.forget(context,peer);
        reject(()->PcIdentity.open(context,address,cert,id));
        reject(()->saved.auth(fingerprint,nonce,"adaptive-v3"));
        reject(()->saved.auth(fingerprint,nonce,"adaptive-v4"));
        reject(()->saved.auth(fingerprint,nonce,"input-v1","A".repeat(43)));
        reject(()->saved.auth(fingerprint,nonce,"files-v2"));
        check(PcIdentity.saved(context).isEmpty());
    }
}
