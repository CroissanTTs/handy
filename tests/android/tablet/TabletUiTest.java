package com.limelight.control;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Application;
import android.content.ClipData;
import android.content.ClipDescription;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.net.Uri;
import android.os.PersistableBundle;
import android.view.ContextThemeWrapper;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.EditText;
import android.widget.TextView;

import com.limelight.nvstream.http.ComputerDetails;
import com.limelight.nvstream.http.PairingManager;
import com.limelight.ui.HandyUi;

import org.junit.Test;
import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;
import org.robolectric.shadows.ShadowAlertDialog;
import org.robolectric.shadows.ShadowLooper;

import java.io.File;
import java.io.FileOutputStream;
import java.math.BigInteger;
import java.security.Principal;
import java.security.PublicKey;
import java.security.cert.X509Certificate;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Set;

import static org.junit.Assert.*;

/** Synthetic controls only. No connection, service, real clipboard, input or screenshot. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk=34,application=Application.class,qualifiers="sw768dp-w1024dp-h768dp-land-mdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class TabletUiTest {
    private static void layout(View view,int w,int h) {
        for(int i=0;i<3;i++){
            // Mimic the second traversal requested by an inset listener in a
            // detached synthetic tree that has no ViewRootImpl to schedule it.
            view.forceLayout();
            view.measure(View.MeasureSpec.makeMeasureSpec(w,View.MeasureSpec.EXACTLY),
                    View.MeasureSpec.makeMeasureSpec(h,View.MeasureSpec.EXACTLY));
            view.layout(0,0,w,h);
        }
    }
    private static void render(View view,String name) throws Exception {
        MobileActionChecks.verify(view,name);
        String path=System.getProperty("handyTabletFrames");
        if(path==null)return;
        assertFalse(view.isAttachedToWindow());
        File dir=new File(path);
        if(!dir.isDirectory())assertTrue(dir.mkdirs());
        Bitmap image=Bitmap.createBitmap(view.getWidth(),view.getHeight(),Bitmap.Config.ARGB_8888);
        try(FileOutputStream out=new FileOutputStream(new File(dir,name+".png"))){
            view.draw(new Canvas(image));
            assertTrue(image.compress(Bitmap.CompressFormat.PNG,100,out));
        } finally {image.recycle();}
    }
    private static View find(View view,String name) {
        if(view.getVisibility()!=View.VISIBLE)return null;
        if(name.equals(String.valueOf(view.getContentDescription()))||
                view instanceof TextView&&name.contentEquals(((TextView)view).getText()))return view;
        if(view instanceof ViewGroup group)for(int i=0;i<group.getChildCount();i++){
            View hit=find(group.getChildAt(i),name);
            if(hit!=null)return hit;
        }
        return null;
    }
    private static View required(View view,String name) {
        View hit=find(view,name);
        assertNotNull(name,hit);
        return hit;
    }
    private static void assertLabel(TextView button) {
        Bitmap image=Bitmap.createBitmap(button.getWidth(),button.getHeight(),Bitmap.Config.ARGB_8888);
        button.draw(new Canvas(image));
        int text=button.getCurrentTextColor();
        boolean bright=(text&255)>130;
        int hits=0;
        for(int row=4;row<image.getHeight()-4;row++)for(int col=4;col<image.getWidth()-4;col++){
            int color=image.getPixel(col,row);
            if(color!=0&&((color&255)>130)==bright)hits++;
        }
        image.recycle();
        assertTrue("visible keyboard label "+button.getText(),hits>3);
        assertEquals("full keyboard label "+button.getText(),0,button.getLayout().getEllipsisCount(0));
    }
    private static void click(View view,String name) {
        View item=required(view,name);
        while(item!=null&&!item.isClickable())item=(View)item.getParent();
        assertNotNull(name,item);
        assertTrue(name,item.isEnabled()&&item.performClick());
    }
    private static void drag(View view,float x,float y,float dx,float dy) {
        for(int action:new int[]{MotionEvent.ACTION_DOWN,MotionEvent.ACTION_MOVE,MotionEvent.ACTION_UP}) {
            MotionEvent e=MotionEvent.obtain(0,action==0?0:action==1?120:60,action,
                    action==0?x:x+dx,action==0?y:y+dy,0);
            try {assertTrue(view.dispatchTouchEvent(e));} finally {e.recycle();}
        }
    }
    private static float y(View view) {
        float result=0;
        do {
            result+=view.getY();
            view=view.getParent() instanceof View parent?parent:null;
        } while(view!=null);
        return result;
    }
    private static float x(View view) {
        float result=0;
        do {
            result+=view.getX();
            view=view.getParent() instanceof View parent?parent:null;
        } while(view!=null);
        return result;
    }
    @Test public void movableGroupsKeepRemoteSurfaceAndDisconnectSeparate() throws Exception {
        Activity activity=Robolectric.buildActivity(Activity.class).create().get();
        FrameLayout host=new FrameLayout(activity);
        host.setBackgroundColor(0xff415064);
        int[] invoked={0};
        Runnable count=()->invoked[0]++;
        View desktop=new View(activity);
        desktop.setOnTouchListener((v,e)->{invoked[0]+=100;return true;});
        host.addView(desktop);
        OfficeActivity.Session.ToolState placement=new OfficeActivity.Session.ToolState();
        TabletSessionTools controls=new TabletSessionTools(activity,host,placement,count,count,count,count,count,count,count,null);
        controls.render(true,"鼠标",true);
        controls.rate("↓ 190KB/s","累计 10 KB");
        layout(host,1024,768);
        assertNull(find(host,"断开"));
        assertNull(find(host,"输入"));
        render(host,"tools-folded");
        click(host,"展开工具栏");
        layout(host,1024,768);
        render(host,"tools");
        View group=host.getChildAt(1),rail=host.getChildAt(2);
        float top=group.getY();
        drag(host,group.getX()+20,top+20,200,100);
        assertEquals("nearest top edge",top,group.getY(),1f);
        assertTrue(group.getX()>160);
        drag(host,group.getX()+group.getWidth()-20,group.getY()+20,-185,300);
        assertEquals("nearest left edge",12,group.getX(),1f);
        assertEquals(104,group.getWidth());
        assertEquals(48,group.getHeight());
        assertTrue(group.getY()>top+200);
        drag(host,group.getX()+20,group.getY()+20,660,430);
        assertEquals("nearest bottom edge",758,group.getY()+group.getHeight(),1f);
        assertTrue(group.getX()+group.getWidth()<rail.getX());
        float first=rail.getY();
        drag(host,rail.getX()+26,rail.getY()+rail.getHeight()-22,-20,-110);
        assertEquals("expanded tools stay centred",first,rail.getY(),1);
        assertEquals(384,rail.getY()+rail.getHeight()/2f,1);
        assertTrue(y(required(host,"画面"))<y(required(host,"操作方式，鼠标")));
        assertTrue(y(required(host,"操作方式，鼠标"))<y(required(host,"输入")));
        assertTrue(y(required(host,"输入"))<y(required(host,"收起工具栏")));
        assertTrue(y(required(host,"断开"))<y(rail));
        assertNull(find(rail,"旋转"));
        assertTrue(controls.show("画面",new String[]{"设置"},new Runnable[]{count},null));
        layout(host,1024,768);
        assertNull(find(host,"设置"));
        assertNotNull(find(host,"关闭面板"));
        assertNull(find(host,"旋转"));
        assertTrue(controls.dismiss());
        assertNull(find(host,"文件"));
        assertEquals(0,invoked[0]);
        click(host,"切换电脑或添加连接，当前 1 台");click(host,"输入");
        assertEquals(2,invoked[0]);
        click(host,"收起工具栏");
        layout(host,1024,768);
        assertNull(find(host,"断开"));assertNull(find(host,"输入"));
        assertNull(find(host,"旋转"));
        drag(host,rail.getX()+24,rail.getY()+26,-50,110);
        float saved=rail.getY();
        assertTrue(saved>420);
        assertNotNull(find(host,"展开工具栏"));
        assertEquals(2,invoked[0]);
        click(host,"展开工具栏");
        layout(host,1024,768);
        assertEquals(384,rail.getY()+rail.getHeight()/2f,1);
        click(host,"收起工具栏");layout(host,1024,768);
        assertEquals("folded position restored",saved,rail.getY(),1);
        click(host,"展开工具栏");
        assertTrue(controls.show("画面",new String[]{"浏览画面"},new Runnable[]{count},null));
        layout(host,1024,768);
        View selection=required(host,"浏览画面");
        assertTrue(x(selection)+selection.getWidth()<rail.getX());
        drag(host,60,80,0,0);
        org.robolectric.shadows.ShadowLooper.idleMainLooper();
        assertNull(find(host,"浏览画面"));
        assertEquals("tap closes panel only",2,invoked[0]);
        assertTrue(controls.status("累计 10 KB","诊断详情"));
        layout(host,1024,768);
        assertNull(find(host,"诊断详情"));
        click(host,"详细诊断");
        assertNotNull(find(host,"诊断详情"));
        controls.rate("↓ 1KB/s","累计 11 KB");
        for(String name:new String[]{"TCP 往返","下载","接收帧率","累计 11 KB"})required(host,name);
        assertNull(find(host,"累计 10 KB"));
        assertNotNull(find(host,"诊断详情"));
        assertTrue(controls.dismiss());
        controls.render(true,"触控",false);
        for(int[] size:new int[][]{{768,1024},{1280,800},{800,600},{720,416}}) {
            layout(host,size[0],size[1]);
            assertNull(find(host,"输入"));assertNull(find(host,"文件"));
            View close=required(host,"断开"),fold=required(host,"收起工具栏");
            assertTrue("disconnect stays at top right outside rail",
                    y(close)+close.getHeight()<y(rail)&&x(close)>size[0]-72);
            assertTrue("fold at bottom",y(fold)>y(required(host,"画面")));
            assertTrue(rail.getX()+rail.getWidth()<=size[0]);
            assertTrue(rail.getY()+rail.getHeight()<=size[1]);
            assertTrue(group.getX()+group.getWidth()<rail.getX());
        }
        controls.render(false,"鼠标",true);
        assertNull(find(host,"断开"));
        controls.close();
        assertEquals(1,host.getChildCount());
    }

    @Test public void rotationInPictureToolsIsReachableForViewerAndControllerAboveTheShortcutBar() throws Exception {
        // Attach the Activity only, without creating a session or connecting.
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        for(boolean viewer:new boolean[]{true,false}) {
            FrameLayout host=new FrameLayout(activity);
            host.setBackgroundColor(0xff415064);
            View desktop=new View(activity);
            desktop.setOnTouchListener((v,e)->{fail("rotation must never reach the desktop");return true;});
            host.addView(desktop);
            Runnable unrelated=()->fail("rotation must not invoke other tools");
            TabletSessionTools controls=new TabletSessionTools(activity,host,new OfficeActivity.Session.ToolState(),
                    unrelated,unrelated,unrelated,unrelated,unrelated,unrelated,()->{},null);
            controls.render(true,"鼠标",!viewer);
            layout(host,1024,768);
            click(host,"展开工具栏");
            View rail=host.getChildAt(2);
            for(int[] bounds:new int[][]{{1024,768,0},{768,1024,0},{390,844,0},{640,320,0},
                    {640,320,54},{568,280,54},{568,240,0}}) {
                int w=bounds[0],h=bounds[1],bottom=bounds[2];
                controls.reserve(bottom);
                layout(host,w,h);
                assertTrue(controls.show("设置",new String[]{"旋转本机画面"},new Runnable[]{activity::rotate},null));
                layout(host,w,h);
                View turn=required(host,"旋转本机画面"),end=required(host,"断开");
                assertTrue(y(end)+end.getHeight()<y(rail));
                assertTrue("toolbar above shortcuts at "+w+" × "+h,y(rail)+rail.getHeight()<=h-bottom);
                assertTrue("rotation target",turn.isClickable()&&turn.getWidth()>=40&&turn.getHeight()>=36);
                assertTrue(x(turn)>=0&&x(turn)+turn.getWidth()<=w&&y(turn)>=0&&y(turn)+turn.getHeight()<=h-bottom);
                // The handle stays at bottom left, with a fixed 44dp reservation.
                assertTrue("leave the restore button reachable",x(rail)>=44&&x(rail)+rail.getWidth()<=w);
                assertTrue("keep signal strip out of the right rail",
                        x(host.getChildAt(1))+host.getChildAt(1).getWidth()<x(rail));
                if(viewer)assertNull(find(host,"输入"));else assertNotNull(find(host,"输入"));
                if(!viewer&&h<=320)render(host,"rotate-"+h+"-"+bottom);
                activity.setRequestedOrientation(android.content.pm.ActivityInfo.SCREEN_ORIENTATION_USER);
                // A detached View has no ViewRootImpl to post performClick().
                // Check hit testing at the rendered target, then invoke its actual click.
                boolean[] hit={false};
                turn.setOnTouchListener((v,e)->{hit[0]|=e.getActionMasked()==MotionEvent.ACTION_DOWN;return false;});
                for(int action:new int[]{MotionEvent.ACTION_DOWN,MotionEvent.ACTION_CANCEL}) {
                    MotionEvent e=MotionEvent.obtain(0,0,action,x(turn)+turn.getWidth()/2f,
                            y(turn)+turn.getHeight()/2f,0);
                    try {assertTrue(host.dispatchTouchEvent(e));} finally {e.recycle();}
                }
                assertTrue("rotation receives the tap",hit[0]);
                turn.setOnTouchListener(null);
                click(host,"旋转本机画面");
                assertEquals(android.content.pm.ActivityInfo.SCREEN_ORIENTATION_PORTRAIT,
                        activity.getRequestedOrientation());
            }
            controls.close();
        }
    }
    @Test @Config(qualifiers="sw390dp-w390dp-h844dp-port-mdpi")
    public void portraitRotationAndFoldChoiceSurviveReattachingTheToolbar() {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        assertEquals(Configuration.ORIENTATION_PORTRAIT,activity.getResources().getConfiguration().orientation);
        FrameLayout host=new FrameLayout(activity);
        OfficeActivity.Session.ToolState state=new OfficeActivity.Session.ToolState();
        Runnable unrelated=()->fail("local rotation should not invoke a remote operation");
        for(boolean resumed:new boolean[]{false,true}) {
            TabletSessionTools controls=new TabletSessionTools(activity,host,state,unrelated,unrelated,
                    unrelated,unrelated,unrelated,unrelated,()->{},null);
            controls.render(true,"触控",true);
            layout(host,390,844);
            {
                assertNull(find(host,"旋转"));assertNull(find(host,"断开"));
                click(host,"展开工具栏");
                layout(host,390,844);
            }
            activity.setRequestedOrientation(android.content.pm.ActivityInfo.SCREEN_ORIENTATION_USER);
            assertTrue(controls.show("设置",new String[]{"旋转本机画面"},new Runnable[]{activity::rotate},null));
            layout(host,390,844);
            click(host,"旋转本机画面");
            assertEquals(android.content.pm.ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE,
                    activity.getRequestedOrientation());
            click(host,"收起工具栏");
            controls.close();
        }
    }
    @Test public void desktopSignalGradesOnlyLivePrimarySamples() {
        DesktopTiming clock=new DesktopTiming();
        assertEquals(0,clock.bars(0));
        for(int[] item:new int[][]{{0,0},{-1,0},{1,4},{29999,4},{30000,3},{59999,3},
                {60000,2},{119999,2},{120000,1},{120000000,1},{120000001,0}}) {
            clock.report(item[0],250);
            assertEquals(item[1],clock.bars(250));
            assertEquals(item[1],clock.bars(3249));
            assertEquals(0,clock.bars(3250));
            assertEquals(0,clock.bars(249));
        }
    }


    @Test public void switchAndResizeInterruptTheFloatingDrag() throws Exception {
        Activity activity=Robolectric.buildActivity(Activity.class).create().get();
        FrameLayout host=new FrameLayout(activity);
        OfficeActivity.Session.ToolState placement=new OfficeActivity.Session.ToolState();
        int[] tapped={0};
        Runnable action=()->tapped[0]++;
        TabletSessionTools tools=new TabletSessionTools(activity,host,placement,action,action,action,action,
                action,action,action,null);
        tools.render(true,"鼠标",true);
        layout(host,844,390);
        View group=host.getChildAt(0);
        assertEquals(104,group.getWidth());
        assertEquals(48,group.getHeight());
        int edge=placement.toolEdge;
        float fraction=placement.toolFraction;
        // Both halves of the strip can start a drag. Neither a hidden
        // desktop nor a changed viewport may finish the previous gesture.
        for(int i=0;i<4;i++){
            float px=x(group)+(i%2==0?20:78),py=y(group)+22;
            for(int actionType:new int[]{MotionEvent.ACTION_DOWN, MotionEvent.ACTION_MOVE,
                    MotionEvent.ACTION_UP}) {
                if(actionType==MotionEvent.ACTION_UP) {
                    if(i==0)layout(host,390,844);
                    else if(i==1){tools.render(false,"",false);tools.render(true,"鼠标",true);}
                    else {
                        MotionEvent cancel=MotionEvent.obtain(0,70,i==2?MotionEvent.ACTION_POINTER_DOWN:
                                MotionEvent.ACTION_CANCEL,px+20,py+60,0);
                        try {group.dispatchTouchEvent(cancel);} finally {cancel.recycle();}
                    }
                }
                MotionEvent event=MotionEvent.obtain(0,actionType==0?0:actionType==1?120:60,actionType,
                        px+(actionType==0?0:140),py+(actionType==0?0:205),0);
                try {group.dispatchTouchEvent(event);} finally {event.recycle();}
            }
            assertEquals("cancelled drag "+i,edge,placement.toolEdge);
            assertEquals("saved position "+i,fraction,placement.toolFraction,0);
            layout(host,844,390);
        }
        assertEquals(0,tapped[0]);
        tools.close();
    }

    @Test public void signalDrawablesKeepSemanticColourAndAnnounceStaleData() throws Exception {
        Activity activity=Robolectric.buildActivity(Activity.class).create().get();
        FrameLayout host=new FrameLayout(activity);
        Runnable noop=()->{};
        TabletSessionTools tools=new TabletSessionTools(activity,host,new OfficeActivity.Session.ToolState(),
                noop,noop,noop,noop,noop,noop,noop,null);
        java.lang.reflect.Field field=TabletSessionTools.class.getDeclaredField("timing");
        field.setAccessible(true);
        DesktopTiming timing=(DesktopTiming)field.get(tools);
        int[] colours={0xffffff,0xff8c82,0xffb45f,0x78e8bd,0x78e8bd};
        int[] samples={-1,120000,60000,30000,29999};
        for(int i=0;i<samples.length;i++) {
            timing.report(samples[i],android.os.SystemClock.elapsedRealtime());
            tools.render(true,"鼠标",true);
            layout(host,640,320);
            ViewGroup chip=(ViewGroup)((ViewGroup)host.getChildAt(0)).getChildAt(0);
            assertTrue(chip.isClickable()&&chip.getWidth()==48);
            String label=String.valueOf(chip.getContentDescription());
            assertTrue(label,i==0?label.contains("暂无"):label.contains("信号 "+i+" 格"));
            android.widget.ImageView image=(android.widget.ImageView)chip.getChildAt(0);
            assertNull(image.getColorFilter());
            Bitmap bitmap=Bitmap.createBitmap(22,18,Bitmap.Config.ARGB_8888);
            image.draw(new Canvas(bitmap));
            for(int j=0;j<4;j++) {
                int pixel=bitmap.getPixel(2+6*j,15);
                assertEquals(i+" bars, column "+j,j<i?colours[i]:0xffffff,pixel&0xffffff);
                assertEquals(j<i?255:i==0?125:61,pixel>>>24,2);
            }
            bitmap.recycle();
            if(i==2)render(host,"two-bars");
        }
        tools.render(false,"",false);
        tools.render(true,"鼠标",true);
        required(host,"连接状态，暂无往返数据");
        assertNull(find(host,"连接状态，信号 4 格，共四格，桌面 TCP 往返 30 ms"));
        tools.close();
    }

    @Test public void parkedBarNeverShiftsTheDesktopOrRestoresThePreviousTarget() throws Exception {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        FrameLayout host=new FrameLayout(activity);
        View media=new View(activity);
        host.addView(media,new FrameLayout.LayoutParams(-1,-1));
        List<String> sent=new ArrayList<>();
        InputDock dock=new InputDock(activity,host,new InputDock.Host() {
            public boolean active(){return true;}
            public void typing(boolean open){}
            public void reserve(int bottom,int end){
                FrameLayout.LayoutParams p=new FrameLayout.LayoutParams(-1,-1);
                p.bottomMargin=bottom;p.setMarginEnd(end);media.setLayoutParams(p);
            }
            public boolean canMagnify(){return false;}
            public void magnify(boolean on){}
            public void text(String value){fail(value);}
            public void key(String value){fail(value);}
            public void batch(){fail("batch");}
            public void voice(){fail("voice");}
            public void keys(){fail("keys");}
            public boolean hasPaste(){return false;}
            public boolean canPaste(){return false;}
            public void paste(){fail("paste");}
            public void error(String message){fail(message);}
        });
        dock.tabletRail(true);dock.setAvailable(true);
        for(int[] size:new int[][]{{1024,768},{768,1024},{390,844},{844,390},{320,568},{568,240}}) {
            int w=size[0],h=size[1];
            dock.setMacPeer(false);dock.clearFavorites();
            dock.keyboard();layout(host,w,h);
            assertNull(find(host,"保存"));
            dock.favorite("保存",()->sent.add("Windows"));
            dock.favorite("项目常用快捷操作",()->fail("not tapped"));
            click(host,"收起键盘");layout(host,w,h);
            View saved=required(host,"保存");
            assertTrue(saved.isShown()||saved.getVisibility()==View.VISIBLE);
            assertTrue(saved.performClick());
            assertEquals(List.of("Windows"),sent);
            sent.clear();
            int mediaWidth=media.getWidth(),mediaHeight=media.getHeight();
            assertEquals(w,mediaWidth);assertEquals(h-44,mediaHeight);
            View start=required(host,"收起功能栏");
            assertEquals(44,start.getHeight());assertEquals(44,start.getWidth());
            float left=x(start),top=y(start);
            for(int n=0;n<10;n++) {
                for(String item:List.of("收起功能栏","展开功能栏")) {
                    View handle=required(host,item);
                    assertEquals(left,x(handle),0);assertEquals(top,y(handle),0);
                    click(host,item);layout(host,w,h);
                    assertEquals(mediaWidth,media.getWidth());assertEquals(mediaHeight,media.getHeight());
                    if(item.equals("收起功能栏")){
                        assertNull(find(host,"保存"));assertNull(find(host,"语音输入"));
                    }
                }
            }
            if(w==390)render(host,"bar-phone");
            dock.setMacPeer(true);dock.keyboard();layout(host,w,h);
            assertNull("old target shortcuts must be retired",find(host,"保存"));
            saved.performClick();
            assertTrue("listener survived a target switch",sent.isEmpty());
            dock.favorite("Mac 任务",()->sent.add("Mac"));layout(host,w,h);
            click(host,"Mac 任务");assertEquals(List.of("Mac"),sent);sent.clear();
            dock.fold();
        }
        dock.close();
    }

    @Test public void localPasteReadsOnlyPermittedSyntheticText() {
        ClipboardManager board=RuntimeEnvironment.getApplication().getSystemService(ClipboardManager.class);
        assertNotNull(board);
        String source="合成文字\n另一行 👋";
        board.setPrimaryClip(ClipData.newPlainText("",source));
        assertEquals(source,LocalPaste.snapshot(board));
        board.setPrimaryClip(ClipData.newHtmlText("",source,"<b>合成文字</b><br>另一行 👋"));
        assertEquals(source,LocalPaste.snapshot(board));
        board.setPrimaryClip(ClipData.newRawUri("",Uri.parse("content://invalid.test/fixture")));
        assertNull(LocalPaste.snapshot(board));
        board.setPrimaryClip(new ClipData("",new String[]{"text/plain"},new ClipData.Item(
                source,null,null,Uri.parse("content://invalid.test/not-text"))));
        assertNull(LocalPaste.snapshot(board));
        for(String key:new String[]{ClipDescription.EXTRA_IS_SENSITIVE,ClipDescription.EXTRA_IS_REMOTE_DEVICE,"other"}) {
            ClipData item=ClipData.newPlainText("",source);
            PersistableBundle extras=new PersistableBundle();
            extras.putBoolean(key,true);
            item.getDescription().setExtras(extras);
            board.setPrimaryClip(item);
            assertNull(LocalPaste.snapshot(board));
        }
        ClipData multiple=ClipData.newPlainText("",source);
        multiple.addItem(new ClipData.Item("another"));
        board.setPrimaryClip(multiple);assertNull(LocalPaste.snapshot(board));
    }

    private static final class Input implements RemoteInput {
        final List<String> events=new ArrayList<>();
        public void sendMouseMove(short x,short y){events.add("move");}
        public void sendMouseButtonDown(byte b){events.add("down");}
        public void sendMouseButtonUp(byte b){events.add("up");}
        public void sendMouseScroll(byte clicks){events.add("wheel");}
        public void sendMouseHighResScroll(short amount){events.add("wheel");}
        public void sendMouseHighResHScroll(short amount){events.add("wheel");}
        public void sendKeyboardInput(short k,byte d,byte m,byte f){events.add("key");}
        public void sendUtf8Text(String text){events.add("text");}
    }

    @Config(instrumentedPackages="com.limelight.nvstream.jni",shadows=LauncherIconUiTest.NoNativeAudio.class)
    @Test public void keyboardTouchIsOneLocalSettingAndSurvivesWorkspaceChanges() {
        Activity first=Robolectric.buildActivity(Activity.class).create().get();
        String title="键盘打开时允许操作桌面";
        String key="touch_while_typing";
        HandyUi.preferences(first).edit().remove(key).commit();
        for(boolean expected:new boolean[]{false,true}) {
            Activity device=Robolectric.buildActivity(Activity.class).create().get();
            HandyUi ui=HandyUi.of(device);
            android.widget.LinearLayout body=ui.column();
            new WorkspaceTools(ui,new HandyDevices(device),(a,t,v)->{},()->{}).populate(body,true,false,null);
            layout(body,360,1800);
            required(body,"输入与操作");
            View toggle=required(body,title);
            assertTrue(toggle.getHeight()>=48);
            assertEquals(expected,((android.widget.Switch)toggle).isChecked());
            assertEquals(expected,HandyUi.preferences(first).getBoolean(key,false));
            assertTrue(toggle.isClickable());
            toggle.performClick();
            assertEquals(!expected,((android.widget.Switch)toggle).isChecked());
            assertEquals(!expected,HandyUi.preferences(first).getBoolean(key,false));
        }
    }

    private static void finger(View host,int action,long elapsed,float x,float y) {
        MotionEvent e=MotionEvent.obtain(0,elapsed,action,x,y,0);
        try {host.dispatchTouchEvent(e);} finally {e.recycle();}
    }
    @Test public void keyboardLockStopsGesturesWithoutGrantingInputOrReplayingAnOldPress() {
        Activity activity=Robolectric.buildActivity(Activity.class).create().get();
        android.content.SharedPreferences prefs=HandyUi.preferences(activity);
        String name=SessionOverlay.KEYBOARD_TOUCH;
        prefs.edit().remove(name).commit();
        FrameLayout host=new FrameLayout(activity);
        OfficeDesktopView surface=new OfficeDesktopView(activity);
        host.addView(surface);
        surface.setDesktopSize(1024,768);
        Input remote=new Input();
        SessionOverlay overlay=new SessionOverlay(activity,host,remote,()->{});
        overlay.setReady(true);overlay.setStatsVisible(false);
        overlay.desktopMode(()->{},false,null);
        layout(host,1024,768);
        overlay.keyboardOpen(true,surface);
        layout(host,1024,768);
        drag(host,350,350,0,0);
        assertTrue("default blocks mouse",remote.events.isEmpty());
        surface.beginPinch();surface.pinch(512,384,512,384,2);
        float left=surface.screenX(0);
        drag(host,350,350,100,0);
        assertEquals("browse behind pad locked",left,surface.screenX(0),.1f);
        prefs.edit().putBoolean(name,true).commit();
        org.robolectric.shadows.ShadowLooper.idleMainLooper();
        layout(host,1024,768);
        drag(host,350,350,0,0);
        assertEquals(List.of("down","up"),remote.events);
        remote.events.clear();
        overlay.desktopMode(()->{},false,(x,y)->true);
        finger(host,MotionEvent.ACTION_DOWN,0,350,350);
        finger(host,MotionEvent.ACTION_MOVE,50,400,350);
        assertEquals(List.of("down"),remote.events);
        prefs.edit().putBoolean(name,false).commit();
        org.robolectric.shadows.ShadowLooper.idleMainLooper();
        assertEquals(List.of("down","up"),remote.events);
        prefs.edit().putBoolean(name,true).commit();
        org.robolectric.shadows.ShadowLooper.idleMainLooper();
        layout(host,1024,768);
        finger(host,MotionEvent.ACTION_MOVE,100,430,330);
        finger(host,MotionEvent.ACTION_UP,140,430,330);
        assertEquals("retired contact",List.of("down","up"),remote.events);
        remote.events.clear();
        overlay.setReady(false);
        drag(host,350,350,0,0);
        assertTrue("missing control permission",remote.events.isEmpty());
        overlay.setReady(true);
        overlay.setEditing(true);
        drag(host,350,350,0,0);
        assertTrue("modal editor",remote.events.isEmpty());
        overlay.setEditing(false);
        prefs.edit().putBoolean(name,false).commit();
        org.robolectric.shadows.ShadowLooper.idleMainLooper();
        drag(host,350,350,0,0);
        assertTrue("direct touch locked",remote.events.isEmpty());
        overlay.keyboardOpen(false,surface);
        layout(host,1024,768);
        drag(host,350,350,0,0);
        assertEquals("parked strip restores direct touch",List.of("down","up"),remote.events);
        overlay.keyboardOpen(true,surface);
        overlay.close();surface.close();
        prefs.edit().remove(name).commit();
        org.robolectric.shadows.ShadowLooper.idleMainLooper();
        assertEquals(List.of("down","up"),remote.events);
    }

    @Test public void keyboardAndSurfaceShareOneViewportEvenInShortLandscape() throws Exception {
        // Attach a Context only. Never invoke OfficeActivity.onCreate or start a session.
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        HandyUi.preferences(activity).edit().putBoolean(KeyboardOptions.EXTENDED_ACTIONS,true).apply();
        FrameLayout host=new FrameLayout(activity);
        View media=new View(activity);
        media.setBackgroundColor(0xff415064);
        host.addView(media,new FrameLayout.LayoutParams(-1,-1));
        Input remote=new Input();
        SessionOverlay overlay=new SessionOverlay(activity,host,remote,()->{});
        overlay.desktopMode(()->{},false,null);
        overlay.setReady(true);overlay.setStatsVisible(false);
        View pad=host.getChildAt(2);
        assertEquals(View.VISIBLE,pad.getVisibility());
        List<String> output=new ArrayList<>();
        boolean[] allowed={false};
        InputDock dock=new InputDock(activity,host,new InputDock.Host() {
            public boolean active(){return true;}
            public void typing(boolean open){}
            public void reserve(int bottom,int end) {
                overlay.reserveKeyboard(bottom,end);
                FrameLayout.LayoutParams bounds=new FrameLayout.LayoutParams(-1,-1);
                bounds.bottomMargin=bottom;
                bounds.setMarginEnd(end);
                media.setLayoutParams(bounds);
            }
            public boolean canMagnify(){return true;}
            public void magnify(boolean on){}
            public void text(String s){fail("unexpected committed text");}
            public void key(String key){output.add(key);}
            public void batch(){output.add("batch");}
            public void voice(){output.add("voice");}
            public void keys(){output.add("keys");}
            public boolean hasPaste(){return true;}
            public boolean canPaste(){return allowed[0];}
            public void paste(){output.add("paste");}
            public void error(String error){fail(error);}
        });
        dock.setAvailable(true);dock.tabletRail(true);
        dock.favorite("我的快捷键",()->output.add("saved"));
        layout(host,1024,768);
        assertNull(find(host,"展开输入菜单"));
        dock.keyboard();
        for(int[] size:new int[][]{{1024,380},{844,140},{640,118},{640,96},{844,72},{1024,355}}) {
            int w=size[0],h=size[1];
            layout(host,w,h);
            render(host,"keyboard-"+w+"-"+h);
            View fold=required(host,"收起键盘"),pop=required(host,"打开电脑键盘");
            assertEquals(media.getWidth(),pad.getWidth());
            assertEquals(media.getHeight(),pad.getHeight());
            assertTrue(media.getWidth()>=118&&media.getHeight()>=60);
            assertTrue("no overlap "+w+"×"+h+" media "+media.getWidth()+"×"+media.getHeight()+
                    " button "+x(pop)+","+y(pop),x(pop)>=media.getRight()||y(pop)>=media.getBottom());
            assertTrue(x(fold)+fold.getWidth()<=w&&y(fold)+fold.getHeight()<=h);
            View quick=required(host,"左右滑动查看更多快捷键");
            View b=required(host,"我的快捷键");
            assertLabel((TextView)b);
            assertTrue("favorites viewport at "+w+"×"+h,quick.getWidth()>=44&&x(b)>=x(quick));
            assertNull(find(host,"远端粘贴"));
            assertNull(find(host,"复制"));
            assertLabel((TextView)required(host,"看全图"));
        }
        assertTrue(output.isEmpty());
        click(host,"打开电脑键盘");layout(host,1024,768);
        click(host,"操作");layout(host,1024,768);
        assertNull(find(host,"我的快捷键"));
        assertTrue(required(host,"放大编辑，打开批量输出").isEnabled());
        assertNull(find(host,"粘贴本机"));
        assertNull(find(host,"粘贴本机，当前连接不可用"));
        assertTrue(required(host,"远端粘贴").isEnabled());
        allowed[0]=true;dock.refreshPaste();layout(host,1024,768);
        click(host,"粘贴本机");click(host,"完整按键与快捷操作");click(host,"语音输入");
        assertEquals(List.of("paste","keys","voice"),output);
        assertFalse(dock.typing());
        layout(host,1024,768);
        assertNotNull(find(host,"弹出键盘"));
        assertEquals(724,pad.getHeight());assertEquals(1024,pad.getWidth());
        assertTrue(remote.events.isEmpty());
        dock.close();overlay.close();
    }

    @Test public void keyboardCanParkAndSendDistinctPositionsWithLocalModifiers() throws Exception {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        HandyUi.preferences(activity).edit().putBoolean(KeyboardOptions.EXTENDED_ACTIONS,true).apply();
        FrameLayout host=new FrameLayout(activity);
        host.setBackgroundColor(0xff415064);
        List<String> sent=new ArrayList<>();
        InputDock dock=new InputDock(activity,host,new InputDock.Host() {
            public boolean active(){return true;}
            public void typing(boolean open){}
            public void reserve(int bottom,int end){}
            public boolean canMagnify(){return false;}
            public void magnify(boolean on){}
            public void text(String value){fail("unexpected typing");}
            public void key(String value){sent.add(value);}
            public void batch(){fail("batch");}
            public void voice(){fail("voice");}
            public void keys(){fail("keys");}
            public boolean hasPaste(){return false;}
            public boolean canPaste(){return false;}
            public void paste(){fail("paste");}
            public void error(String error){fail(error);}
            public void positions(int[] keys){sent.add(java.util.Arrays.toString(keys));}
        });
        dock.tabletRail(true);dock.setAvailable(true);
        layout(host,1024,768);
        dock.keyboard();layout(host,1024,768);
        click(host,"收起键盘");layout(host,1024,768);
        assertFalse(dock.typing());
        assertNull(find(host,"复制"));
        assertNull(find(host,"保存"));
        click(host,"收起功能栏");layout(host,1024,768);
        assertNull(find(host,"远端粘贴"));
        click(host,"展开功能栏");
        layout(host,1024,768);
        assertTrue(x(required(host,"快捷键设置"))<x(required(host,"打开电脑键盘")));
        assertTrue(x(required(host,"打开电脑键盘"))<x(required(host,"语音输入")));
        click(host,"打开电脑键盘");
        layout(host,1024,768);render(host,"keyboard-pc");
        click(host,"操作");layout(host,1024,768);
        click(host,"远端粘贴");
        click(host,"返回");layout(host,1024,768);
        View board=required(host,"电脑键盘按键区");
        click(board,"左 Ctrl");
        click(board,"←");
        click(board,"右 Ctrl");
        assertEquals(List.of("CTRL+V","[285, 459]"),sent);
        click(host,"数字与菜单");
        layout(host,1024,768);
        click(board,"数字键盘 回车");
        assertNull(find(board,"主键区 回车"));
        click(host,"主键盘");layout(host,1024,768);
        click(board,"主键区 回车");
        click(host,"操作");layout(host,1024,768);
        click(board,"右 Ctrl");click(required(host,"左右滑动查看更多快捷键"),"向右");
        assertEquals(List.of("CTRL+V","[285, 459]","[413, 412]","[284]","[413, 461]"),sent);
        click(host,"数字与菜单");layout(host,1024,768);
        for(int[] size:new int[][]{{390,844},{640,320},{844,390},{768,1024}}) {
            layout(host,size[0],size[1]);render(host,"keyboard-num-"+size[0]);
            if(size[0]>=809)assertTrue(y(required(host,"主键盘"))>0);
            else {
                assertTrue(y(required(host,"字母"))>0);
                assertTrue(required(host,"数字").isSelected());
            }
            assertNotNull(required(host,"数字键盘 回车"));
            assertTrue(x(required(host,"收起电脑键盘"))<size[0]);
        }
        View stale=required(host,"数字键盘 回车");
        click(host,"收起电脑键盘");
        stale.performClick();
        assertEquals(5,sent.size());
        dock.close();
    }
    @Test @Config(sdk={21,34},qualifiers="sw320dp-w320dp-h640dp-port-mdpi")
    @GraphicsMode(GraphicsMode.Mode.LEGACY)
    public void localAndRemotePasteRemainDistinctAtPhoneAndTabletWidths() {
        // Detached views only. No remote connection or Android clipboard is opened.
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        HandyUi.preferences(activity).edit().putBoolean(KeyboardOptions.EXTENDED_ACTIONS,true).apply();
        java.util.Map<String,?> preferences=HandyUi.preferences(activity).getAll();
        for(int width:new int[]{320,360,390,640,844,1024})for(boolean rail:new boolean[]{false,true}) {
            int height=width<600?640:320;
            FrameLayout host=new FrameLayout(activity);
            List<String> sent=new ArrayList<>();
            boolean[] enabled={false};
            InputDock dock=new InputDock(activity,host,new InputDock.Host() {
                public boolean active(){return true;}
                public void typing(boolean open){}
                public void reserve(int bottom,int end){}
                public boolean canMagnify(){return false;}
                public void magnify(boolean on){fail("zoom");}
                public void text(String text){fail("typing");}
                public void key(String key){sent.add(key);}
                public void batch(){fail("batch");}
                public void voice(){fail("voice");}
                public void keys(){fail("keys");}
                public boolean hasPaste(){return true;}
                public boolean canPaste(){return enabled[0];}
                public void paste(){sent.add("local");}
                public void error(String message){fail(message);}
                public void positions(int[] keys){sent.add(java.util.Arrays.toString(keys));}
            });
            try {
                dock.tabletRail(rail);dock.setAvailable(true);
                layout(host,width,height);
                dock.keyboard();layout(host,width,height);
                click(host,"打开电脑键盘");layout(host,width,height);
                for(boolean mac:new boolean[]{false,true}) {
                    enabled[0]=false;
                    dock.setMacPeer(mac);layout(host,width,height);
                    View board=required(host,"电脑键盘按键区");
                    boolean paged=width<(mac?688:809);
                    if(paged){click(host,"功能");layout(host,width,height);}
                    click(board,mac?"右 Cmd":"右 Ctrl");
                    if(paged){click(host,"字母");layout(host,width,height);}
                    click(board,"V");layout(host,width,height);
                    if(rail){click(host,"操作");layout(host,width,height);}
                    android.widget.HorizontalScrollView strip=(android.widget.HorizontalScrollView)
                            required(host,"左右滑动查看更多快捷键");
                    // The V action row omits ungranted local actions. The older
                    // compatibility row keeps its disabled placeholder.
                    View remote=required(host,"远端粘贴");
                    if(rail) {
                        assertNull(find(host,"粘贴本机"));
                        assertNull(find(host,"粘贴本机，当前连接不可用"));
                    } else assertFalse(required(host,"粘贴本机").isEnabled());
                    assertTrue(remote.isEnabled());
                    for(boolean local:new boolean[]{false,true}) {
                        if(local){enabled[0]=true;dock.refreshPaste();layout(host,width,height);}
                        View item=local?required(host,"粘贴本机"):remote;
                        strip.scrollTo(item.getLeft(),0);
                        assertTrue(item.getWidth()>0&&item.getHeight()>0);
                        assertTrue("reachable at "+width,item.getLeft()>=strip.getScrollX()&&
                                item.getRight()<=strip.getScrollX()+strip.getWidth());
                        assertTrue(item.isEnabled()&&item.performClick());
                    }
                    assertEquals(List.of(mac?"[92, 303]":"[413, 303]",mac?"CMD+V":"CTRL+V","local"),sent);
                    sent.clear();
                }
            } finally {dock.close();}
        }
        assertEquals(preferences,HandyUi.preferences(activity).getAll());
    }
    @Test public void externalKeyboardCoversTheSamePositionsAndIgnoresUnrelatedKeys() {
        java.util.Set<Integer> physical=new java.util.TreeSet<>(),desktop=new java.util.TreeSet<>();
        for(int scan=0;scan<280;scan++)if(ExternalKeys.position(scan)>0)physical.add(ExternalKeys.position(scan));
        for(boolean extra:new boolean[]{false,true})
            for(String[] row:DesktopKeys.rows(false,extra))
                for(String token:row)desktop.add(DesktopKeys.position(token));
        assertEquals(104,physical.size());assertEquals(desktop,physical);
        assertEquals(0,ExternalKeys.position(116)); // Android power
        assertEquals(0,ExternalKeys.position(115)); // Android volume
        assertEquals(0x19c,ExternalKeys.position(96));
        assertEquals(0x11c,ExternalKeys.position(28));
    }

    @Test public void shortcutsMirrorTheBatchAndComposerAtSheetWidth() throws Exception {
        Activity activity=Robolectric.buildActivity(Activity.class).get();
        HandyUi.preferences(activity).edit().putString("theme","light").apply();
        ComboLibrary.write(activity,false,new org.json.JSONArray()
                .put(new org.json.JSONObject().put("label","复制").put("macro","key CTRL+C"))
                .put(new org.json.JSONObject().put("label","粘贴").put("macro","key CTRL+V"))
                .put(new org.json.JSONObject().put("label","新建窗口").put("macro","key CTRL+N")));
        ShortcutList page=new ShortcutList(activity,false,()->fail("save"));
        layout(page,520,610);
        assertFalse(page.pending());
        View add=required(page,"新建快捷键");
        assertEquals(156,add.getWidth());
        assertEquals(62,required(page,"预设").getWidth());
        assertEquals(226,((View)add.getParent()).getWidth());
        assertTrue(add.getHeight()>=50);
        render(page,"shortcuts-list-520");
        HandyUi.preferences(activity).edit().putString("theme","dark").apply();
        page=new ShortcutList(activity,false,()->fail("save"));
        click(page,"新建快捷键");layout(page,580,650);
        assertFalse(required(page,"完成").isEnabled());
        render(page,"shortcuts-composer-580");
    }

    @Test public void stagedShortcutsKeepEditsLocalUntilSave() throws Exception {
        Activity activity=Robolectric.buildActivity(Activity.class).create().get();
        Context context=activity;
        ComboLibrary.write(context,false,new org.json.JSONArray());
        ComboLibrary.write(context,true,new org.json.JSONArray());
        int[] saves={0};
        ShortcutList page=new ShortcutList(context,false,()->saves[0]++);
        layout(page,420,780);
        click(page,"新建快捷键");layout(page,420,780);
        click(page,"左 Ctrl");click(page,"字母");click(page,"S");
        click(page,"完成");layout(page,420,780);
        assertTrue(page.pending());
        assertEquals(0,ComboLibrary.read(context,false).length());
        click(page,"Mac");layout(page,420,780);
        click(page,"新建快捷键");layout(page,420,780);
        click(page,"左 Cmd");click(page,"空格");
        click(page,"完成");layout(page,420,780);render(page,"shortcuts-draft");
        assertTrue(page.pending());
        assertEquals(0,ComboLibrary.read(context,true).length());
        View row=required(page,"⌘+空格");
        drag(page,x(row)+row.getWidth()-32,y(row)+20,-170,0);layout(page,420,780);
        assertNull(find(page,"⌘+空格"));
        click(page,"撤销删除");layout(page,420,780);
        click(page,"保存全部快捷操作");
        assertEquals(1,saves[0]);assertFalse(page.pending());
        assertEquals("key CTRL+S",ComboLibrary.read(context,false).getJSONObject(0).getString("macro"));
        assertEquals("key CMD+SPACE",ComboLibrary.read(context,true).getJSONObject(0).getString("macro"));
        click(page,"新建快捷键");layout(page,420,780);
        click(page,"字母");click(page,"A");click(page,"完成");
        ComboLibrary.write(context,true,new org.json.JSONArray());
        click(page,"保存全部快捷操作");
        assertEquals(1,saves[0]);assertTrue(page.pending());
        assertEquals(0,ComboLibrary.read(context,true).length());
    }

    private static View rowFor(View page,String name) {
        View row=required(page,name);
        while(!row.isClickable()&&row.getParent() instanceof View)row=(View)row.getParent();
        assertTrue(row.isClickable()&&row.isFocusable());
        assertTrue(row.getWidth()>=48&&row.getHeight()>=70);
        return row;
    }
    private static void longDrag(View page,float x,float y,float dy) {
        for(int action:new int[]{MotionEvent.ACTION_DOWN,MotionEvent.ACTION_MOVE,MotionEvent.ACTION_UP}) {
            MotionEvent e=MotionEvent.obtain(0,action==0?0:action==1?460:405,action,x,action==0?y:y+dy,0);
            try {assertTrue(page.dispatchTouchEvent(e));} finally {e.recycle();}
            if(action==MotionEvent.ACTION_DOWN)ShadowLooper.idleMainLooper(360,java.util.concurrent.TimeUnit.MILLISECONDS);
        }
    }
    private static void dragShortcut(View page,String name,String target) {
        View handle=rowFor(page,name);
        longDrag(page,x(handle)+24,y(handle)+24,y(rowFor(page,target))-y(handle));
    }
    private static void shortcutOrder(View page,String... names) {
        float last=-1;
        for(String name:names) {
            float current=y(rowFor(page,name));
            assertTrue(name+" at "+current+" should follow "+last,current>last);
            last=current;
        }
    }

    @Test public void shortcutAutoNameTracksTheChordWithoutOverwritingTypedNames() throws Exception {
        Activity a=Robolectric.buildActivity(Activity.class).create().get();
        JSONArray original=new JSONArray()
                .put(new JSONObject().put("label","Ctrl+S").put("macro","key CTRL+S"))
                .put(new JSONObject().put("label","粘贴").put("macro","key RCTRL+V"));
        ComboLibrary.write(a,false,original);
        int[] saves={0};
        ShortcutList page=new ShortcutList(a,false,()->saves[0]++);
        layout(page,320,640);
        assertNull(find(page,"Ctrl+S，Ctrl+S"));
        click(page,"Ctrl+S");layout(page,320,640);
        EditText name=(EditText)required(page,"快捷键名称");
        assertEquals("Ctrl+S",name.getText().toString());
        click(page,"A");click(page,"完成");layout(page,320,640);
        click(page,"Ctrl+S，Ctrl+A");
        name=(EditText)required(page,"快捷键名称");
        name.setText("");
        assertEquals("自动命名 · Ctrl+A",name.getHint().toString());
        click(page,"左 Shift");click(page,"S");
        assertEquals("",name.getText().toString());
        assertEquals("自动命名 · Ctrl+Shift+S",name.getHint().toString());
        click(page,"完成");layout(page,320,640);
        required(page,"Ctrl+Shift+S");required(page,"粘贴，右Ctrl+V");
        assertEquals(original.toString(),ComboLibrary.read(a,false).toString());
        click(page,"保存全部快捷操作");
        assertEquals(1,saves[0]);
        JSONObject auto=ComboLibrary.read(a,false).getJSONObject(0);
        assertEquals("Ctrl+Shift+S",auto.getString("label"));
        assertTrue(auto.getBoolean("autoName"));
        page=new ShortcutList(a,false,()->saves[0]++);
        click(page,"Ctrl+Shift+S");layout(page,320,640);
        name=(EditText)required(page,"快捷键名称");
        assertEquals("",name.getText().toString());
        click(page,"D");click(page,"完成");layout(page,320,640);
        required(page,"Ctrl+Shift+D");assertNull(find(page,"Ctrl+Shift+S"));
        click(page,"Ctrl+Shift+D");
        name=(EditText)required(page,"快捷键名称");
        name.setText("自定义");click(page,"P");click(page,"完成");
        click(page,"保存全部快捷操作");
        JSONObject fixed=ComboLibrary.read(a,false).getJSONObject(0);
        assertFalse(fixed.has("autoName"));
        assertEquals("自定义",fixed.getString("label"));
        assertEquals("key CTRL+SHIFT+P",fixed.getString("macro"));
        assertEquals(original.get(1).toString(),ComboLibrary.read(a,false).get(1).toString());
    }

    @Test public void shortcutListMatchesAllFourApple101EditorSizes() throws Exception {
        Activity a=Robolectric.buildActivity(Activity.class).create().get();
        JSONArray saved=new JSONArray().put(ComboLibrary.entry("","key CTRL+C",false))
                .put(ComboLibrary.entry("新建窗口","key CTRL+N",false))
                .put(ComboLibrary.entry("","key CTRL+SHIFT+S",false));
        ComboLibrary.write(a,false,saved);
        ShortcutList page=new ShortcutList(a,false,()->fail("No automatic save"));
        for(int[] size:new int[][]{{520,610},{568,320},{320,568},{610,520},{440,439},{440,440},{568,320}}) {
            int width=size[0],height=size[1];
            boolean compact=width>=440&&height<440;
            layout(page,width,height);
            View platform=required(page,"Windows"),save=required(page,"保存全部快捷操作");
            View add=required(page,"新建快捷键");
            assertEquals(compact,find(page,"快捷键设置")==null);
            assertTrue(save.getHeight()>=44&&platform.getHeight()>=44&&add.getHeight()>=50);
            if(compact){
                assertEquals(156,add.getWidth());
                assertTrue(Math.abs(y(platform)-y(save))<8);
                assertTrue(y(required(page,"Ctrl+C"))<90);
            } else {
                assertTrue(y(platform)>=y(save)+save.getHeight());
                assertEquals(width>=480&&height<680?156:width-110,add.getWidth());
            }
            required(page,"左 Ctrl + C");
            View hint=required(page,"长按整行拖动排序");
            assertTrue(y(hint)>y(required(page,"新建窗口")));
            assertFalse(page.pending());
            render(page,"apple101-"+width+"-"+height);
        }
        dragShortcut(page,"新建窗口","Ctrl+C");layout(page,568,320);
        shortcutOrder(page,"新建窗口","Ctrl+C","Ctrl+Shift+S");
        required(page,"修改尚未保存");
        layout(page,320,568);shortcutOrder(page,"新建窗口","Ctrl+C","Ctrl+Shift+S");
        assertEquals(saved.toString(),ComboLibrary.read(a,false).toString());
        HandyUi.preferences(a).edit().putString("theme","dark").apply();
        ShortcutList dark=new ShortcutList(a,false,()->fail("No automatic save"));
        for(int[] size:new int[][]{{568,320},{610,520}}) {
            layout(dark,size[0],size[1]);
            assertEquals(size[1]<440,find(dark,"快捷键设置")==null);
            assertTrue(y(required(dark,"新建快捷键"))+50<=size[1]);
            required(dark,"左 Ctrl + C");
            render(dark,"apple101-dark-"+size[0]+"-"+size[1]);
        }
    }

    @Test public void shortcutDragAndTapReorderOnlyVisibleDraftSlots() throws Exception {
        Activity a=Robolectric.buildActivity(Activity.class).create().get();
        JSONArray original=new JSONArray()
                .put(ComboLibrary.entry("复制","key CTRL+C",false))
                .put(ComboLibrary.entry("两步","text abc\nwait 30",false))
                .put(ComboLibrary.entry("","key RCTRL+V",false))
                .put(ComboLibrary.entry("另存为","key CTRL+SHIFT+S",false));
        JSONArray mac=new JSONArray().put(ComboLibrary.entry("","key RCMD+C",true))
                .put(ComboLibrary.entry("","key CMD+V",true));
        ComboLibrary.write(a,false,original);ComboLibrary.write(a,true,mac);
        int[] saves={0},cancels={0};
        ShortcutList page=new ShortcutList(a,false,()->saves[0]++,()->cancels[0]++);
        layout(page,320,640);
        assertNull(find(page,"两步"));
        shortcutOrder(page,"复制","右Ctrl+V","另存为");
        render(page,"shortcuts-order-320");
        dragShortcut(page,"复制","另存为");layout(page,320,640);
        shortcutOrder(page,"右Ctrl+V","另存为","复制");
        assertTrue(page.pending());assertNull(find(page,"快捷键名称"));
        assertEquals(original.toString(),ComboLibrary.read(a,false).toString());
        page.requestClose();
        AlertDialog ask=ShadowAlertDialog.getLatestAlertDialog();
        ask.getButton(AlertDialog.BUTTON_POSITIVE).performClick();ShadowLooper.idleMainLooper();
        layout(page,320,640);
        assertEquals(1,cancels[0]);assertFalse(page.pending());
        shortcutOrder(page,"复制","右Ctrl+V","另存为");
        dragShortcut(page,"另存为","复制");layout(page,320,640);
        shortcutOrder(page,"另存为","复制","右Ctrl+V");
        View handle=rowFor(page,"另存为");
        var node=handle.createAccessibilityNodeInfo();
        assertFalse(node.getActionList().stream().anyMatch(a1->"上移".equals(a1.getLabel())));
        assertTrue(handle.performAccessibilityAction(com.limelight.R.id.handy_shortcut_down,null));
        layout(page,320,640);shortcutOrder(page,"复制","另存为","右Ctrl+V");
        View last=rowFor(page,"右Ctrl+V");
        assertFalse(last.createAccessibilityNodeInfo().getActionList().stream().anyMatch(a1->"下移".equals(a1.getLabel())));
        assertTrue(last.performAccessibilityAction(com.limelight.R.id.handy_shortcut_up,null));
        layout(page,320,640);shortcutOrder(page,"复制","右Ctrl+V","另存为");
        assertFalse(page.pending());
        dragShortcut(page,"复制","另存为");layout(page,320,640);
        View second=required(page,"另存为，Ctrl+Shift+S");
        drag(page,190,y(second)+20,-119,0);layout(page,320,640);
        assertNull(find(page,"另存为"));
        click(page,"撤销删除");layout(page,320,640);
        shortcutOrder(page,"右Ctrl+V","另存为","复制");
        click(page,"Mac");layout(page,320,640);
        shortcutOrder(page,"右⌘+C","⌘+V");
        click(page,"Windows");layout(page,320,640);
        shortcutOrder(page,"右Ctrl+V","另存为","复制");
        assertEquals(0,saves[0]);assertEquals(original.toString(),ComboLibrary.read(a,false).toString());
        click(page,"保存全部快捷操作");
        assertEquals(1,saves[0]);assertFalse(page.pending());
        JSONArray saved=ComboLibrary.read(a,false);
        int[] expected={2,1,3,0};
        for(int i=0;i<expected.length;i++)assertEquals(original.get(expected[i]).toString(),saved.get(i).toString());
        assertEquals(mac.toString(),ComboLibrary.read(a,true).toString());
        page=new ShortcutList(a,false,()->fail("unexpected save"));
        layout(page,520,780);shortcutOrder(page,"右Ctrl+V","另存为","复制");
    }

    @Test @Config(shadows=SessionChromeParityTest.FocusedDesktop.class)
    public void shortcutSessionUpdatesStripAndMenuOnlyOnSaveAndNeverSendsKeys() throws Exception {
        OfficeActivity a=Robolectric.buildActivity(OfficeActivity.class).get();
        JSONArray mac=new JSONArray().put(ComboLibrary.entry("","key CMD+V",true))
                .put(ComboLibrary.entry("第二项","key RSHIFT+V",true));
        ComboLibrary.write(a,true,mac);
        Input input=new Input();
        FrameLayout host=new FrameLayout(a);
        ControlPanel panel=new ControlPanel(a,host,input,editing->{});
        try {
            panel.setMacPeer(true);
            panel.setReady(true);
            panel.showTextInput();layout(host,1024,768);
            View previous=required(host,"执行快捷键，⌘+V");
            assertTrue(x(previous)<x(required(host,"执行快捷键，第二项")));
            click(host,"快捷键设置");ShadowLooper.idleMainLooper();
            AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
            View page=dialog.getWindow().getDecorView();
            assertTrue(dialog.isShowing());
            dragShortcut(page,"⌘+V","第二项");ShadowLooper.idleMainLooper();
            shortcutOrder(page,"第二项","⌘+V");
            assertEquals(mac.toString(),ComboLibrary.read(a,true).toString());
            click(page,"保存全部快捷操作");ShadowLooper.idleMainLooper();
            assertFalse(dialog.isShowing());
            panel.showTextInput();layout(host,1024,768);
            assertTrue(x(required(host,"执行快捷键，第二项"))<x(required(host,"执行快捷键，⌘+V")));
            previous.performClick();
            panel.dismissInput();layout(host,1024,768);
            click(host,"展开快捷键和组合操作");click(host,"组合");layout(host,1024,768);
            assertTrue(x(required(host,"执行 第二项，长按编辑"))<x(required(host,"执行 ⌘+V，长按编辑")));
            click(host,"编辑收藏");ShadowLooper.idleMainLooper();
            AlertDialog menu=ShadowAlertDialog.getLatestAlertDialog();
            View choices=menu.getWindow().getDecorView();
            assertTrue(y(required(choices,"第二项"))<y(required(choices,"⌘+V")));
            menu.dismiss();ShadowLooper.idleMainLooper();
            assertTrue(input.events.isEmpty());
        } finally {panel.close();}
    }

    @Test @Config(shadows=SessionChromeParityTest.FocusedDesktop.class)
    public void compactCompatibilityFavoritesKeepFirstActionsAndOrder() throws Exception {
        OfficeActivity a=Robolectric.buildActivity(OfficeActivity.class).get();
        JSONArray keys=new JSONArray();
        for(int i=0;i<8;i++)keys.put(ComboLibrary.entry("顺序测试 "+i,"key F3",false));
        ComboLibrary.write(a,false,keys);
        FrameLayout host=new FrameLayout(a);
        Input input=new Input();
        ControlPanel panel=new ControlPanel(a,host,input,editing->{});
        try {
            panel.setReady(true);
            layout(host,650,720);
            click(host,"展开快捷键和组合操作");click(host,"组合");
            for(int height:new int[]{210,720,210}) {
                layout(host,650,height);
                View first=required(host,"执行 顺序测试 0，长按编辑");
                View last=required(host,"执行 顺序测试 7，长按编辑");
                View strip=(View)first.getParent().getParent();
                assertTrue(strip instanceof android.widget.HorizontalScrollView);
                assertTrue(x(first)<x(last)&&last.getRight()>strip.getWidth());
                if(height==210) {
                    assertEquals(44,strip.getHeight());
                    assertEquals(44,first.getHeight());
                    View actions=required(host,"编辑收藏");
                    assertTrue(y(actions)+actions.getHeight()<=height);
                }
            }
            assertTrue(input.events.isEmpty());
        } finally {panel.close();}
    }

    @Test public void shortcutInterruptedDragAndLongListScrollAreLocal() throws Exception {
        var owner=Robolectric.buildActivity(Activity.class).setup();
        try {
            Activity a=owner.get();
            JSONArray original=new JSONArray();
            for(int i=0;i<48;i++)original.put(ComboLibrary.entry("按键 "+i,"key A",false));
            ComboLibrary.write(a,false,original);
            ShortcutList page=new ShortcutList(a,false,()->fail("unexpected save"));
            a.setContentView(page);ShadowLooper.idleMainLooper();
            assertFalse(required(page,"新建快捷键").isEnabled());
            View handle=rowFor(page,"按键 0");
            View ancestor=handle;
            while(!(ancestor instanceof android.widget.ScrollView))ancestor=(View)ancestor.getParent();
            android.widget.ScrollView scroll=(android.widget.ScrollView)ancestor;
            float start=y(handle)-y(page)+24,edge=y(scroll)-y(page)+scroll.getHeight()-8;
            float left=x(handle)-x(page)+24;
            for(int action:new int[]{MotionEvent.ACTION_DOWN,MotionEvent.ACTION_MOVE,MotionEvent.ACTION_CANCEL}) {
                MotionEvent e=MotionEvent.obtain(0,action*50L,action,left,action==0?start:edge,0);
                try {assertTrue(page.dispatchTouchEvent(e));} finally {e.recycle();}
                if(action==MotionEvent.ACTION_DOWN)ShadowLooper.idleMainLooper(360,java.util.concurrent.TimeUnit.MILLISECONDS);
                if(action==MotionEvent.ACTION_MOVE) {
                    ShadowLooper.idleMainLooper(240,java.util.concurrent.TimeUnit.MILLISECONDS);
                    assertTrue("edge drag must scroll",scroll.getScrollY()>0);
                    assertFalse(page.pending());
                }
            }
            int stopped=scroll.getScrollY();
            ShadowLooper.idleMainLooper(240,java.util.concurrent.TimeUnit.MILLISECONDS);
            assertEquals(stopped,scroll.getScrollY());
            assertFalse(page.pending());assertFalse(handle.isPressed());
            assertEquals(original.toString(),ComboLibrary.read(a,false).toString());
            scroll.scrollTo(0,0);shortcutOrder(page,"按键 0","按键 1","按键 47");
        } finally {owner.pause().stop().destroy();}
    }

    @Test public void shortcutWrappedTitlesCrossShortRowsAndLegacyNamesRemainLiteral() throws Exception {
        Activity a=Robolectric.buildActivity(Activity.class).create().get();
        String longTitle="保存当前项目的另一份副本并打开工作目录";
        JSONArray original=new JSONArray()
                .put(ComboLibrary.entry("Ctrl + S","key CTRL+S",false))
                .put(ComboLibrary.entry(longTitle,"key RCTRL+RSHIFT+RALT+RWIN+PRINTSCREEN",false));
        ComboLibrary.write(a,false,original);
        HandyUi.preferences(a).edit().putString("theme","dark").apply();
        RuntimeEnvironment.setFontScale(1.3f);
        try {
            ShortcutList page=new ShortcutList(a,false,()->fail("unexpected commit"));
            layout(page,320,690);
            render(page,"shortcuts-wrapped-320");
            required(page,"Ctrl + S");assertNull(find(page,"Ctrl+S"));
            View tall=rowFor(page,longTitle),shorter=rowFor(page,"Ctrl + S");
            assertTrue(tall.getHeight()>shorter.getHeight());
            longDrag(page,x(tall)+24,y(tall)+24,-48);layout(page,320,690);
            shortcutOrder(page,longTitle,"Ctrl + S");
            assertEquals(original.toString(),ComboLibrary.read(a,false).toString());
        } finally {RuntimeEnvironment.setFontScale(1f);}
    }

    @Test public void shortcutNamesAreOptionalOnlyForSingleKeyRecipes() throws Exception {
        Activity a=Robolectric.buildActivity(Activity.class).create().get();
        JSONObject imported=new JSONObject().put("macro","按键 RCTRL+Y");
        ComboLibrary.write(a,false,new JSONArray().put(imported));
        JSONObject loaded=ComboLibrary.read(a,false).getJSONObject(0);
        assertEquals("右Ctrl+Y",ComboLibrary.title(loaded,false));
        assertFalse(loaded.has("label"));
        ComboWorkspace recipes=new ComboWorkspace(a,false,false,null);
        layout(recipes,390,640);
        EditText source=(EditText)required(recipes,"组合步骤");
        source.setText("文字 内容\n等待 5");click(recipes,"保存");
        assertEquals(1,ComboLibrary.read(a,false).length());
        source.setText("按键 CTRL+SHIFT+S");click(recipes,"保存");
        JSONArray saved=ComboLibrary.read(a,false);
        assertEquals(2,saved.length());
        assertEquals("Ctrl+Shift+S",ComboLibrary.title(saved.getJSONObject(1),false));
        assertEquals("",ComboLibrary.enteredName(saved.getJSONObject(1)));
        assertEquals(imported.toString(),saved.getJSONObject(0).toString());
        recipes.dispose();
    }

    @Test public void touchSwitchCancelsThePreviousPadAndHidesTheOldPointer() {
        Activity activity=Robolectric.buildActivity(Activity.class).create().get();
        FrameLayout host=new FrameLayout(activity);
        Input remote=new Input();
        SessionOverlay overlay=new SessionOverlay(activity,host,remote,()->{});
        overlay.setReady(true);overlay.setStatsVisible(false);
        overlay.desktopMode(()->{},false,null);
        assertTrue(overlay.canStack());
        layout(host,1024,768);
        View pad=host.getChildAt(1);
        MotionEvent down=MotionEvent.obtain(0,0,MotionEvent.ACTION_DOWN,200,250,0);
        try {assertTrue(host.dispatchTouchEvent(down));} finally {down.recycle();}
        overlay.desktopMode(()->{},false,(x,y)->true);
        assertFalse(overlay.canStack());
        MotionEvent up=MotionEvent.obtain(0,90,MotionEvent.ACTION_UP,200,250,0);
        try {host.dispatchTouchEvent(up);} finally {up.recycle();}
        assertTrue(remote.events.isEmpty());
        assertEquals("触控",overlay.mouseSwitch().getText().toString());
        drag(host,218,200,0,0);
        assertEquals(List.of("down","up"),remote.events);
        overlay.desktopMode(()->{},true,null);
        assertEquals(View.GONE,pad.getVisibility());
        OfficeDesktopView desktop=new OfficeDesktopView(activity);
        OfficeCursorOverlay pointer=new OfficeCursorOverlay(activity,desktop);
        pointer.setDesktop(1024,768);pointer.setPosition(512,384);pointer.setActive(true);
        layout(desktop,1024,768);layout(pointer,1024,768);
        Bitmap image=Bitmap.createBitmap(1024,768,Bitmap.Config.ARGB_8888);
        Canvas canvas=new Canvas(image);
        for(boolean shown:new boolean[]{true,false,true,false}) {
            pointer.setShown(shown);
            image.eraseColor(0);
            pointer.draw(canvas);
            boolean hit=false;
            for(int row=366;row<=430;row++)for(int col=495;col<=560;col++)hit|=image.getPixel(col,row)!=0;
            assertEquals(shown,hit);
            assertFalse(desktop.isCursorShown());
        }
        image.recycle();pointer.close();desktop.close();overlay.close();
    }

    @Test public void cursorTipTracksThePixelCenterAcrossRotationZoomAndKeyboardInsets() throws Exception {
        for (int dpi : new int[]{160,320,420}) {
            Context app=RuntimeEnvironment.getApplication();
            Configuration config=new Configuration(app.getResources().getConfiguration());
            config.densityDpi=dpi;
            checkPointer(new ContextThemeWrapper(app.createConfigurationContext(config),
                    android.R.style.Theme_Material_NoActionBar),dpi);
        }
    }

    private static void checkPointer(Context activity,int dpi) throws Exception {
        OfficeDesktopView desktop=new OfficeDesktopView(activity);
        OfficeCursorOverlay cursor=new OfficeCursorOverlay(activity,desktop);
        cursor.setDesktop(1661,1080);
        cursor.setActive(true);
        assertEquals(dpi,cursor.getResources().getDisplayMetrics().densityDpi);
        int x=830,y=540;
        Bitmap actual=Bitmap.createBitmap(64,64,Bitmap.Config.ARGB_8888);
        Bitmap expected=Bitmap.createBitmap(64,64,Bitmap.Config.ARGB_8888);
        try {
            for(int[] window:new int[][]{{390,844},{844,390},{1180,820},{820,1180},{844,190}}) {
                int w=window[0],h=window[1];
                layout(desktop,w,h);
                layout(cursor,w,h);
                desktop.fitToScreen();
                cursor.setPosition(x,y);
                for(int state=0;state<4;state++) {
                    switch(state) {
                        case 1 -> desktop.pinch(w/2f,h/2f,w/2f,h/2f,3.5f);
                        case 2 -> {desktop.fitToScreen();desktop.stretchWindow(true);}
                        case 3 -> {desktop.stretchWindow(false);cursor.reading(true);}
                    }
                    DesktopViewport v=desktop.viewport();
                    float px=v.screenX(x+.5f),py=v.screenY(y+.5f);
                    assertEquals((y<<16)|x,v.pixelAt(px,py));
                    for(int size=0;size<3;size++) {
                        cursor.setPointerSize(size);
                        float unit=(size==0?.8f:size==1?1f:1.33f)*dpi/160f;
                        expected.eraseColor(0);
                        new OfficeDesktopView.PointerGlyph().draw(new Canvas(expected),
                                new android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG),16,16,unit);
                        assertEquals("white core",0xffffffff,expected.getPixel(16+Math.round(4*unit),16+Math.round(7*unit)));
                        for(boolean viewer:new boolean[]{false,true}) {
                            cursor.setEdgeMarker(viewer);
                            actual.eraseColor(0);
                            Canvas c=new Canvas(actual);
                            c.translate(16-px,16-py);
                            cursor.draw(c);
                            assertTrue(w+"x"+h+" mode "+state+" size "+size+" viewer "+viewer,
                                    expected.sameAs(actual));
                            String frames=System.getProperty("handyTabletFrames");
                            if(frames!=null&&!viewer&&dpi==420&&w==390&&state==0) {
                                File dir=new File(frames);
                                if(!dir.isDirectory())assertTrue(dir.mkdirs()||dir.isDirectory());
                                File file=new File(dir,"cursor-tip-"+size+".png");
                                try(FileOutputStream out=new FileOutputStream(file)) {
                                    assertTrue(actual.compress(Bitmap.CompressFormat.PNG,100,out));
                                }
                            }
                        }
                    }
                }
                cursor.reading(false);
            }
            cursor.setDesktop(1920,1080);
            actual.eraseColor(0);
            Canvas blank=new Canvas(actual);
            blank.translate(16-desktop.screenX(x),16-desktop.screenY(y));
            cursor.draw(blank);
            expected.eraseColor(0);
            assertTrue(expected.sameAs(actual));
        } finally {cursor.close();desktop.close();actual.recycle();expected.recycle();}
    }

    private static Context context(int w,int h,float font) {
        Context app=RuntimeEnvironment.getApplication();
        Configuration c=new Configuration(app.getResources().getConfiguration());
        c.screenWidthDp=w;c.screenHeightDp=h;c.smallestScreenWidthDp=Math.min(w,h);
        c.densityDpi=160;c.fontScale=font;c.orientation=w>h?2:1;
        return new ContextThemeWrapper(app.createConfigurationContext(c),android.R.style.Theme_Material_NoActionBar);
    }
    private static ComputerDetails computer(int id) {
        ComputerDetails item=new ComputerDetails();
        item.uuid="sample-"+id;
        item.name=id==1?"工作电脑":"MacBook Pro";
        item.state=ComputerDetails.State.ONLINE;
        item.pairState=PairingManager.PairState.PAIRED;
        item.serverCert=new Token(id);
        item.activeAddress=item.localAddress=new ComputerDetails.AddressTuple("192.0.2."+id,47989);
        return item;
    }
    private static void resize(HandyWorkspace home,int w,int h) throws Exception {
        layout(home,w,h);
        // Detached views do not receive the posted resize callback.
        var method=HandyWorkspace.class.getDeclaredMethod("build");
        method.setAccessible(true);method.invoke(home);
        layout(home,w,h);
    }
    @Test public void portraitListLandscapeSplitAndFilesFollowTheSelectedIdentity() throws Exception {
        List<String> sent=new ArrayList<>();
        Context app=context(768,1024,1f);
        HandyUi.preferences(app).edit().putString("selection","stream/sample-1").commit();
        HandyWorkspace home=new HandyWorkspace(app,(action,t,anchor)->sent.add(action+" "+t.uuid));
        List<ComputerDetails> computers=List.of(computer(1),computer(2));
        HandyDevices.remember(app,computers.get(0).serverCert,"tower");
        HandyDevices.remember(app,computers.get(1).serverCert,"pro");
        home.submit(computers);home.submit(computers);
        layout(home,768,1024);
        assertNull(find(home,"文件传输"));
        assertNull(find(home,"连接桌面"));
        render(home,"devices-portrait");
        click(home,"选择 MacBook Pro，状态未知");
        layout(home,768,1024);
        assertTrue(sent.isEmpty());
        assertNull(find(home,"选择 工作电脑，状态未知"));
        render(home,"details-portrait");
        click(home,"连接桌面");click(home,"鼠标与键盘");click(home,"浏览 MacBook Pro 的文件");
        assertEquals(List.of("desktop sample-2","controller sample-2","files sample-2"),sent);
        resize(home,1024,768);
        render(home,"devices-landscape");
        View row=required(home,"选择 MacBook Pro，状态未知");
        assertTrue(row.isSelected());
        assertTrue(x(row)+row.getWidth()<x(required(home,"连接桌面")));
        View stale=required(home,"浏览 MacBook Pro 的文件");
        click(home,"选择 工作电脑，状态未知");
        layout(home,1024,768);
        assertTrue(stale.performClick());
        assertEquals(3,sent.size());
        click(home,"浏览 工作电脑 的文件");
        assertEquals("files sample-1",sent.get(3));
        resize(home,768,1024);
        assertNotNull(find(home,"浏览 工作电脑 的文件"));
        assertTrue(home.backToDevices());
        layout(home,768,1024);
        assertTrue(required(home,"选择 工作电脑，状态未知").isSelected());
        assertFalse(home.backToDevices());
        assertEquals(4,sent.size());
    }
    @Test public void phoneRetainsIndependentMouseAndFileList() throws Exception {
        for(int[] size:new int[][]{{390,844},{844,390},{640,320}}) {
            Context app=context(size[0],size[1],1f);
            HandyWorkspace home=new HandyWorkspace(app,(act,t,anchor)->{});
            home.submit(List.of(computer(1),computer(2)));
            layout(home,size[0],size[1]);
            View selected=required(home,"选择 工作电脑，状态未知");
            if(size[0]<600) {
                assertNull(find(home,"连接桌面"));
                assertNull(find(home,"鼠标与键盘"));
                render(home,"list-"+size[0]);
                assertTrue(selected.performClick());
                layout(home,size[0],size[1]);
                assertNull(find(home,"选择 工作电脑，状态未知"));
            } else {
                assertTrue(selected.performClick());
                layout(home,size[0],size[1]);
                assertSame(selected,required(home,"选择 工作电脑，状态未知"));
            }
            assertNotNull(find(home,"鼠标与键盘"));assertNotNull(find(home,"文件传输"));
            assertNotNull(find(home,"连接桌面"));
            render(home,"phone-"+size[0]);
            if(size[0]<600) {
                assertTrue(home.backToDevices());
                layout(home,size[0],size[1]);
                assertTrue(required(home,"选择 工作电脑，状态未知").isSelected());
                assertFalse(home.backToDevices());
            }
        }
    }

    // Deliberately not parseable as a real certificate. The workspace must only hash its DER bytes.
    static final class Token extends X509Certificate {
        final int i;
        Token(int index) {i=index;}
        public byte[] getEncoded() {return new byte[]{0x49,0x44,(byte)i};}
        public String toString() {return "synthetic";}
        public void checkValidity() {} public void checkValidity(Date d) {}
        public void verify(PublicKey k) {} public void verify(PublicKey k, String p) {}
        public Principal getIssuerDN(){return null;} public Principal getSubjectDN(){return null;}
        public int getVersion(){return 0;} public BigInteger getSerialNumber(){return null;}
        public Date getNotAfter(){return null;} public Date getNotBefore(){return null;}
        public byte[] getTBSCertificate(){return null;} public byte[] getSignature(){return null;}
        public String getSigAlgName(){return null;} public String getSigAlgOID(){return null;}
        public byte[] getSigAlgParams(){return null;} public boolean[] getIssuerUniqueID(){return null;}
        public boolean[] getSubjectUniqueID(){return null;} public boolean[] getKeyUsage(){return null;}
        public int getBasicConstraints(){return -1;} public PublicKey getPublicKey(){return null;}
        public boolean hasUnsupportedCriticalExtension(){return false;}
        public Set<String> getCriticalExtensionOIDs(){return null;}
        public Set<String> getNonCriticalExtensionOIDs(){return null;}
        public byte[] getExtensionValue(String key){return null;}
    }
}
