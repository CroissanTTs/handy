package com.limelight.control;

import android.os.Handler;
import android.view.View;
import java.security.cert.X509Certificate;
import java.util.List;
import static com.limelight.control.ActivityAssertions.*;

/** Actual activity and Java state machines. Network, Android views and time come from the in-memory fixture. */
public final class OfficeRecoveryUiTest {
    private static OfficeActivity page(X509Certificate pin,OfficePicture options,boolean viewing)throws Exception {
        return page(pin,options,viewing,"a".repeat(64));
    }
    private static OfficeActivity page(X509Certificate pin,OfficePicture options,boolean viewing,String client)throws Exception {
        OfficeActivity app=new OfficeActivity();
        app.intent.putExtra(OfficeActivity.EXTRA_HOST,"local.fixture")
                .putExtra(OfficeActivity.EXTRA_SERVER_CERT,pin.getEncoded())
                .putExtra(PcIdentity.EXTRA_CLIENT,client);
        app.onCreate(null);
        set(app,"pin",pin);set(app,"initialError",null);set(app,"displayOnly",viewing);
        set(app,"picture",options);
        app.onResume();
        return app;
    }
    private static OfficeActivity.Session session(OfficeActivity app)throws Exception {
        return (OfficeActivity.Session)get(app,"session");
    }
    private static ConnectionScreen progress(OfficeActivity app)throws Exception {
        return (ConnectionScreen)get(app,"connectionScreen");
    }
    private static OfficeDesktopView canvas(OfficeActivity app)throws Exception {
        return (OfficeDesktopView)get(app,"desktop");
    }
    private static void hello(OfficeActivity app,boolean windows,boolean input)throws Exception {
        OfficeActivity.Session s=session(app);
        s.connection.pcWindows=windows;s.connection.pcInput=input;
        s.connection.resolution=windows&&input;
        s.onCapabilities(true);
        s.onReady(800,400);s.onState(800,400,true,false,"disabled");
        Handler.drain();
    }
    private static void image(OfficeActivity app,long sequence)throws Exception {
        OfficeActivity.Session s=session(app);
        reader(()->s.onFrame(new OfficeFrame(sequence,true,true)));
        Handler.drain();Handler.advance(40);
        canvas(app).paint();Handler.drain();
    }
    private static void finish(OfficeActivity app) throws Exception {
        call(app,"cancelConnection");app.onDestroy();Handler.drain();
    }
    private static void profiles() {
        String a="host:"+"a".repeat(64),b="host:"+"b".repeat(64);
        check(!OfficePicture.key(a,true).equals(OfficePicture.key(b,true)),"different host pins");
        check(!OfficePicture.key(a,true).equals(OfficePicture.key(a,false)),"separate protocol families");
        for(String name:new String[]{null,"host:x","example.local","shared computer","192.0.2.2",a+"/x"})
            check(OfficePicture.key(name,true)==null,"never use addresses, aliases or malformed keys");
        for(boolean pc:new boolean[]{false,true}) {
            for(String bad:new String[]{"","auto","auto|0|15|512|-1","auto|8|0|512|-1","video|2|0|80000|-1",
                    "bad|0|60|512|-1","auto|0|60|512|13","auto|x|60|512|-1","x".repeat(4096)})
                check(OfficePicture.decode(bad,pc).defaults(pc),"corrupt preferences revert to safe defaults");
            for(String strategy:OfficePicture.STRATEGIES)for(int fps:new int[]{0,30,60})
                for(int size:pc?new int[]{0,1,2,3,4}:new int[]{-1,0,4}) {
                    OfficePicture original=new OfficePicture();
                    original.strategy=strategy;original.resolution=size;original.refresh=fps;original.rate=1024;
                    OfficePicture copy=OfficePicture.decode(original.encode(pc),pc);
                    check(copy.strategy.equals(strategy)&&copy.refresh==fps&&copy.resolution==size&&copy.rate==1024,
                            "only per-controller presentation preferences round-trip");
                }
        }
        DesktopViewport old=new DesktopViewport(),restored=new DesktopViewport();
        old.resize(800,400,1600,800);old.pinch(400,200,370,190,2);
        restored.copyFrom(old);restored.resize(400,800,1600,800);
        check(restored.factor()==2,"same desktop retains local zoom when turned");
        restored.resize(400,800,800,600);
        check(restored.factor()==1,"changed desktop dimensions fit once");
    }
    private static void clocks() {
        for(int limit:new int[]{0,30,60}) {
            OfficePresentation gate=new OfficePresentation(limit);
            int shown=0;
            for(int step=0;step<1200;step++) {
                long now=step*1_000_000_000L/120;
                if(gate.waitNs(now)>0)continue;
                gate.delivered(now);shown++;
            }
            check(shown==(limit==0?1200:limit*10),"stable local cadence at "+limit+" got "+shown);
            long gap=20_000_000_000L;
            check(gate.waitNs(gap)==0,"immediate after long static gap");
            gate.delivered(gap);
            check(limit==0||gate.waitNs(gap)>0,"no catch-up burst");
            gate.reset();check(gate.waitNs(gap)==0,"invalidation must not delay the first image");
        }
        // Android can post before VSYNC and finish a few milliseconds late.
        // Both halves must retain cadence without a catch-up burst.
        for(int limit:new int[]{30,60}) {
            final long frame=1_000_000_000L/limit;
            for(long tick:new long[]{1_000_000L,3_000_000L,4_000_000L,5_000_000L,15_625_000L}) {
                OfficePresentation gate=new OfficePresentation(limit);
                long previous=-frame,source=-1;
                int shown=0;
                for(long now=0;now<20_000_000_000L;now+=tick) {
                    long available=now*60/1_000_000_000L;
                    if(source==available||gate.waitNs(now)>0)continue;
                    check(now-previous>=frame*2/3,"no adjacent clock bursts");
                    gate.delivered(now);
                    previous=now;source=available;shown++;
                }
                check(Math.abs(shown-20*limit)<=1,"drift at "+limit+" Hz and "+tick+" ns, got "+shown);
            }
            OfficePresentation gate=new OfficePresentation(limit);
            gate.delivered(0);
            gate.delivered(frame-2_000_000L); // Intentional pre-VSYNC handoff
            check(gate.waitNs(2*frame-1)>0,"early post must not advance the next slot");
            long late=3*frame-1_000_000L;
            gate.delivered(late);
            check(gate.waitNs(late+frame/2)>0,"do not burst after a missed slot");
            gate.reset();
            check(gate.waitNs(late)==0,"next desktop has its own clock");
        }
        OfficeRecovery r=new OfficeRecovery();
        check(r.retryDelay(1)==-1,"no opening retry");
        r.presented(500);
        check(r.retryDelay(500)==1000&&r.retryDelay(1600)==2000&&r.retryDelay(4700)==4000&&r.retryDelay(10000)==-1,
                "bounded retry delays");
        r.presented(12000);check(r.retryDelay(12500)==-1,"an unstable peer does not renew its own budget");
        r.presented(14000);check(r.retryDelay(44000)==1000,"stable desktop renews its budget");
        check(r.retryDelay(63000)==-1,"do not cross the deadline");
    }
    private static void permissions(X509Certificate pin)throws Exception {
        for(String mode:new String[]{"grant","mac","no-input","no-capability","viewer","override","late"}) {
            OfficePicture p=new OfficePicture();p.resolution=3;p.refresh=30;
            OfficeActivity app=page(pin,p,"viewer".equals(mode));
            OfficeActivity.Session s=session(app);
            OfficeConnection link=s.connection;
            if(mode.equals("late")){link.split=true;link.inputBound=false;}
            hello(app,!mode.equals("mac"),!mode.equals("no-input"));
            if(mode.equals("no-capability"))link.resolution=false;
            if(mode.equals("override")){s.onState(800,400,true,false,"user_changed");Handler.drain();}
            check(link.resolutionCalls==0&&link.localLimit==30,"no resize before first draw or remote refresh changes");
            image(app,1);
            if(mode.equals("late")) {
                check(link.resolutionCalls==0,"late input grant still gates resize");
                link.inputBound=true;s.onInputReady();Handler.drain();
            }
            boolean allowed=mode.equals("grant")||mode.equals("late");
            check(link.resolutionCalls==(allowed?1:0),"saved resolution gating "+mode);
            if(allowed) {
                check(link.requestW==1440&&link.requestH==1080&&!app.tabletControl(),"wait for live size and paint");
                s.onState(800,400,true,true,"nearest_mode");Handler.drain();image(app,2);
                check(app.tabletControl()&&app.receivedSize().contains("800 × 400")&&link.resolutionCalls==1,"one resize and actual image");
                app.onConfigurationChanged(new android.content.res.Configuration());s.onInputReady();Handler.drain();
                check(link.resolutionCalls==1,"do not re-request during rotation or a side-channel callback");
            }
            finish(app);
        }
    }
    private static void pause(X509Certificate pin)throws Exception {
        for(boolean windows:new boolean[]{false,true})for(String mode:new String[]{"switch","low-memory","resume","cancel","timeout","denied"}) {
            OfficeActivity app=page(pin,new OfficePicture(),false);
            OfficeActivity.Session s=session(app);
            OfficeConnection link=s.connection;
            link.pauseCapable=true;
            hello(app,windows,true);image(app,1);
            check(app.tabletControl(),"ready before a pause");
            s.tools.initialized=true;s.tools.toolEdge=2;
            s.tools.toolsCollapsed=false;s.tools.railY=.72f;
            app.rotate();
            int savedOrientation=app.requested;
            if(mode.equals("switch")) {
                app.switchSession("");
                check(!app.currentDesktop(s.tools),"old expanded controls cannot end the next desktop");
                s.onDisplayPaused(true,link.epoch);Handler.drain();
                check(OfficeSessions.find(s.id)==s&&s.still!=null&&session(app)==null,"held desktop keeps only its own still");
                check((s.still.image!=null)==windows,"parked Mac holds only its zoom and no pixels");
                app.onDestroy();
                app=new OfficeActivity();app.intent.putExtra(OfficeSessions.RESTORE,s.id);
                app.onCreate(null);app.onResume();
                check(session(app)==s&&s.tools.toolEdge==2&&canvas(app).restored==1,"session switch restores tools and crop");
            } else {
                app.onPause();
                check(link.paused&&link.suspended&&s.still!=null&&progress(app).image==null,"background is opaque and has stopped media");
                check((s.still.image!=null)==windows,"Mac background keeps no transition image");
                if(!windows)check(!canvas(app).bitmap,"Mac background retires the old composite");
                s.onDisplayPaused(true,link.epoch);Handler.drain();
                app.onStop();Handler.advance(2000);
                check(session(app)==s&&!link.closed&&link.suspended&&!app.currentDesktop(s.tools)&&
                        link.pauseRequests.equals(List.of(true)),"two seconds on Home never dials, resumes or unlocks input");
                if(mode.equals("low-memory")){
                    DesktopViewport crop=s.still.crop;
                    app.onLowMemory();
                    check(s.still!=null&&s.still.image==null&&s.still.crop==crop,
                            "memory pressure drops only pixels and preserves this desktop's crop");
                }
                if(mode.equals("timeout")) {
                    Handler.advance(120001);
                    check(s.still==null&&link.closed&&session(app)==null,"bounded background hold");
                    app.onDestroy();continue;
                }
                if(mode.equals("denied")) {
                    s.onError("input",-6,"denied");Handler.drain();app.onResume();
                    check(s.still==null&&session(app)==null&&progress(app).image==null,"revocation erases the old frame");
                    finish(app);continue;
                }
                app.onResume();
            }
            check(link.pauseRequests.equals(List.of(true,false)),"balanced pause and resume");
            check(!s.tools.toolsCollapsed&&s.tools.toolEdge==2&&s.tools.railY==.72f&&app.requested==savedOrientation,
                    "restore only this desktop's toolbar, placement and local orientation");
            check(progress(app).getVisibility()==View.VISIBLE&&s.awaitingPicture&&!app.tabletControl()&&link.suspended,
                    "recovery screen stays in front without live input");
            check((progress(app).image!=null)==(windows&&!mode.equals("low-memory")),"show only eligible pictures");
            s.onDisplayPaused(false,link.epoch);s.onDisplayResumed(link.epoch);s.onInputReady();Handler.drain();
            check(link.presented==1&&link.acks.equals(List.of(1L))&&!app.tabletControl(),"still is not a frame, ACK or permission");
            if(mode.equals("cancel")) {
                progress(app).back.run();
                check(link.closed&&session(app)==null&&s.still==null&&progress(app).image==null,"cancel clears everything");
                app.onDestroy();continue;
            }
            image(app,2);
            app.onWindowFocusChanged(true);
            check(app.currentDesktop(s.tools)&&!app.currentDesktop(new OfficeActivity.Session.ToolState()),
                    "only the live desktop owns the current expanded tools");
            check(link.presented==2&&link.acks.equals(List.of(1L,2L))&&app.tabletControl()&&
                    s.still==null&&progress(app).image==null&&progress(app).getVisibility()==View.GONE,"fresh presentation alone unlocks");
            finish(app);
        }
    }
    private static void reconnect(X509Certificate pin)throws Exception {
        for(boolean windows:new boolean[]{false,true})for(String mode:new String[]{"network","cancel","denied","expired","handoff","no-first","changed","stopped","disabled"}) {
            OfficeActivity app=page(pin,new OfficePicture(),false);
            OfficeActivity.Session s=session(app);
            hello(app,windows,true);
            if(!mode.equals("no-first"))image(app,1);
            s.tools.toolEdge=1;
            s.connection.ended=mode.equals("handoff");
            s.connection.network=!mode.equals("denied")&&!s.connection.ended;
            if(mode.equals("disabled"))com.limelight.ui.HandyUi.preferences(app).edit().putBoolean("auto_reconnect",false).apply();
            try {
                s.onError("frame",mode.equals("denied")?-6:-1,"fixture");Handler.drain();
            } finally {
                if(mode.equals("disabled"))com.limelight.ui.HandyUi.preferences(app).edit().putBoolean("auto_reconnect",true).apply();
            }
            check(session(app)==null&&s.connection.closed,"old transport retired");
            if(mode.equals("denied")||mode.equals("handoff")||mode.equals("no-first")||mode.equals("disabled")) {
                Handler.advance(21000);
                check(session(app)==null&&progress(app).image==null,"no retry or pixels for "+mode);
            } else {
                check((progress(app).image!=null)==windows&&progress(app).getVisibility()==View.VISIBLE,
                        "network drop retains an eligible Windows picture only");
                if(mode.equals("cancel"))progress(app).back.run();
                if(mode.equals("stopped"))app.onPause();
                if(mode.equals("changed"))set(app,"pcClient","c".repeat(64));
                Handler.advance(1000);
                OfficeActivity.Session fresh=session(app);
                if(mode.equals("cancel")||mode.equals("stopped")) {
                    check(fresh==null&&progress(app).image==null,"cancel and background stop queued retries");
                } else if(mode.equals("changed")) {
                    check(fresh==null&&progress(app).image==null,"another pairing cannot inherit a picture or retry");
                } else {
                    check(fresh!=null&&fresh!=s&&fresh.connection.suspended&&!fresh.connection.manualDesktop&&
                            fresh.tools.toolEdge==1&&canvas(app).restored==1&&!app.tabletControl(),"retry verifies before accepting input");
                    if(mode.equals("expired")) {
                        Handler.advance(20000);
                        check(session(app)==null&&fresh.connection.closed&&progress(app).image==null,"recovery deadline closes outstanding attempt");
                    } else {
                        hello(app,windows,true);check((progress(app).image!=null)==windows,"only Windows has retry pixels");
                        image(app,1);Handler.advance(21000);
                        check(session(app)==fresh&&app.tabletControl()&&progress(app).image==null&&fresh.connection.acks.equals(List.of(1L))&&
                                fresh.connection.inputs.isEmpty(),"restore without replaying old input");
                    }
                }
            }
            finish(app);
        }
    }
    private static void localOverride(X509Certificate pin)throws Exception {
        for(boolean pause:new boolean[]{false,true}) {
            OfficePicture p=new OfficePicture();p.resolution=3;
            OfficeActivity app=page(pin,p,false);
            hello(app,true,true);image(app,1);
            OfficeActivity.Session s=session(app);
            check(s.connection.resolutionCalls==1,"one size request after first draw");
            if(pause)s.onState(800,400,true,false,"user_changed");
            else {OfficeStatus status=new OfficeStatus();status.displayReason="user_changed";s.onStatus(status);}
            Handler.drain();image(app,2);
            check(s.hostChangedSize&&s.displayReason.contains("本地调整"),"host takes ownership of its display");
            if(pause) {
                s.connection.pauseCapable=true;
                app.onPause();s.onDisplayPaused(true,s.connection.epoch);Handler.drain();
                app.onResume();s.onDisplayPaused(false,s.connection.epoch);Handler.drain();
                image(app,3);
                check(session(app)==s&&s.connection.resolutionCalls==1,"pause does not reissue the remembered size");
            } else {
                s.connection.network=true;
                s.onError("frame",-1,"fixture");Handler.drain();Handler.advance(1000);
                hello(app,true,true);image(app,1);
                OfficeActivity.Session next=session(app);
                check(next!=s&&next.connection.resolutionCalls==0&&next.hostChangedSize&&
                        next.displayReason.contains("本地调整"),"verified reconnection must preserve the host override");
                check(app.tabletControl(),"the new picture restores input independently of the override");
            }
            android.app.AlertDialog.selection=null;call(app,"showResolution");
            check(android.app.AlertDialog.selection==null,"no stale display picker after ownership is returned locally");
            finish(app);
        }
    }
    private static RemoteInput actions(OfficeActivity app)throws Exception {
        return ((SessionOverlay)get(app,"overlay")).input;
    }
    private static void oldAction(RemoteInput input) {
        input.sendMouseMove((short)3,(short)5);
        input.sendMouseButtonDown((byte)1);input.sendMouseButtonUp((byte)1);
        input.sendMouseHighResScroll((short)120);
        input.sendKeyboardInput((short)65,(byte)3,(byte)0,(byte)0);
        input.sendKeyboardInput((short)65,(byte)4,(byte)0,(byte)0);
        try {input.sendUtf8Text("stale");throw new AssertionError("a stale text submission must not report success");}
        catch(IllegalArgumentException expected) {}
    }
    private static void retiredCallbacks(X509Certificate pin)throws Exception {
        for(String direction:new String[]{"switch","retry","narrow","denied","certificate"}) {
            OfficeActivity app=page(pin,new OfficePicture(),false);
            hello(app,true,true);image(app,1);
            OfficeActivity.Session retired=session(app);
            OfficeConnection link=retired.connection;
            RemoteInput old=actions(app);
            app.onWindowFocusChanged(true);
            old.sendMouseButtonDown((byte)1);
            app.onWindowFocusChanged(false);
            check(link.inputs.equals(List.of("down:1","up:1")),"loss of focus releases an active drag");
            app.onWindowFocusChanged(true);link.inputs.clear();
            reader(()->retired.onFrame(new OfficeFrame(2,true,true)));
            Handler.drain();
            Runnable stalePaint=canvas(app).completions.get(0);
            if(direction.equals("switch")) {
                link.pauseCapable=true;app.switchSession("");
                retired.onDisplayPaused(true,link.epoch);Handler.drain();
                app.onDestroy();
                app=new OfficeActivity();app.intent.putExtra(OfficeSessions.RESTORE,retired.id);
                app.onCreate(null);app.onResume();
                retired.onDisplayPaused(false,link.epoch);Handler.drain();
            } else {
                link.network=true;
                retired.onError("frame",direction.equals("denied")?-6:direction.equals("certificate")?-2:-1,"fixture");
                Handler.drain();Handler.advance(1000);
                if(direction.equals("denied")||direction.equals("certificate")) {
                    oldAction(old);stalePaint.run();Handler.advance(21000);
                    check(session(app)==null&&progress(app).image==null&&link.acks.equals(List.of(1L))&&link.inputs.isEmpty(),
                            "authorization failure takes priority over simultaneous transport loss");
                    finish(app);continue;
                }
                hello(app,true,!direction.equals("narrow"));
                if(direction.equals("narrow"))check(progress(app).image==null,"a narrower grant clears old pixels immediately");
            }
            OfficeActivity.Session next=session(app);
            oldAction(old);oldAction(actions(app));stalePaint.run();
            check(link.inputs.isEmpty()&&next.connection.inputs.isEmpty()&&link.acks.equals(List.of(1L))&&
                    !app.tabletControl(),"no stale key, pointer, text or presentation during restoration");
            image(app,3);oldAction(old);stalePaint.run();
            boolean same=retired==next;
            check(link.inputs.isEmpty()&&next.connection.inputs.isEmpty()&&next.connection.acks.equals(same?List.of(1L,3L):List.of(3L))&&
                    next.connection.presented==(same?2:1),"retired callbacks cannot touch even a reused transport");
            if(direction.equals("narrow")) {
                oldAction(actions(app));
                check(!app.tabletControl()&&next.connection.inputs.isEmpty(),"a narrowed role remains view-only after an actual draw");
            } else {
                actions(app).sendUtf8Text("fresh");
                check(next.connection.inputs.equals(List.of("text")),"only an action from the active owner succeeds");
            }
            finish(app);
        }
    }
    private static void appleSourceReplacement(X509Certificate pin)throws Exception {
        for(boolean useVideo:new boolean[]{false,true}) {
            OfficeActivity app=page(pin,new OfficePicture(),false);
            hello(app,false,true);image(app,1);
            OfficeActivity.Session current=session(app);
            OfficeConnection link=current.connection;
            RemoteInput input=actions(app);
            input.sendMouseButtonDown((byte)1);
            LocalPointer cursor=(LocalPointer)get(app,"pointer");
            check(cursor.isHeld(),"The previous source should have a held drag");
            Runnable late;
            if(useVideo) {
                reader(()->current.onVideo(new OfficeVideoFrame(2)));Handler.drain();
                OfficeVideoSurface.Callback old=((OfficeVideoSurface)get(app,"video")).callback;
                late=()->{old.onRendered(2);old.onFailure();};
            } else {
                reader(()->current.onFrame(new OfficeFrame(2,true,true)));Handler.drain();
                late=canvas(app).completions.get(0);
            }
            int resets=current.decoder.resets;
            long epoch=++link.epoch;
            // A new source and its complete reset may arrive before the main
            // thread is able to retire the old controls and pending display.
            reader(()->{
                current.onSourceChanged(epoch);
                current.onState(800,400,true,false,"disabled");
                current.onFrame(new OfficeFrame(3,true,true));
            });
            Handler.drain();late.run();Handler.drain();
            check(!cursor.isHeld()&&current.decoder.resets==resets+1&&current.awaitingPicture&&
                    !app.tabletControl()&&!current.closed&&!current.failed.get()&&link.videoErrors==0,
                    "A stale surface callback or drag crossed the source boundary");
            link.inputs.clear();oldAction(input);
            check(link.inputs.isEmpty()&&link.acks.equals(List.of(1L)),"Neither decoded nor retired media permits input");
            canvas(app).paint();Handler.drain();late.run();Handler.drain();
            check(link.acks.equals(List.of(1L,3L))&&app.tabletControl()&&current.slots.availablePermits()==2,
                    "Only the new independent picture can release control");
            input.sendUtf8Text("fresh");
            check(link.inputs.equals(List.of("text")),"New control is operational");
            link.pauseCapable=true;
            app.onPause();
            check(current.still!=null&&current.still.image==null&&!canvas(app).bitmap,
                    "same size Mac replacements must not be remembered as pixels");
            finish(app);
        }
    }
    private static void videoBoundary(X509Certificate pin)throws Exception {
        for(int hz:new int[]{0,60,30})for(boolean windows:new boolean[]{false,true})
                for(boolean switching:new boolean[]{false,true}) {
            OfficePicture p=new OfficePicture();p.refresh=hz;
            OfficeActivity app=page(pin,p,false);
            OfficeActivity.Session s=session(app);
            OfficeConnection link=s.connection;link.pauseCapable=true;link.split=true;
            hello(app,windows,true);
            reader(()->s.onVideo(new OfficeVideoFrame(1)));Handler.drain();
            check(link.localLimit==hz&&s.video.callback.presentationDelayNs()==0,"initial video waits for no local slot");
            s.video.render();
            RemoteInput old=actions(app);
            reader(()->s.onVideo(new OfficeVideoFrame(2)));Handler.drain();
            OfficeVideoSurface.Callback pending=s.video.callback;
            check(!pending.cancelledBeforeSubmit(),"live ticket was refused");
            if(switching)app.switchSession("");else app.onPause();
            check(s.still!=null&&(s.still.image!=null)==windows,"no Mac video readback on switch or pause");
            check(pending.cancelledBeforeSubmit()&&link.suspended&&s.slots.availablePermits()==2,
                    "an old reset reaching submit after pause must be cancelled");
            s.onDisplayPaused(true,link.epoch);Handler.drain();
            if(switching) {
                app.onDestroy();
                app=new OfficeActivity();app.intent.putExtra(OfficeSessions.RESTORE,s.id);app.onCreate(null);
            }
            app.onResume();s.onDisplayPaused(false,link.epoch);Handler.drain();
            reader(()->s.onVideo(new OfficeVideoFrame(3)));Handler.drain();
            oldAction(old);oldAction(actions(app));pending.onRendered(2);pending.onFailure();Handler.drain();
            check(pending.cancelledBeforeSubmit()&&!s.video.callback.cancelledBeforeSubmit()&&
                    s.video.callback.presentationDelayNs()==0&&!app.tabletControl()&&link.inputs.isEmpty()&&
                    link.acks.equals(List.of(1L))&&link.videoErrors==0,"old input or video crossed the resume boundary");
            s.video.render();Handler.drain();
            if(switching)oldAction(old);
            actions(app).sendUtf8Text("new");
            check(app.tabletControl()&&link.inputs.equals(List.of("text"))&&link.acks.equals(List.of(1L,3L))&&
                    link.presented==2&&s.slots.availablePermits()==2,"only a fresh callback enables control");
            finish(app);
        }
    }
    private static void focusPause(X509Certificate pin)throws Exception {
        for(boolean windows:new boolean[]{false,true})for(String path:new String[]{
                "short","held","resumed","background","before-timeout","dialog","legacy","revoked"}) {
            OfficeActivity a=page(pin,new OfficePicture(),false);
            OfficeActivity.Session s=session(a);
            OfficeConnection wire=s.connection;
            wire.pauseCapable=!path.equals("legacy");
            hello(a,windows,true);image(a,1);a.onWindowFocusChanged(true);
            ControlPanel panel=(ControlPanel)get(a,"panel");
            panel.dockMode=1;panel.localSheet=path.equals("dialog");
            LocalPointer pointer=(LocalPointer)get(a,"pointer");
            pointer.button(1,true);check(pointer.isHeld(),"test needs a drag");
            a.onWindowFocusChanged(false);Handler.advance(800);
            check(!pointer.isHeld()&&wire.pauseRequests.isEmpty(),"blur cancels immediately without pausing frames");
            var released=List.copyOf(wire.inputs);
            oldAction(actions(a));
            check(!pointer.isHeld()&&released.equals(wire.inputs),"covered overlay cannot forward late callbacks");
            if(path.equals("before-timeout")) {
                a.onPause();a.onStop();Handler.advance(3000);
                check(wire.pauseRequests.equals(List.of(true)),"real background must not wait or pause twice");
                a.onResume();a.onWindowFocusChanged(true);
            } else if(path.equals("short")||path.equals("legacy")||path.equals("dialog")) {
                if(path.equals("short"))a.onWindowFocusChanged(true);
                Handler.advance(2500);
                check(wire.pauseRequests.isEmpty()&&panel.ready,"no stale timer or local editor pause");
                finish(a);continue;
            } else {
                a.onWindowFocusChanged(false);Handler.advance(1199);
                check(wire.pauseRequests.isEmpty(),"never pause early");
                Handler.advance(1);
                check(wire.pauseRequests.equals(List.of(true))&&wire.suspended&&!panel.ready,
                        "two seconds from first blur, not last callback");
                check(s.still!=null&&(s.still.image!=null)==windows,"focus pause source privacy");
                if(path.equals("held")) {
                    Handler.advance(3000);check(wire.pauseRequests.size()==1,"only one pause request");
                }
                if(path.equals("revoked")) {
                    s.onError("input",-6,"denied");Handler.drain();a.onWindowFocusChanged(true);
                    check(panel.restores==0&&session(a)==null,"never restore a revoked desktop");
                    a.onDestroy();continue;
                }
                s.onDisplayPaused(true,wire.epoch);Handler.drain();
                if(path.equals("background")) {
                    a.onPause();a.onStop();Handler.advance(2500);
                    check(wire.pauseRequests.equals(List.of(true)),"no second pause on Home");
                    a.onResume();
                }
                a.onWindowFocusChanged(true);
            }
            check(wire.pauseRequests.equals(List.of(true,false))&&!panel.ready&&panel.restores==0,
                    "return waits for fresh paint and input");
            s.onDisplayPaused(false,wire.epoch);s.onDisplayResumed(wire.epoch);s.onInputReady();Handler.drain();
            check(!panel.ready&&panel.restores==0,"input grant alone cannot reopen the board");
            image(a,2);a.onWindowFocusChanged(true);
            check(panel.ready&&panel.restores==1&&panel.dockMode==1,"one restore after fresh paint only");
            finish(a);
        }
    }
    private static void previewBudget(X509Certificate pin)throws Exception {
        OfficeActivity.Session[] held=new OfficeActivity.Session[4];
        DesktopViewport[] crop=new DesktopViewport[4];
        for(int i=0;i<held.length;i++) {
            String client=String.valueOf((char)('a'+i)).repeat(64);
            OfficeActivity app=page(pin,new OfficePicture(),false,client);
            OfficeActivity.Session s=held[i]=session(app);
            s.connection.pauseCapable=true;
            hello(app,i!=1,true);image(app,1);
            app.switchSession("");
            s.onDisplayPaused(true,s.connection.epoch);Handler.drain();
            check(OfficeSessions.find(s.id)==s&&s.still!=null,"session missing after switch");
            crop[i]=s.still.crop;app.onDestroy();
            if(i==2)check(held[0].still.image!=null&&held[1].still.image==null&&held[2].still.image!=null,
                    "Mac viewport does not consume a Windows picture slot");
        }
        check(held[0].still.image==null&&held[2].still.image!=null&&held[3].still.image!=null,
                "evict only the oldest pixel copy");
        OfficeActivity app=new OfficeActivity();app.intent.putExtra(OfficeSessions.RESTORE,held[2].id);
        app.onCreate(null);app.onResume();
        check(session(app)==held[2]&&progress(app).image==held[2].still.image&&progress(app).image!=null,
                "the active session may use only its own authenticated still");
        for(int i:new int[]{0,1,3}) {
            check(held[i].still.crop==crop[i]&&held[i].still.image==null,
                    "returning to a preview drops all other pixels without losing viewports");
        }
        check(!app.tabletControl(),"a still must never be an input acknowledgment");
        finish(app);OfficeSessions.clear();
    }
    private static void composite(X509Certificate pin)throws Exception {
        OfficePicture p=new OfficePicture();p.refresh=30;
        OfficeActivity app=page(pin,p,false);hello(app,true,true);image(app,1);
        OfficeActivity.Session s=session(app);
        // The first complete picture has been shown, later deltas are retired
        // in order and must not generate one visible image per ACK.
        reader(()->s.onFrame(new OfficeFrame(2,false,true)));
        reader(()->s.onFrame(new OfficeFrame(3,false,true)));
        Handler.drain();Handler.advance(40);canvas(app).paint();
        check(s.connection.acks.equals(List.of(1L,2L,3L))&&s.connection.presented==2,
                "all processed frames are acknowledged, the coalesced pair is counted once");
        check(s.slots.availablePermits()==2,"coalescing returned both render slots");
        finish(app);
    }
    public static void run(X509Certificate pin)throws Exception {
        Handler.timers=true;
        try {
            profiles();clocks();permissions(pin);pause(pin);reconnect(pin);localOverride(pin);retiredCallbacks(pin);
            appleSourceReplacement(pin);videoBoundary(pin);previewBudget(pin);focusPause(pin);composite(pin);
            System.out.println("OfficeRecoveryUiTest passed: local profiles, frame budget, 7 permission, 12 pause, 16 reconnect, 2 host override, 5 stale owner, 2 Mac source, 12 video pause/switch and composite cases");
        } finally {Handler.timers=false;OfficeSessions.clear();}
    }
}
