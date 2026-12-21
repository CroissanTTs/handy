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
import android.view.inspector.WindowInspector;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputConnection;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ListView;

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
        return toolbarAction(b.getText().toString());
    }

    private boolean toolbarAction(String label) throws Exception {
        View tools=(View)get(activity,"toolbarScroll");
        Button b=find(tools,label);
        if(clickable(b))return b.performClick();
        Button more=find(tools,"更多");
        if(!clickable(more)||!more.performClick())return false;
        android.widget.PopupMenu popup=(android.widget.PopupMenu)get(tools,"menu");
        for(int i=0;i<popup.getMenu().size();i++) {
            android.view.MenuItem entry=popup.getMenu().getItem(i);
            if(label.contentEquals(entry.getTitle())) {
                if(!popup.getMenu().performIdentifierAction(entry.getItemId(),0))
                    throw new IllegalStateException("Unavailable menu item");
                popup.dismiss();
                return true;
            }
        }
        throw new IllegalStateException("Missing toolbar action");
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

    private static void touch(View target,long start,int dt,int action,int firstId,float... xy) {
        int count=xy.length/2;
        MotionEvent.PointerProperties[] ids=new MotionEvent.PointerProperties[count];
        MotionEvent.PointerCoords[] coords=new MotionEvent.PointerCoords[count];
        for(int i=0;i<count;i++){
            ids[i]=new MotionEvent.PointerProperties();
            ids[i].id=firstId+i;
            ids[i].toolType=MotionEvent.TOOL_TYPE_FINGER;
            coords[i]=new MotionEvent.PointerCoords();
            coords[i].x=xy[2*i];coords[i].y=xy[2*i+1];coords[i].pressure=1;coords[i].size=.2f;
        }
        MotionEvent event=MotionEvent.obtain(start,start+dt,action,count,ids,coords,0,0,1,1,0,0,
                android.view.InputDevice.SOURCE_TOUCHSCREEN,0);
        try {
            if(!target.dispatchTouchEvent(event))throw new IllegalStateException("Pad ignored");
        } finally {event.recycle();}
    }

    private static final int SECOND_DOWN=MotionEvent.ACTION_POINTER_DOWN|(1<<MotionEvent.ACTION_POINTER_INDEX_SHIFT);
    private static final int SECOND_UP=MotionEvent.ACTION_POINTER_UP|(1<<MotionEvent.ACTION_POINTER_INDEX_SHIFT);

    private void pointerAt(int x,int y) throws Exception {
        Object pointer=get(activity,"pointer"),cursor=get(activity,"cursor");
        if((int)call(pointer,"getX")!=x || (int)call(pointer,"getY")!=y ||
                (int)get(cursor,"x")!=x || (int)get(cursor,"y")!=y || (boolean)call(pointer,"isHeld") ||
                (boolean)call(get(activity,"overlay"),"isGestureActive"))
            throw new IllegalStateException("Unexpected cursor position or unreleased input");
    }

    private void near(String key,float actual,float expected) {
        if(!(Math.abs(actual-expected)<.05f)) {
            output.putString("crop",key);
            output.putString("geometry",actual+" / "+expected);
            throw new IllegalStateException("Local crop mismatch");
        }
    }

    private void verifyCrop(float factor,float drift) throws Exception {
        View desk=(View)get(activity,"desktop"),layer=(View)get(activity,"videoLayer");
        ViewGroup clip=(ViewGroup)get(activity,"mediaViewport");
        if(desk.getParent()!=clip || layer.getParent()!=clip || !clip.getClipChildren() ||
                clip.getWidth()!=desk.getWidth() || clip.getHeight()!=desk.getHeight() ||
                clip.getWidth()!=layer.getWidth() || clip.getHeight()!=layer.getHeight())
            throw new IllegalStateException("Video and bitmap must share the same visible bounds");
        float fit=Math.min(desk.getWidth()/1920f,desk.getHeight()/1080f);
        // A desktop point away from centre would move under a centre-only scale.
        float x=desk.getWidth()*.5f+120*fit,y=desk.getHeight()*.5f;
        // At 1.5x on a short landscape phone, both side bars may still be visible.
        // In that case only the centred image is possible. Otherwise preserve the
        // original focus and pan, up to the nearest edge of the desktop.
        float centred=desk.getWidth()*.5f+120*fit*factor;
        float travel=Math.max(0,(1920*fit*factor-desk.getWidth())*.5f);
        float expectedX=Math.max(centred-travel,Math.min(centred+travel,x+drift));
        near("viewport",(float)call(call(desk,"viewport"),"factor"),factor);
        near("desktop-x",(float)call(desk,"screenX",new Class<?>[]{int.class},1080),expectedX);
        near("desktop-y",(float)call(desk,"screenY",new Class<?>[]{int.class},540),y);
        near("layer-width",layer.getScaleX(),factor);near("layer-height",layer.getScaleY(),factor);
        near("layer-x",x*factor+layer.getTranslationX(),expectedX);
        near("layer-y",y*factor+layer.getTranslationY(),y);
    }

    private void pinch(View surface,long t,boolean open) throws Exception {
        View desk=(View)get(activity,"desktop");
        float x=(float)call(desk,"screenX",new Class<?>[]{int.class},1080),y=desk.getHeight()*.5f;
        int[] deskAt=new int[2],surfaceAt=new int[2];
        desk.getLocationInWindow(deskAt);surface.getLocationInWindow(surfaceAt);
        x+=deskAt[0]-surfaceAt[0];y+=deskAt[1]-surfaceAt[1];
        float r=desk.getWidth()*(open?.09f:.18f),end=r*(open?2:.75f);
        float dx=open?getDp(9):0;
        touch(surface,t,0,MotionEvent.ACTION_DOWN,0,x-r,y);
        touch(surface,t,15,SECOND_DOWN,0,x-r,y,x+r,y);
        float mid=(r+end)*.5f,v=y+getDp(15);
        touch(surface,t,45,MotionEvent.ACTION_MOVE,0,x-mid,v,x+mid,v);
        touch(surface,t,65,MotionEvent.ACTION_MOVE,0,x-end,y,x+end,y);
        // Pan within the same pinch, lift opposite fingers on each pass,
        // then deliberately move the last finger before lifting it.
        touch(surface,t,85,MotionEvent.ACTION_MOVE,0,x+dx-end,y,x+dx+end,y);
        touch(surface,t,105,open?MotionEvent.ACTION_POINTER_UP:SECOND_UP,0,x+dx-end,y,x+dx+end,y);
        int remaining=open?1:0;
        touch(surface,t,120,MotionEvent.ACTION_MOVE,remaining,x,y+getDp(23));
        touch(surface,t,145,MotionEvent.ACTION_UP,remaining,x,y+getDp(32));
        verifyCrop(open?2:1.5f,getDp(9));
    }

    private void move(View surface,long t,float dx,float dy,int delay) {
        float unit=activity.getResources().getDisplayMetrics().density;
        float x=surface.getWidth()*.5f,y=surface.getHeight()*.5f;
        touch(surface,t,0,MotionEvent.ACTION_DOWN,0,x,y);
        touch(surface,t,delay,MotionEvent.ACTION_MOVE,0,x+dx*unit,y+dy*unit);
        touch(surface,t,delay+25,MotionEvent.ACTION_UP,0,x+dx*unit,y+dy*unit);
    }

    private void zoomGestures(View surface) throws Exception {
        if(!(boolean)call(get(activity,"pointer"),"isHover") || !(boolean)call(get(activity,"overlay"),"fullMouse"))
            throw new IllegalStateException("Full-screen live mouse must be the default");
        long t=SystemClock.uptimeMillis()-1500;
        float x=surface.getWidth()*.5f,y=surface.getHeight()*.5f;
        pointerAt(960,540);verifyCrop(1,0);
        // Use quarter dp to keep int truncation stable across emulator densities.
        move(surface,t,24.25f,12.25f,32);
        pointerAt(1008,564);
        touch(surface,t+100,0,MotionEvent.ACTION_DOWN,0,x,y);
        touch(surface,t+100,50,MotionEvent.ACTION_UP,0,x,y);
        pinch(surface,t+200,true);pointerAt(1008,564);
        output.putInt("pinchOut",Math.round(((View)get(activity,"videoLayer")).getScaleX()*100));
        move(surface,t+450,12.25f,4.25f,32);pointerAt(1032,572);
        pinch(surface,t+600,false);pointerAt(1032,572);
        output.putInt("pinchIn",Math.round(((View)get(activity,"videoLayer")).getScaleX()*100));
    }

    private static ListView listIn(View view) {
        if(view instanceof ListView && view.isShown())return (ListView)view;
        if(view instanceof ViewGroup) {
            ViewGroup group=(ViewGroup)view;
            for(int i=0;i<group.getChildCount();i++){
                ListView list=listIn(group.getChildAt(i));
                if(list!=null)return list;
            }
        }
        return null;
    }

    private boolean chooseOption(String title) {
        for(View window:WindowInspector.getGlobalWindowViews()) {
            if(!window.hasWindowFocus() || window==activity.getWindow().getDecorView())continue;
            ListView list=listIn(window);
            if(list==null || list.isLayoutRequested())continue;
            for(int i=0;i<list.getCount();i++) {
                if(!String.valueOf(list.getItemAtPosition(i)).startsWith(title))continue;
                View row=list.getChildAt(i-list.getFirstVisiblePosition());
                if(row==null){list.setSelection(i);return false;}
                return list.performItemClick(row,i,list.getItemIdAtPosition(i));
            }
        }
        return false;
    }

    private void mouseGestures(View surface) throws Exception {
        long t=SystemClock.uptimeMillis()-1000;
        float x=surface.getWidth()*.5f,y=surface.getHeight()*.5f;
        float unit=activity.getResources().getDisplayMetrics().density;
        for(float dy:new float[]{0,24.125f*unit}){
            float b=x+getDp(45);
            touch(surface,t,0,MotionEvent.ACTION_DOWN,0,x,y);
            touch(surface,t,18,SECOND_DOWN,0,x,y,b,y);
            touch(surface,t,72,MotionEvent.ACTION_MOVE,0,x,y+dy,b,y+dy);
            touch(surface,t,88,SECOND_UP,0,x,y+dy,b,y+dy);
            touch(surface,t,102,MotionEvent.ACTION_UP,0,x,y+dy);
            t+=180;
        }
        pointerAt(1032,572);verifyCrop(1,0);
        if((Boolean)get(get(get(activity,"overlay"),"padTouch"),"signalled"))
            throw new IllegalStateException("Two-finger tap or scroll triggered a hold");
    }

    private void timedHold() throws Exception {
        long[] start={0};
        float[] point={0,0};
        onUi("press",()->{
            View surface=(View)get(activity,"chrome");
            point[0]=surface.getWidth()*.31f;
            point[1]=surface.getHeight()*.55f;
            start[0]=SystemClock.uptimeMillis();
            touch(surface,start[0],0,MotionEvent.ACTION_DOWN,0,point[0],point[1]);
            if((Boolean)get(get(get(activity,"overlay"),"padTouch"),"signalled"))
                throw new IllegalStateException("Hold already signalled on down");
            return true;
        });
        // Leave the UI thread free: the real View timer must arm without any MOVE.
        SystemClock.sleep(200);
        onUi("held",()->{
            if(!(Boolean)get(get(get(activity,"overlay"),"padTouch"),"signalled"))return false;
            if((Boolean)call(get(activity,"pointer"),"isHeld"))
                throw new IllegalStateException("Long press sent LEFT before moving");
            output.putBoolean("holdFeedback",true);
            render("hold",root);
            View surface=(View)get(activity,"chrome");
            float u=activity.getResources().getDisplayMetrics().density;
            float x=point[0]+16.25f*u,y=point[1]-8.25f*u;
            int elapsed=(int)(SystemClock.uptimeMillis()-start[0]);
            touch(surface,start[0],elapsed,MotionEvent.ACTION_MOVE,0,x,y);
            touch(surface,start[0],elapsed+1,MotionEvent.ACTION_UP,0,x,y);
            pointerAt(1064,556);
            return true;
        });
    }

    private static boolean rotationEntry(View view) {
        return target(view,"展开工具栏")!=null || target(view,"画面")!=null || target(view,"旋转")!=null;
    }

    private void openTools() throws Exception {
        boolean[] folded={false};
        onUi("toolHandle",()->{
            folded[0]=target(root,"展开工具栏")!=null;
            return activity.hasWindowFocus() && rotationEntry(root);
        });
        if(folded[0])railTap("展开工具栏",false);
        onUi("toolReady",()->target(root,"画面")!=null || target(root,"旋转")!=null);
    }

    private static View target(View view,String name) {
        if (view==null || !view.isShown())return null;
        if (view.isClickable() && view.isEnabled() && (name.contentEquals(String.valueOf(view.getContentDescription()))
                || (view instanceof Button && name.contentEquals(((Button)view).getText()))))
            return view;
        if (view instanceof ViewGroup) {
            ViewGroup group=(ViewGroup)view;
            for(int n=0;n<group.getChildCount();n++){
                View button=target(group.getChildAt(n),name);
                if(button!=null)return button;
            }
        }
        return null;
    }

    // The current desktop opens the computer keyboard through the input
    // rail. Scroll a cap fully into view, then hit it through root dispatch.
    // Never invoke a key listener, a network method or a real IME directly.
    private void railTap(String name,boolean cap) throws Exception {
        Rect previous=new Rect();
        onUi("tap-"+name,()->{
            View button=null;
            if(cap) {
                ViewGroup board=(ViewGroup)get(get(dock,"computer"),"board");
                for(int i=0;i<board.getChildCount();i++) {
                    View child=board.getChildAt(i);
                    if(name.equals(get(child,"token"))) {button=child;break;}
                }
            } else button=target(root,name);
            output.putString("check","target="+(button!=null)+" focus="+activity.hasWindowFocus());
            if(button==null||!button.isShown()||!button.isClickable()||!button.isEnabled()||
                    !activity.hasWindowFocus()||button.getWidth()==0||button.getHeight()==0)return false;
            if((cap||name.equals("收起键盘")||name.equals("弹出键盘")||name.equals("收起功能栏")||
                    name.equals("展开功能栏")||name.equals("设置")||name.equals("旋转本机画面"))
                    &&(button.getWidth()<getDp(44)-1||button.getHeight()<getDp(44)-1))
                throw new IllegalStateException("Small "+name);
            Rect area=new Rect();
            if(!button.getGlobalVisibleRect(area)||area.width()<button.getWidth()-1||area.height()<button.getHeight()-1) {
                output.putString("geometry",area.toShortString()+" button "+button.getWidth()+"x"+button.getHeight());
                button.requestRectangleOnScreen(new Rect(0,0,button.getWidth(),button.getHeight()),true);
                return false;
            }
            // IME and panel insets can still be animating while a control is
            // attached and clickable. Wait for the target, never repeat a tap.
            if(!cap&&!previous.equals(area)) { previous.set(area);return false; }
            output.putString("geometry",name+" "+area.toShortString()+" root "+root.getWidth()+"x"+root.getHeight());
            int[] offset=new int[2];
            root.getLocationInWindow(offset);
            float x=area.exactCenterX()-offset[0],y=area.exactCenterY()-offset[1];
            long t=SystemClock.uptimeMillis();
            touch(root,t,0,MotionEvent.ACTION_DOWN,0,x,y);
            touch(root,t,40,MotionEvent.ACTION_UP,0,x,y);
            return true;
        });
        SystemClock.sleep(name.equals("画面")||name.equals("设置")||name.equals("展开工具栏")?300:125);
    }

    private int visualStep;
    private Object beforeDismiss;
    private int keyboardContentHeight;
    private void assertTool(String label,String icon,String badge) throws Exception {
        onUi("tool-"+(++visualStep)+"-"+label,()->{
            View tool=target(root,label);
            output.putString("check","found="+(tool!=null)+" physical="+get(dock,"physical")+
                    " live="+get(dock,"composing")+" parked="+get(dock,"parked")+
                    " changed="+(beforeDismiss!=null&&beforeDismiss!=get(get(activity,"toolbarScroll"),"tablet"))+
                    " h="+keyboardContentHeight);
            if(tool==null || tool.getWidth()==0 || tool.isLayoutRequested())return false;
            android.widget.ImageView image=(android.widget.ImageView)get(tool,"face");
            android.widget.ImageView mark=(android.widget.ImageView)get(tool,"corner");
            int art=(int)get(tool,"art"),extra=(int)get(tool,"badge");
            if(image.getDrawable()==null||!image.isShown()||
                    !icon.equals(tool.getResources().getResourceEntryName(art))||
                    (badge==null?(extra!=0||mark.isShown()):
                            (!mark.isShown()||mark.getDrawable()==null||
                             !badge.equals(tool.getResources().getResourceEntryName(extra)))))
                throw new IllegalStateException("Wrong rail artwork");
            return true;
        });
    }

    private void foldAndReopen() throws Exception {
        assertTool("收起键盘","handy77_keyboard_hide",null);
        railTap("收起键盘",false);
        assertTool("弹出键盘","handy77_keyboard","handy77_badge_show");
        onUi("parked",()->!(Boolean)call(dock,"typing") && !((View)get(dock,"computer")).isShown());
        railTap("收起功能栏",false);
        assertTool("展开功能栏","handy77_expand_right",null);
        onUi("hiddenTools",()->target(root,"弹出键盘")==null&&target(root,"语音输入")==null);
        railTap("展开功能栏",false);
        assertTool("弹出键盘","handy77_keyboard","handy77_badge_show");
        railTap("弹出键盘",false);
        assertTool("收起键盘","handy77_keyboard_hide",null);
        onUi("liveAgain",()->(Boolean)call(dock,"typing")&&((View)get(dock,"ime")).isFocused()&&
                !((View)get(dock,"computer")).isShown());
        onUi("systemKeyboardAgain",()->{
            if(!root.getRootWindowInsets().isVisible(WindowInsets.Type.ime()))return false;
            beforeDismiss=get(get(activity,"toolbarScroll"),"tablet");
            keyboardContentHeight=Math.round((root.getHeight()-root.getPaddingTop()-root.getPaddingBottom())/
                    root.getResources().getDisplayMetrics().density);
            return beforeDismiss!=null;
        });
        railTap("收起键盘",false);
        assertTool("弹出键盘","handy77_keyboard","handy77_badge_show");
        onUi("systemKeyboardClosed",()->{
            if(root.getRootWindowInsets().isVisible(WindowInsets.Type.ime()))return false;
            if(beforeDismiss!=get(get(activity,"toolbarScroll"),"tablet"))
                throw new IllegalStateException("Keyboard dismissal replaced the active rail");
            return target(root,"弹出键盘")!=null&&!((Boolean)call(dock,"typing"));
        });
        output.putBoolean("keyboardRoundTrip",true);
    }

    private void typingGestures(boolean physical,boolean allow) throws Exception {
        String tag=(physical?"board":"ime")+(allow?"Allowed":"Blocked");
        onUi(tag+"Preference",()->{
            android.content.SharedPreferences prefs=activity.getSharedPreferences("handy_appearance_v2",0);
            if(!prefs.edit().putBoolean("touch_while_typing",allow).commit())throw new IllegalStateException("Setting");
            return true;
        });
        SystemClock.sleep(170);
        onUi(tag+"Surface",()->{
            View desk=(View)get(activity,"desktop"),pad=(View)get(get(activity,"overlay"),"pad");
            if(!desk.isShown()||!activity.hasWindowFocus()||pad.isShown()!=allow)return false;
            View keys=(View)get(dock,"dock");
            Rect a=new Rect(),b=new Rect();
            if(!desk.getGlobalVisibleRect(a)||!keys.getGlobalVisibleRect(b))return false;
            if(Rect.intersects(a,b))throw new IllegalStateException("Keys overlap the viewport");
            int[] origin=new int[2];
            root.getLocationInWindow(origin);
            float x=a.exactCenterX()-origin[0],y=a.exactCenterY()-origin[1];
            float r=Math.min(a.width()*.09f,getDp(30)),dx=getDp(16),dy=getDp(25);
            output.putString("geometry",a.toShortString()+" / "+b.toShortString());
            if(a.height()<dy*2||a.width()<getDp(100))throw new IllegalStateException("No usable preview");
            // One tap, a hold and drag, parallel scroll, then a local pinch.
            long t=SystemClock.uptimeMillis()-1200;
            touch(root,t,0,MotionEvent.ACTION_DOWN,0,x,y);
            touch(root,t,50,MotionEvent.ACTION_UP,0,x,y);
            t+=180;
            touch(root,t,0,MotionEvent.ACTION_DOWN,0,x,y);
            touch(root,t,290,MotionEvent.ACTION_MOVE,0,x+dx,y);
            touch(root,t,305,MotionEvent.ACTION_UP,0,x+dx,y);
            t+=400;
            touch(root,t,0,MotionEvent.ACTION_DOWN,0,x-r,y);
            touch(root,t,16,SECOND_DOWN,0,x-r,y,x+r,y);
            touch(root,t,70,MotionEvent.ACTION_MOVE,0,x-r,y+dy,x+r,y+dy);
            touch(root,t,90,SECOND_UP,0,x-r,y+dy,x+r,y+dy);
            touch(root,t,100,MotionEvent.ACTION_UP,0,x-r,y+dy);
            t+=220;
            float start=(float)call(call(desk,"viewport"),"factor");
            float end=start>3?r*.55f:r*1.7f;
            touch(root,t,0,MotionEvent.ACTION_DOWN,0,x-r,y);
            touch(root,t,15,SECOND_DOWN,0,x-r,y,x+r,y);
            touch(root,t,60,MotionEvent.ACTION_MOVE,0,x-end,y,x+end,y);
            touch(root,t,85,SECOND_UP,0,x-end,y,x+end,y);
            touch(root,t,110,MotionEvent.ACTION_UP,0,x-end,y);
            float after=(float)call(call(desk,"viewport"),"factor");
            if((Math.abs(after-start)>.01f)!=allow)
                throw new IllegalStateException("Pinch gate");
            return true;
        });
        SystemClock.sleep(280);
        onUi(tag+"StillOpen",()->{
            View input=(View)get(dock,physical?"computer":"ime");
            return input.isShown()&&(physical||input.isFocused())&&(Boolean)call(dock,"typing");
        });
    }
    private void railInput(boolean rotateScreen,String pointer,boolean stored) throws Exception {
        if(rotateScreen) {
            rotationOnly(false);
            output.remove("complete");
        }
        if(!pointer.isEmpty()) {
            if((boolean)get(activity,"directTouch")!="direct".equals(pointer)||
                    activity.getSharedPreferences("handy_appearance_v2",0).getBoolean("touch_while_typing",false)!=stored)
                throw new IllegalStateException("Pointer or controller setting");
        }
        openTools();
        railTap("输入",false);
        onUi("railIME",()->{
            View live=(View)get(dock,"ime");
            if(!live.isFocused()||!live.isShown())return false;
            ime=live.onCreateInputConnection(new EditorInfo());
            if(ime==null||!ime.setComposingText("han",1)||!ime.setComposingText("hanzi",1)
                    ||!ime.commitText("汉字",1)||!ime.finishComposingText()||!ime.commitText("A🙂",1))
                throw new IllegalStateException("Rail composition failed");
            StringBuilder block=new StringBuilder("  甲\t  🙂\n\n乙\n\n\n");
            for(int row=0;row<16;row++)block.append("丙\n\n\n\n\n\n\n\n");
            if(!ime.commitText(block.append("丁\n  ").toString(),1))throw new IllegalStateException("Block insertion");
            return true;
        });
        SystemClock.sleep(500);
        if(!pointer.isEmpty()) {
            typingGestures(false,false);
            typingGestures(false,true);
        }
        assertTool("收起键盘","handy77_keyboard_hide",null);
        railTap("打开电脑键盘",false);
        onUi("railBoard",()->{
            if(!((View)get(dock,"computer")).isShown())return false;
            if(ime.commitText("迟到",1))throw new IllegalStateException("Inactive IME still accepting input");
            return true;
        });
        SystemClock.sleep(500);
        boolean mac=(Boolean)get(dock,"macPeer");
        railTap(mac?"CMD":"CTRL",true);
        railTap("C",true);
        railTap("SHIFT",true);
        railTap("取消已选修饰键",false);
        railTap(mac?"导航与数字":"数字与菜单",false);
        railTap("NUM7",true);
        railTap("NUMENTER",true);
        if(mac)railTap("RCTRL",true);
        railTap("主键盘",false);
        if(!mac)railTap("RCTRL",true);
        railTap("A",true);
        if(!pointer.isEmpty()) {
            typingGestures(true,false);
            typingGestures(true,true);
            output.putString("typingPointer",pointer);
        }
        foldAndReopen();
        SystemClock.sleep(500);
        output.putString("surface","side-rail");
        output.putBoolean("macKeyboard",mac);
        output.putBoolean("complete",true);
    }

    // Hit the visible rail through the root dispatch path, not an internal
    // rotation callback. This also catches an overlay covering the icon.
    void rotationOnly(boolean only) throws Exception {
        onUi("railReady",()->{
            Object session=get(activity,"session");
            root=(View)get(activity,"root");
            return session!=null && (Boolean)get(session,"firstRendered") && (only || (Boolean)get(session,"controlsEnabled"))
                    && activity.hasWindowFocus() && rotationEntry(root);
        });
        final Object original=get(activity,"session");
        final Object link=get(original,"connection");
        final boolean initial=root.getWidth()>root.getHeight();
        for(int n=0;n<2;n++){
            boolean target=n==0?!initial:initial;
            openTools();
            boolean[] legacy={false};
            onUi("rotationEntry"+n,()->{
                legacy[0]=target(root,"旋转")!=null;
                return activity.hasWindowFocus() && rotationEntry(root);
            });
            if(legacy[0])railTap("旋转",false);
            else {
                // The shared V2 rail deliberately does not add a fifth action.
                // Exercise the same visible menu path as a phone or tablet user.
                railTap("画面",false);
                railTap("设置",false);
                railTap("旋转本机画面",false);
            }
            onUi("verifyRotation"+n,()->{
                if(get(activity,"session")!=original || get(original,"connection")!=link)
                    throw new IllegalStateException("Session replaced");
                if ((Boolean)get(activity,"displayOnly")!=only || (Boolean)get(original,"controlsEnabled")==only)
                    throw new IllegalStateException("Unexpected role");
                boolean wide=activity.getResources().getConfiguration().orientation==
                        android.content.res.Configuration.ORIENTATION_LANDSCAPE;
                return wide==target && (root.getWidth()>root.getHeight())==target &&
                        activity.hasWindowFocus() && rotationEntry(root);
            });
            SystemClock.sleep(350);
        }
        output.putBoolean("rotation",true);
        output.putBoolean("readonly",only);
        output.putBoolean("complete",true);
    }

    private void rotate(boolean toWide, Object originalSession) throws Exception {
        String stage=toWide?"landscape":"portrait";
        onUi(stage+"Click",()->activity.hasWindowFocus()&&toolbarAction("旋转"));
        onUi(stage+"Frame",()-> {
            if(get(activity,"session")!=originalSession)throw new IllegalStateException("Reconnected");
            View bar=(View)get(activity,"toolbarScroll");
            boolean wide=activity.getResources().getConfiguration().orientation==
                    android.content.res.Configuration.ORIENTATION_LANDSCAPE;
            if(!activity.hasWindowFocus()||!bar.isShown()||wide!=toWide||toWide!=(root.getWidth()>root.getHeight()))
                return false;
            if(!(Boolean)get(originalSession,"controlsEnabled")||!clickable(find(bar,"返回")))return false;
            return toWide==clickable(find(root,"全屏"));
        });
        SystemClock.sleep(520);
        onUi(stage+"Controls",()->{
            Object overlay=get(activity,"overlay"),plan=get(overlay,"portrait");
            View deck=(View)get(overlay,"portraitDeck"),keys=(View)get(panel,"portraitKeys");
            int rows=(int)get(panel,"portraitRows");
            View media=(View)get(activity,"mediaViewport"),desk=(View)get(activity,"desktop");
            View chrome=(View)get(activity,"chrome");
            // The test scene is 16:9. Small split windows can legitimately keep the single surface.
            boolean spare=chrome.getWidth()>=getDp(280) &&
                    chrome.getHeight()-getDp(48)-Math.ceil(chrome.getWidth()*9./16)>=getDp(260);
            if(toWide||plan==null) {
                if(!toWide&&spare)return false;
                if(plan!=null||rows!=0||deck.isShown()||keys!=null&&keys.isShown())return false;
                if(!toWide)output.putInt("portraitRows",0);
                return true;
            }
            View pad=(View)get(overlay,"pad"),stats=(View)get(overlay,"stats");
            View input=(View)get(dock,"dock");
            if(!deck.isShown()||!pad.isShown()||!input.isShown()||keys==null||!keys.isShown())return false;
            if(rows<1||rows>2||desk.getHeight()!=media.getHeight()
                    ||pad.getTop()!=media.getTop()-chrome.getTop()
                    ||stats.getTop()!=pad.getTop()+desk.getHeight()||deck.getTop()!=stats.getTop()
                    ||pad.getBottom()!=keys.getTop()||keys.getBottom()>input.getTop())return false;
            ViewGroup buttons=(ViewGroup)keys;
            for(int i=0;i<rows;i++) {
                ViewGroup bar=(ViewGroup)buttons.getChildAt(i);
                if(bar.getChildCount()!=3)return false;
                for(int j=0;j<3;j++){
                    Button action=(Button)bar.getChildAt(j);
                    if(!clickable(action)||action.getHeight()<getDp(44))return false;
                }
            }
            if (!clickable(find(input,"虚拟键盘"))||!clickable(find(input,"批量输出"))
                    ||!clickable(find(input,"语音输入")))return false;
            render("portrait",root);
            output.putInt("portraitRows",rows);
            return true;
        });
    }

    // Observe synthetic surfaces by generation, never by recognizing their contents.
    // Do not ACK or force a drawing pass. The host waits for the production ACK.
    void macCovers(boolean only) throws Exception {
        Object[] identity={null};
        if(!only)onUi("waitingForInput",()->{
            Object s=get(activity,"session");
            if(s==null || !(boolean)get(s,"firstRendered"))return false;
            if((boolean)get(s,"controlsEnabled") || ((View)get(activity,"chrome")).isShown()
                    || !((View)get(activity,"connectionScreen")).isShown())
                throw new IllegalStateException("Input toolbar appeared too early");
            output.putBoolean("heldForInput",true);
            return true;
        });
        for(int index=1;index<=9;index++) {
            final int seq=index;
            if(seq>1)onUi("retire"+seq,()->{
                Object s=get(activity,"session");
                if(s!=identity[0])throw new IllegalStateException("Desktop changed");
                if(!(boolean)get(s,"awaitingPicture")||(long)get(s,"latestBitmapSequence")!=-1)return false;
                return get(get(activity,"desktop"),"desktop")==null &&
                       !(boolean)get(s,"controlsEnabled") && get(s,"still")==null;
            });
            onUi("surface"+seq,()->{
                Object s=get(activity,"session");
                if(s==null||!activity.hasWindowFocus())return false;
                if(identity[0]==null)identity[0]=s;
                if(s!=identity[0]||(boolean)get(s,"closed"))throw new IllegalStateException("Different session");
                if((long)get(s,"latestBitmapSequence")!=seq || !(boolean)get(s,"firstRendered")
                        || (boolean)get(s,"awaitingPicture"))return false;
                boolean enabled=(boolean)get(s,"controlsEnabled");
                if(only && enabled)throw new IllegalStateException("Unexpected input");
                android.graphics.Bitmap image=(android.graphics.Bitmap)get(get(activity,"desktop"),"desktop");
                return (only||enabled) && image!=null && !image.isRecycled()
                        && image.getWidth()==(seq==9?1280:960) && image.getHeight()==(seq==9?720:540)
                        && ((View)get(activity,"chrome")).isShown();
            });
        }
        output.putInt("surfaces",9);
        output.putInt("retired",8);
        output.putBoolean("readOnly",only);
    }

    // Only the isolated, re-signed test app uses this fixture. Observe natural
    // Android draws. Never force redraws, request screenshots or send an ACK.
    @SuppressWarnings("unchecked")
    void scroll(String pattern,int limit,long expected) throws Exception {
        onUi("scrollReady",()->{
            Object s=get(activity,"session");
            return s!=null && activity.hasWindowFocus() && (boolean)get(s,"firstRendered")
                    && (boolean)get(s,"controlsEnabled");
        });
        Object session=get(activity,"session"),link=get(session,"connection"),view=get(activity,"desktop");
        if((int)get(get(session,"picture"),"refresh")!=limit)throw new IllegalStateException("Profile");
        View surface=(View)get(activity,"chrome");
        float density=activity.getResources().getDisplayMetrics().density;
        float x=surface.getWidth()*.42f, b=x+45*density, y=surface.getHeight()*.29f;
        boolean first=pattern.equals("first"),slow=pattern.equals("slow"),reverse=pattern.equals("reverse");
        if(!first&&!slow&&!reverse&&!pattern.equals("fast"))throw new IllegalArgumentException();
        final int moves=first?1:slow?14:39;
        final long[] stamp=new long[5]; // gesture start, last move, marker paint, exact text, down time
        final java.util.List<Runnable> after=(java.util.List<Runnable>)get(view,"drawComplete");
        class Observe implements Runnable {
            boolean failed;
            final int[] pixels=new int[512*96];
            @Override public void run() {
                long now=System.nanoTime();
                try {
                    android.graphics.Bitmap image=(android.graphics.Bitmap)get(view,"desktop");
                    if(image!=null&&!image.isRecycled()&&image.getWidth()==1920&&image.getHeight()==1080) {
                        int serial=0;
                        for(int i=0;i<8;i++)if(android.graphics.Color.red(image.getPixel(48+i*32,16))>127)serial|=1<<i;
                        if(serial>0&&serial<=moves&&stamp[2]==0)stamp[2]=now;
                        if(stamp[1]!=0&&serial==moves&&stamp[3]==0) {
                            image.getPixels(pixels,0,512,96,96,512,96);
                            int sum=1;
                            for(int pixel:pixels)sum=31*sum+(pixel&0xffffff);
                            if((sum&0xffffffffL)==expected)stamp[3]=now;
                        }
                    }
                    if(stamp[3]==0)after.add(this);
                } catch(Exception failure){failed=true;}
            }
        }
        Observe observer=new Observe();
        SystemClock.sleep(1800);
        onUi("scrollDown",()->{
            after.add(observer);
            stamp[4]=SystemClock.uptimeMillis();
            touch(surface,stamp[4],0,MotionEvent.ACTION_DOWN,0,x,y);
            touch(surface,stamp[4],1,SECOND_DOWN,0,x,y,b,y);
            return true;
        });
        long begin=SystemClock.uptimeMillis();
        for(int n=0;n<moves;n++) {
            long wait=begin+n*(slow?85:17)-SystemClock.uptimeMillis();
            if(wait>0)SystemClock.sleep(wait);
            final int step=n;
            float dy=first?24:slow?14+n*5:12+3*(reverse&&n>19?38-n:n);
            float current=y+(dy+(first?.125f:0))*density;
            onUi("scrollMove",()->{
                // Deterministic motion timestamps. Measure draw and stop times
                // against the actual monotonic clock, including UI scheduling.
                int dt=2+step*(slow?85:17);
                if(step==0)stamp[0]=System.nanoTime();
                if(step==moves-1)stamp[1]=System.nanoTime();
                touch(surface,stamp[4],dt,MotionEvent.ACTION_MOVE,0,x,current,b,current);
                if(step==moves-1) {
                    touch(surface,stamp[4],dt+1,SECOND_UP,0,x,current,b,current);
                    touch(surface,stamp[4],dt+2,MotionEvent.ACTION_UP,0,x,current);
                }
                return true;
            });
        }
        SystemClock.sleep(3200);
        onUi("scrollComplete",()->{
            after.remove(observer);
            if(observer.failed||session!=get(activity,"session")||!(boolean)get(session,"controlsEnabled"))
                throw new IllegalStateException("Lost scroll owner");
            long[] times=(long[])get(link,"presentedNs");
            StringBuilder data=new StringBuilder();
            synchronized(times) {
                for(long t:times)if(t>=stamp[0]){
                    if(data.length()>0)data.append(',');
                    data.append((t-stamp[0])/1000);
                }
            }
            output.putString("scrollUs",data.toString());
            output.putLong("gestureUs",(stamp[1]-stamp[0])/1000);
            output.putLong("firstUs",stamp[2]==0?-1:(stamp[2]-stamp[0])/1000);
            output.putLong("sharpUs",stamp[3]==0?-1:(stamp[3]-stamp[1])/1000);
            output.putBoolean("complete",true);
            return true;
        });
    }

    void run(boolean rotateScreen,boolean pcPeer,String pointer,boolean stored) throws Exception {
        onUi("ready",()->{
            Object session=get(activity,"session");
            if(session==null||!activity.hasWindowFocus()||!(Boolean)get(session,"controlsEnabled"))return false;
            if(!(Boolean)call(get(session,"connection"),pcPeer?"isInputChannelReady":"canSync"))
                throw new IllegalStateException("ALPN");
            panel=get(activity,"panel");dock=get(panel,"dock");
            root=(View)get(activity,"root");
            return root.isShown()&&root.getWidth()>0;
        });
        SystemClock.sleep(450);
        boolean wide=activity.getResources().getConfiguration().orientation==
                android.content.res.Configuration.ORIENTATION_LANDSCAPE;
        // Phones start in landscape. Tablets follow the user's orientation.
        if(!wide&&activity.getResources().getConfiguration().smallestScreenWidthDp<600)
            throw new IllegalStateException("Phone desktop did not open in landscape");
        boolean[] modern={false};
        onUi("desktopSurface",()->{
            modern[0]=!((View)get(activity,"toolbarScroll")).isShown() && rotationEntry(root);
            return modern[0] || ((View)get(activity,"toolbarScroll")).isShown();
        });
        if(modern[0]) {
            railInput(rotateScreen,pointer,stored);
            return;
        }
        if(pcPeer)throw new IllegalStateException("Missing PC input rail");
        // Preserve the original toolbar, clipboard and editor battery for
        // builds exposing the legacy UI. The side rail has a separate receipt.
        if(rotateScreen) {
            Object session=get(activity,"session");
            rotate(!wide,session);
            rotate(wide,session);
            output.putBoolean("rotation",true);
        }
        if(wide) {
            click("focusDesktop","全屏");
            onUi("focusTools",()->{
                View bar=(View)get(activity,"toolbarScroll");
                View card=(View)get(get(activity,"overlay"),"stats");
                View tools=(View)get(panel,"root");
                Button edge=find(root,"工具"),entry=find(root,"展开输入菜单");
                if(bar.isShown()||card.isShown()||tools.isShown()||!clickable(edge)||!clickable(entry)
                        ||edge.getHeight()<getDp(44))return false;
                if(((View)get(activity,"mediaViewport")).getTop()!=((View)get(activity,"chrome")).getTop())return false;
                render("focus",root);
                output.putBoolean("focusDesktop",true);
                return true;
            });
            click("restoreTools","工具");
            SystemClock.sleep(480);
            onUi("restoredFocus",activity::hasWindowFocus);
        }
        onUi("groupedTools",()->{
            View bar=(View)get(activity,"toolbarScroll");
            View desk=(View)get(activity,"desktop"), pad=(View)get(get(activity,"overlay"),"pad");
            int[] barAt=new int[2],screenAt=new int[2],padAt=new int[2];
            bar.getLocationInWindow(barAt);desk.getLocationInWindow(screenAt);pad.getLocationInWindow(padAt);
            if(screenAt[1]<barAt[1]+bar.getHeight()||padAt[1]!=screenAt[1]||pad.getHeight()!=desk.getHeight())
                throw new IllegalStateException("Toolbar covers the desktop or offsets the gesture plane");
            boolean compact=wide&&activity.getResources().getConfiguration().fontScale<=1.25f;
            int expectedHeight=getDp(compact?40:48);
            Button entry=find(root,"展开输入菜单");
            if(bar.getHeight()!=expectedHeight || ((View)get(panel,"expand")).getHeight()!=expectedHeight ||
                    ((View)get(bar,"focus")).getHeight()!=expectedHeight)
                throw new IllegalStateException("Session buttons must share a compact toolbar baseline");
            if(!clickable(entry)||entry.getWidth()<getDp(44)||entry.getHeight()<getDp(44)
                    ||compact&&entry.getWidth()>getDp(50))throw new IllegalStateException("Oversized input launcher");
            if(compact&&find(bar,"文件")!=null)throw new IllegalStateException("Files should be under More");
            output.putInt("toolbarPx",bar.getHeight());
            output.putInt("launcherPx",entry.getWidth());
            if(wide&&root.getWidth()>=getDp(460)) {
                View meter=(View)get(get(activity,"overlay"),"stats");
                Rect r=new Rect();
                if(!meter.getGlobalVisibleRect(r)||r.width()!=meter.getWidth()||r.bottom>screenAt[1])
                    throw new IllegalStateException("Meter should fit inside wide toolbar");
            }
            if(!clickable(find(bar,"更多")) || find(bar,"连接状态")!=null || find(bar,"显示＋控制")!=null)
                throw new IllegalStateException("Secondary actions must stay grouped, including on a wide screen");
            if(!wide && !rotateScreen) return true;
            render("tools",root);
            return true;
        });
        click("shortcutTray","展开快捷键和组合操作");
        onUi("quickKeys",()->{
            for(String key:new String[]{"常用","按键","组合","停止","复制\nCtrl+C","显示桌面\nWin+D"})
                if(!clickable(find(root,key)))return false;
            if(find(root,"编辑配置")!=null||find(root,"F1")!=null)
                throw new IllegalStateException("Shortcut groups overlap");
            if(root.getWidth()>=600*root.getResources().getDisplayMetrics().density) {
                int width=find(root,"复制\nCtrl+C").getWidth();
                for(String key:new String[]{"复制\nCtrl+C","显示桌面\nWin+D","批量输出"}) {
                    ViewGroup strip=(ViewGroup)find(root,key).getParent();
                    if(strip.getChildCount()!=3)continue;
                    for(int i=0;i<3;i++)
                        if(Math.abs(strip.getChildAt(i).getWidth()-width)>1)
                            throw new IllegalStateException("Common shortcuts must align across rows");
                }
            }
            if(find(root,"停止").getLineCount()!=1)throw new IllegalStateException("Stop label wrapped");
            View tray=(View)get(panel,"tray");
            if(wide&&activity.getResources().getConfiguration().fontScale<=1.25f&&
                    (tray.getWidth()>getDp(348)||tray.getHeight()>getDp(202)))
                throw new IllegalStateException("Shortcut tray still obscures the preview");
            if(clickable(find(root,"展开输入菜单")))throw new IllegalStateException("Overlapping control layers");
            output.putInt("trayWidthPx",tray.getWidth());
            output.putInt("trayHeightPx",tray.getHeight());
            render("shortcuts",root);
            return true;
        });
        click("navigateKeys","按键");
        onUi("keyboardKeys",()->{
            if(!clickable(find(root,"控制 Ctrl"))||find(root,"F12")==null||find(root,"编辑配置")!=null)return false;
            View desk=(View)get(activity,"desktop");
            if(wide&&desk.getHeight()>=getDp(222)&&activity.getResources().getConfiguration().fontScale<=1.25f) {
                View last=find(root,"F12");
                Rect r=new Rect();
                if(!last.getGlobalVisibleRect(r)||r.width()!=last.getWidth()||r.height()!=last.getHeight())
                    throw new IllegalStateException("Bottom function row must be completely visible");
                if(last.getHeight()<getDp(32))throw new IllegalStateException("Function keys too small");
                if(((android.widget.ScrollView)get(panel,"viewport")).canScrollVertically(1))
                    throw new IllegalStateException("Unexpected clipped key row");
            }
            render("keys",root);
            return true;
        });
        click("macroKeys","组合");
        onUi("macroGroup",()->{
            if(!clickable(find(root,"编辑收藏"))||!clickable(find(root,"编辑配置"))||find(root,"控制 Ctrl")!=null)return false;
            render("combos",root);
            return true;
        });
        click("closeShortcuts","收起快捷键");
        output.putBoolean("shortcuts",true);
        onUi("toolbar",()->{
            View tools=(View)get(activity,"toolbarScroll");
            Rect bounds=new Rect();
            for(String label:new String[]{"返回","鼠标","画面","文件","旋转","连接状态","更多"}) {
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
        onUi("pinch",()->{
            View pad=(View)get(get(activity,"overlay"),"pad");
            if(!pad.isShown()||pad.getWidth()<root.getWidth()*.8)return false;
            zoomGestures((View)get(activity,"chrome"));
            return true;
        });
        onUi("displaySettings",()->toolbarAction("画面"));
        onUi("resetZoom",()->chooseOption("重置本机画面缩放"));
        onUi("mouse",()->{
            if(!activity.hasWindowFocus())return false;
            verifyCrop(1,0);pointerAt(1032,572);
            output.putBoolean("resetZoom",true);
            mouseGestures((View)get(activity,"chrome"));
            return true;
        });
        timedHold();
        SystemClock.sleep(175);
        onUi("snapshotDesktop",()->{render("desktop",root);return true;});
        onUi("browseSettings",()->toolbarAction("画面"));
        onUi("browseOnly",()->chooseOption("浏览画面"));
        onUi("disable",()->{
            if(!activity.hasWindowFocus())return false;
            if(((View)get(get(activity,"overlay"),"pad")).isShown())throw new IllegalStateException("Mode not off");
            return toolbarAction("画面");
        });
        onUi("resumeMouse",()->chooseOption("退出浏览"));
        onUi("resumeMouseFocus",activity::hasWindowFocus);
        click("launch","展开输入菜单");
        onUi("menu",()->{
            int last=-1;
            for(String label:new String[]{"虚拟键盘","批量输出","语音输入"}) {
                Button b=find(root,label);
                if(!clickable(b)||b.getLeft()<=last)return false;
                last=b.getLeft();
            }
            View menu=(View)get(dock,"menu");
            if(wide&&activity.getResources().getConfiguration().fontScale<=1.25f&&menu.getWidth()>getDp(344))
                throw new IllegalStateException("Input menu obscures the desktop");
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
            // Compare with window height in the same coordinate system. A tablet
            // can center a landscape window below the physical display origin.
            keys.getLocationInWindow(where);
            int height=activity.getWindowManager().getCurrentWindowMetrics().getBounds().height();
            int inset=live.getRootWindowInsets().getInsets(WindowInsets.Type.ime()).bottom;
            int gap=height-inset-where[1]-keys.getHeight();
            output.putInt("imeGap",gap);
            output.putInt("keyTop",where[1]);
            output.putInt("winH",height);
            output.putInt("insetPx",inset);
            output.putInt("keyHeight",keys.getHeight());
            if(gap<0||where[1]<4)throw new IllegalStateException("Keyboard overlap");
            int top=where[1],left=where[0];
            View desk=(View)get(activity,"desktop");
            desk.getLocationInWindow(where);
            if(where[1]+desk.getHeight()>top && where[0]+desk.getWidth()>left)
                throw new IllegalStateException("Covered desktop");
            output.putInt("previewPx",desk.getHeight());
            output.putInt("previewWidthPx",desk.getWidth());
            output.putBoolean("sideKeys",(Boolean)get(dock,"side"));
            if(desk.getHeight()<getDp(30)||desk.getWidth()<getDp(100))
                throw new IllegalStateException("Empty preview");
            if(wide&&(!clickable(find(root,"看全图"))||
                    ((View)get(activity,"videoLayer")).getScaleX()<1.5f))
                throw new IllegalStateException("Auto reading not active");
            ime=live.onCreateInputConnection(new EditorInfo());
            if(ime==null||!ime.setComposingText("han",1)||!ime.setComposingText("hanzi",1))
                throw new IllegalStateException("Cannot compose");
            if(wide&&activity.getResources().getConfiguration().fontScale<=1.25f) {
                ViewGroup caps=(ViewGroup)get(dock,"quick");
                Rect visible=new Rect();
                for(int i=0;i<caps.getChildCount();i++) {
                    View b=caps.getChildAt(i);
                    if(b.getGlobalVisibleRect(visible)&&visible.width()!=b.getWidth())
                        throw new IllegalStateException("Partially visible IME key");
                }
            }
            render("keyboard",root);
            return true;
        });
        if(!wide)click("magnify","看光标");
        onUi("reading",()->{
            View scene=(View)get(activity,"videoLayer");
            float scale=scene.getScaleX();
            if(scale<1.5f || Math.abs(scene.getScaleY()-scale)>.01f)return false;
            Object reading=get(get(activity,"desktop"),"reading");
            if(reading==null || Math.abs((Float)call(reading,"factor")-scale)>.01f)
                throw new IllegalStateException("PNG scale");
            output.putInt("zoomPercent",Math.round(scale*100));
            render("reading",root);
            return true;
        });
        click("uncrop","看全图");
        if(wide) {
            click("magnifyAgain","看光标");
            click("uncropAgain","看全图");
        }
        SystemClock.sleep(220);
        onUi("commit",()->{
            if(((View)get(activity,"videoLayer")).getScaleX()!=1f||
                    get(get(activity,"desktop"),"reading")!=null)
                throw new IllegalStateException("Stuck in zoom");
            for(String name:new String[]{"放大编辑，打开批量输出","复制","远端粘贴","收起虚拟键盘"}) {
                Button b=find(root,name);
                Rect visible=new Rect();
                if(!clickable(b)||!b.getGlobalVisibleRect(visible)||visible.width()!=b.getWidth()
                        ||visible.height()!=b.getHeight())throw new IllegalStateException("Clipped shortcut");
            }
            if(find(root,"切换窗口 Alt+Tab")==null||find(root,"显示桌面 Win+D")==null)
                throw new IllegalStateException("Receiver-specific editing keys missing");
            if(!ime.commitText("汉字",1)||!ime.finishComposingText()||!ime.commitText("A🙂",1))
                throw new IllegalStateException("Cannot commit");
            return true;
        });
        onUi("newTarget",()->{
            View pad=(View)get(get(activity,"overlay"),"pad");
            if(!pad.isShown()||!ime.setComposingText("old",1))return false;
            long t=SystemClock.uptimeMillis()-80;
            touch(pad,t,0,MotionEvent.ACTION_DOWN,0,115,125);
            touch(pad,t,30,MotionEvent.ACTION_UP,0,115,125);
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
        click("remotePaste","远端粘贴");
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
            // Floating editors can have a different window origin from the activity.
            android.view.WindowMetrics metrics=activity.getWindowManager().getCurrentWindowMetrics();
            int keyboardTop=metrics.getBounds().bottom-metrics.getWindowInsets().getInsets(WindowInsets.Type.ime()).bottom;
            int visibleHeight=((View)get(entry,"editor")).getHeight();
            output.putInt("draftHeight",visibleHeight);
            if(keyboardTop<where[1]+entry.getHeight()||visibleHeight<30)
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
            return true;
        });
        // Wait for the previous batch editor's IME to finish dismissing.
        // A keyboard still sliding away is not the new speech editor's IME.
        SystemClock.sleep(480);
        onUi("speechEntryReady",()->{
            Object voice=get(panel,"voice");
            View sheet=(View)call(voice,"view");
            EditText editor=(EditText)get(voice,"draft");
            if(!sheet.hasWindowFocus()||editor.getRootWindowInsets().isVisible(WindowInsets.Type.ime()))
                return false;
            render("speech",sheet);
            long now=SystemClock.uptimeMillis()-52;
            touch(editor,now,0,MotionEvent.ACTION_DOWN,0,editor.getWidth()*.5f,getDp(14));
            touch(editor,now,45,MotionEvent.ACTION_UP,0,editor.getWidth()*.5f,getDp(14));
            return true;
        });
        onUi("speechIme",()->{
            EditText editor=(EditText)get(get(panel,"voice"),"draft");
            return editor.hasFocus()&&editor.getRootWindowInsets().isVisible(WindowInsets.Type.ime());
        });
        SystemClock.sleep(550);
        onUi("speechType",()->{
            Object voice=get(panel,"voice");
            EditText editor=(EditText)get(voice,"draft");
            if(!editor.hasFocus()||!editor.getRootWindowInsets().isVisible(WindowInsets.Type.ime()))return false;
            editor.setSelection(editor.length());
            InputConnection connection=editor.onCreateInputConnection(new EditorInfo());
            if(connection==null||!connection.commitText("追加",1))throw new IllegalStateException("Speech keyboard");
            return true;
        });
        SystemClock.sleep(200);
        onUi("speechApply",()->{
            Object voice=get(panel,"voice");
            View sheet=(View)call(voice,"view");
            EditText editor=(EditText)get(voice,"draft");
            WindowInsets insets=editor.getRootWindowInsets();
            android.view.WindowMetrics metrics=activity.getWindowManager().getCurrentWindowMetrics();
            int bottom=metrics.getWindowInsets().getInsets(WindowInsets.Type.ime()).bottom;
            if(!insets.isVisible(WindowInsets.Type.ime())||sheet.isLayoutRequested()||bottom==0) {
                output.putString("stage","speechApply-state-"+insets.isVisible(WindowInsets.Type.ime())
                        +"-pending"+sheet.isLayoutRequested()+"-keyboard"+bottom+"-draft"+editor.getHeight());
                return false;
            }
            int limit=metrics.getBounds().bottom-bottom;
            int[] where=new int[2];

            for(View item:new View[]{editor, find(sheet,"关闭"),find(sheet,"应用到草稿")}) {
                item.getLocationOnScreen(where);
                Rect bounds=new Rect();
                if(!item.isShown() || !item.getGlobalVisibleRect(bounds)||item.getHeight()<getDp(28)
                        ||bounds.height()!=item.getHeight() || where[1]+item.getHeight()>limit) {
                    output.putString("stage","speechApply-"+(item==editor?"draft":"action")+"-height"+item.getHeight()
                            +"-visible"+bounds.height()+"-y"+where[1]+"-limit"+limit+"-scroll"+sheet.getScrollY());
                    return false;
                }
            }
            render("speechIme",sheet);
            output.putInt("voiceHeight",editor.getHeight());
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
