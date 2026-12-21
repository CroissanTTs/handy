package org.handy.fixture;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Instrumentation;
import android.content.Context;
import android.content.Intent;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;

import java.util.List;
import java.util.concurrent.Callable;
import java.util.concurrent.FutureTask;
import static org.handy.fixture.HandyAppProbe.call;
import static org.handy.fixture.HandyAppProbe.get;

/** Instrument only the test APK and the paired synthetic localhost receiver. */
final class HandyVisitProbe {
    private static final String CONTROL="com.limelight.control.";
    private final Instrumentation lab;
    private final Context ctx;
    private final Bundle out;
    private final Class<?> identity;
    private Activity picker,screen;

    HandyVisitProbe(Instrumentation lab,Bundle out) throws Exception {
        this.lab=lab;
        this.ctx=lab.getTargetContext();
        this.out=out;
        identity=Class.forName(CONTROL+"PcIdentity");
    }
    private <T> T ui(Callable<T> job) throws Exception {
        FutureTask<T> future=new FutureTask<>(job);
        lab.runOnMainSync(future);
        return future.get();
    }
    private void await(String phase,Callable<Boolean> condition) throws Exception {
        out.putString("stage",phase);
        long end=SystemClock.uptimeMillis()+14000;
        while(SystemClock.uptimeMillis()<end) {
            if(ui(condition))return;
            SystemClock.sleep(50);
        }
        throw new IllegalStateException("Fixture phase timed out");
    }
    private void requireEmpty() throws Exception {
        List<?> existing=(List<?>)call(identity,"saved",new Class<?>[]{Context.class},ctx);
        if(!existing.isEmpty())throw new IllegalStateException("Requires a blank test instance");
    }
    void run(boolean guest) throws Exception {
        requireEmpty();
        String field=guest?"guestHeader":"add";
        Instrumentation.ActivityMonitor monitor=lab.addMonitor(CONTROL+"OfficeActivity",null,false);
        try {
            picker=lab.startActivitySync(new Intent().setClassName(ctx,CONTROL+"PcPairActivity")
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            await("picker",()->picker.hasWindowFocus()&&((Button)get(picker,field)).isEnabled());
            ui(()->{
                EditText target=(EditText)get(picker,"address");
                target.setText("127.0.0.1");
                Button button=(Button)get(picker,field);
                if(!button.isShown()||!button.performClick())throw new IllegalStateException("Unusable action");
                if(guest) {
                    Button purpose=(Button)get(picker,"guestPicker");
                    if(!purpose.getText().toString().contains("仅显示")||!purpose.performClick())
                        throw new IllegalStateException("Missing invitation purpose");
                }
                return null;
            });
            if(guest) {
                await("chooseControl",()->{
                    AlertDialog options=(AlertDialog)get(picker,"prompt");
                    return options!=null&&options.isShowing()&&options.getListView().getChildCount()==3;
                });
                ui(()->{
                    android.widget.ListView list=((AlertDialog)get(picker,"prompt")).getListView();
                    if(!"显示与控制".equals(list.getItemAtPosition(1))
                            ||!list.performItemClick(list.getChildAt(1),1,list.getItemIdAtPosition(1)))
                        throw new IllegalStateException("Missing control option");
                    return null;
                });
                await("invitation",()->picker.hasWindowFocus()&&((Button)get(picker,"guest")).isEnabled());
                ui(()->{
                    Button submit=(Button)get(picker,"guest");
                    if(!submit.isShown()||!submit.performClick())throw new IllegalStateException("No visit action");
                    return null;
                });
            }
            await("syntheticConfirmation",()->{
                AlertDialog prompt=(AlertDialog)get(picker,"prompt");
                return prompt!=null&&prompt.isShowing()&&prompt.getButton(AlertDialog.BUTTON_POSITIVE).isEnabled();
            });
            ui(()->{
                AlertDialog prompt=(AlertDialog)get(picker,"prompt");
                if(!"127.0.0.1".contentEquals(((EditText)get(picker,"address")).getText()))
                    throw new IllegalStateException("Unexpected target");
                prompt.getButton(AlertDialog.BUTTON_POSITIVE).performClick();
                return null;
            });
            out.putString("stage","handoff");
            screen=lab.waitForMonitorWithTimeout(monitor,15000);
            if(screen==null)throw new IllegalStateException("Desktop did not open");
            await("temporaryFirstFrame",()->{
                Object session=get(screen,"session");
                return session!=null&&(boolean)get(session,"firstRendered")&&
                        ((View)get(screen,"chrome")).getVisibility()==View.VISIBLE;
            });
            await("temporaryInput",()->{
                Object session=get(screen,"session");
                Object connection=get(session,"connection");
                return (boolean)call(connection,"canUseInput")==guest&&(boolean)get(session,"controlsEnabled")==guest;
            });
            final Object token=ui(()->{
                Object session=get(screen,"session");
                if(!(boolean)get(screen,"temporaryRoute")||get(screen,"filesButton")!=null||
                        get(session,"names")!=null||((View)get(screen,"modeButton")).getVisibility()==View.VISIBLE)
                    throw new IllegalStateException("Unexpected permanent feature");
                if(!guest&&!String.valueOf(get(session,"lastStreamInfo")).contains("未授权键鼠"))
                    throw new IllegalStateException("Missing view-only reason");
                return get(screen,"temporary");
            });
            requireEmpty();
            if(token==null)throw new IllegalStateException("Missing session");
            ui(()->{ screen.finish(); return null; });
            await("cleanup",()->screen.isDestroyed()&&get(token,"signer")==null);
            requireEmpty();
            out.putBoolean("firstFrame",true);
            out.putBoolean("controlled",guest);
            out.putBoolean("temporaryCleared",true);
            out.putString("stage","done");
        } finally {
            lab.removeMonitor(monitor);
            lab.runOnMainSync(()->{
                if(screen!=null&&!screen.isFinishing())screen.finish();
                if(picker!=null&&!picker.isFinishing())picker.finish();
            });
        }
    }
}
