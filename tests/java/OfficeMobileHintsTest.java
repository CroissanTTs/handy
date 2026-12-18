package com.limelight.control;

import android.content.Context;
import com.limelight.binding.PlatformBinding;
import com.limelight.nvstream.http.LimelightCryptoProvider;
import java.io.File;
import java.nio.file.Files;
import java.security.KeyFactory;
import java.security.PrivateKey;
import java.security.cert.X509Certificate;
import java.security.spec.PKCS8EncodedKeySpec;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

/** Real TLS and RSA against the Windows receiver's isolated loopback fixture. */
public final class OfficeMobileHintsTest implements OfficeConnection.Listener {
    private final CountDownLatch ready=new CountDownLatch(1),state=new CountDownLatch(1),
            frame=new CountDownLatch(1),input=new CountDownLatch(1),closed=new CountDownLatch(1);
    private final CountDownLatch paused=new CountDownLatch(1),shown=new CountDownLatch(1);
    private final OfficeFrameOrder order=new OfficeFrameOrder();
    private boolean restoring;
    private OfficeConnection connection;
    private volatile String kind;
    private volatile int error;
    private static void check(boolean ok) {if(!ok)throw new AssertionError();}
    public void onDeviceKind(String value) {
        check(kind==null&&ready.getCount()==1);
        kind=value;
    }
    public void onReady(int w,int h) {check(kind!=null);ready.countDown();}
    public void onState(int w,int h,boolean display,boolean adapted,String reason) {state.countDown();}
    public void onInputReady() {input.countDown();}
    public void onFrame(OfficeFrame value) {
        try {order.accept(value,connection.usesDictionary());}
        catch(java.io.IOException error) {throw new IllegalStateException(error);}
        if(restoring)check(!connection.isInputChannelReady()&&!connection.offerText("before presentation"));
        if(value.last) {connection.acknowledgeFrame(value.sequence);frame.countDown();}
    }
    public void onDisplayPaused(boolean value,long epoch) {
        check(epoch==connection.displayEpoch()&&!connection.isInputChannelReady());
        if(value)paused.countDown();
        else {order.resetForResume();restoring=true;}
    }
    public void onDisplayResumed(long epoch) {
        check(restoring&&epoch==connection.displayEpoch()&&connection.isInputChannelReady());
        restoring=false;shown.countDown();
    }
    public void onError(String stage,int code,String message) {error=code;}
    public void onClosed() {closed.countDown();}

    private static void identity(File dir) throws Exception {
        X509Certificate client=PcIdentityTest.pin(dir,"client");
        PrivateKey key=KeyFactory.getInstance("RSA").generatePrivate(new PKCS8EncodedKeySpec(
                Files.readAllBytes(dir.toPath().resolve("client.pk8"))));
        PlatformBinding.identity=new LimelightCryptoProvider() {
            public X509Certificate getClientCertificate() {return client;}
            public PrivateKey getClientPrivateKey() {return key;}
            public byte[] getPemEncodedClientCertificate() {throw new AssertionError();}
            public String encodeBase64String(byte[] data) {throw new AssertionError();}
        };
    }
    private void verify(File dir,int port,String mode) throws Exception {
        identity(dir);
        boolean controller=mode.equals("controller"),viewer=mode.equals("viewer");
        connection=new OfficeConnection(new Context(dir),"127.0.0.1",PcIdentityTest.pin(dir,"host"),this,
                (channel,host,pin,notify)->OfficeChannel.connect(channel,host,pin,notify,port));
        connection.deviceKind("droidpad");
        connection.setControllerOnly(controller);
        connection.setDisplayOnly(viewer);
        connection.setScreenRefreshRate(viewer?50:120);
        connection.configureDesktop(80,80,!controller,false,false);
        connection.start();
        try {
            if(mode.equals("denied")||mode.equals("revoked")) {
                check(closed.await(5,TimeUnit.SECONDS)&&error==(mode.equals("denied")?-2:-4)&&kind==null&&ready.getCount()==1);
                return;
            }
            check(ready.await(5,TimeUnit.SECONDS)&&state.await(2,TimeUnit.SECONDS));
            if(!controller)check(frame.await(3,TimeUnit.SECONDS));
            if(!controller&&!viewer)check(input.await(3,TimeUnit.SECONDS));
            check(error==0&&connection.isVersion4()!=controller);
            if(mode.equals("legacy")) {
                check("pc".equals(kind)&&!connection.supportsCompact()&&!connection.highRefreshEnabled());
                check(!connection.canOutput()&&!connection.canSync());
                return;
            }
            check("tower".equals(kind));
            check(connection.supportsCompact()!=controller&&connection.highRefreshEnabled()==(!controller&&!viewer));
            check(connection.canOutput()!=viewer&&connection.canSync()==(!controller&&!viewer));
        } finally {
            connection.close();
            check(closed.await(3,TimeUnit.SECONDS));
        }
    }
    private void open(File dir,int port,short key) throws Exception {
        connection=new OfficeConnection(new Context(dir),"127.0.0.1",PcIdentityTest.pin(dir,"host"),this,
                (channel,host,pin,notify)->OfficeChannel.connect(channel,host,pin,notify,port));
        connection.setScreenRefreshRate(60);connection.deviceKind("droidpad");
        connection.configureDesktop(80,80,true,false,false);
        connection.start();
        check(frame.await(6,TimeUnit.SECONDS)&&input.await(3,TimeUnit.SECONDS)&&
                connection.supportsDisplayPause()&&connection.highRefreshEnabled());
        connection.sendKeyboardInput(key,(byte)3,(byte)0,(byte)0);
    }
    private void pause() throws Exception {
        check(connection.setDisplayPaused(true)&&paused.await(5,TimeUnit.SECONDS));
        check(!connection.offerText("background")&&!connection.isInputChannelReady());
    }
    private static void switchDisplays(File first,int firstPort,File second,int secondPort) throws Exception {
        identity(first); // Same generated mobile credential, distinct pinned hosts.
        OfficeMobileHintsTest a=new OfficeMobileHintsTest(),b=new OfficeMobileHintsTest();
        try {
            a.open(first,firstPort,(short)65);
            check(System.in.read()=='+'); // Host has applied A's held key.
            a.pause();
            b.open(second,secondPort,(short)66);
            check(System.in.read()=='+'); // B is active throughout A's long pause.
            b.pause();
            check(a.connection.setDisplayPaused(false)&&a.shown.await(6,TimeUnit.SECONDS));
            b.connection.close();
            check(b.closed.await(3,TimeUnit.SECONDS)&&b.error==0&&System.in.read()=='+'); // A's split fence.
            a.connection.sendKeyboardInput((short)67,(byte)3,(byte)0,(byte)0);
            a.connection.sendKeyboardInput((short)67,(byte)4,(byte)0,(byte)0);
            check(System.in.read()=='+'&&a.error==0);
        } finally {
            if(a.connection!=null)a.connection.close();
            if(b.connection!=null)b.connection.close();
        }
    }
    public static void main(String[] args) throws Exception {
        if(args[2].equals("switch")) {
            switchDisplays(new File(args[0]),Integer.parseInt(args[1]),new File(args[3]),Integer.parseInt(args[4]));
            return;
        }
        new OfficeMobileHintsTest().verify(new File(args[0]),Integer.parseInt(args[1]),args[2]);
    }
}
