package com.limelight.control;

import android.app.Activity;
import android.app.Application;
import android.content.res.ColorStateList;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Rect;
import android.graphics.drawable.Drawable;
import android.view.View;
import android.widget.Button;
import com.limelight.R;
import java.io.File;
import java.io.FileOutputStream;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=34,application=Application.class,qualifiers="sw390dp-w390dp-h844dp-port-mdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class MobileIconsUiTest {
    @Test public void canDetectSymbolFallbackEvenWhenTheIconIsInTheApk() {
        Activity context=Robolectric.buildActivity(Activity.class).get();
        Button close=new Button(context);
        close.setOnClickListener(v->{});
        close.layout(0,0,44,44);
        close.setContentDescription("收起键盘");
        close.setText("⌄");
        assertThrows(AssertionError.class,()->MobileActionChecks.verify(close,"symbol"));
        close.setText("");
        assertThrows(AssertionError.class,()->MobileActionChecks.verify(close,"missing vector"));
        MobileIcons.icon(close,"keyboard.chevron.compact.down","收起键盘",23);
        MobileActionChecks.verify(close,"vector");
        close.setContentDescription(null);
        assertThrows(AssertionError.class,()->MobileActionChecks.verify(close,"unlabelled"));
        close.setContentDescription("收起键盘");
        close.layout(0,0,44,30);
        assertThrows(AssertionError.class,()->MobileActionChecks.verify(close,"short row"));
    }

    @Test public void clippedCaptionIsDetectedEvenWithoutAnEllipsis() {
        Activity context=Robolectric.buildActivity(Activity.class).get();
        android.widget.TextView hint=new android.widget.TextView(context);
        hint.setText("本机查看\n单指平移，双指缩放");
        hint.setTextSize(18f);
        int w=android.view.View.MeasureSpec.makeMeasureSpec(250,android.view.View.MeasureSpec.EXACTLY);
        hint.measure(w,android.view.View.MeasureSpec.makeMeasureSpec(24,android.view.View.MeasureSpec.EXACTLY));
        hint.layout(0,0,250,24);
        assertThrows(AssertionError.class,()->MobileActionChecks.verify(hint,"lost second line"));
        hint.measure(w,android.view.View.MeasureSpec.makeMeasureSpec(80,android.view.View.MeasureSpec.EXACTLY));
        hint.layout(0,0,250,80);
        MobileActionChecks.verify(hint,"visible text");
    }
    private static void render(Bitmap image,String name) throws Exception {
        String path=System.getProperty("handyTabletFrames");
        if(path==null)return;
        File dir=new File(path);
        if(!dir.isDirectory())assertTrue(dir.mkdirs());
        try(FileOutputStream out=new FileOutputStream(new File(dir,name+".png"))){
            assertTrue(image.compress(Bitmap.CompressFormat.PNG,100,out));
        }
    }
    private static Rect ink(Bitmap image,int fg,int tolerance) {
        Rect bounds=new Rect();
        for(int y=0;y<image.getHeight();y++)for(int x=0;x<image.getWidth();x++) {
            int p=image.getPixel(x,y);
            if(Color.alpha(p)>96&&Math.abs(Color.red(p)-Color.red(fg))<=tolerance&&
               Math.abs(Color.green(p)-Color.green(fg))<=tolerance&&
               Math.abs(Color.blue(p)-Color.blue(fg))<=tolerance)
                bounds.union(x,y,x+1,y+1);
        }
        return bounds;
    }
    @Test public void everyActionIsDrawableWithoutAnInstalledSymbolFont() throws Exception {
        Activity context=Robolectric.buildActivity(Activity.class).get();
        List<String> keys=new ArrayList<>(List.of("keyboard","keyboard.chevron.compact.down",
                "slider.horizontal.3","mic","rectangle.on.rectangle","arrow.left",
                "arrow.right","arrow.up","arrow.down"));
        for(var field:R.drawable.class.getFields()) {
            String name=field.getName();
            if(name.startsWith("handy_ui_"))keys.add(name.substring(9).replace('_','.'));
        }
        Collections.sort(keys);
        assertTrue(keys.size()>60);
        int rows=(keys.size()+10)/11;
        Bitmap preview=Bitmap.createBitmap(11*56,2*rows*52,Bitmap.Config.ARGB_8888);
        Canvas grid=new Canvas(preview);
        android.graphics.Paint paint=new android.graphics.Paint();
        for(int mode:new int[]{0,1}) {
            int fg=mode==0?0xff292723:0xfff7f6f2;
            paint.setColor(mode==0?0xfffaf8f5:0xff1b1c1e);
            grid.drawRect(0,mode*rows*52,preview.getWidth(),(mode+1)*rows*52,paint);
            for(int n=0;n<keys.size();n++) {
                String key=keys.get(n);
                Bitmap tile=Bitmap.createBitmap(32,32,Bitmap.Config.ARGB_8888);
                Drawable d=MobileIcons.drawable(context,key,28,fg);
                d.setBounds(2,2,30,30);
                d.draw(new Canvas(tile));
                Rect area=ink(tile,fg,4);
                assertTrue(key+" empty "+area,area.width()>3&&area.height()>=(key.equals("minus")?2:4));
                assertTrue(key+" cropped "+area,area.left>=1&&area.top>=1&&area.right<=31&&area.bottom<=31);
                grid.drawBitmap(tile,n%11*56+12,(n/11+mode*rows)*52+10,null);
                tile.recycle();
            }
        }
        render(preview,"mobile-actions");
        preview.recycle();
    }

    @Test public void dismissKeyboardIsCenteredAccessibleAndNeverTypesText() {
        Activity context=Robolectric.buildActivity(Activity.class).get();
        Button v=new Button(context);
        v.setBackground(null);
        int[] hits={0};
        v.setOnClickListener(ignored->hits[0]++);
        int active=0xff372d28,disabled=0xffa69285;
        v.setTextColor(new ColorStateList(new int[][]{{-android.R.attr.state_enabled},{}},new int[]{disabled,active}));
        MobileIcons.icon(v,"keyboard.chevron.compact.down","收起键盘",20);
        v.setPadding(7,2,3,6);
        for(int direction:new int[]{View.LAYOUT_DIRECTION_LTR,View.LAYOUT_DIRECTION_RTL})
            for(int width:new int[]{44,62})for(boolean enabled:new boolean[]{true,false}) {
                v.setEnabled(enabled);
                v.setLayoutDirection(direction);
                v.measure(View.MeasureSpec.makeMeasureSpec(width,View.MeasureSpec.EXACTLY),
                        View.MeasureSpec.makeMeasureSpec(48,View.MeasureSpec.EXACTLY));
                v.layout(0,0,width,48);
                Bitmap tile=Bitmap.createBitmap(width,48,Bitmap.Config.ARGB_8888);
                v.draw(new Canvas(tile));
                Rect box=ink(tile,enabled?active:disabled,4);
                assertTrue(box.toString(),box.width()>=16&&box.height()>=14);
                assertEquals(box.toString(),width/2f,box.exactCenterX(),1.5f);
                assertEquals(box.toString(),24f,box.exactCenterY(),1.5f);
                assertEquals("收起键盘",v.getContentDescription());
                assertEquals("",v.getText().toString());
                tile.recycle();
            }
        assertEquals(0,hits[0]);
        v.setEnabled(true);
        assertTrue(v.performClick());
        assertEquals(1,hits[0]);
    }
}
