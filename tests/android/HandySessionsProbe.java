package org.handy.fixture;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.Context;
import android.content.Intent;
import android.os.Bundle;
import android.os.SystemClock;
import android.util.Base64;
import android.view.View;
import android.view.ViewGroup;
import android.view.inspector.WindowInspector;
import android.widget.TextView;

import java.util.concurrent.Callable;
import java.util.concurrent.FutureTask;

import static org.handy.fixture.HandyAppProbe.call;
import static org.handy.fixture.HandyAppProbe.get;

/** The blank AVD only. Read our own views and use generated TLS identities. */
final class HandySessionsProbe {
    private final Instrumentation lab;
    private final Context context;
    private final Bundle options,out;
    private final Class<?> pool;
    private final static String PKG="com.limelight.control.";
    private Activity home,canvas;
    private Instrumentation.ActivityMonitor desktop;

    HandySessionsProbe(Instrumentation lab,Bundle options,Bundle out)throws Exception {
        this.lab=lab;this.context=lab.getTargetContext();this.options=options;this.out=out;
        pool=Class.forName(PKG+"OfficeSessions");
    }
    private <T> T ui(Callable<T> task)throws Exception {
        FutureTask<T> job=new FutureTask<>(task);
        lab.runOnMainSync(job);
        return job.get();
    }
    private void await(String stage,Callable<Boolean> ready)throws Exception {
        out.putString("stage",stage);
        long end=SystemClock.elapsedRealtime()+30000;
        do {
            if(ui(ready))return;
            SystemClock.sleep(50);
        } while(SystemClock.elapsedRealtime()<end);
        throw new IllegalStateException("Session state timeout");
    }
    private int count()throws Exception {return (int)call(pool,"count");}
    private boolean presented()throws Exception {
        Object s=get(canvas,"session");
        View toolbar=(View)get(canvas,"chrome");
        return canvas.hasWindowFocus()&&s!=null&&(boolean)get(s,"firstRendered")&&
                toolbar!=null&&toolbar.isShown()&&!(boolean)get(s,"closed")&&!((java.util.concurrent.atomic.AtomicBoolean)get(s,"failed")).get();
    }
    private static boolean click(View view,String label) {
        if(!view.isShown()||!view.isEnabled())return false;
        String desc=String.valueOf(view.getContentDescription());
        String text=view instanceof TextView?((TextView)view).getText().toString().trim():"";
        if(view.isClickable()&&(label.equals(text)||desc.startsWith(label)))return view.performClick();
        if(view instanceof ViewGroup) {
            ViewGroup group=(ViewGroup)view;
            for(int i=0;i<group.getChildCount();i++)if(click(group.getChildAt(i),label))return true;
        }
        return false;
    }
    private void tap(String stage,String label)throws Exception {
        await(stage,()->{
            for(View root:WindowInspector.getGlobalWindowViews())
                if(root.hasWindowFocus()&&click(root,label))return true;
            return false;
        });
    }
    private Object start(String key,boolean readOnly)throws Exception {
        out.putString("stage",key);
        Intent intent=new Intent().setClassName(context,PKG+"OfficeActivity")
                .putExtra("PcName","书房").putExtra("Host","127.0.0.1")
                .putExtra("DisplayOnly",readOnly)
                .putExtra("ServerCert",Base64.decode(options.getString(key),Base64.DEFAULT));
        desktop=lab.addMonitor(PKG+"OfficeActivity",null,false);
        ui(()->{home.startActivity(intent);return null;});
        canvas=lab.waitForMonitorWithTimeout(desktop,15000);
        if(canvas==null)throw new IllegalStateException("No canvas");
        await(key+"Paint",this::presented);
        Object s=ui(()->get(canvas,"session"));
        if(!ui(()->(boolean)call(get(s,"connection"),"supportsDisplayPause"))||
                readOnly!=ui(()->(boolean)get(s,"displayOnly")))throw new IllegalStateException("Unexpected grant");
        return s;
    }
    void run()throws Exception {
        try {
            home=lab.startActivitySync(new Intent().setClassName(context,PKG+"PcPairActivity")
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            await("start",()->home.hasWindowFocus()&&count()==0);
            Object a=start("alpha",false);
            await("firstInput",()->(boolean)get(a,"controlsEnabled"));
            tap("tabsA","切换电脑或添加连接");
            tap("parkA","连接另一台电脑");
            await("parked",()->home.hasWindowFocus()&&count()==1&&get(a,"video")==null&&
                    ((java.lang.ref.WeakReference<?>)get(a,"owner")).get()==null);
            long paused=SystemClock.elapsedRealtime();
            Object b=start("beta",true);
            if(ui(()->(boolean)get(b,"controlsEnabled")))throw new IllegalStateException("View only");
            // The switcher lives beside signal strength, even when the tools are folded.
            tap("tabsB","切换电脑或添加连接");
            out.putString("stage","heartbeat");
            SystemClock.sleep(Math.max(0,paused+15400-SystemClock.elapsedRealtime()));
            desktop=lab.addMonitor(PKG+"OfficeActivity",null,false);
            tap("switchBack","切换到 ");
            canvas=lab.waitForMonitorWithTimeout(desktop,15000);
            if(canvas==null)throw new IllegalStateException("Missing previous viewer");
            await("resumed",()->presented()&&count()==1&&get(canvas,"session")==a&&
                    (boolean)get(a,"controlsEnabled")&&!(boolean)get(b,"closed"));
            tap("expandA","展开工具栏");
            tap("closeCurrent","断开");
            await("onlyB",()->home.hasWindowFocus()&&count()==1&&(boolean)get(a,"closed")&&
                    !(boolean)get(b,"closed")&&((java.lang.ref.WeakReference<?>)get(b,"owner")).get()==null);
            ui(()->{call(pool,"clear");return null;});
            await("closed",()->count()==0&&(boolean)get(b,"closed"));
            out.putBoolean("sessions",true);
        } finally {
            if(desktop!=null)lab.removeMonitor(desktop);
            ui(()->{
                call(pool,"clear");
                if(canvas!=null&&!canvas.isDestroyed())canvas.finish();
                if(home!=null&&!home.isDestroyed())home.finish();
                return null;
            });
        }
    }
}
