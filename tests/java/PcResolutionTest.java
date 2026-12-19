package com.limelight.control;

import android.content.Context;
import java.io.File;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;
import java.util.function.BooleanSupplier;
import static com.limelight.control.PcIdentityTest.check;

/** Uses the production PC pairing and desktop connection against a synthetic monitor. */
public final class PcResolutionTest implements OfficeConnection.Listener {
    private static final String HOST="127.0.0.1";
    private final OfficeConnection pc;
    private final BlockingQueue<String> screens=new LinkedBlockingQueue<>();
    private String state;
    private volatile String error;
    private volatile int rate;
    private volatile boolean paused,resumed,changing;
    private volatile int readyCount;

    private PcResolutionTest(Context context,int port,String scenario) throws Exception {
        PcPairing pairing=new PcPairing(context,HOST,port);
        check(pairing.run(code->pairing.approve())==null);
        PcIdentity.Entry saved=PcIdentity.saved(context).get(0);
        PcIdentity identity=PcIdentity.open(context,HOST,saved.pin,saved.client);
        pc=new OfficeConnection(context,HOST,saved.pin,this,
                (lane,host,pin,notify)->OfficeChannel.connect(lane,host,pin,notify,port));
        if("temporary".equals(scenario))pc.setPcPeer(identity::auth);
        else pc.setSavedPcPeer(identity::auth,true);
        pc.setDisplayOnly("view".equals(scenario));
        pc.deviceKind("droidpad");
        // Even a stale mobile preference cannot opt into a Windows mode change.
        pc.configureDesktop(1920,1080,true,true,false);
        pc.configurePolicy("office",1024);
    }
    public void onReady(int width,int height) { }
    public void onInputReady() {readyCount++;}
    public void onStatus(OfficeStatus status) {rate=status.rateKbps;}
    public void onDisplayPaused(boolean value,long epoch) {paused=value;}
    public void onDisplayResumed(long epoch) {resumed=true;}
    public void onState(int w,int h,boolean display,boolean adapted,String reason) {
        state=w+"x"+h+" "+reason;
    }
    public void onFrame(OfficeFrame frame) {
        if(!frame.last)return;
        if(state!=null&&changing) {
            if(pc.isInputChannelReady()||pc.canChangeResolution())error="old canvas still accepts input";
            pc.sendMouseAbsolute(999,888);
        }
        pc.acknowledgeFrame(frame.sequence);
        if(state!=null) {
            if(!state.startsWith(frame.width+"x"+frame.height+" "))error="geometry differs from frame";
            changing=false;
            screens.add(state);state=null;
        }
    }
    public void onError(String stage,int code,String detail) {error=stage+" "+code+" "+detail;}
    public void onClosed() { }
    private void await(String label,BooleanSupplier ready) throws Exception {
        long limit=System.nanoTime()+TimeUnit.SECONDS.toNanos(7);
        while(!ready.getAsBoolean()) {
            if(error!=null||System.nanoTime()>=limit)throw new AssertionError(label+": "+error);
            Thread.sleep(8);
        }
        if(error!=null)throw new AssertionError(error);
    }
    private void screen(String expected) throws Exception {
        await(expected,()->!screens.isEmpty());
        String actual=screens.remove();
        if(!expected.equals(actual))throw new AssertionError("expected "+expected+" received "+actual);
    }
    private void choose(int width,int height,String expected) throws Exception {
        int before=readyCount;
        changing=true;
        check(pc.requestResolution(width,height));
        check(!pc.requestResolution(width,height));
        screen(expected);
        await("new input geometry",()->pc.canChangeResolution()&&(!pc.isVersion4()||readyCount>before));
        check(pc.requestWidth()==width&&pc.requestHeight()==height);
    }
    private void verify(String scenario,boolean split) throws Exception {
        check(!pc.canChangeResolution()&&!pc.requestResolution(1280,720));
        pc.start();
        screen("1366x768 disabled");
        check(pc.isVersion4()==split&&pc.requestWidth()==0&&pc.requestHeight()==0);
        if(pc.canUseInput())await("input channel",pc::isInputChannelReady);
        if(!scenario.equals("normal")&&!scenario.equals("local")) {
            check(!pc.canChangeResolution()&&!pc.requestResolution(1280,720));
            return;
        }
        check(pc.canChangeResolution()&&!pc.requestResolution(0,0));
        check(!pc.requestResolution(1080,1920)&&!pc.requestResolution(2048,1536)&&!pc.requestResolution(1280,0));
        pc.suspendInput(true);
        check(!pc.requestResolution(1280,720));
        pc.suspendInput(false);
        choose(1280,720,"1280x720 exact_mode");
        pc.sendMouseAbsolute(4095,4095);
        pc.configureDesktop(1080,1920,true,false,false);
        pc.configurePolicy("office",2048);
        await("bitrate",()->rate==2048);
        check(pc.requestWidth()==1280&&pc.requestHeight()==720);
        check(pc.setDisplayPaused(true));
        await("pause",()->paused);
        check(!pc.canChangeResolution()&&!pc.requestResolution(1920,1080));
        check(pc.setDisplayPaused(false));
        await("resume",()->resumed&&pc.canChangeResolution());
        check(pc.requestWidth()==1280&&pc.requestHeight()==720);
        if("local".equals(scenario)) {
            // The host fixture simulates a manual Windows change when this packet arrives.
            pc.configurePolicy("office",4096);
            screen("1024x768 user_changed");
            check(pc.requestWidth()==0&&pc.requestHeight()==0);
            check(!pc.canChangeResolution()&&!pc.requestResolution(1280,720));
            pc.configureDesktop(1080,1920,true,true,false);
            pc.configurePolicy("office",1024);
            // Dropping the previous marker on the next rate edit must preserve the manual choice.
            screen("1024x768 user_changed");
            await("manual change preserved",()->rate==1024);
        } else {
            choose(1600,900,"1600x900 exact_mode");
            choose(1440,1080,"1280x960 nearest_mode");
            choose(1920,1080,"1920x1080 exact_mode");
            choose(0,0,"1366x768 disabled");
            choose(1280,720,"1280x720 exact_mode");
        }
        check(screens.isEmpty()&&error==null);
    }
    public static void main(String[] args) throws Exception {
        PcResolutionTest test=new PcResolutionTest(new Context(new File(args[0])),Integer.parseInt(args[1]),args[2]);
        try {test.verify(args[2],"v4".equals(args[3]));}
        finally {test.pc.close();}
        check(test.pc.requestWidth()==0&&test.pc.requestHeight()==0&&!test.pc.canChangeResolution());
    }
}
