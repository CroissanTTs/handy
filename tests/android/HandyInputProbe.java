package org.handy.fixture;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Instrumentation;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Rect;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputConnection;
import android.widget.Button;
import android.widget.EditText;

import java.io.FileOutputStream;
import java.util.concurrent.atomic.AtomicReference;

import static org.handy.fixture.HandyAppProbe.call;
import static org.handy.fixture.HandyAppProbe.get;

/** Exercise only the lab app's own views. No system clipboard, audio service or OS input injection. */
final class HandyInputProbe {
    private final Instrumentation lab;
    private final Activity activity;
    private final Bundle output;
    private Object panel, dock;
    private View root;
    private InputConnection ime;

    HandyInputProbe(Instrumentation lab,Activity activity,Bundle output) {
        this.lab=lab;this.activity=activity;this.output=output;
    }
    private interface Check {boolean ready() throws Exception;}
    private void onUi(String stage,Check check) throws Exception {
        output.putString("stage",stage);
        long deadline=SystemClock.uptimeMillis()+7500;
        AtomicReference<Exception> fault=new AtomicReference<>();
        while(SystemClock.uptimeMillis()<deadline) {
            boolean[] result={false};
            lab.runOnMainSync(()->{
                try {result[0]=check.ready();}
                catch(Exception failure){fault.set(failure);}
            });
            if(fault.get()!=null)throw fault.get();
            if(result[0])return;
            SystemClock.sleep(90);
        }
        throw new IllegalStateException(stage);
    }

    private static Button find(View v,String name) {
        if(v==null || !v.isShown())return null;
        if(v instanceof Button && (name.contentEquals(((Button)v).getText())||name.equals(v.getContentDescription())))return (Button)v;
        if(v instanceof ViewGroup) {
            ViewGroup group=(ViewGroup)v;
            for(int i=0;i<group.getChildCount();i++){
                Button b=find(group.getChildAt(i),name);
                if(b!=null)return b;
            }
        }
        return null;
    }
    private static boolean clickable(Button b) {
        return b!=null && b.isEnabled() && b.isShown() && b.getGlobalVisibleRect(new Rect());
    }
    private void click(String stage, String name) throws Exception {
        onUi(stage,()->{
            Button b=find(root,name);
            return clickable(b)&&b.performClick();
        });
    }

    private boolean manageClipboard() throws Exception {
        Object sharing=get(panel,"sharing");
        if(sharing==null||(Boolean)get(sharing,"enabled")||(Boolean)get(sharing,"returnEnabled"))
            throw new IllegalStateException("Clipboard default");
        Button b=(Button)get(sharing,"button");
        if(!b.isEnabled()||!activity.hasWindowFocus())return false;
        if(clickable(b))return b.performClick();
        View tools=(View)get(activity,"toolbarScroll");
        Button more=find(tools,"更多");
        if(!clickable(more)||!more.performClick())return false;
        android.widget.PopupMenu popup=(android.widget.PopupMenu)get(tools,"menu");
        for(int i=0;i<popup.getMenu().size();i++) {
            android.view.MenuItem entry=popup.getMenu().getItem(i);
            if(entry.getTitle().equals(b.getText())) {
                if(!popup.getMenu().performIdentifierAction(entry.getItemId(),0))
                    throw new IllegalStateException("Unavailable menu item");
                popup.dismiss();
                return true;
            }
        }
        throw new IllegalStateException("Missing clipboard action");
    }

    private int getDp(int size) {
        return Math.round(size*activity.getResources().getDisplayMetrics().density);
    }

    private void render(String name,View v) throws Exception {
        // Draw only the generated test view tree. Never capture the system
        // screen, microphone, keyboard, settings fields or a remote desktop.
        if(v==null||v.getWidth()<1||v.getHeight()<1||v.getWidth()>2200||v.getHeight()>2200)
            throw new IllegalStateException("No layout");
        Bitmap pixels=Bitmap.createBitmap(v.getWidth(),v.getHeight(),Bitmap.Config.ARGB_8888);
        try(FileOutputStream out=activity.openFileOutput("synthetic-"+name+".png",0)){
            v.draw(new Canvas(pixels));
            if(!pixels.compress(Bitmap.CompressFormat.PNG,100,out))throw new IllegalStateException("Render");
        } finally {pixels.recycle();}
    }

