package com.limelight.control;

import android.app.AlertDialog;
import android.content.DialogInterface;
import android.os.Bundle;
import android.os.Handler;
import java.security.cert.X509Certificate;
import java.util.concurrent.TimeUnit;
import static com.limelight.control.ActivityAssertions.*;

/** Real activity and confirmation UI over the isolated lifecycle fixture. */
public final class OfficeReleaseUiTest {
    private static OfficeActivity page(X509Certificate pin,Bundle state) throws Exception {
        OfficeActivity app=new OfficeActivity();
        app.intent.putExtra(OfficeActivity.EXTRA_HOST,"fixture.invalid")
                  .putExtra(OfficeActivity.EXTRA_SERVER_CERT,pin.getEncoded())
                  .putExtra(PcIdentity.EXTRA_CLIENT,"c".repeat(64));
        app.onCreate(state);
        // The lifecycle fixture deliberately has no DER or storage. TLS tests use generated certificates.
        set(app,"pin",pin);set(app,"initialError",null);
        app.onResume();
        return app;
    }
    private static OfficeActivity.Session session(OfficeActivity app)throws Exception {
        return (OfficeActivity.Session)get(app,"session");
    }
    private static ConnectionScreen screen(OfficeActivity app)throws Exception {
        return (ConnectionScreen)get(app,"connectionScreen");
    }
    private static DesktopRelease refuse(OfficeActivity app)throws Exception {
        OfficeActivity.Session current=session(app);
        check(current.connection.manualDesktop,"Only manual desktop entries should offer release");
        DesktopRelease offer=new DesktopRelease();
        current.connection.release=offer;
        AlertDialog.positive=AlertDialog.neutral=null;
        current.onError("desktop_active",-3,"占用");Handler.drain();
        long deadline=System.nanoTime()+TimeUnit.SECONDS.toNanos(3);
        while(AlertDialog.positive==null&&System.nanoTime()<deadline){Handler.drain();Thread.sleep(2);}
        check(session(app)==null&&offer.calls==0&&AlertDialog.positive!=null&&AlertDialog.neutral==null,
                "Refusal does not release and has exactly one destructive action");
        check(DesktopAlerts.title.equals("设备使用中")&&DesktopAlerts.detail.contains("「书房平板」正在控制"),
                "Show the verified owner on this offer only");
        return offer;
    }
    public static void run(X509Certificate pin)throws Exception {
        for(boolean forget:new boolean[]{false,true}) {
            OfficeActivity owner=new OfficeActivity();
            String client="b".repeat(64);
            set(owner,"pcClient",client);
            OfficeActivity.Session parked=new OfficeActivity.Session(owner,"fixture.invalid",pin);
            parked.connection.pauseCapable=true;
            parked.connection.paused=true;
            parked.connection.suspendInput(true);
            parked.owner.clear();
            check(OfficeSessions.park(owner,parked),"Park a signed, authenticated desktop");
            parked.connection.ended=true;
            parked.onError("desktop_replaced",0,"private log text");
            // A list refresh may collect the failed session before its main-thread callback.
            check(!OfficeSessions.held(pin,client),"Failed tab was not retired");
            Handler.drain();
            check(OfficeSessions.takeNotice(pin,null,parked.host,false)==null&&
                    OfficeSessions.takeNotice(pin,"c".repeat(64),parked.host,false)==null&&
                    OfficeSessions.takeNotice(pin,client,"changed.invalid",false)==null&&
                    OfficeSessions.takeNotice(pin,client,parked.host,true)==null,
                    "A different pairing, endpoint or mode must not see this notice");
            if(forget)OfficeSessions.invalidate(pin,client);
            check(OfficeSessions.takeNotice(pin,client,parked.host,false)==(forget?null:DesktopNotice.REPLACED)&&
                    OfficeSessions.takeNotice(pin,client,parked.host,false)==null,"Deliver once or forget the notice");
        }
        for(String action:new String[]{"cancel","background","switch","reconnect","stale","lost","identity"}) {
            OfficeActivity app=page(pin,null);
            DesktopRelease offer=refuse(app);
            DialogInterface.OnClickListener select=AlertDialog.positive;
            if(action.equals("cancel")||action.equals("background")||action.equals("switch")) {
                if(action.equals("cancel"))AlertDialog.negative.onClick(new AlertDialog(),-2);
                else if(action.equals("background")){app.onPause();app.onResume();}
                else set(app,"pcClient","d".repeat(64));
                select.onClick(new AlertDialog(),-1);
                check(offer.calls==0&&session(app)==null,"Late callback after "+action);
            } else {
                if(action.equals("lost"))offer.outcome=DesktopRelease.Result.UNCONFIRMED;
                if(action.equals("stale"))offer.outcome=DesktopRelease.Result.STALE;
                if(action.equals("identity"))offer.outcome=DesktopRelease.Result.IDENTITY;
                select.onClick(new AlertDialog(),-1);
                select.onClick(new AlertDialog(),-1);
                long until=System.nanoTime()+TimeUnit.SECONDS.toNanos(3);
                while(!offer.cancelled&&System.nanoTime()<until) {Handler.drain();Thread.sleep(2);}
                check(offer.calls==1&&offer.cancelled,"One action per offer for "+action);
                if(action.equals("reconnect")) {
                    OfficeActivity.Session replacement=session(app);
                    check(replacement!=null&&!replacement.connection.manualDesktop,"Exactly one ordinary admission");
                    replacement.onError("desktop_paused",-3,"占用");Handler.drain();
                    select.onClick(new AlertDialog(),-1);
                    check(offer.calls==1&&session(app)==null,"No second release or admission after a race");
                }
                check(session(app)==null&&screen(app).retryEnabled,"End at the entry after "+action);
            }
            app.onPause();app.onDestroy();
        }
        OfficeActivity app=page(pin,null);
        OfficeActivity.Session original=session(app);
        original.connection.ended=true;
        original.onError("desktop_disconnected",0,"断开");Handler.drain();
        check(DesktopAlerts.title.equals("连接中断")&&DesktopAlerts.detail.contains("已结束")&&session(app)==null,
                "Remote end must be terminal");
        Bundle state=new Bundle();app.onSaveInstanceState(state);
        app.onPause();app.onResume();
        check(session(app)==null,"No automatic recovery of the disconnected owner");
        app.onPause();app.onDestroy();
        OfficeActivity restored=page(pin,state);
        check(session(restored)==null&&AlertDialog.positive!=null&&DesktopAlerts.detail.contains("已结束"),
                "No silent takeover after recreation");
        AlertDialog.positive.onClick(new AlertDialog(),-1);
        check(session(restored).connection.manualDesktop,"A real tap can start a new attempt");
        restored.onPause();restored.onDestroy();
        for(String stage:new String[]{"desktop_replaced","identity","access"}) {
            OfficeActivity terminal=page(pin,null);
            OfficeActivity.Session live=session(terminal);
            live.firstRendered=true;
            live.connection.ended=stage.equals("desktop_replaced");
            live.onError(stage,stage.equals("access")?-4:0,"private log text");Handler.drain();
            String reason=stage.equals("access")?"权限":stage.equals("identity")?"身份":"接管";
            check(DesktopAlerts.title.equals("连接中断")&&DesktopAlerts.detail.contains(reason)&&
                    !DesktopAlerts.detail.contains("private log")&&AlertDialog.positive==null,"Safe reason for "+stage);
            terminal.onPause();terminal.onResume();
            check(session(terminal)==null&&DesktopAlerts.detail.contains(reason),"Do not auto-reconnect "+stage);
            screen(terminal).retry.run();
            check(session(terminal)==null,"A stale retry must be ignored "+stage);
            terminal.onPause();terminal.onDestroy();
        }
    }
}
