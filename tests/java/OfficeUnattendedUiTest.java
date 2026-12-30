package com.limelight.control;

import android.app.AlertDialog;
import android.os.Handler;
import android.widget.Button;
import java.security.cert.X509Certificate;
import static com.limelight.control.ActivityAssertions.*;

/** Activity callbacks only. No system input, speech, clipboard, passwords or host operations. */
public final class OfficeUnattendedUiTest {
    private static OfficeActivity page(X509Certificate pin,boolean login) throws Exception {
        OfficeActivity app=new OfficeActivity();
        app.intent.putExtra(OfficeActivity.EXTRA_HOST,"local.fixture")
                .putExtra(OfficeActivity.EXTRA_SERVER_CERT,pin.getEncoded());
        app.onCreate(null);
        set(app,"pin",pin);set(app,"initialError",null);
        app.onResume();app.onWindowFocusChanged(true);
        OfficeActivity.Session current=(OfficeActivity.Session)get(app,"session");
        check(get(app,"panel")==null,"no input widgets until authenticated capabilities");
        current.connection.login=login;
        current.connection.restart=!login;
        current.onCapabilities(true);
        current.onReady(800,400);
        current.onState(800,400,true,false,"disabled");
        Handler.drain();
        check(!app.canRestart(current),"no restart before presentation");
        reader(()->current.onFrame(new OfficeFrame(1,true,true)));
        Handler.drain();Handler.advance(40);
        check(!app.canRestart(current),"decoding a picture is insufficient");
        ((OfficeDesktopView)get(app,"desktop")).paint();Handler.drain();
        check(current.controlsEnabled,"fixture has input");
        return app;
    }
    private static void confirm(OfficeActivity app,OfficeActivity.Session current,String reason) throws Exception {
        check(app.canRestart(current),"visible control session can request a restart");
        app.confirmRestart(current);
        AlertDialog pop=(AlertDialog)get(app,"restartDialog");
        Button send=pop.getButton(AlertDialog.BUTTON_POSITIVE);
        check(pop.isShowing()&&current.connection.restartRequests==0,"the first tap is never enough");
        switch(reason) {
            case "cancel":pop.dismiss();break;
            case "revoked":current.connection.restart=false;break;
            case "redraw":current.inputGeneration++;break;
            case "switch":set(app,"switchTarget","other");break;
            case "unfocused":send.focused=false;break;
            case "pause":app.onPause();break;
            case "confirm":break;
            default:throw new AssertionError();
        }
        send.click.onClick(send);
        send.click.onClick(send);
        check(current.connection.restartRequests==("confirm".equals(reason)?1:0),"confirmation guard "+reason);
        if(!"pause".equals(reason))call(app,"cancelConnection");
        app.onDestroy();Handler.drain();
    }
    public static void run(X509Certificate pin) throws Exception {
        for(String reason:new String[]{"cancel","revoked","redraw","switch","unfocused","pause","confirm"}) {
            OfficeActivity app=page(pin,false);
            confirm(app,(OfficeActivity.Session)get(app,"session"),reason);
        }
        int reports=ClientDiagnostics.records.size(),names=DeviceNames.started;
        OfficeActivity app=page(pin,true);
        OfficeActivity.Session current=(OfficeActivity.Session)get(app,"session");
        check(!app.canRestart(current)&&get(app,"panel")==null&&get(app,"filesButton")==null&&
                get(app,"toolbarScroll")==null&&!app.localPasteDesktop(),"login has no ordinary tools");
        WindowsLoginControls login=(WindowsLoginControls)get(app,"loginControls");
        Button toggle=(Button)get(login,"toggle");
        toggle.click.onClick(toggle);
        DesktopKeyboard keyboard=(DesktopKeyboard)get(login,"keyboard");
        check(keyboard.open,"local computer keyboard opens");
        keyboard.send.accept(new int[]{0x12a,0x11e});
        check(current.connection.inputs.equals(java.util.List.of("key","key","key","key")),"only individual key edges");
        check(login.fold()&&!keyboard.open,"keyboard closes");
        keyboard.send.accept(new int[]{0x11e});
        check(current.connection.inputs.size()==4,"no delayed taps after close");
        login.external(0x12a,true);
        login.blur();
        check(current.connection.inputs.size()==6,"blur releases a held physical modifier");
        check(reports==ClientDiagnostics.records.size()&&names==DeviceNames.started,"no auxiliary login channels");
        app.onPause();
        check(current.connection.closed&&current.still==null&&get(app,"continuation")==null,"login has no cached picture");
        app.onDestroy();Handler.drain();
        System.out.println("OfficeUnattendedUiTest passed: confirmation, stale callbacks, login keys and no retained preview");
    }
}