    private static void finger(View pad,long start,int dt,int action,float x,float y,int count) {
        MotionEvent.PointerProperties[] ids=new MotionEvent.PointerProperties[count];
        MotionEvent.PointerCoords[] coords=new MotionEvent.PointerCoords[count];
        for(int i=0;i<count;i++){
            ids[i]=new MotionEvent.PointerProperties();
            ids[i].id=i;
            ids[i].toolType=MotionEvent.TOOL_TYPE_FINGER;
            coords[i]=new MotionEvent.PointerCoords();
            coords[i].x=x+50*i;coords[i].y=y;coords[i].pressure=1;coords[i].size=.2f;
        }
        MotionEvent event=MotionEvent.obtain(start,start+dt,action,count,ids,coords,0,0,1,1,0,0,
                android.view.InputDevice.SOURCE_TOUCHSCREEN,0);
        try {
            if(!pad.dispatchTouchEvent(event))throw new IllegalStateException("Pad ignored");
        } finally {event.recycle();}
    }

    private void gestures(View pad) throws Exception {
        int down=MotionEvent.ACTION_POINTER_DOWN|(1<<MotionEvent.ACTION_POINTER_INDEX_SHIFT);
        int up=MotionEvent.ACTION_POINTER_UP|(1<<MotionEvent.ACTION_POINTER_INDEX_SHIFT);
        long t=SystemClock.uptimeMillis()-1400;
        finger(pad,t,0,0,140,180,1);
        finger(pad,t,60,1,140,180,1);
        int a=120;
        for(int dy:new int[]{0,60}){
            finger(pad,t,a,0,150,180,1);
            finger(pad,t,a+18,down,150,180,2);
            finger(pad,t,a+72,2,150,180+dy,2);
            finger(pad,t,a+88,up,150,180+dy,2);
            finger(pad,t,a+102,1,150,180+dy,1);
            a+=180;
        }
        finger(pad,t,600,0,140,170,1);
        finger(pad,t,782,2,180,190,1);
        finger(pad,t,805,1,210,190,1);
        finger(pad,t,890,0,70,120,1);
        finger(pad,t,935,2,150,200,1);
        finger(pad,t,981,1,170,200,1);
    }

