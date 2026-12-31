package com.limelight.control;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Application;
import android.content.Context;
import android.provider.Settings;
import android.view.View;

import org.bouncycastle.crypto.params.Ed25519PrivateKeyParameters;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.LooperMode;

import java.security.cert.X509Certificate;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.TimeUnit;

import static com.limelight.control.DesktopPresence.State;
import static org.junit.Assert.*;
import org.robolectric.shadows.ShadowLooper;

/** Apple 80 directory/confirmation contract. No sockets, DNS, or app credentials. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk=34,application=Application.class,qualifiers="sw320dp-w320dp-h640dp-port-mdpi",
        instrumentedPackages="com.limelight.nvstream.jni",shadows=LauncherIconUiTest.NoNativeAudio.class)
@LooperMode(LooperMode.Mode.PAUSED)
public class DesktopPresenceUiTest {
    static PcIdentity.Entry entry(int n,int cert)throws Exception {
        var init=PcIdentity.class.getDeclaredConstructor(Context.class,String.class,
                X509Certificate.class,Ed25519PrivateKeyParameters.class);
        init.setAccessible(true);
        byte[] seed=new byte[32];seed[0]=(byte)n;
        return new PcIdentity.Entry(init.newInstance(RuntimeEnvironment.getApplication(),"fixture-"+n+".invalid",
                new TabletUiTest.Token(cert),new Ed25519PrivateKeyParameters(seed,0)));
    }
    static void advance(int ms) {ShadowLooper.idleMainLooper(ms,TimeUnit.MILLISECONDS);}

    @Test public void duplicateNamesAreNumberedWithoutShowingAddresses() {
        var labels=OfficeTitles.distinct(List.of("Office","office","office · 1","研发","研发"),
                List.of("stream/2","pc/1","pc/3","stream/4","pc/5"));
        assertEquals(List.of("Office · 3","office · 2","office · 1","研发 · 2","研发 · 1"),labels);
    }

    @Test public void coveredDirectoryDefersNewQueriesAndReusesUnexpiredRows() throws Exception {
        var a=entry(1,1);var b=entry(2,2);
        List<Runnable> queue=new ArrayList<>();
        WorkspacePresence model=new WorkspacePresence(queue::add,(peer,probe)->
                peer==a?State.IDLE:State.UNSUPPORTED,()->{});
        model.show(List.of(a,b));advance(200);
        assertEquals(1,queue.size());
        model.covered(true);queue.remove(0).run();advance(800);
        assertEquals(State.IDLE,model.state(a));
        model.refresh();advance(500);assertTrue(queue.isEmpty());
        model.covered(false);advance(0);
        assertEquals(1,queue.size());queue.remove(0).run();advance(0);
        assertEquals(State.UNSUPPORTED,model.state(b));
        model.covered(true);model.show(List.of(a,b));advance(5_000);
        model.covered(false);advance(500);assertTrue(queue.isEmpty());
        model.covered(true);advance(20_000);assertTrue(queue.isEmpty());
        model.covered(false);advance(0);assertEquals(1,queue.size());
        queue.remove(0).run();advance(500);assertTrue(queue.isEmpty());
        model.hide();
    }

    @Test public void visibleOnlySerialDebouncedAndNoLateDelivery()throws Exception {
        PcIdentity.Entry a=entry(1,1),b=entry(2,2),replacement=entry(1,3);
        List<Runnable> queue=new ArrayList<>();
        List<String> calls=new ArrayList<>();
        WorkspacePresence model=new WorkspacePresence(queue::add,(peer,probe)->{
            calls.add(peer.host);return peer==a?State.IDLE:State.BUSY;
        },()->{});
        model.show(List.of(a,a,b));
        assertEquals(State.CHECKING,model.state(a));
        advance(199);assertTrue(queue.isEmpty());
        advance(1);assertEquals(1,queue.size());
        model.refresh();advance(300);assertEquals(1,queue.size());
        queue.remove(0).run();advance(0);
        assertEquals(State.IDLE,model.state(a));
        advance(119);assertTrue(queue.isEmpty());
        advance(1);assertEquals(1,queue.size());
        model.hide();
        queue.remove(0).run();advance(120_000);
        assertTrue(queue.isEmpty());
        assertEquals(State.CHECKING,model.state(b));
        assertEquals(State.UNKNOWN,model.state(a));
        model.show(List.of(a));advance(200);
        model.show(List.of(replacement));advance(200);
        queue.remove(0).run();advance(0);
        assertEquals(State.CHECKING,model.state(replacement));
        queue.remove(0).run();advance(0);
        assertEquals(State.BUSY,model.state(replacement));
        assertEquals(State.CHECKING,model.state(a));
        model.clear();advance(150_000);
        assertEquals(4,calls.size());assertTrue(queue.isEmpty());
    }

    @Test public void legacyBackoffAndManualRefreshPreserveFreshLabels()throws Exception {
        PcIdentity.Entry a=entry(1,1),legacy=entry(2,2);
        List<Runnable> queue=new ArrayList<>();
        WorkspacePresence model=new WorkspacePresence(queue::add,(peer,p)->peer==a?State.IDLE:State.UNSUPPORTED,()->{});
        model.show(List.of(a,legacy));advance(200);queue.remove(0).run();advance(120);
        queue.remove(0).run();advance(1);
        assertEquals(State.IDLE,model.state(a));assertEquals(State.UNSUPPORTED,model.state(legacy));
        model.hide();advance(1000);model.show(List.of(a,legacy));advance(500);
        assertTrue(queue.isEmpty());advance(20_000);
        assertEquals(1,queue.size());queue.remove(0).run();advance(160);
        assertTrue(queue.isEmpty());
        model.refresh();model.refresh();advance(1);
        assertTrue(model.refreshing());
        assertEquals(State.IDLE,model.state(a));assertEquals(1,queue.size());
        queue.remove(0).run();advance(119);assertTrue(queue.isEmpty());
        advance(1);assertEquals(1,queue.size());
        queue.remove(0).run();advance(0);
        assertFalse(model.refreshing());
        model.clear();advance(120_000);
        assertTrue(queue.isEmpty());
    }

    @Test public void m02ManualRefreshHoldsLabelsAndJoinsTheCurrentPass()throws Exception {
        PcIdentity.Entry a=entry(1,1),b=entry(2,2);
        List<Runnable> queue=new ArrayList<>();
        List<String> calls=new ArrayList<>();
        WorkspacePresence model=new WorkspacePresence(queue::add,(peer,p)->{
            calls.add(peer.host);
            if(peer==b)return State.UNSUPPORTED;
            return calls.size()==1?State.IDLE:State.CONTROLLED;
        },()->{});
        model.show(List.of());model.refresh();assertFalse(model.refreshing());
        model.show(List.of(a,b));advance(200);queue.remove(0).run();advance(120);
        queue.remove(0).run();advance(20_000);
        assertEquals(1,queue.size()); // automatic pass already running
        model.refresh();model.refresh();model.show(List.of(a,b));advance(31_000);
        assertEquals(State.IDLE,model.state(a));assertTrue(model.refreshing());
        assertEquals(State.UNSUPPORTED,model.state(b));
        queue.remove(0).run();advance(120);
        assertEquals(State.CONTROLLED,model.state(a));assertTrue(model.refreshing());
        model.refresh();queue.remove(0).run();advance(350);
        assertEquals(List.of(a.host,b.host,a.host,b.host),calls);
        assertTrue(queue.isEmpty());assertFalse(model.refreshing());
        model.show(List.of(b));advance(119_000);
        assertEquals(State.UNSUPPORTED,model.state(b));assertTrue(queue.isEmpty());
        advance(1_000);assertEquals(1,queue.size());
        model.refresh();model.show(List.of());
        assertFalse(model.refreshing());
        queue.remove(0).run();advance(1);assertEquals(State.CHECKING,model.state(b));
        model.clear();
    }

    @Test public void m02FailedQueryDoesNotLeaveProgressOrSuppressNextCheck()throws Exception {
        PcIdentity.Entry a=entry(1,1);
        List<Runnable> queue=new ArrayList<>();
        WorkspacePresence model=new WorkspacePresence(queue::add,(peer,p)->{
            throw new IllegalStateException();
        },()->{});
        model.show(List.of(a));model.refresh();advance(200);
        queue.remove(0).run();advance(0);
        assertEquals(State.UNKNOWN,model.state(a));assertFalse(model.refreshing());
        advance(20_000);assertEquals(1,queue.size());
        model.refresh();model.hide();assertFalse(model.refreshing());
        queue.remove(0).run();advance(0);
        model.clear();
    }

    @Test public void labelsMatchTheSharedTable() {
        assertEquals("不支持查询",State.UNSUPPORTED.label);
        assertEquals(0xff16734f,State.IDLE.color(false));
        assertEquals(0xff76cda5,State.IDLE.color(true));
        assertEquals(0xff935200,State.CONTROLLED.color(false));
        assertEquals(0xffffbd67,State.BUSY.color(true));
        assertEquals(0xff9abada,State.UNKNOWN.color(true));
        assertEquals(0xff60636a,State.OFFLINE.color(false));
        assertNotEquals(State.IDLE.label,State.CONNECTED.label);
        assertEquals("状态未知",State.UNKNOWN.label);
        assertEquals("访问受限",State.LOCKED.label);
    }

    @Test public void devicePressAnimatesOnlyThePaintingAndReversesAtCurrentScale() {
        var owner=Robolectric.buildActivity(Activity.class).setup();
        Activity page=owner.get();
        View face=new View(page);
        page.setContentView(face);
        Settings.Global.putFloat(page.getContentResolver(),Settings.Global.ANIMATOR_DURATION_SCALE,1f);
        Settings.Global.putFloat(page.getContentResolver(),Settings.Global.TRANSITION_ANIMATION_SCALE,1f);
        try {
            assertTrue(HandyMotion.enabled(page));
            face.layout(0,0,200,48);
            face.setOnClickListener(v->{});
            HandyMotion.press(face);
            pressEvent(face,android.view.MotionEvent.ACTION_DOWN);
            assertNotNull(face.getAnimation());
            assertEquals(100,face.getAnimation().getDuration());
            assertEquals(.975f,transform(face,100),.0001f);
            assertEquals(1f,face.getScaleX(),0f);
            assertEquals(200,face.getWidth());
            pressEvent(face,android.view.MotionEvent.ACTION_UP);
            float halfway=transform(face,45);
            assertTrue(halfway>.975f&&halfway<1);
            pressEvent(face,android.view.MotionEvent.ACTION_DOWN);
            assertEquals(halfway,transform(face,0),.0001f);
            pressEvent(face,android.view.MotionEvent.ACTION_CANCEL);
            assertEquals(1f,transform(face,100),.0001f);
        } finally { owner.pause().stop().destroy(); }
    }
    private static void pressEvent(View face,int action) {
        android.view.MotionEvent event=android.view.MotionEvent.obtain(1,2,action,1,1,0);
        try {face.dispatchTouchEvent(event);} finally {event.recycle();}
    }
    private static float transform(View face,int elapsed) {
        var a=face.getAnimation();
        var t=new android.view.animation.Transformation();
        a.setStartTime(1000);
        a.getTransformation(1000+elapsed,t);
        float[] m=new float[9];
        t.getMatrix().getValues(m);
        return m[0];
    }
    @Test @Config(sdk={21,34}) public void safeButtonAndReducedMotion() {
        var owner=Robolectric.buildActivity(Activity.class).setup();
        Activity page=owner.get();
        List<String> result=new ArrayList<>();
        Settings.Global.putFloat(page.getContentResolver(),Settings.Global.ANIMATOR_DURATION_SCALE,0f);
        try {
            assertFalse(HandyMotion.enabled(page));
            for(String title:List.of("设备使用中","连接中断")) {
                AlertDialog dialog=DesktopAlerts.show(page,title,"「书房平板」正在控制「工作电脑」。继续将断开它的桌面连接。",
                        ()->result.add("back"),"断开并连接",()->result.add("release"));
                View back=dialog.getButton(AlertDialog.BUTTON_NEGATIVE);
                pressEvent(back,android.view.MotionEvent.ACTION_DOWN);
                assertNull(back.getAnimation());
                assertTrue(back.getAlpha()<1);
                pressEvent(back,android.view.MotionEvent.ACTION_CANCEL);
                assertEquals(1f,back.getAlpha(),0f);
                advance(16);
                assertEquals(1f,dialog.getWindow().getDecorView().getScaleX(),0f);
                assertTrue(dialog.getButton(-2).hasFocus());
                assertEquals("返回",dialog.getButton(-2).getText());
                assertEquals(View.GONE,dialog.getButton(-3).getVisibility());
                dialog.getButton(-2).performClick();advance(16);
            }
            assertEquals(List.of("back","back"),result);
            assertEquals("这台电脑",DesktopAlerts.target("user@example.invalid"));
            assertEquals("这台电脑",DesktopAlerts.target("192.0.2.8"));
            assertEquals("工作电脑",DesktopAlerts.target("工作电脑"));
        } finally {
            Settings.Global.putFloat(page.getContentResolver(),Settings.Global.ANIMATOR_DURATION_SCALE,1f);
            owner.pause().stop().destroy();
        }
    }
}
