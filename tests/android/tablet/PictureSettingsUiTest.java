package com.limelight.control;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Application;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ImageView;
import android.widget.TextView;

import com.limelight.ui.HandyUi;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;
import org.robolectric.shadows.ShadowAlertDialog;

import java.lang.reflect.Field;
import java.security.cert.X509Certificate;

import static org.junit.Assert.*;

/** Runs the actual preference editor, still-image capture and transition UI over synthetic pixels only. */
@RunWith(org.robolectric.RobolectricTestRunner.class)
@Config(sdk=34,application=Application.class,qualifiers="sw360dp-w640dp-h360dp-land-mdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class PictureSettingsUiTest {
    private ActivityController<Activity> host;
    private Activity activity;
    private final X509Certificate win=new TabletUiTest.Token(24),mac=new TabletUiTest.Token(25);
    private final String client="c".repeat(64);
    private int saves;
    private boolean paired;

    @Before public void setUp() {
        host=Robolectric.buildActivity(Activity.class).setup();
        activity=host.get();
        paired=true;
        HandyDevices.remember(activity,win,"tower");
        HandyDevices.remember(activity,mac,"pro");
    }
    @After public void close() {host.pause().stop().destroy();}
    private static void idle(){org.robolectric.shadows.ShadowLooper.idleMainLooper();}
    private static View find(View root,String text) {
        if(text.contentEquals(String.valueOf(root.getContentDescription()))||
                root instanceof TextView&&text.contentEquals(((TextView)root).getText()))return root;
        if(root instanceof ViewGroup) {
            ViewGroup group=(ViewGroup)root;
            for(int i=0;i<group.getChildCount();i++) {
                View item=find(group.getChildAt(i),text);
                if(item!=null)return item;
            }
        }
        return null;
    }
    private static View content(AlertDialog dialog) {return dialog.getWindow().getDecorView();}
    private static void click(View root,String text) {
        View item=find(root,text);assertNotNull(text,item);
        while(!item.isClickable()&&item.getParent() instanceof View)item=(View)item.getParent();
        assertTrue(text,item.performClick());idle();
    }
    private AlertDialog edit(X509Certificate pin,String id) {
        PictureSettings.show(HandyUi.of(activity),pin,id,()->saves++,()->paired);idle();
        AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
        assertNotNull(dialog);
        return dialog;
    }
    private static void choose(AlertDialog parent,String label,int index) {
        click(content(parent),label);
        AlertDialog menu=ShadowAlertDialog.getLatestAlertDialog();
        assertNotSame(parent,menu);
        assertTrue(menu.getListView().performItemClick(null,index,index));idle();
    }
    private static void done(AlertDialog editor,boolean save) {
        click(content(editor),save?"保存":"取消");
        assertFalse(editor.isShowing());
    }
    @Test public void savedWindowsOverridesOnlyChangeAfterConfirmation() {
        PictureSettings.viewport(activity,win,true);
        AlertDialog editor=edit(win,client);
        choose(editor,"画面策略",2);
        choose(editor,"桌面分辨率",3);
        click(content(editor),"更多设置");
        click(content(editor),"30 帧/秒");
        assertTrue(PictureSettings.load(activity,win,true).defaults(true));
        done(editor,true);
        OfficePicture saved=PictureSettings.load(activity,win,true);
        assertEquals("office",saved.strategy);assertEquals(3,saved.resolution);
        assertEquals(30,saved.refresh);assertEquals(-1,saved.rate);assertEquals(1,saves);
        assertTrue(PictureSettings.load(activity,mac,true).defaults(true));
        assertTrue(PictureSettings.load(activity,win,false).defaults(false));
        AlertDialog next=edit(win,client);
        choose(next,"桌面分辨率",4);done(next,false);
        assertEquals(3,PictureSettings.load(activity,win,true).resolution);
        PictureSettings.resolution(activity,win,true,3,0);
        assertEquals(0,PictureSettings.load(activity,win,true).resolution);
        PictureSettings.resolution(activity,win,true,0,4);
        assertEquals("a temporary choice cannot opt into remembering",0,PictureSettings.load(activity,win,true).resolution);
    }
    @Test public void macAndUnknownCapabilityHideUnsupportedSizes() {
        AlertDialog editor=edit(mac,client);
        assertNull(find(content(editor),"桌面分辨率"));
        click(content(editor),"更多设置");click(content(editor),"60 帧/秒");
        done(editor,true);
        assertEquals(60,PictureSettings.load(activity,mac,true).refresh);
        PictureSettings.viewport(activity,win,false);
        editor=edit(win,client);
        assertNull(find(content(editor),"桌面分辨率"));done(editor,false);
        PictureSettings.viewport(activity,win,true);
        editor=edit(win,client);
        assertNotNull(find(content(editor),"桌面分辨率"));done(editor,false);
    }
    @Test public void staleApprovalOrAnotherPreferenceEditCannotOverwriteSettings() {
        AlertDialog editor=edit(win,client);
        choose(editor,"画面策略",1);
        paired=false;done(editor,true);
        assertEquals(0,saves);assertTrue(PictureSettings.load(activity,win,true).defaults(true));
        paired=true;
        editor=edit(win,client);
        choose(editor,"画面策略",3);
        PictureSettings.policy(activity,win,true,null,2048,-1);
        done(editor,true);
        OfficePicture saved=PictureSettings.load(activity,win,true);
        assertEquals(0,saves);assertEquals(2048,saved.rate);assertTrue(saved.strategy.isEmpty());
        PictureSettings.policy(activity,win,true,"office",-1,-1);
        saved=PictureSettings.load(activity,win,true);
        assertEquals("office",saved.strategy);assertEquals(2048,saved.rate);
        PictureSettings.forget(activity,win,true);
        assertTrue(PictureSettings.load(activity,win,true).defaults(true));
    }
    @Test public void legacyDesktopUsesItsOwnSettings() {
        AlertDialog editor=edit(win,null);
        choose(editor,"桌面分辨率",2);
        choose(editor,"画面策略",1);
        done(editor,true);
        OfficePicture picture=PictureSettings.load(activity,win,false);
        assertEquals(4,picture.resolution);assertEquals("auto",picture.strategy);
        assertTrue(PictureSettings.load(activity,win,true).defaults(true));
        PictureSettings.resolution(activity,win,false,4,0);
        assertEquals(0,PictureSettings.load(activity,win,false).resolution);
        PictureSettings.forget(activity,win,false);
        assertEquals(-1,PictureSettings.load(activity,win,false).resolution);
    }
    private static void set(OfficeDesktopView view,String field,Object value)throws Exception {
        Field f=OfficeDesktopView.class.getDeclaredField(field);f.setAccessible(true);f.set(view,value);
    }
    @Test public void stillIsBoundedIdentityScopedAndDoesNotIssueDrawingReceipts() throws Exception {
        OfficeDesktopView desktop=new OfficeDesktopView(activity);
        desktop.layout(0,0,1920,1080);
        desktop.setDesktopSize(1920,1080);
        Bitmap source=Bitmap.createBitmap(1920,1080,Bitmap.Config.ARGB_8888);
        source.eraseColor(Color.MAGENTA);
        set(desktop,"desktop",source);
        OfficeStill incomplete=OfficeStill.capture(win,client,false,desktop,null,false,false);
        assertNotNull(incomplete);assertNull(incomplete.image);
        set(desktop,"completeComposite",true);
        desktop.pinch(960,540,960,540,2);
        int[] receipts={0};
        desktop.afterDraw(()->receipts[0]++);
        OfficeStill still=OfficeStill.capture(win,client,false,desktop,null,false,false);
        assertNotNull(still);assertNotNull(still.image);
        OfficeStill cropOnly=OfficeStill.viewportOnly(mac,client,false,desktop);
        assertNotNull(cropOnly);assertNull(cropOnly.image);
        assertEquals(2f,cropOnly.crop.factor(),.001f);
        assertTrue(cropOnly.matches(mac,client,false));
        assertFalse(cropOnly.matches(win,client,false));
        assertSame(cropOnly,OfficeStill.dropPixels(cropOnly));
        OfficeStill trimmed=OfficeStill.dropPixels(still);
        assertNotNull(trimmed);assertNull(trimmed.image);
        assertSame(still.crop,trimmed.crop);
        assertTrue(trimmed.matches(win,client,false));
        assertFalse(trimmed.matches(mac,client,false));
        assertTrue(still.image.getWidth()*still.image.getHeight()<=640*1024);
        assertEquals(Color.MAGENTA,still.image.getPixel(10,10));
        source.eraseColor(Color.BLUE);
        assertEquals(Color.MAGENTA,still.image.getPixel(10,10));
        assertEquals(0,receipts[0]);
        assertTrue(still.matches(win,client,false));
        assertFalse(still.matches(mac,client,false));
        assertFalse(still.matches(win,null,false));
        assertFalse(still.matches(win,client,true));
        OfficeDesktopView target=new OfficeDesktopView(activity);
        target.restoreCrop(still.crop);target.layout(0,0,640,360);target.setDesktopSize(1920,1080);
        assertEquals(2f,target.viewport().factor(),.001f);
        target.setDesktopSize(800,600);assertEquals(1f,target.viewport().factor(),.001f);
        desktop.close();target.close();
    }
    @Test public void progressHidesTargetAndClearsTheStillOnFailureOrNewContent() {
        ConnectionScreen screen=new ConnectionScreen(activity,"Computer fixture","查看",()->{},()->{});
        activity.setContentView(screen);idle();
        screen.begin();
        assertEquals(View.GONE,find(screen,"Computer fixture").getVisibility());
        assertNotNull(find(screen,"取消"));
        Bitmap still=Bitmap.createBitmap(100,50,Bitmap.Config.ARGB_8888);
        screen.recovering(still,"正在恢复桌面");
        ImageView view=(ImageView)screen.getChildAt(0);
        assertSame(still,((android.graphics.drawable.BitmapDrawable)view.getDrawable()).getBitmap());
        screen.progress("初始界面","不能显示");
        assertNotNull(find(screen,"正在恢复桌面"));
        screen.showFailure("frame",-6,"撤权",true,false);
        assertNull(view.getDrawable());assertEquals(View.GONE,view.getVisibility());
        screen.recovering(still,"正在恢复桌面");screen.hide();
        assertNull(view.getDrawable());assertEquals(View.GONE,screen.getVisibility());
    }
}
