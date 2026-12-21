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
        catch(IOException|GeneralSecurityException|IllegalArgumentException|IllegalStateException expected) {}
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
        Desktop(Context context,int port,PcIdentity.Temporary peer) {
            controller=false;
            order.enablePcVisuals();
            channel=new OfficeConnection(context,peer.host,peer.pin,this,
                    (raw,host,pin,notify)->OfficeChannel.connect(raw,host,pin,notify,port));
            channel.setPcPeer(peer::auth);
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
        void verify(boolean split,String rejectStage) throws Exception {
            verify(split,rejectStage,"mac");
        }
        void verify(boolean split,String rejectStage,String expectedKind) throws Exception {
            channel.start();
            try {
                check(closed.await(8,TimeUnit.SECONDS));
                check(expectedKind.equals(kind));
                check(channel.isVersion4()==split&&!channel.isInputChannelReady());
                if(rejectStage!=null)check(rejectStage.equals(failedStage)&&error==-1&&frames==0);
                else check(error==-6&&frames==(controller?0:2));
            } finally {channel.close();}
        }
    }
    /** Real Windows receiver logic with a synthetic capture/input fixture on loopback. */
    private static final class Once implements OfficeConnection.Listener {
        final CountDownLatch frame=new CountDownLatch(1),input=new CountDownLatch(1),closed=new CountDownLatch(1);
        OfficeConnection channel;
        volatile int error;
        public void onReady(int w,int h) {check(w>0&&h>0&&!channel.isMacPeer());}
        public void onInputReady() {input.countDown();}
        public void onFrame(OfficeFrame value) {channel.acknowledgeFrame(value.sequence);frame.countDown();}
        public void onError(String stage,int code,String message) {error=code;}
        public void onClosed() {closed.countDown();}
        void verifyRenewal(Context context,int port,PcIdentity.Entry peer) throws Exception {
            channel=new OfficeConnection(context,peer.host,peer.pin,this,
                    (raw,host,pin,notify)->OfficeChannel.connect(raw,host,pin,notify,port));
            channel.setPcPeer((fp,n,codec,session)->PcIdentity.open(context,peer.host,peer.pin,peer.client)
                    .auth(fp,n,codec,session));
            channel.start();
            try {
                check(frame.await(5,TimeUnit.SECONDS));
                check(input.await(3,TimeUnit.SECONDS));
                check(error==0&&channel.isVersion4()&&channel.canUseInput()&&!channel.canUseFiles());
            } finally {
                channel.close();
                check(closed.await(3,TimeUnit.SECONDS));
            }
        }
        void verify(Context context,int port,PcIdentity.Temporary peer,boolean control) throws Exception {
            channel=new OfficeConnection(context,peer.host,peer.pin,this,
                    (raw,host,pin,notify)->OfficeChannel.connect(raw,host,pin,notify,port));
            channel.setTemporaryPcPeer(peer::auth);
            channel.setDisplayOnly(peer.purpose==PcIdentity.Purpose.VIEW);
            channel.start();
            try {
                check(frame.await(5,TimeUnit.SECONDS));
                if(control)check(input.await(3,TimeUnit.SECONDS));
                check(error==0&&channel.isVersion4()&&channel.canUseInput()==control&&!channel.canUseFiles());
                check(!channel.canOutput()&&!channel.canSync());
            } finally {
                peer.close();channel.close();
                check(closed.await(3,TimeUnit.SECONDS));
            }
        }
    }
    private static void temporary(Context context,File dir,int port,String mode,String nonce,
                                  X509Certificate cert,X509Certificate other) throws Exception {
        String host="127.0.0.1",fp=OfficeAuth.fingerprint(cert);
        boolean guest=mode.startsWith("guest");
        boolean known=mode.endsWith("Known")||mode.equals("guestChanged")||mode.equals("guestRevoked");
        PcIdentity.Entry previous=null;
        File store=new File(dir,"handy-pc-v1");
        byte[] before=null;
        if(known) {
            PcIdentity.beginPair(context,host).remember(context,cert);
            previous=PcIdentity.saved(context).get(0);
            before=java.nio.file.Files.readAllBytes(store.toPath());
        }
        PcIdentity.Purpose purpose=mode.equals("guestViewWin")?PcIdentity.Purpose.VIEW:
                mode.equals("guestFilesWin")?PcIdentity.Purpose.FILES:PcIdentity.Purpose.CONTROL;
        PcPairing attempt=new PcPairing(context,host,port,guest,purpose);
        String[] offered={null};
        boolean[] reviewed={false};
        PcPairing.ShowCode shown=code->{
            check(!mode.equals("guestChanged"));
            if(offered[0]==null) {
                check(attempt.needsLocalReview()==guest);
                offered[0]=code;
                System.out.println(code);
            } else {
                check(!guest&&!reviewed[0]&&offered[0].equals(code)&&attempt.needsLocalReview());
            }
            if(mode.equals("guestCancel"))attempt.cancel();
            else if(attempt.needsLocalReview()) {
                reviewed[0]=true;
                if(mode.equals("hostVisitCancelled"))attempt.cancel();
                else attempt.approve();
            } else attempt.presented();
        };
        if(mode.startsWith("malformed")||mode.equals("guestChanged")||mode.equals("guestCancel")||mode.equals("hostVisitCancelled")) {
            reject(()->attempt.run(shown));
            check(reviewed[0]==mode.equals("hostVisitCancelled"));
        } else if(mode.equals("guestDenied")) {
            try {attempt.run(shown);throw new AssertionError("temporary denied");}
            catch(IOException error) {check("temporary_required".equals(error.getMessage()));}
        } else {
            PcIdentity.Temporary handle=attempt.run(shown);
            check(reviewed[0]);
            check(handle!=null&&handle.host.equals(host)&&handle.pin.equals(cert));
            if(known)check(handle.client.equals(previous.client)!=guest);
            if(!known||guest)reject(()->PcIdentity.open(context,host,cert,handle.client));
            reject(()->handle.auth(fp,nonce,"adaptive-v4",null));
            String token=handle.offer();
            reject(()->PcIdentity.Temporary.claim("wrong token"));
            check(PcIdentity.Temporary.claim(token,purpose==PcIdentity.Purpose.FILES)==handle);
            reject(()->PcIdentity.Temporary.claim(token));
            reject(handle::offer);
            PcIdentity.Temporary.discard(token); // Late launch cleanup must not invalidate the claimed session.
            reject(()->handle.auth(fp,nonce,"files-v2",null));
            reject(()->handle.auth(fp,nonce,"device-name-v1",null));
            reject(()->handle.auth(fp,nonce,"clipboard-v1",null));
            reject(()->handle.auth(fp,nonce,"pair",null));
            reject(()->handle.auth(OfficeAuth.fingerprint(other),nonce,"adaptive-v4",null));
            reject(()->handle.auth(fp,nonce,"input-v1","A".repeat(43)));
            reject(()->handle.auth(fp,nonce+"x","adaptive-v4",null));
            if(mode.equals("guestFilesWin")) {
                temporaryFiles(port,handle);
            } else if(mode.equals("guestControlWin")||mode.equals("hostViewWin")||mode.equals("guestViewWin")) {
                new Once().verify(context,port,handle,mode.equals("guestControlWin"));
            } else if(mode.equals("guestLegacy")||mode.equals("hostSplit")) {
                new Desktop(context,port,handle).verify(mode.equals("hostSplit"),null);
            } else if(mode.equals("guestRevoked")) {
                PcIdentity.forget(context,previous);
                reject(()->handle.auth(fp,nonce,"adaptive-v4",null));
                handle.close();check(PcIdentity.saved(context).isEmpty());
                return;
            } else {
                String sideNonce="A".repeat(43);
                System.out.println(handle.auth(fp,nonce,"adaptive-v4",null));
                reject(()->handle.auth(fp,sideNonce,"input-v1","B".repeat(42)+"A"));
                reject(()->handle.auth(fp,nonce,"input-v1",nonce));
                System.out.println(handle.auth(fp,sideNonce,"input-v1",nonce));
                reject(()->handle.auth(fp,sideNonce,"input-v1",nonce));
            }
            reject(()->handle.auth(fp,nonce,"adaptive-v3",null));
            reject(()->handle.auth(fp,nonce,"adaptive-v4",null));
            handle.close();
        }
        if(known) {
            check(java.util.Arrays.equals(before,java.nio.file.Files.readAllBytes(store.toPath())));
            check(PcIdentity.open(context,host,cert,previous.client)!=null);
        } else check(PcIdentity.saved(context).isEmpty()&&!store.exists());
    }
    private static void temporaryFiles(int port,PcIdentity.Temporary handle) throws Exception {
        byte[] bytes=new byte[73319];
        for(int i=0;i<bytes.length;i++)bytes[i]=(byte)(i*73);
        FileTransfer.Entry remote=null;
        try {
            for(int i=0;i<4;i++)try(FileTransfer files=new FileTransfer()) {
                files.connectPc(handle.host,port,handle.pin,handle::fileAuth,FileTransfer.Protocol.DETECT);
                check(!files.device&&files.writable&&files.protocol==FileTransfer.Protocol.V2);
                if(i==0)check(files.roots().files.size()==1);
                if(i==1)check("sample.bin".equals(files.upload(new java.io.ByteArrayInputStream(bytes),
                        "sample.bin",bytes.length,(done,total)->{})));
                if(i==2) {
                    remote=files.list(0).files.stream().filter(e->e.name.equals("sample.bin")).findFirst().orElseThrow();
                    check(remote.size==bytes.length);
                }
                if(i==3) {
                    java.io.ByteArrayOutputStream written=new java.io.ByteArrayOutputStream();
                    files.download(remote,written,(done,total)->{});
                    check(java.util.Arrays.equals(bytes,written.toByteArray()));
                }
            }
        } finally {handle.close();}
    }
    private static void selectedVisit(Context context,File dir,int port,String mode) throws Exception {
        String host="127.0.0.1";
        if(mode.equals("saveSelection")) {
            PcPairing pair=new PcPairing(context,host,port);
            check(pair.run(code->{System.out.println(code);pair.approve();})==null);
            check(PcIdentity.saved(context).size()==1);
            return;
        }
        File store=new File(dir,"handy-pc-v1");
        byte[] before=java.nio.file.Files.readAllBytes(store.toPath());
        PcIdentity.Entry entry=PcIdentity.saved(context).get(0);
        if (mode.startsWith("renew")) {
            boolean files=mode.equals("renewFiles");
            PcPairing renewal=new PcPairing(context,host,port,false,
                    files?PcIdentity.Purpose.FILES:PcIdentity.Purpose.CONTROL,entry);
            check(renewal.needsLocalReview());
            PcPairing.ShowCode confirm=code->{System.out.println(code);renewal.approve();};
            if (mode.equals("renewDenied")) reject(()->renewal.run(confirm));
            else {
                check(renewal.run(confirm)==null);
                if (files) {
                    PcIdentity saved=PcIdentity.open(context,host,entry.pin,entry.client);
                    try(FileTransfer channel=new FileTransfer()) {
                        channel.connectPc(host,port,entry.pin,saved::auth,FileTransfer.Protocol.V2);
                        check(channel.roots().files.size()==1);
                    }
                } else new Once().verifyRenewal(context,port,entry);
            }
            check(java.util.Arrays.equals(before,java.nio.file.Files.readAllBytes(store.toPath())));
            return;
        }
        PcIdentity.Purpose purpose=mode.equals("selectedView")?PcIdentity.Purpose.VIEW:
                mode.equals("selectedControl")?PcIdentity.Purpose.CONTROL:PcIdentity.Purpose.FILES;
        PcIdentity.Temporary visit=PcIdentity.selectedVisit(context,entry,purpose);
        check(PcIdentity.Temporary.claim(visit.offer(),purpose==PcIdentity.Purpose.FILES)==visit);
        if(mode.equals("selectedDenied")) {
            try(FileTransfer files=new FileTransfer()) {
                reject(()->files.connectPc(host,port,entry.pin,visit::fileAuth,FileTransfer.Protocol.V2));
            } finally {visit.close();}
        } else if(purpose==PcIdentity.Purpose.FILES)temporaryFiles(port,visit);
        else new Once().verify(context,port,visit,purpose==PcIdentity.Purpose.CONTROL);
        check(java.util.Arrays.equals(before,java.nio.file.Files.readAllBytes(store.toPath())));
    }
    private static void temporaryLifecycle(Context context,String host,String nonce,X509Certificate cert,
                                           X509Certificate other) throws Exception {
        String fp=OfficeAuth.fingerprint(cert),pairNonce="A".repeat(43),fresh="B".repeat(42)+"A";
        PcIdentity peer=PcIdentity.beginPair(context,host,true);
        reject(()->peer.remember(context,cert));
        PcIdentity.Temporary expired=peer.temporary(cert,pairNonce);
        String ticket=expired.offer();PcIdentity.Temporary.discard(ticket);
        reject(()->PcIdentity.Temporary.claim(ticket));reject(expired::offer);
        PcIdentity.Temporary current=peer.temporary(cert,pairNonce);
        PcIdentity.Temporary.claim(current.offer());
        reject(()->current.auth(fp,pairNonce,"adaptive-v4",null));
        current.auth(fp,nonce,"adaptive-v4",null);
        current.close();
        reject(()->current.auth(fp,fresh,"input-v1",nonce));
        PcIdentity.Temporary legacy=peer.temporary(cert,pairNonce);
        PcIdentity.Temporary.claim(legacy.offer());
        legacy.auth(fp,nonce,"adaptive-v3",null);
        reject(()->legacy.auth(fp,fresh,"input-v1",nonce));
        legacy.close();
        PcIdentity.Temporary view=peer.temporary(cert,pairNonce,PcIdentity.Purpose.VIEW);
        PcIdentity.Temporary.claim(view.offer());
        view.auth(fp,nonce,"adaptive-v4",null);
        reject(()->view.auth(fp,fresh,"input-v1",nonce));
        reject(()->view.fileAuth(fp,fresh,"files-v2"));
        view.close();
        PcIdentity.Temporary misdirected=peer.temporary(cert,pairNonce,PcIdentity.Purpose.FILES);
        String wrong=misdirected.offer();
        reject(()->PcIdentity.Temporary.claim(wrong));
        reject(()->PcIdentity.Temporary.claim(wrong,true));
        PcIdentity.Temporary wrongDesktop=peer.temporary(cert,pairNonce,PcIdentity.Purpose.CONTROL);
        reject(()->PcIdentity.Temporary.claim(wrongDesktop.offer(),true));
        PcIdentity.Temporary onlyFiles=peer.temporary(cert,pairNonce,PcIdentity.Purpose.FILES);
        reject(()->onlyFiles.fileAuth(fp,fresh,"files-v2"));
        PcIdentity.Temporary.claim(onlyFiles.offer(),true);
        reject(()->onlyFiles.auth(fp,nonce,"adaptive-v4",null));
        reject(()->onlyFiles.fileAuth(fp,pairNonce,"files-v2"));
        reject(()->onlyFiles.fileAuth(OfficeAuth.fingerprint(other),nonce,"files-v2"));
        for(String forbidden:new String[]{"clipboard-v1","files-v1","adaptive-v4","input-v1","device-name-v1"})
            reject(()->onlyFiles.fileAuth(fp,nonce,forbidden));
        onlyFiles.fileAuth(fp,nonce,"files-v2");
        onlyFiles.close();
        reject(()->onlyFiles.fileAuth(fp,fresh,"files-v2"));
        PcIdentity.Temporary stale=peer.temporary(cert,pairNonce);
        PcIdentity.Temporary.claim(stale.offer());
        PcIdentity.beginPair(context,host).remember(context,other);
        reject(()->stale.auth(fp,nonce,"adaptive-v4",null));
        reject(()->peer.temporary(cert,pairNonce));
        stale.close();
        PcIdentity known=PcIdentity.beginPair(context,host,true);
        reject(()->known.pair(cert,pairNonce));
        reject(()->known.temporary(cert,pairNonce));
        PcIdentity.Entry entry=PcIdentity.saved(context).get(0);
        PcIdentity.Temporary selected=PcIdentity.selectedVisit(context,entry,PcIdentity.Purpose.FILES);
        PcIdentity.Temporary.claim(selected.offer(),true);
        PcIdentity.forget(context,entry);
        reject(()->selected.fileAuth(OfficeAuth.fingerprint(other),fresh,"files-v2"));
        reject(()->PcIdentity.selectedVisit(context,entry,PcIdentity.Purpose.FILES));
        selected.close();
        reject(()->known.temporary(other,pairNonce));
    }
    public static void main(String[] args) throws Exception {
        File dir=new File(args[0]);
        Context context=new Context(dir);
        String address="127.0.0.1",mode=args[2];
        X509Certificate cert=pin(dir,"host"),other=pin(dir,"other");
        String fingerprint=OfficeAuth.fingerprint(cert);
        int port=Integer.parseInt(args[1]);
        String nonce=args[3];
        if(mode.equals("temporaryLifecycle")) {
            temporaryLifecycle(context,address,nonce,cert,other);return;
        }
        if(mode.startsWith("selected")||mode.startsWith("renew")||mode.equals("saveSelection")) {
            selectedVisit(context,dir,port,mode);return;
        }
        if(mode.startsWith("guest")||mode.startsWith("host")||mode.startsWith("malformed")) {
            temporary(context,dir,port,mode,nonce,cert,other);return;
        }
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
        check(!attempt.needsLocalReview());
        if(mode.equals("lateCancel")||mode.equals("changedWhileWaiting")) {
            // Block the final write until the same challenge has been approved.
            // Cancel the request or create a different local identity in between.
            CountDownLatch shown=new CountDownLatch(1),hold=new CountDownLatch(1);
            java.util.concurrent.FutureTask<Void> task=new java.util.concurrent.FutureTask<>(()->{
                reject(()->attempt.run(code->{
                    System.out.println(code);shown.countDown();
                    try {check(hold.await(3,TimeUnit.SECONDS));}
                    catch(InterruptedException e) {throw new AssertionError(e);}
                    attempt.presented();
                }));
                return null;
            });
            Thread worker=new Thread(task);
            worker.start();
            check(shown.await(4,TimeUnit.SECONDS));
            synchronized(PcIdentity.class) {
                hold.countDown();
                long deadline=System.nanoTime()+TimeUnit.SECONDS.toNanos(4);
                while(worker.getState()!=Thread.State.BLOCKED&&!task.isDone()&&System.nanoTime()<deadline)
                    Thread.sleep(5);
                check(worker.getState()==Thread.State.BLOCKED);
                if(mode.equals("lateCancel"))attempt.cancel();
                else PcIdentity.beginPair(context,address).remember(context,other);
            }
            task.get(4,TimeUnit.SECONDS);
            if(mode.equals("lateCancel"))check(PcIdentity.saved(context).isEmpty());
            else check(PcIdentity.saved(context).size()==1&&PcIdentity.saved(context).get(0).pin.equals(other));
            return;
        }
        Call pair=()->attempt.run(code->{
            check(PcIdentity.saved(context).isEmpty());
            System.out.println(code);
            if(mode.equals("cancel"))attempt.cancel();
            else attempt.presented(); // ordinary Android has no second approve action
        });
        if(!mode.equals("approved")&&!mode.equals("desktop")&&!mode.equals("pairedFalse")) {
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
            new Desktop(context,port,peer,false).verify(false,null);
            new Desktop(context,port,peer,false).verify(true,null);
            new Desktop(context,port,peer,true).verify(false,null);
            // The next input connection loses ALPN, then another one replaces the TLS certificate.
            new Desktop(context,port,peer,false).verify(true,"input");
            new Desktop(context,port,peer,false).verify(true,"identity");
            new Desktop(context,port,peer,false).verify(true,null,"air");
            new Desktop(context,port,peer,true).verify(false,null,"air");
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
