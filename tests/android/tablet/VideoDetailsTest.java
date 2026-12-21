package com.limelight.control;

import android.app.AlertDialog;
import android.app.Application;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.TextView;
import java.lang.reflect.Field;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk={21,34}, application=Application.class)
public class VideoDetailsTest {
    private static Field field(Object owner, String name) throws Exception {
        Field f=owner.getClass().getDeclaredField(name); f.setAccessible(true); return f;
    }
    private static View find(View node,String text) {
        if(node instanceof TextView v && text.contentEquals(v.getText()))return v;
        if(node instanceof ViewGroup group)for(int index=0;index<group.getChildCount();index++){
            View child=find(group.getChildAt(index),text);
            if(child!=null)return child;
        }
        return null;
    }
    private static void check(boolean tablet, int width, int height) throws Exception {
        OfficeActivity screen=Robolectric.buildActivity(OfficeActivity.class).get();
        FrameLayout host=new FrameLayout(screen);
        field(screen,"resumed").setBoolean(screen,true);
        OfficeActivity.Session session=new OfficeActivity.Session(screen,"test.invalid",new TabletUiTest.Token(25));
        field(screen,"session").set(screen,session);
        SessionOverlay overlay=new SessionOverlay(screen,host,session.connection,()->{});
        field(screen,"overlay").set(screen,overlay);
        OfficeVideoSurface video=new OfficeVideoSurface(screen);
        field(screen,"video").set(screen,video);
        session.video=video;
        OfficeVideoSurface.VideoWindow window=(OfficeVideoSurface.VideoWindow)field(video,"timings").get(video);
        Runnable empty=()->{};
        TabletSessionTools tools=null;
        try {
            overlay.setReady(true);
            window.add(System.nanoTime(),3_000_000L,0,-1);
            window.add(System.nanoTime(),5_000_000L,4_000_000L,2_000_000L);
            String sample=screen.videoDetails();
            assertTrue(sample,sample.contains("输入到取出平均 4.00 ms")&&sample.contains("纹理接收 1 帧"));
            assertTrue(sample,!sample.contains("转色")&&sample.contains("被替换 1 帧"));
            assertFalse(overlay.statusSummary().contains("含排队"));
            if(tablet) {
                tools=new TabletSessionTools(screen,host,new OfficeActivity.Session.ToolState(),
                            empty,empty,empty,empty,empty,empty,empty,null);
                tools.render(true,"鼠标",true);
                assertTrue(tools.status("累计 10 KB","已有详情"));
                host.measure(View.MeasureSpec.makeMeasureSpec(width,View.MeasureSpec.EXACTLY),View.MeasureSpec.makeMeasureSpec(height,View.MeasureSpec.EXACTLY));
                host.layout(0,0,width,height);
                TextView detail=(TextView)field(tools,"liveDetail").get(tools);
                assertEquals(View.GONE,detail.getVisibility());
                assertTrue(find(host,"详细诊断").performClick());
                assertTrue(detail.getText().toString().contains("含排队"));
                assertTrue(detail.getText().toString().contains("已有详情"));
                video.pause();
                tools.rate("↓ 1 KB/s","累计 11 KB");
                assertEquals("已有详情",detail.getText().toString());
                assertTrue(find(host,"收起诊断").performClick());
                assertEquals(View.GONE,detail.getVisibility());
                tools.dismiss();
                assertNull(field(tools,"liveDetail").get(tools));
            } else {
                screen.showOfficeExplanation();
                AlertDialog sheet=(AlertDialog)field(screen,"statusDialog").get(screen);
                assertTrue(sheet.isShowing());
                TextView label=sheet.findViewById(android.R.id.message);
                Button toggle=sheet.getButton(AlertDialog.BUTTON_NEUTRAL);
                assertFalse(label.getText().toString().contains("含排队"));
                assertTrue(toggle.performClick());
                assertTrue(label.getText().toString().contains("含排队"));
                assertEquals("收起诊断",toggle.getText().toString());
                video.pause();
                screen.refreshVideoDiagnostics();
                assertFalse(label.getText().toString().contains("含排队"));
                assertTrue(toggle.performClick());
                assertFalse(label.getText().toString().contains("暂无 H.264"));
                sheet.dismiss();
            }
            assertTrue(screen.videoDetails().isEmpty());
        } finally {
            if(tools!=null)tools.close();
            overlay.close();video.close();
        }
    }
    @Test @Config(qualifiers="sw360dp-w360dp-h740dp-port-mdpi")
    public void phonePortrait() throws Exception {check(false,360,740);}
    @Test @Config(qualifiers="sw360dp-w740dp-h360dp-land-mdpi")
    public void phoneLandscape() throws Exception {check(false,740,360);}
    @Test @Config(qualifiers="sw768dp-w768dp-h1024dp-port-mdpi")
    public void tabletPortrait() throws Exception {check(true,768,1024);}
    @Test @Config(qualifiers="sw768dp-w1024dp-h768dp-land-mdpi")
    public void tabletLandscape() throws Exception {check(true,1024,768);}

    @Test public void replacementWithoutAWaitHasAnIndependentExpiryAndNoFictitiousConversionTime() {
        OfficeVideoSurface.VideoWindow window=new OfficeVideoSurface.VideoWindow();
        window.add(1_000L,3_000_000L,0,-1);
        String replaced=window.read(2_000L).details();
        assertTrue(replaced,replaced.contains("解码后被替换 1 帧"));
        assertFalse(replaced,replaced.contains("纹理接收")||replaced.contains("转色")||replaced.contains("等刷新"));
        window.add(400_000_000L,2_000_000L,5_000_000L,1_000_000L);
        String actual=window.read(1_000_001_000L).details();
        assertTrue(actual,actual.contains("纹理接收 1 帧")&&actual.contains("最长 5.0 ms"));
        assertFalse(actual,actual.contains("被替换")||actual.contains("转色"));
        assertEquals("",window.read(1_400_000_000L).details());
        window.clear();
        assertEquals("",window.read(1_000L).details());
    }
}
