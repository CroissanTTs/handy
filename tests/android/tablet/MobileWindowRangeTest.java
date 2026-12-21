package com.limelight.control;

import android.app.Activity;
import android.app.Application;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;
import com.limelight.ui.HandyUi;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;
import static org.junit.Assert.*;

/** Resizing a compatibility window must not hide or overlap the last action.
 * Exercise the actual width thresholds in both directions on high-density displays. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk=34,application=Application.class,qualifiers="sw390dp-w390dp-h844dp-port-xhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class MobileWindowRangeTest {
    private enum Role { DESKTOP, VIEWER, CONTROLLER }

    private static Button add(LinearLayout row,String caption,float density) {
        Button item=new Button(row.getContext());
        item.setText(caption);
        item.setMinWidth(Math.round(48*density));item.setMinimumWidth(Math.round(48*density));
        item.setOnClickListener(v->{});
        row.addView(item);
        return item;
    }
    private static void verifyScreen(float scale,boolean dark,Role kind) {
        try(var screen=Robolectric.buildActivity(Activity.class).setup()) {
            checkBar(screen.get(),scale,dark,kind);
        }
    }

    private static void checkBar(Activity a,float scale,boolean dark,Role kind) {
        float d=a.getResources().getDisplayMetrics().density;
        assertTrue("Scaled layout",d>1.25f);
        assertEquals(scale,a.getResources().getConfiguration().fontScale,.01f);
        HandyUi.preferences(a).edit().putString("theme",dark?"dark":"light").apply();
        LinearLayout row=new LinearLayout(a);
        Button back=add(row,"返回",d);
        if(kind!=Role.CONTROLLER)add(row,"会话",d);
        if(kind==Role.DESKTOP)add(row,"鼠标",d);
        if(kind!=Role.VIEWER){
            var cb=add(row,"剪贴板 · 开",d);
            cb.setContentDescription("剪贴板已开启");
        }
        if(kind!=Role.CONTROLLER)add(row,"画面",d);
        Button files=kind==Role.DESKTOP?add(row,"文件",d):null;
        if(kind==Role.CONTROLLER) {
            add(row,"纯鼠标",d);
            add(row,"光标与体感",d);
        }
        add(row,"旋转",d);
        add(row,"连接状态",d);
        OfficeToolbar bar=new OfficeToolbar(a,row,files,"工作电脑 · 笔记本（共享 2）");
        for(int w:new int[]{148,178,208,240,275,320,350,359,360,368,390,426,427,428,441,512,610,667,
                736,810,844,932,1024,1180,1366,280,320,667}) {
            int width=Math.round(w*d),height=Math.round(ConnectionScreen.barDp(a)*d);
            String scene="width="+w+"/d="+d+"/f="+scale+"/"+kind+":"+dark;
            for(int i=0;i<3;i++){
                bar.forceLayout();
                bar.measure(View.MeasureSpec.makeMeasureSpec(width,View.MeasureSpec.EXACTLY),View.MeasureSpec.makeMeasureSpec(height,View.MeasureSpec.EXACTLY));
                bar.layout(0,0,width,height);
            }
            MobileActionChecks.verify(bar,scene);
            ViewGroup r=(ViewGroup)bar.getChildAt(0);
            int end=0;
            for(int j=0;j<r.getChildCount();j++) {
                View slot=r.getChildAt(j);
                if(slot.getVisibility()!=View.VISIBLE)continue;
                assertTrue(scene+" overlap",slot.getLeft()>=end);
                end=slot.getRight();
                assertTrue(scene+" partly clipped at "+end,end<=width-bar.getPaddingLeft()+1);
                TextView b=slot instanceof FrameLayout frame?(TextView)frame.getChildAt(0):(TextView)slot;
                assertNotNull(scene+" missing artwork "+b.getText(),b.getCompoundDrawables()[0]);
                assertTrue(scene+" no caption",b.getText().length()>0||b.getContentDescription()!=null);
            }
            assertTrue(scene+" back hidden",back.getVisibility()==View.VISIBLE&&((View)back.getParent()).getVisibility()==View.VISIBLE);
        }
    }
    private static void exercise() {
        try{
            for(float s:new float[]{1,1.3f,1.65f,2}){
                RuntimeEnvironment.setFontScale(s);
                for(Role role:Role.values())for(boolean dark:new boolean[]{false,true})verifyScreen(s,dark,role);
            }
        } finally { RuntimeEnvironment.setFontScale(1); }
    }
    @Test public void portrait() {exercise();}
    @Test @Config(qualifiers="sw320dp-w844dp-h390dp-land-xxhdpi") public void landscape() {exercise();}
}
