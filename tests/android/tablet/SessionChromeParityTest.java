package com.limelight.control;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Application;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.os.SystemClock;
import android.provider.Settings;
import android.view.View;
import android.view.ViewGroup;
import android.view.accessibility.AccessibilityNodeInfo;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.ScrollView;
import android.widget.TextView;

import com.limelight.ui.HandyUi;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;
import org.robolectric.shadows.ShadowAlertDialog;
import org.robolectric.shadows.ShadowLooper;

import java.lang.reflect.Field;
import java.io.File;
import java.io.FileOutputStream;
import java.util.concurrent.TimeUnit;

import static org.junit.Assert.*;

/** Detached synthetic views. No transport is started and no real desktop, IME or clipboard is used. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk=34,application=Application.class,qualifiers="sw390dp-w390dp-h844dp-port-mdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class SessionChromeParityTest {
    private static final Runnable NONE=()->{};
    private static void layout(View root,int w,int h) {
        for(int i=0;i<4;i++) {
            root.forceLayout();
            root.measure(View.MeasureSpec.makeMeasureSpec(w,View.MeasureSpec.EXACTLY),
                    View.MeasureSpec.makeMeasureSpec(h,View.MeasureSpec.EXACTLY));
            root.layout(0,0,w,h);
        }
    }
    private static void render(View root,String name) throws Exception {
        String path=System.getProperty("handyTabletFrames");
        if(path==null)return;
        File dir=new File(path);
        assertTrue(dir.isDirectory()||dir.mkdirs());
        Bitmap frame=Bitmap.createBitmap(root.getWidth(),root.getHeight(),Bitmap.Config.ARGB_8888);
        try(FileOutputStream out=new FileOutputStream(new File(dir,"session-"+name+".png"))) {
            Canvas canvas=new Canvas(frame);
            canvas.drawColor(0xff415064);
            root.draw(canvas);
            assertTrue(frame.compress(Bitmap.CompressFormat.PNG,100,out));
        } finally {frame.recycle();}
    }
    private static void field(OfficeActivity activity,String name,Object value) throws Exception {
        Field field=OfficeActivity.class.getDeclaredField(name);
        field.setAccessible(true);
        field.set(activity,value);
    }
    private static View find(View root,String title) {
        if(root.getVisibility()!=View.VISIBLE)return null;
        if(title.equals(String.valueOf(root.getContentDescription()))||
                root instanceof TextView text&&title.contentEquals(text.getText()))return root;
        if(root instanceof ViewGroup children)for(int i=0;i<children.getChildCount();i++) {
            View target=find(children.getChildAt(i),title);
            if(target!=null)return target;
        }
        return null;
    }
    private static View required(View root,String title) {
        View item=find(root,title);
        assertNotNull(title,item);
        return item;
    }
    private static void click(View root,String title) {
        View item=required(root,title);
        assertTrue(title,item.isEnabled()&&item.performClick());
    }
    private static View flyout(FrameLayout root) {
        View rail=root.getChildAt(1);
        ViewGroup layer=(ViewGroup)root.getChildAt(root.getChildCount()-1);
        View sheet=layer.getChildAt(0);
        assertEquals(Math.min(316,layer.getWidth()-102),sheet.getWidth());
        assertTrue(sheet.getX()>=12);
        assertEquals(8,rail.getX()-layer.getX()-sheet.getX()-sheet.getWidth(),.5f);
        assertTrue(sheet.getY()>=12&&sheet.getY()+sheet.getHeight()<=layer.getHeight()-12);
        return sheet;
    }
    private static TabletSessionTools tools(Activity a,FrameLayout root,Runnable rotation) {
        TabletSessionTools tools=new TabletSessionTools(a,root,new OfficeActivity.Session.ToolState(),
                NONE,NONE,NONE,NONE,NONE,NONE,rotation,null);
        tools.render(true,"鼠标",true);
        return tools;
    }

    @Test public void railFitsBothDevicesWithFixedCollapseAndRealIcons() throws Exception {
        Activity a=Robolectric.buildActivity(Activity.class).create().get();
        for(String theme:new String[]{"light","dark"}) {
            HandyUi.preferences(a).edit().putString("theme",theme).apply();
            FrameLayout root=new FrameLayout(a);
            TabletSessionTools tools=tools(a,root,NONE);
            View group=root.getChildAt(0);
            ViewGroup rail=(ViewGroup)root.getChildAt(1);
            for(int[] size:new int[][]{{390,844,0},{844,390,44},{320,568,44},{568,240,0},
                    {280,220,0},{768,1024,44},{1024,768,0},{568,280,54}}) {
                tools.reserve(size[2]);
                layout(root,size[0],size[1]);
                assertEquals(104,group.getWidth());
                assertEquals(48,group.getHeight());
                assertEquals(70,rail.getWidth());
                assertEquals(size[0]-12,rail.getX()+rail.getWidth(),.5f);
                View end=required(root,"断开");
                assertEquals(52,end.getWidth());
                assertEquals(48,end.getHeight());
                assertTrue(rail.getY()>=end.getY()+end.getHeight()+16);
                assertTrue(rail.getY()+rail.getHeight()<=size[1]-size[2]);
                assertTrue(rail.getChildAt(0) instanceof ScrollView);
                assertEquals(0,rail.getChildAt(0).getHeight()%required(rail,"画面").getHeight());
                assertSame(rail,required(rail,"收起工具栏").getParent());
                assertNull(find(rail,"旋转"));
                for(String label:new String[]{"画面","操作方式，鼠标","输入","收起工具栏"}) {
                    ViewGroup slot=(ViewGroup)required(rail,label);
                    assertEquals(58,slot.getWidth());
                    assertTrue(slot.getHeight()>=44&&slot.getHeight()<=56);
                    assertNotNull(((ImageView)slot.getChildAt(0)).getDrawable());
                    assertEquals(0xffffffff,((TextView)slot.getChildAt(1)).getCurrentTextColor());
                }
                click(rail,"收起工具栏");
                layout(root,size[0],size[1]);
                assertNull(find(root,"断开"));
                assertNull(find(rail,"输入"));
                assertEquals(44,rail.getWidth());
                assertEquals(60,rail.getHeight());
                if(size[0]==390)render(root,"folded-"+theme);
                click(rail,"展开工具栏");
            }
            tools.close();
            assertEquals(0,root.getChildCount());
        }
    }

    @Test public void viewerKeepsLocalRotationAndDismissedPanelsCannotAct() throws Exception {
        Activity a=Robolectric.buildActivity(Activity.class).create().get();
        FrameLayout root=new FrameLayout(a);
        int[] clicks={0};
        TabletSessionTools tools=tools(a,root,()->clicks[0]++);
        tools.render(true,"鼠标",false);
        layout(root,320,568);
        assertNull(find(root,"输入"));
        assertNull(find(root,"操作方式，鼠标"));
        View rail=root.getChildAt(1);
        assertTrue(tools.show("画面 · 接收 1920 × 1080",new String[0],new Runnable[0],null));
        layout(root,320,568);
        View old=required(root,"旋转");
        assertTrue(required(rail,"画面").isSelected());
        View panel=((ViewGroup)root.getChildAt(root.getChildCount()-1)).getChildAt(0);
        assertEquals(8,rail.getX()-panel.getX()-panel.getWidth(),1f);
        render(root,"viewer-320");
        assertTrue(old.performClick());
        assertEquals(1,clicks[0]);
        assertFalse(required(rail,"画面").isSelected());
        assertTrue(tools.show("分辨率\n本次临时调整",new String[]{"原始","1920 × 1080"},
                new Runnable[]{NONE,NONE},null,1));
        assertTrue(required(root,"1920 × 1080").isSelected());
        assertFalse(required(root,"原始").isSelected());
        required(root,"返回画面");
        layout(root,320,568);
        render(root,"resolution-320");
        old.performClick();
        assertEquals(1,clicks[0]);
        tools.close();
        old.performClick();
        assertEquals(1,clicks[0]);
    }

    @Test public void pointerChipsAndSwitchLosePermissionTogether() throws Exception {
        OfficeActivity a=Robolectric.buildActivity(OfficeActivity.class).get();
        OfficeActivity.Session session=new OfficeActivity.Session(a,"test.invalid",new TabletUiTest.Token(56));
        session.controlsEnabled=true;
        field(a,"session",session);
        field(a,"resumed",true);
        field(a,"windowFocused",true);
        field(a,"cursor",new OfficeCursorOverlay(a,new OfficeDesktopView(a)));
        FrameLayout root=new FrameLayout(a);
        TabletSessionTools tools=tools(a,root,NONE);
        int[] calls={0};
        assertTrue(tools.show("画面 · 接收 1920 × 1080",
                new String[]{"调整分辨率\n实际 1920 × 1080","浏览画面 · 单指平移，双指缩放","重置本机画面缩放","设置"},
                new Runnable[]{NONE,NONE,NONE,NONE},null));
        layout(root,768,1024);
        assertTrue(required(root,"自动均衡").isSelected());
        flyout(root);
        render(root,"picture-768");
        assertTrue(tools.show("操作方式 · 滑动移动指针",
                new String[]{"使用鼠标","使用触控","悬停（Hover）· 开","光标大小 · 标准"},
                new Runnable[]{NONE,()->calls[0]++,NONE,NONE},null,0));
        layout(root,390,844);
        required(root,"鼠标与触控");
        assertTrue(required(root,"标准").isSelected());
        flyout(root);
        render(root,"pointer-390");
        View touch=required(root,"使用触控");
        assertFalse(touch.isSelected());
        assertTrue(required(root,"使用鼠标").isSelected());
        for(String choice:new String[]{"使用鼠标","使用触控","标准"}) {
            ViewGroup row=(ViewGroup)required(root,choice);
            assertEquals(row.getChildAt(0).getLeft(),row.getWidth()-row.getChildAt(2).getRight(),1f);
        }
        AccessibilityNodeInfo toggle=required(root,"悬停").createAccessibilityNodeInfo();
        assertTrue(toggle.isCheckable()&&toggle.isChecked());
        assertNull(find(root,"显示鼠标"));
        assertNull(find(root,"双指滚动"));
        assertTrue(tools.show("操作方式 · 指下点按与拖动",
                new String[]{"使用鼠标","使用触控","显示鼠标 · 关","光标大小 · 标准"},
                new Runnable[]{NONE,NONE,NONE,NONE},null,1));
        layout(root,844,390);
        assertFalse(required(root,"显示鼠标").createAccessibilityNodeInfo().isChecked());
        assertNull(find(root,"悬停"));
        required(root,"在触控位置显示光标");
        render(root,"touch-844");
        assertTrue(tools.show("双指滚动",new String[]{"自动","精细","整格"},
                new Runnable[]{NONE,()->calls[0]++,NONE},null,0));
        layout(root,844,390);
        required(root,"返回设置");
        assertNull(find(root,"返回鼠标与触控"));
        View staleScroll=required(root,"精细");
        session.controlsEnabled=false;
        tools.render(true,"鼠标",false);
        assertFalse(tools.showingPanel());
        assertNull(find(root,"鼠标与触控"));
        staleScroll.performClick();
        touch.performClick();
        assertEquals(0,calls[0]);
        tools.close();
    }

    @Test public void attachedFlyoutHonoursInsetsAfterAnimationAndWithMotionDisabled() throws Exception {
        var owner=Robolectric.buildActivity(Activity.class).setup();
        Activity a=owner.get();
        FrameLayout stage=new FrameLayout(a),root=new FrameLayout(a);
        root.setPadding(8,10,12,6);
        stage.addView(root,new FrameLayout.LayoutParams(390,600));
        a.setContentView(stage);
        TabletSessionTools tools=tools(a,root,NONE);
        try {
            for(boolean animate:new boolean[]{true,false}) {
                // Settings are Robolectric's isolated in-memory service.
                Settings.Global.putFloat(a.getContentResolver(),Settings.Global.ANIMATOR_DURATION_SCALE,animate?1f:0f);
                Settings.Global.putFloat(a.getContentResolver(),Settings.Global.TRANSITION_ANIMATION_SCALE,animate?1f:0f);
                assertEquals(animate,HandyMotion.enabled(a));
                assertTrue(tools.show("操作方式 · 滑动移动指针",
                        new String[]{"使用鼠标","使用触控","悬停（Hover）· 开"},
                        new Runnable[]{NONE,NONE,NONE},null,0));
                View panel=((ViewGroup)root.getChildAt(root.getChildCount()-1)).getChildAt(0);
                assertTrue(panel.isAttachedToWindow());
                assertEquals(animate?8f:0f,panel.getTranslationX(),.01f);
                ShadowLooper.idleMainLooper(400,TimeUnit.MILLISECONDS);
                assertEquals(0f,panel.getTranslationX(),.01f);
                assertEquals(1f,panel.getAlpha(),.01f);
                flyout(root);
                render(root,animate?"pointer-motion":"pointer-reduced");
                tools.dismiss();
                ShadowLooper.idleMainLooper(400,TimeUnit.MILLISECONDS);
            }
        } finally {
            tools.close();
            Settings.Global.putFloat(a.getContentResolver(),Settings.Global.ANIMATOR_DURATION_SCALE,1f);
            Settings.Global.putFloat(a.getContentResolver(),Settings.Global.TRANSITION_ANIMATION_SCALE,1f);
            owner.pause().stop().destroy();
        }
    }

    @Test public void summaryHasThreeReadingsAndOnlyExpandsOnRequest() throws Exception {
        Activity a=Robolectric.buildActivity(Activity.class).create().get();
        FrameLayout root=new FrameLayout(a);
        TabletSessionTools tools=tools(a,root,NONE);
        layout(root,1024,768);
        tools.rate("123 KB/s","17 帧/秒","累计 8 MB");
        Field field=TabletSessionTools.class.getDeclaredField("timing");
        field.setAccessible(true);
        ((DesktopTiming)field.get(tools)).report(999,SystemClock.elapsedRealtime());
        assertTrue(tools.status("累计 8 MB","分阶段诊断"));
        layout(root,1024,768);
        View panel=((ViewGroup)root.getChildAt(root.getChildCount()-1)).getChildAt(0);
        assertEquals(340,panel.getWidth());
        assertEquals(12,panel.getX(),.5f);
        assertEquals(66,panel.getY(),.5f);
        for(String text:new String[]{"TCP 往返","下载","接收帧率","<1 ms","123 KB/s","17 帧/秒"})
            required(root,text);
        assertNull(find(root,"累计 8 MB"));
        assertNull(find(root,"分阶段诊断"));
        render(root,"signal-1024");
        click(root,"详细诊断");
        layout(root,1024,768);
        assertEquals(536,panel.getWidth());
        render(root,"diagnostics-1024");
        required(root,"累计 8 MB");
        required(root,"分阶段诊断");
        tools.rate("44 KB/s","0 帧/秒","累计 9 MB");
        required(root,"累计 9 MB");
        required(root,"0 帧/秒");
        assertNull(find(root,"累计 8 MB"));
        click(root,"收起诊断");
        layout(root,1024,768);
        assertEquals(340,panel.getWidth());
        tools.rate("—","—","");
        assertNull(find(root,"<1 ms"));
        assertNull(find(root,"44 KB/s"));
        assertNull(find(root,"0 帧/秒"));
        required(root,"连接状态，暂无往返数据");
        tools.close();
        HandyUi.preferences(a).edit().putString("theme","light").apply();
        tools=tools(a,root,NONE);
        layout(root,320,568);
        assertTrue(tools.status("累计 0 B","暂无样本"));
        layout(root,320,568);
        render(root,"signal-320-light");
        assertEquals(44,required(root,"关闭连接状态").getWidth());
        tools.close();
    }

    @Test public void acceptedPicturesAreSeparateFromDisplayedUpdatesAndResetOnPause() {
        OfficeActivity a=Robolectric.buildActivity(OfficeActivity.class).get();
        OfficeActivity.Session session=new OfficeActivity.Session(a,"test.invalid",new TabletUiTest.Token(57));
        SessionOverlay overlay=new SessionOverlay(a,new FrameLayout(a),session.connection,NONE);
        String[] last={""};
        try {
            overlay.setDeliverySource(()->"更新 47 次/秒");
            overlay.setTabletMeter((download,received,detail)->last[0]=received);
            overlay.beginSession();
            assertEquals("—",last[0]);
            overlay.receivedFrame();overlay.receivedFrame();
            ShadowLooper.idleMainLooper(1,TimeUnit.SECONDS);
            assertEquals("2 帧/秒",last[0]);
            assertTrue(overlay.statusSummary().contains("更新 47 次/秒"));
            overlay.pause();
            assertEquals("—",last[0]);
            overlay.receivedFrame();
            overlay.resume();
            ShadowLooper.idleMainLooper(1,TimeUnit.SECONDS);
            assertEquals("0 帧/秒",last[0]);
        } finally {overlay.close();}
    }

    @Test public void shortcutTrayUsesRealDirectionsAndReleasesTheSelectedModifier() throws Exception {
        OfficeActivity a=Robolectric.buildActivity(OfficeActivity.class).get();
        FrameLayout root=new FrameLayout(a);
        int[] keys={0};
        RemoteInput sink=new RemoteInput() {
            public void sendMouseMove(short x,short y){fail();}
            public void sendMouseButtonDown(byte button){fail();}
            public void sendMouseButtonUp(byte button){fail();}
            public void sendMouseScroll(byte clicks){fail();}
            public void sendMouseHighResScroll(short amount){fail();}
            public void sendMouseHighResHScroll(short amount){fail();}
            public void sendUtf8Text(String text){fail();}
            public void sendKeyboardInput(short code,byte direction,byte modifiers,byte flags){keys[0]++;}
        };
        ControlPanel panel=new ControlPanel(a,root,sink,editing->{});
        try {
            panel.setMacPeer(true);
            panel.setReady(true);
            layout(root,390,844);
            click(root,"展开快捷键和组合操作");
            click(root,"按键");
            layout(root,390,844);
            for(String name:new String[]{"向左","向上","向下","向右"}) {
                TextView arrow=(TextView)required(root,name);
                assertSame(SessionArt77.Key.class,arrow.getClass());
                assertEquals(0,arrow.getText().length());
                assertTrue(arrow.isEnabled());
            }
            assertEquals(0,keys[0]);
            TextView modifier=(TextView)required(root,"Control");
            assertNotNull(modifier.getCompoundDrawablesRelative()[0]);
            assertTrue(modifier.performClick());
            assertTrue(modifier.isSelected());
            assertEquals(1,keys[0]);
            render(root,"shortcuts-390");
            panel.setReady(false);
            assertFalse(modifier.isSelected());
            assertFalse(modifier.isEnabled());
            assertEquals(2,keys[0]);
        } finally {panel.close();}
    }

    @Test public void pickerSeparatesSwitchAndDisconnect() throws Exception {
        OfficeActivity a=Robolectric.buildActivity(OfficeActivity.class).get();
        OfficeActivity.Session session=new OfficeActivity.Session(a,"test.invalid",new TabletUiTest.Token(58));
        OfficeSessionMenu.show(a,session);
        AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
        try {
            View root=dialog.getWindow().getDecorView();
            required(root,"切换电脑");
            required(root,"连接另一台电脑");
            required(root,"当前");
            String title=session.title();
            View end=required(root,"断开 "+title);
            String mode=session.connection.canUseInput()?"显示与控制":"仅显示";
            View select=required(root,"当前会话 "+title+"，当前，"+mode);
            assertNotSame(select,end.getParent());
            assertTrue(select.isSelected());
            assertEquals("",((TextView)end).getText().toString());
            View content=(View)required(root,"完成").getParent().getParent();
            content.measure(View.MeasureSpec.makeMeasureSpec(318,View.MeasureSpec.EXACTLY),
                    View.MeasureSpec.makeMeasureSpec(600,View.MeasureSpec.AT_MOST));
            content.layout(0,0,318,content.getMeasuredHeight());
            render(content,"picker");
            click(root,"完成");
            assertFalse(dialog.isShowing());
            assertFalse(session.closed);
        } finally {dialog.dismiss();}
    }
}
