package com.limelight.control;

import android.content.Context;
import com.limelight.binding.PlatformBinding;
import com.limelight.nvstream.http.LimelightCryptoProvider;
import com.limelight.nvstream.input.KeyboardPacket;
import java.io.File;
import java.nio.file.Files;
import java.security.KeyFactory;
import java.security.PrivateKey;
import java.security.cert.X509Certificate;
import java.security.spec.PKCS8EncodedKeySpec;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;

/** Only generated identities and a Python fixture on a random loopback port. */
public final class OfficeUnattendedTest implements OfficeConnection.Listener {
    private final CountDownLatch ready=new CountDownLatch(1), input=new CountDownLatch(1),
            frame=new CountDownLatch(1), state=new CountDownLatch(1), closed=new CountDownLatch(1);
    private final AtomicBoolean retained=new AtomicBoolean(true);
    private volatile OfficeFrame picture;
    private volatile int error;
    private OfficeConnection session;
    private static void check(boolean ok) {if(!ok)throw new AssertionError();}
    private static void await(CountDownLatch signal) throws Exception {check(signal.await(7,TimeUnit.SECONDS));}
    public void onReady(int w,int h) {ready.countDown();}
    public void onState(int w,int h,boolean display,boolean adapted,String reason) {state.countDown();}
    public void onInputReady() {input.countDown();}
    public void onFrame(OfficeFrame value) {picture=value;frame.countDown();}
    public void onError(String stage,int code,String message) {error=code;}
    public void onClosed() {closed.countDown();}
    private void denied() {
        check(!session.canRestartWindows()&&!session.requestRestart());
    }
    private void run(File dir,int port,String mode) throws Exception {
        Context context=new Context(dir);
        X509Certificate pin=PcIdentityTest.pin(dir,"host");
        session=new OfficeConnection(context,"127.0.0.1",pin,this,
                (channel,host,cert,notify)->OfficeChannel.connect(channel,host,cert,notify,port));
        boolean mobile=mode.startsWith("rsa"),controller=mode.startsWith("controller"),viewer=mode.startsWith("viewer");
        if(mobile) {
            X509Certificate client=PcIdentityTest.pin(dir,"client");
            PrivateKey key=KeyFactory.getInstance("RSA").generatePrivate(new PKCS8EncodedKeySpec(
                    Files.readAllBytes(dir.toPath().resolve("client.pk8"))));
            PlatformBinding.identity=new LimelightCryptoProvider() {
                public X509Certificate getClientCertificate() {return client;}
                public PrivateKey getClientPrivateKey() {return key;}
                public byte[] getPemEncodedClientCertificate() {throw new AssertionError();}
                public String encodeBase64String(byte[] data) {throw new AssertionError();}
            };
            if(!mode.startsWith("rsaUnverified"))session.setSavedMobilePeer();
        } else {
            PcIdentity id=PcIdentity.beginPair(context,"127.0.0.1");
            id.remember(context,pin);
            PcIdentity saved=PcIdentity.open(context,"127.0.0.1",pin,id.client);
            if(mode.startsWith("guest"))session.setTemporaryPcPeer(saved::auth);
            else if(mode.equals("unverified"))session.setPcPeer(saved::auth);
            else session.setSavedPcPeer(saved::auth,true,()->retained.get()&&
                    !(mode.endsWith("WriterRevoked")&&Thread.currentThread().getName().endsWith("writer")));
        }
        session.setControllerOnly(controller);
        session.setDisplayOnly(viewer);
        session.configureDesktop(320,200,!controller,false,false);
        denied();
        session.start();
        try {
            if(mode.endsWith("Rejected")) {
                await(closed);
                check(error!=0&&ready.getCount()==1);
                denied();
                return;
            }
            await(ready);
            await(state);
            denied();
            if(!controller) {
                await(frame);
                if(session.isVersion4()&&session.canUseInput())await(input);
                denied();
                session.acknowledgeFrame(picture.sequence,!mode.equals("hidden")&&!mode.equals("staleAck"));
                if(mode.equals("staleAck")) {
                    denied();
                    session.acknowledgeFrame(picture.sequence,true);
                }
            }
            boolean login=mode.endsWith("Login");
            check(session.isWindowsLogin()==login);
            if(mode.contains("Matrix")&&!login)check(session.canUseFiles()&&session.canUseInput());
            if(login) {
                denied();
                check(!session.canUseFiles()&&!session.canOutput()&&!session.canSync()&&!session.canPasteLocal());
                check(!session.canReadClipboard()&&!session.canStyleClipboard()&&!session.canChangeResolution());
                check(!session.offerText("synthetic"));
                try {session.pastePhone("synthetic",null,m->{});throw new AssertionError();}
                catch(IllegalArgumentException expected) {}
                try {session.batchOutput("synthetic",null,(ok,m)->{});throw new AssertionError();}
                catch(IllegalArgumentException expected) {}
                check(session.offerKeyboardInput((short)65,KeyboardPacket.KEY_DOWN));
                check(session.offerKeyboardInput((short)65,KeyboardPacket.KEY_UP));
                check(session.offerKeyboardInput((short)0x11e,KeyboardPacket.KEY_DOWN));
                check(session.offerKeyboardInput((short)0x11e,KeyboardPacket.KEY_UP));
                check(session.offerKeyboardInput((short)0x800d,KeyboardPacket.KEY_DOWN));
                check(session.offerKeyboardInput((short)0x800d,KeyboardPacket.KEY_UP));
                session.sendMouseAbsolute(12,13);
                if(mode.equals("revokedLogin")||mode.equals("rsaRevokedLogin")) {
                    if(mobile)OfficeConnection.forgetMobilePeer(pin);
                    else retained.set(false);
                    check(!session.isInputChannelReady()&&!session.offerKeyboardInput((short)66,KeyboardPacket.KEY_DOWN));
                    await(closed);
                    return;
                }
            } else if(mode.endsWith("WriterRevoked")) {
                check(session.requestRestart());
                denied();
            } else if(mode.endsWith("Restart")) {
                check(session.canRestartWindows());
                session.suspendInput(true);
                denied();
                session.suspendInput(false);
                check(session.requestRestart());
                denied();
            } else {
                if(mode.equals("forgotten")) {
                    check(session.canRestartWindows());
                    retained.set(false);
                }
                if(mode.equals("rsaForgotten")) {
                    check(session.canRestartWindows());
                    OfficeConnection.forgetMobilePeer(pin);
                }
                denied();
            }
            // Keep the fixture alive until it has observed all writes on both lanes.
            if(session.canUseInput())session.sendMouseMove((short)3,(short)4);
            await(closed);
            denied();
        } finally {session.close();}
    }
    public static void main(String[] args) throws Exception {
        new OfficeUnattendedTest().run(new File(args[0]),Integer.parseInt(args[1]),args[2]);
    }
}
