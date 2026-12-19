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
        current.onError("desktop_active",-3,"占用");Handler.drain();
        check(session(app)==null&&offer.calls==0&&screen(app).retryEnabled,"Refusal does not release");
        return offer;
    }
    public static void run(X509Certificate pin)throws Exception {
        for(String action:new String[]{"cancel","background","switch","release","reconnect","stale","lost","identity"}) {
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
                if(action.equals("release"))AlertDialog.neutral.onClick(new AlertDialog(),-3);
                else select.onClick(new AlertDialog(),-1);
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
        check(screen(app).phase.contains("已断开")&&session(app)==null,"Remote end must be terminal");
        Bundle state=new Bundle();app.onSaveInstanceState(state);
        app.onPause();app.onResume();
        check(session(app)==null,"No automatic recovery of the disconnected owner");
        app.onPause();app.onDestroy();
        OfficeActivity restored=page(pin,state);
        check(session(restored)==null&&screen(restored).retryEnabled,"No silent takeover after recreation");
        screen(restored).retry.run();
        check(session(restored).connection.manualDesktop,"A real tap can start a new attempt");
        restored.onPause();restored.onDestroy();
    }
}