    void run() throws Exception {
        onUi("ready",()->{
            Object session=get(activity,"session");
            if(session==null||!activity.hasWindowFocus()||!(Boolean)get(session,"controlsEnabled"))return false;
            if(!(Boolean)call(get(session,"connection"),"canSync"))throw new IllegalStateException("ALPN");
            panel=get(activity,"panel");dock=get(panel,"dock");
            root=(View)get(activity,"root");
            return root.isShown()&&root.getWidth()>0;
        });
        SystemClock.sleep(450);
        onUi("toolbar",()->{
            View tools=(View)get(activity,"toolbarScroll");
            Rect bounds=new Rect();
            for(String label:new String[]{"返回","鼠标 · 开","画面","文件","旋转","连接状态","更多"}) {
                Button b=find(tools,label);
                if (b!=null&&(!b.getGlobalVisibleRect(bounds)||bounds.width()!=b.getWidth()))
                    throw new IllegalStateException("Partially visible desktop action");
            }
            Button more=find(tools,"更多");
            if(more!=null) {
                if(!more.performClick())return false;
                android.widget.PopupMenu popup=(android.widget.PopupMenu)get(tools,"menu");
                if(popup==null||popup.getMenu().size()==0)throw new IllegalStateException("Empty overflow");
                popup.dismiss();
            }
            return true;
        });
        onUi("toolbarClosed",activity::hasWindowFocus);
        onUi("clipIndicator",()->{
            Object sharing=get(panel,"sharing");
            Button cb=(Button)get(sharing,"button");
            if (!cb.isEnabled() || cb.getVisibility()!=View.VISIBLE)return false;
            View tools=(View)get(activity,"toolbarScroll");
            if(tools.getWidth()>=getDp(237)&&!clickable(cb))
                throw new IllegalStateException("Clipboard status pushed off screen");
            return true;
        });
        onUi("mouse",()->{
            View pad=(View)get(get(activity,"overlay"),"pad");
            if(!pad.isShown()||pad.getWidth()<root.getWidth()*.8)return false;
            gestures(pad);render("desktop",root);
            return true;
        });
        onUi("disable",()->{
            View button=(View)get(get(activity,"overlay"),"mouseSwitch");
            button.performClick();
            if(((View)get(get(activity,"overlay"),"pad")).isShown())throw new IllegalStateException("Mode not off");
            button.performClick();
            return true;
        });
        click("launch","展开输入菜单");
        onUi("menu",()->{
            int last=-1;
            for(String label:new String[]{"虚拟键盘","批量输出","语音输入"}) {
                Button b=find(root,label);
                if(!clickable(b)||b.getLeft()<=last)return false;
                last=b.getLeft();
            }
            render("menu",root);
            return true;
        });
        click("openIme","虚拟键盘");
        onUi("keyboard",()->{
            View live=(View)get(dock,"ime");
            if(!live.isFocused() || !live.isShown())return false;
            WindowInsets insets=live.getRootWindowInsets();
            if(insets==null||!insets.isVisible(WindowInsets.Type.ime()))return false;
            return true;
        });
        SystemClock.sleep(480);
        onUi("compose",()->{
            View live=(View)get(dock,"ime");
            View keys=(View)get(dock,"typing");
            int[] where=new int[2];
            keys.getLocationOnScreen(where);
            int height=activity.getWindowManager().getCurrentWindowMetrics().getBounds().height();
            int inset=live.getRootWindowInsets().getInsets(WindowInsets.Type.ime()).bottom;
            int gap=height-inset-where[1]-keys.getHeight();
            output.putInt("imeGap",gap);
            output.putInt("keyTop",where[1]);
            if(gap<0||where[1]<4)throw new IllegalStateException("Keyboard overlap");
            int top=where[1];
            View desk=(View)get(activity,"desktop");
            desk.getLocationOnScreen(where);
            if(where[1]+desk.getHeight()>top)
                throw new IllegalStateException("Covered desktop");
            ime=live.onCreateInputConnection(new EditorInfo());
            if(ime==null||!ime.setComposingText("han",1)||!ime.setComposingText("hanzi",1))
                throw new IllegalStateException("Cannot compose");
            render("keyboard",root);
            return true;
        });
        click("magnify","看光标");
        onUi("reading",()->{
            View scene=(View)get(activity,"videoLayer");
            float scale=scene.getScaleX();
            if(scale<1.5f || Math.abs(scene.getScaleY()-scale)>.01f)return false;
            if((Float)get(get(activity,"desktop"),"readingScale")<=0)throw new IllegalStateException("PNG scale");
            output.putInt("zoomPercent",Math.round(scale*100));
            render("reading",root);
            return true;
        });
        click("uncrop","看全图");
        SystemClock.sleep(220);
        onUi("commit",()->{
            if(((View)get(activity,"videoLayer")).getScaleX()!=1f||
                    (Float)get(get(activity,"desktop"),"readingScale")!=0f)
                throw new IllegalStateException("Stuck in zoom");
            if(!ime.commitText("汉字",1)||!ime.finishComposingText()||!ime.commitText("A🙂",1))
                throw new IllegalStateException("Cannot commit");
            return true;
        });
        onUi("newTarget",()->{
            View pad=(View)get(get(activity,"overlay"),"pad");
            if(!pad.isShown()||!ime.setComposingText("old",1))return false;
            long t=SystemClock.uptimeMillis()-80;
            finger(pad,t,0,0,115,125,1);
            finger(pad,t,30,1,115,125,1);
            if(ime.commitText("迟到",1)||ime.finishComposingText())
                throw new IllegalStateException("A stale word crossed a click");
            return true;
        });
        onUi("freshEditor",()->{
            View live=(View)get(dock,"ime");
            if(!live.isFocused()||!live.getRootWindowInsets().isVisible(WindowInsets.Type.ime()))return false;
            InputConnection active=live.onCreateInputConnection(new EditorInfo());
            return active!=null&&active.commitText("新",1);
        });
        // A remote copy followed immediately by paste must never consult a
        // local clipboard, even when the user has not opted into sharing.
        click("remoteCopy","复制");
        click("remotePaste","粘贴");
        click("expand","放大编辑，打开批量输出");
        onUi("draft",()->{
            Object entry=get(panel,"batch");
            if(entry==null||!((View)entry).hasWindowFocus())return false;
            EditText editor=(EditText)get(entry,"editor");
            if(editor.getHeight()<30||!editor.isFocused()||
                    !editor.getRootWindowInsets().isVisible(WindowInsets.Type.ime()))return false;
            editor.setText("测试草稿");
            editor.getText().setSpan(new android.text.style.StyleSpan(android.graphics.Typeface.BOLD),0,2,
                    android.text.Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
            return true;
        });
        SystemClock.sleep(460);
        onUi("addSpeech",()->{
            View entry=(View)get(panel,"batch");
            if(entry==null||!entry.hasWindowFocus())return false;
            Object saved=call(panel,"leave");
            if(saved==null||!"测试草稿".contentEquals((CharSequence)get(get(saved,"draft"),"text"))||
                    get(saved,"trip")!=null)throw new IllegalStateException("Unexpected handoff");
            int[] where=new int[2];
            entry.getLocationOnScreen(where);
            int height=activity.getWindowManager().getCurrentWindowMetrics().getBounds().height();
            int inset=entry.getRootWindowInsets().getInsets(WindowInsets.Type.ime()).bottom;
            int visibleHeight=((View)get(entry,"editor")).getHeight();
            output.putInt("draftHeight",visibleHeight);
            if(height-inset<where[1]+entry.getHeight()||visibleHeight<30)
                throw new IllegalStateException("Covered batch");
            if(entry.getWidth()>=getDp(480)&&entry.getHeight()<=getDp(180)) {
                if(visibleHeight<entry.getHeight()*.80f)
                    throw new IllegalStateException("Short landscape editor");
                int[] at=new int[2];
                View text=(View)get(entry,"editor");
                text.getLocationOnScreen(at);
                int edge=at[0]+text.getWidth();
                for(String label:new String[]{"关闭","粘贴","语音","发送"}) {
                    Button action=find(entry,label);
                    if(!clickable(action))throw new IllegalStateException("Hidden draft action");
                    action.getLocationOnScreen(at);
                    if(at[0]<edge)throw new IllegalStateException("Overlap");
                }
            }
            render("draft",entry);
            Button b=find(entry,"语音");
            return clickable(b)&&b.performClick();
        });
        onUi("speech",()->{
            Object voice=get(panel,"voice");
            if(voice==null)return false;
            View sheet=(View)call(voice,"view");
            if(!sheet.hasWindowFocus() || sheet.getHeight()==0)return false;
            EditText editor=(EditText)get(voice,"draft");
            if(!"测试草稿".contentEquals(editor.getText()))throw new IllegalStateException("Missing draft");
            render("speech",sheet);
            editor.setText("测试草稿追加");
            return find(sheet,"应用到草稿").performClick();
        });
        onUi("restore",()->{
            View entry=(View)get(panel,"batch");
            if(entry==null || !entry.hasWindowFocus())return false;
            EditText editor=(EditText)get(entry,"editor");
            if(!"测试草稿追加".contentEquals(editor.getText()))throw new IllegalStateException("Lost speech edit");
            if(editor.getText().getSpans(0,2,android.text.style.StyleSpan.class).length==0)
                throw new IllegalStateException("Lost rich draft");
            return find(entry,"发送").performClick();
        });
        onUi("rejected",()->{
            View entry=(View)get(panel,"batch");
            if(entry==null||!entry.hasWindowFocus()||(Boolean)get(panel,"pasting"))return false;
            EditText editor=(EditText)get(entry,"editor");
            if(editor.getError()==null||!editor.isEnabled()||!"测试草稿追加".contentEquals(editor.getText()))
                throw new IllegalStateException("Missing draft after refusal");
            return find(entry,"发送").performClick();
        });
        onUi("receipt",()->get(panel,"dialog")==null && activity.hasWindowFocus() && !(Boolean)get(panel,"pasting"));
        // A video renegotiation can hide the panel before either a failure
        // or a success receipt arrives. Do not repeat a successful draft.
        for(int i=0;i<2;i++) {
            final boolean retry=i==1;
            click("delayedMenu","展开输入菜单");
            click("delayedEditor","批量输出");
            onUi("delayedSend",()->{
                View entry=(View)get(panel,"batch");
                if(entry==null||!entry.hasWindowFocus())return false;
                EditText e=(EditText)get(entry,"editor");
                if(!(retry?"延时确认":"").contentEquals(e.getText()))throw new IllegalStateException("Wrong retained draft");
                if(!retry)e.setText("延时确认");
                if(!find(entry,"发送").performClick()||!(Boolean)get(panel,"pasting"))
                    throw new IllegalStateException("Missing request");
                call(panel,"setReady",new Class<?>[]{boolean.class},false);
                return true;
            });
            onUi("dismissBeforeAck",()->{
                if(get(panel,"dialog")!=null)return false;
                if(!(Boolean)get(panel,"pasting"))throw new IllegalStateException("Receipt was too early");
                return true;
            });
            onUi("awaitDelayedReceipt",()->{
                if((Boolean)get(panel,"pasting"))return false;
                call(panel,"setReady",new Class<?>[]{boolean.class},true);
                return true;
            });
            onUi("recovered",activity::hasWindowFocus);
        }
        click("verifyMenu","展开输入菜单");
        click("verifyEditor","批量输出");
        onUi("clearedAfterDelayedSuccess",()->{
            View entry=(View)get(panel,"batch");
            if(entry==null||!entry.hasWindowFocus())return false;
            if(((EditText)get(entry,"editor")).length()!=0)throw new IllegalStateException("Already sent");
            return find(entry,"关闭").performClick();
        });
        onUi("verifyClosed",()->get(panel,"dialog")==null&&activity.hasWindowFocus());
        click("reopen","展开输入菜单");
        click("speechEntry","语音输入");
        onUi("directSpeech",()->{
            Object voice=get(panel,"voice");
            if(voice==null||!((View)call(voice,"view")).hasWindowFocus())return false;
            if(((EditText)get(voice,"draft")).length()!=0)throw new IllegalStateException("Stale voice");
            Button configure=(Button)get(voice,"configure");
            return configure.isEnabled()&&configure.performClick();
        });
        onUi("providers",()->{
            Object voice=get(panel,"voice");
            View page=(View)get(voice,"preferences");
            if(page==null||page.getHeight()<1||!page.hasWindowFocus())return false;
            if(find(page,"保存设置")==null||find(page,"清除服务设置和密钥")==null)
                throw new IllegalStateException("Missing speech settings");
            return find(page,"返回").performClick();
        });
        onUi("returnFromSettings",()->{
            Object voice=get(panel,"voice");
            if(get(voice,"preferences")!=null)return false;
            ((AlertDialog)get(panel,"dialog")).dismiss();
            return true;
        });
        onUi("closed",()->get(panel,"dialog")==null&&activity.hasWindowFocus());
        onUi("consent",this::manageClipboard);
        onUi("decline",()->{
            Object sharing=get(panel,"sharing");
            AlertDialog consent=(AlertDialog)get(sharing,"consent");
            if(consent==null||!consent.isShowing()||!consent.getWindow().getDecorView().hasWindowFocus())
                return false;
            if(get(sharing,"clipboard")!=null||get(sharing,"link")!=null)
                throw new IllegalStateException("Early clipboard");
            Button b=consent.getButton(AlertDialog.BUTTON_NEGATIVE);
            if(!clickable(b))return false;
            render("consent",consent.getWindow().getDecorView());
            return b.performClick();
        });
        onUi("finished",()->get(get(panel,"sharing"),"consent")==null&&activity.hasWindowFocus());
        // The fixture always rejects the request. No sync_ready can reach
        // this device and no Android clipboard listener may be registered.
        onUi("askAgain",this::manageClipboard);
        onUi("requestRemote",()->{
            Object sharing=get(panel,"sharing");
            AlertDialog consent=(AlertDialog)get(sharing,"consent");
            if(consent==null||!consent.isShowing()||!consent.getWindow().getDecorView().hasWindowFocus())
                return false;
            return consent.getButton(AlertDialog.BUTTON_POSITIVE).performClick();
        });
        onUi("pendingGrant",()->{
            Object sharing=get(panel,"sharing");
            if(get(sharing,"clipboard")!=null)throw new IllegalStateException("Premature clipboard start");
            return (Boolean)get(sharing,"enabled")&&(Boolean)get(sharing,"firstWait");
        });
        click("pendingMenu","展开输入菜单");
        click("pendingBatch","批量输出");
        onUi("pauseDuringOutput",()->{
            View entry=(View)get(panel,"batch");
            Object sharing=get(panel,"sharing");
            if(entry==null||!entry.hasWindowFocus()||get(sharing,"link")==null||
                    !"待允许".equals(get(sharing,"state")))return false;
            ((EditText)get(entry,"editor")).setText("手动输出");
            if(!find(entry,"发送").performClick()||!(Boolean)get(panel,"pasting"))
                throw new IllegalStateException("No manual output");
            if(get(sharing,"link")!=null || get(sharing,"clipboard")!=null)
                throw new IllegalStateException("Concurrent clipboard");
            return true;
        });
        onUi("pendingResumed",()->{
            View entry=(View)get(panel,"batch");
            Object sharing=get(panel,"sharing");
            return entry!=null&&entry.hasWindowFocus()&&!(Boolean)get(panel,"pasting")&&
                    ((EditText)get(entry,"editor")).getError()!=null&&get(sharing,"link")!=null;
        });
        onUi("deniedByComputer",()->{
            Object sharing=get(panel,"sharing");
            return !(Boolean)get(sharing,"enabled")&&get(sharing,"link")==null&&get(sharing,"clipboard")==null;
        });
        onUi("lastClose",()->find((View)get(panel,"batch"),"关闭").performClick());
        onUi("finalFocus",()->get(panel,"dialog")==null&&activity.hasWindowFocus());
        output.putString("complete","true");
    }
}
