package com.limelight.control;

import android.content.Context;
import java.io.File;
import java.io.IOException;
import java.nio.file.Files;
import java.security.cert.X509Certificate;
import java.util.Base64;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;

/** Loopback synthetic TLS. No Android audio objects are linked. */
public final class OfficeMicTest implements OfficeConnection.Listener {
    private final CountDownLatch input=new CountDownLatch(1),frame=new CountDownLatch(1),
            closed=new CountDownLatch(1),stopped=new CountDownLatch(1),sent=new CountDownLatch(1);
    private final AtomicBoolean retained=new AtomicBoolean(true),opened=new AtomicBoolean();
    private volatile OfficeFrame picture;
    private volatile int error;
    public void onReady(int w,int h) {}
    public void onState(int w,int h,boolean display,boolean adapted,String reason) {}
    public void onInputReady(){input.countDown();}
    public void onFrame(OfficeFrame value){picture=value;frame.countDown();}
    public void onError(String stage,int code,String message){error=code;}
    public void onClosed(){closed.countDown();}
    private static void check(boolean ok){if(!ok)throw new AssertionError();}
    private static void await(CountDownLatch latch)throws Exception{check(latch.await(7,TimeUnit.SECONDS));}
    private static void vectors(File dir)throws Exception{
        for(String line:Files.readAllLines(dir.toPath().resolve("vectors"))) {
            String[] fields=line.split(" ");
            byte[] packet=Base64.getDecoder().decode(fields[1]);
            try {
                if(fields[0].endsWith("R")) {
                    long number=OfficeMicWire.receipt(packet);
                    check(number==Long.parseLong(fields[2]));
                } else {
                    byte[] encoded=OfficeMicWire.payload(packet);
                    check(java.util.Arrays.equals(packet,OfficeMicWire.frame(Long.parseLong(fields[2]),encoded)));
                }
                check(!fields[0].startsWith("bad"));
            } catch(IOException expected) {check(fields[0].startsWith("bad"));}
        }
        OfficeMicWire.Window window=new OfficeMicWire.Window();
        for(int i=0;i<6;i++)check(window.admit(i));
        check(!window.admit(6));
        try {window.confirm(4);throw new AssertionError();} catch(IOException expected){}
        window.confirm(0);
        check(window.admit(7));
        for(long invalid:new long[]{7,6,15,0x100000000L}) {
            try {window.admit(invalid);throw new AssertionError();}catch(IOException expected){}
        }
    }
    private void run(File dir,int port,String mode)throws Exception {
        Context context=new Context(dir);
        X509Certificate pin=PcIdentityTest.pin(dir,"host");
        PcIdentity id=PcIdentity.beginPair(context,"127.0.0.1");
        id.remember(context,pin);
        PcIdentity saved=PcIdentity.open(context,"127.0.0.1",pin,id.client);
        OfficeConnection session=new OfficeConnection(context,"127.0.0.1",pin,this,
                (channel,host,cert,notify)->OfficeChannel.connect(channel,host,cert,notify,port));
        if(mode.equals("guest"))session.setTemporaryPcPeer(saved::auth);
        else session.setSavedPcPeer(saved::auth,true,retained::get);
        session.setDisplayOnly(mode.equals("view"));
        session.configureDesktop(320,200,true,false,false);
        check(!session.canUseMicrophone());
        session.start();
        try {
            await(frame);
            if(session.isVersion4()&&session.canUseInput())await(input);
            check(!session.canUseMicrophone());
            session.acknowledgeFrame(picture.sequence,!mode.equals("hidden"));
            boolean enabled=!(mode.equals("view")||mode.equals("guest")||mode.equals("hidden")
                    ||mode.equals("old")||mode.equals("legacy")||mode.equals("login")||mode.equals("noInput"));
            check(session.canUseMicrophone()==enabled);
            OfficeConnection.MicCapture source=out->{
                check(opened.compareAndSet(false,true));
                out.send(0,new byte[]{(byte)0xf8,(byte)0xff,(byte)0xfe},System.nanoTime());
                sent.countDown();
                while(out.active())Thread.sleep(4);
            };
            check(session.openMicrophone(source,()->{},message->stopped.countDown())==enabled);
            if(enabled) {
                if(mode.equals("mute")||mode.equals("pause")||mode.equals("forget")) {
                    await(sent);
                    check(!session.openMicrophone(source,()->{},message->{}));
                    if(mode.equals("mute"))session.stopMicrophone();
                    if(mode.equals("pause"))session.suspendInput(true);
                    if(mode.equals("forget"))retained.set(false);
                }
                await(stopped);
                check(opened.get()==!(mode.equals("nonce")||mode.equals("badReady")||mode.equals("downgrade")));
                if(mode.equals("pause"))session.suspendInput(false);
            } else check(!opened.get());
            check(error==0);
            if(session.canUseInput())session.sendMouseMove((short)3,(short)4);
            await(closed);
        } finally {session.close();}
    }
    public static void main(String[] args)throws Exception{
        if(args.length==1)vectors(new File(args[0]));
        else new OfficeMicTest().run(new File(args[0]),Integer.parseInt(args[1]),args[2]);
    }
}
