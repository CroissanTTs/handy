package com.limelight.control;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Application;
import android.content.ComponentName;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.drawable.Drawable;
import android.view.View;
import android.view.ViewGroup;
import android.widget.LinearLayout;
import android.widget.TextView;

import com.limelight.ui.HandyUi;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;
import org.robolectric.shadows.ShadowAlertDialog;
import org.robolectric.shadows.ShadowLooper;

import java.io.File;
import java.io.FileOutputStream;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

import static org.junit.Assert.*;

/** Exercise Settings and the merged manifest. No devices, real launcher or user state. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk={21,28,34,35},application=Application.class,qualifiers="w360dp-h720dp-port-mdpi",
        instrumentedPackages="com.limelight.nvstream.jni",shadows=LauncherIconUiTest.NoNativeAudio.class)
public class LauncherIconUiTest {
    // The adjacent game-stream preferences read audio constants on page construction.
    @org.robolectric.annotation.Implements(value=com.limelight.nvstream.jni.MoonBridge.class,isInAndroidSdk=false)
    public static class NoNativeAudio {
        @org.robolectric.annotation.Implementation protected static void __staticInitializer__() {}
    }
    private ActivityController<Activity> host;
    private Activity activity;
    private PackageManager pm;
    private static final String PREFIX="com.limelight.launcher.";
    @Before public void setup(){
        host=Robolectric.buildActivity(Activity.class).setup();
        activity=host.get();
        pm=activity.getPackageManager();
    }
    @After public void finish(){host.pause().stop().destroy();}
    private View settings(boolean dark) {
        HandyUi ui=new HandyUi(activity,dark);
        LinearLayout body=ui.column();
        new WorkspaceTools(ui,new HandyDevices(activity),(a,t,v)->{},()->{}).populate(body,true,false,null);
        activity.setContentView(body);
        ShadowLooper.idleMainLooper();
        return body;
    }
    private static View find(View root,String text) {
        if (text.contentEquals(String.valueOf(root.getContentDescription())) ||
                root instanceof TextView && text.contentEquals(((TextView)root).getText()))return root;
        if (root instanceof ViewGroup group)for(int i=0;i<group.getChildCount();i++){
            View child=find(group.getChildAt(i),text);
            if(child!=null)return child;
        }
        return null;
    }
    private static View action(View root,String text) {
        View found=find(root,text);
        assertNotNull(text,found);
        while(!found.isClickable()&&found.getParent() instanceof View) found=(View)found.getParent();
        assertTrue(text,found.isClickable());
        return found;
    }
    private AlertDialog choose(View root,String text) {
        action(root,"应用图标").performClick();
        ShadowLooper.idleMainLooper();
        AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
        assertTrue(dialog.isShowing());
        View candidate=action(dialog.getWindow().getDecorView(),text);
        candidate.performClick();
        assertTrue(candidate.isSelected());
        return dialog;
    }
    private void close(AlertDialog dialog,int button){
        dialog.getButton(button).performClick();
        ShadowLooper.idleMainLooper();
        assertFalse(dialog.isShowing());
        assertFalse(activity.isFinishing());
    }
    private void launcher(String expected) {
        Intent query=new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
                .setPackage(activity.getPackageName());
        List<ResolveInfo> icons=pm.queryIntentActivities(query,0);
        assertEquals("Exactly one mobile launcher",1,icons.size());
        var info=icons.get(0).activityInfo;
        assertEquals(PREFIX+expected,info.name);
        assertEquals("com.limelight.PcView",info.targetActivity);
        assertTrue(info.exported);
        assertNotNull(info.loadIcon(pm));
        ComponentName pc=new ComponentName(activity.getPackageName(),"com.limelight.PcView");
        assertEquals(PackageManager.COMPONENT_ENABLED_STATE_DEFAULT,pm.getComponentEnabledSetting(pc));
    }
    @Test public void defaultLauncherTargetsRealHome(){launcher("Amber");}

    @Test public void everyIconWorksAndDuplicateEntriesCanBeRepaired() {
        Set<Integer> images=new HashSet<>();
        for(LauncherIcon icon:LauncherIcon.values()){
            assertTrue(icon.label,icon.apply(activity));
            assertSame(icon,LauncherIcon.current(activity));
            assertTrue(images.add(icon.preview));
            assertNotNull(activity.getDrawable(icon.preview));
            launcher(icon.alias.substring(PREFIX.length()));
        }
        // Older Android may stop halfway between enabling the new icon and
        // disabling the last one. Reapplying the choice must converge.
        pm.setComponentEnabledSetting(new ComponentName(activity.getPackageName(),PREFIX+"Blue"),
                PackageManager.COMPONENT_ENABLED_STATE_ENABLED,PackageManager.DONT_KILL_APP);
        assertTrue(LauncherIcon.VIOLET.apply(activity));
        launcher("Violet");
        assertTrue(LauncherIcon.AMBER.apply(activity));
        launcher("Amber");
    }

    @Test public void blockedComponentAccessDoesNotBreakSettingsOrDisableTheOldIcon(){
        var locked=new android.content.ContextWrapper(activity){
            @Override public PackageManager getPackageManager(){throw new SecurityException("managed");}
        };
        assertNull(LauncherIcon.current(locked));
        assertFalse(LauncherIcon.BLUE.apply(locked));
        launcher("Amber");
    }

    private static void save(Bitmap bitmap,String name)throws Exception{
        String path=System.getProperty("handyTabletFrames");
        if(path==null)return;
        File dir=new File(path);
        if(!dir.isDirectory())assertTrue(dir.mkdirs());
        try(var file=new FileOutputStream(new File(dir,name+".png"))){
            assertTrue(bitmap.compress(Bitmap.CompressFormat.PNG,100,file));
        }
    }

    @Test @Config(sdk=34,qualifiers="w640dp-h320dp-land-mdpi")
    @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void compactLandscapeShowsRealDistinctPreviewsAndReachableActions()throws Exception{
        Set<Integer> paints=new HashSet<>();
        for(LauncherIcon icon:LauncherIcon.values()){
            Drawable drawable=activity.getDrawable(icon.preview);
            Bitmap tile=Bitmap.createBitmap(96,96,Bitmap.Config.ARGB_8888);
            drawable.setBounds(0,0,96,96);
            drawable.draw(new Canvas(tile));
            int tileColor=tile.getPixel(8,48);
            assertTrue(icon.label,paints.add(tileColor));
            assertNotEquals(icon.label,tileColor,tile.getPixel(48,24));
            tile.recycle();
        }
        for(boolean dark:new boolean[]{false,true}){
            AlertDialog dialog=choose(settings(dark),"陶橙");
            View root=dialog.getWindow().getDecorView();
            root.measure(View.MeasureSpec.makeMeasureSpec(336,View.MeasureSpec.EXACTLY),
                    View.MeasureSpec.makeMeasureSpec(300,View.MeasureSpec.AT_MOST));
            root.layout(0,0,root.getMeasuredWidth(),root.getMeasuredHeight());
            for(LauncherIcon icon:LauncherIcon.values()){
                View card=action(root,icon.label);
                assertTrue(icon.label,card.getWidth()>=48 && card.getHeight()>=48);
            }
            View apply=dialog.getButton(AlertDialog.BUTTON_POSITIVE);
            assertTrue(apply.isShown()&&apply.getHeight()>=36);
            int[] bottom=new int[2],buttons=new int[2];
            View last=action(root,"鸢尾");
            last.getLocationInWindow(bottom);
            apply.getLocationInWindow(buttons);
            assertTrue("Both rows should fit above the buttons without scrolling",
                    bottom[1]+last.getHeight()<=buttons[1]);
            Bitmap shot=Bitmap.createBitmap(root.getWidth(),root.getHeight(),Bitmap.Config.ARGB_8888);
            root.draw(new Canvas(shot));
            save(shot,dark?"picker-dark":"picker-light");
            shot.recycle();
            close(dialog,AlertDialog.BUTTON_NEGATIVE);
        }
    }

    @Test public void previewCancelApplyAndResetSurviveThemeChange(){
        View root=settings(false);
        AlertDialog dialog=choose(root,"海蓝");
        launcher("Amber");
        close(dialog,AlertDialog.BUTTON_NEGATIVE);
        launcher("Amber");
        close(choose(root,"海蓝"),AlertDialog.BUTTON_POSITIVE);
        launcher("Blue");
        assertNotNull(find(root,"海蓝"));
        root=settings(true);
        assertNotNull(find(root,"海蓝"));
        close(choose(root,"琥珀白"),AlertDialog.BUTTON_POSITIVE);
        launcher("Amber");
    }
}
