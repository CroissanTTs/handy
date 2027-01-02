package com.limelight.control;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Application;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.os.SystemClock;
import android.provider.Settings;
import android.view.InputDevice;
import android.view.KeyEvent;
import android.view.Menu;
import android.view.MenuItem;
import android.view.MotionEvent;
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
import org.robolectric.shadows.ShadowPopupMenu;

import java.lang.reflect.Field;
import java.io.File;
import java.io.FileOutputStream;
import java.util.ArrayList;
import java.util.List;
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
    private static void compare(View root,String name,int w,int h) throws Exception {
        int lastW=root.getWidth(),lastH=root.getHeight();
        try {
            layout(root,w,h);
            render(root,"compare-"+name);
        } finally {
            layout(root,lastW,lastH);
        }
    }
    private static void render(View root,String name) throws Exception {
        render(root,name,null);
    }
    private static void render(View root,String name,OfficeDesktopView desktop) throws Exception {
        MobileActionChecks.verify(root,name);
        String path=System.getProperty("handyTabletFrames");
        if(path==null&&desktop==null)return;
        Bitmap frame=Bitmap.createBitmap(root.getWidth(),root.getHeight(),Bitmap.Config.ARGB_8888);
        try {
            Canvas canvas=new Canvas(frame);
            canvas.drawColor(desktop==null?0xff415064:0xff000000);
            if(desktop!=null) {
                desktop.draw(canvas);
                assertDoubled(frame,true);
            }
            root.draw(canvas);
            if(path==null)return;
            File dir=new File(path);
            assertTrue(dir.isDirectory()||dir.mkdirs());
            try(FileOutputStream out=new FileOutputStream(new File(dir,"session-"+name+".png"))) {
                assertTrue(frame.compress(Bitmap.CompressFormat.PNG,100,out));
            }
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
    @Test public void localZoomOnlyMovesTheViewportAndIgnoresRetiredButtons() throws Exception {
        Activity a=Robolectric.buildActivity(Activity.class).setup().get();
        HandyUi.preferences(a).edit().putString("theme","dark").apply();
        FrameLayout chrome=new FrameLayout(a);
        OfficeDesktopView desktop=new OfficeDesktopView(a);
        desktop.setDesktopSize(1920,1080);
        layout(desktop,844,390);
        assertTrue(desktop.canBrowse());
        LocalZoomDialog dialog=new LocalZoomDialog(a,desktop,chrome);
        dialog.show();
        View root=dialog.findViewById(android.R.id.content);
        layout(root,844,390);
        assertEquals(0f,chrome.getAlpha(),.001f);
        assertNull(find(root,"定位光标"));
        assertNotNull(find(root,"200%"));
        for(String label:new String[]{"缩小","放大"}) {
            TextView key=(TextView)required(root,label);
            assertEquals("",key.getText().toString());
            assertNotNull(key.getCompoundDrawables()[0]);
        }
        dialog.cursor(1920,0);
        assertNull(find(root,"定位光标"));
        dialog.cursor(1200,440);
        layout(root,844,390);
        render(root,"browse-dark");
        click(root,"定位光标");
        assertEquals(422,desktop.viewport().screenX(1200.5f),.01f);
        assertEquals(195,desktop.viewport().screenY(440.5f),.01f);
        dialog.cursor(-1,-1);
        assertNull(find(root,"定位光标"));
        click(root,"放大");
        assertNotNull(find(root,"250%"));
        assertEquals(422,desktop.viewport().screenX(1200.5f),.01f);
        for(int i=0;i<3;i++)click(root,"放大");
        assertEquals(4f,desktop.viewport().factor(),.001f);
        assertFalse(required(root,"放大").isEnabled());
        desktop.beginPinch();
        desktop.pinch(400,200,400,200,1.5f);
        assertEquals(4f,desktop.viewport().factor(),.001f);
        View stale=required(root,"还原");
        click(root,"完成");
        assertFalse(dialog.isShowing());
        assertEquals(1f,chrome.getAlpha(),.001f);
        stale.performClick();
        assertEquals(4f,desktop.viewport().factor(),.001f);
        desktop.beginPinch();
        desktop.pinch(400,200,400,200,1.5f);
        assertEquals(6f,desktop.viewport().factor(),.001f);
        desktop.close();
    }

    @Test public void localZoomKeepsExistingScaleAndResetClosesWithoutChangingDesktopSize() throws Exception {
        Activity a=Robolectric.buildActivity(Activity.class).setup().get();
        FrameLayout chrome=new FrameLayout(a);
        OfficeDesktopView desktop=new OfficeDesktopView(a);
        assertFalse(desktop.canBrowse());
        desktop.setDesktopSize(1661,1080);
        layout(desktop,390,844);
        desktop.blockGestures(true);
        assertFalse(desktop.canBrowse());
        desktop.blockGestures(false);
        desktop.beginPinch();
        desktop.pinch(200,390,200,390,1.5f);
        LocalZoomDialog dialog=new LocalZoomDialog(a,desktop,chrome);
        dialog.show();
        View root=dialog.findViewById(android.R.id.content);
        dialog.cursor(1660,1079);
        layout(root,390,844);
        assertNotNull(find(root,"150%"));
        click(root,"缩小");
        assertFalse(required(root,"缩小").isEnabled());
        click(root,"定位光标");
        assertEquals(2f,desktop.viewport().factor(),.001f);
        assertTrue(desktop.viewport().screenX(1660.5f)<390);
        assertTrue(desktop.viewport().screenY(1079.5f)<844);
        click(root,"还原");
        assertFalse(dialog.isShowing());
        assertEquals(1f,desktop.viewport().factor(),.001f);
        assertEquals(390,desktop.viewport().screenX(1661),.01f);
        desktop.close();
    }

    @Test public void localZoomFitsCompactWindows() throws Exception {
        Activity a=Robolectric.buildActivity(Activity.class).setup().get();
        HandyUi.preferences(a).edit().putString("theme","light").apply();
        FrameLayout chrome=new FrameLayout(a);
        OfficeDesktopView desktop=new OfficeDesktopView(a);
        desktop.setDesktopSize(1920,1080);
        layout(desktop,320,568);
        LocalZoomDialog dialog=new LocalZoomDialog(a,desktop,chrome);
        dialog.show();
        View root=dialog.findViewById(android.R.id.content);
        dialog.cursor(241,201);
        for(int[] size:new int[][]{{1180,820},{390,844},{320,568},{240,320},{844,200}}) {
            layout(root,size[0],size[1]);
            render(root,"browse-"+size[0]);
            for(String label:new String[]{"定位光标","缩小","放大","还原","完成"}) {
                View button=required(root,label);
                android.graphics.Rect rect=new android.graphics.Rect(0,0,button.getWidth(),button.getHeight());
                ((ViewGroup)root).offsetDescendantRectToMyCoords(button,rect);
                assertTrue(label+" "+rect,rect.left>=0&&rect.right<=size[0]&&rect.top>=0&&rect.bottom<=size[1]);
            }
        }
        dialog.onBackPressed();
        assertFalse(dialog.isShowing());
        assertEquals(1f,chrome.getAlpha(),.001f);
        assertEquals(2f,desktop.viewport().factor(),.001f);
        desktop.close();
    }

    @Test public void localZoomLargeTypeRemainsReadable() throws Exception {
        org.robolectric.RuntimeEnvironment.setFontScale(1.65f);
        try {
            Activity a=Robolectric.buildActivity(Activity.class).setup().get();
            HandyUi.preferences(a).edit().putString("theme","dark").apply();
            OfficeDesktopView desktop=new OfficeDesktopView(a);
            desktop.setDesktopSize(1920,1080);
            layout(desktop,280,480);
            LocalZoomDialog dialog=new LocalZoomDialog(a,desktop,new FrameLayout(a));
            dialog.show();
            View root=dialog.findViewById(android.R.id.content);
            dialog.cursor(1840,80);
            layout(root,280,480);
            render(root,"browse-large");
            TextView hint=(TextView)required(root,"本机查看 · 单指平移，双指缩放");
            int lines=hint.getLineCount();
            assertTrue("All gesture hints must be visible, including pinch",
                    hint.getLayout().getLineBottom(lines-1)<=hint.getHeight());
            assertEquals(hint.getText().length(),hint.getLayout().getLineEnd(lines-1));
            for(String title:new String[]{"还原","完成","200%"}) {
                TextView label=(TextView)required(root,title);
                assertEquals(title,1,label.getLineCount());
                assertEquals(title,0,label.getLayout().getEllipsisCount(0));
                assertTrue(title,label.getLayout().getLineWidth(0)<=label.getWidth());
            }
            dialog.dismiss();
            desktop.close();
        } finally {org.robolectric.RuntimeEnvironment.setFontScale(1f);}
    }

    private static void pan(View root,int action,int x,int y) {
        long now=SystemClock.uptimeMillis();
        android.view.MotionEvent e=android.view.MotionEvent.obtain(now-10,now,action,x,y,0);
        try {root.dispatchTouchEvent(e);} finally {e.recycle();}
    }

    @Test public void zoomGestureIsLocalAndOldContactCannotContinueAfterDismiss() {
        Activity a=Robolectric.buildActivity(Activity.class).setup().get();
        FrameLayout chrome=new FrameLayout(a);
        OfficeDesktopView desktop=new OfficeDesktopView(a);
        desktop.setDesktopSize(1920,1080);
        layout(desktop,844,390);
        LocalZoomDialog d=new LocalZoomDialog(a,desktop,chrome);
        d.show();
        View root=d.findViewById(android.R.id.content);
        layout(root,844,390);
        float before=desktop.viewport().left();
        pan(root,android.view.MotionEvent.ACTION_DOWN,40,200);
        pan(root,android.view.MotionEvent.ACTION_MOVE,70,200);
        assertEquals(before+30,desktop.viewport().left(),.01f);
        d.dismiss();
        pan(root,android.view.MotionEvent.ACTION_MOVE,100,200);
        pan(desktop,android.view.MotionEvent.ACTION_MOVE,130,200);
        assertEquals(before+30,desktop.viewport().left(),.01f);
        desktop.close();
    }

    private static void contacts(View root,int action,int change,float... xy) {
        int count=xy.length/2;
        android.view.MotionEvent.PointerProperties[] props=new android.view.MotionEvent.PointerProperties[count];
        android.view.MotionEvent.PointerCoords[] coords=new android.view.MotionEvent.PointerCoords[count];
        for(int i=0;i<count;i++) {
            props[i]=new android.view.MotionEvent.PointerProperties();
            props[i].id=i;
            props[i].toolType=android.view.MotionEvent.TOOL_TYPE_FINGER;
            coords[i]=new android.view.MotionEvent.PointerCoords();
            coords[i].x=xy[i*2];coords[i].y=xy[i*2+1];coords[i].pressure=1;
        }
        long now=SystemClock.uptimeMillis();
        int type=action|(change<<android.view.MotionEvent.ACTION_POINTER_INDEX_SHIFT);
        android.view.MotionEvent e=android.view.MotionEvent.obtain(now-20,now,type,count,props,coords,
                0,0,1,1,0,0,InputDevice.SOURCE_TOUCHSCREEN,0);
        try {root.dispatchTouchEvent(e);} finally {e.recycle();}
    }

    @Test public void pairedZoomAnchorsAtFourPointsAndRebasesAfterAFingerLeaves() {
        Activity a=Robolectric.buildActivity(Activity.class).setup().get();
        OfficeDesktopView desktop=new OfficeDesktopView(a);
        desktop.setDesktopSize(1920,1080);
        layout(desktop,844,390);
        LocalZoomDialog d=new LocalZoomDialog(a,desktop,new FrameLayout(a));
        d.show();
        View root=d.findViewById(android.R.id.content);
        layout(root,844,390);
        try {
            DesktopViewport v=desktop.viewport();
            contacts(root,MotionEvent.ACTION_DOWN,0,421,195);
            contacts(root,MotionEvent.ACTION_POINTER_DOWN,1,421,195,423,195);
            contacts(root,MotionEvent.ACTION_MOVE,0,420,195,424,195);
            assertEquals("first valid pair is a baseline",2,v.factor(),.001f);
            contacts(root,MotionEvent.ACTION_MOVE,0,419,195,425,195);
            assertEquals("six points from four",3,v.factor(),.001f);
            assertEquals(422,v.screenX(960),.1f);
            contacts(root,MotionEvent.ACTION_MOVE,0,398,209,478,209);
            assertEquals(4,v.factor(),.001f);
            assertEquals(438,v.screenX(960),.1f);
            contacts(root,MotionEvent.ACTION_MOVE,0,435.5f,209,440.5f,209);
            assertEquals("return after hitting limit",2.5f,v.factor(),.001f);
            assertEquals(438,v.screenX(960),.1f);
            float x=v.left();
            contacts(root,MotionEvent.ACTION_POINTER_UP,1,435.5f,209,440.5f,209);
            contacts(root,MotionEvent.ACTION_MOVE,0,450.5f,209);
            assertEquals(x+15,v.left(),.05f);
            contacts(root,MotionEvent.ACTION_CANCEL,0,450.5f,209);
            contacts(root,MotionEvent.ACTION_MOVE,0,490,209);
            assertEquals(x+15,v.left(),.05f);
        } finally {d.dismiss();desktop.close();}
    }

    @Test public void localZoomPanelSpacesAndOverlappingContactsCannotPanOrClickTheDesktop() {
        Activity a=Robolectric.buildActivity(Activity.class).setup().get();
        OfficeDesktopView desktop=new OfficeDesktopView(a);
        desktop.setDesktopSize(1920,1080);
        layout(desktop,844,390);
        int[] clicks={0};
        desktop.setOnClickListener(v->clicks[0]++);
        LocalZoomDialog d=new LocalZoomDialog(a,desktop,new FrameLayout(a));
        d.show();
        View root=d.findViewById(android.R.id.content);
        layout(root,844,390);
        try {
            DesktopViewport v=desktop.viewport();
            float x=v.left();
            pan(root,MotionEvent.ACTION_DOWN,580,10);
            pan(root,MotionEvent.ACTION_MOVE,505,30);
            pan(root,MotionEvent.ACTION_UP,505,30);
            assertEquals("empty margin inside the sheet",x,v.left(),.01f);
            pan(root,MotionEvent.ACTION_DOWN,530,45);
            pan(root,MotionEvent.ACTION_MOVE,608,45);
            pan(root,MotionEvent.ACTION_MOVE,500,65);
            pan(root,MotionEvent.ACTION_UP,500,65);
            assertEquals("do not resume a contact crossing a reserved area",x,v.left(),.01f);
            contacts(root,MotionEvent.ACTION_DOWN,0,100,220);
            contacts(root,MotionEvent.ACTION_POINTER_DOWN,1,100,220,650,50);
            contacts(root,MotionEvent.ACTION_MOVE,0,80,210,710,55);
            contacts(root,MotionEvent.ACTION_POINTER_UP,1,80,210,710,55);
            pan(root,MotionEvent.ACTION_MOVE,120,240);
            pan(root,MotionEvent.ACTION_UP,120,240);
            assertEquals("a second contact on the panel cannot start a pinch",2,v.factor(),.001f);
            assertEquals(x,v.left(),.01f);
            pan(root,MotionEvent.ACTION_DOWN,120,240);
            pan(root,MotionEvent.ACTION_UP,120,240);
            assertEquals("no desktop click callback while browsing",0,clicks[0]);
        } finally {d.dismiss();desktop.close();}
    }

    @Test public void localZoomRequiresFreshContactWhenTheReticleOrWindowMoves() {
        Activity a=Robolectric.buildActivity(Activity.class).setup().get();
        OfficeDesktopView desktop=new OfficeDesktopView(a);
        desktop.setDesktopSize(1920,1080);
        layout(desktop,844,390);
        LocalZoomDialog d=new LocalZoomDialog(a,desktop,new FrameLayout(a));
        d.show();
        View root=d.findViewById(android.R.id.content);
        layout(root,844,390);
        try {
            DesktopViewport v=desktop.viewport();
            float x=v.left();
            pan(root,MotionEvent.ACTION_DOWN,45,180);
            d.cursor(440,320);
            layout(root,844,390);
            pan(root,MotionEvent.ACTION_MOVE,85,180);
            assertEquals("taller reserved rectangle cancels movement",x,v.left(),.01f);
            pan(root,MotionEvent.ACTION_UP,85,180);
            pan(root,MotionEvent.ACTION_DOWN,45,180);
            d.cursor(455,335);
            pan(root,MotionEvent.ACTION_MOVE,80,180);
            assertEquals("ordinary cursor updates do not cancel",x+35,v.left(),.01f);
            d.cursor(-1,-1);
            layout(root,844,390);
            pan(root,MotionEvent.ACTION_MOVE,110,180);
            assertEquals(x+35,v.left(),.01f);
            pan(root,MotionEvent.ACTION_UP,110,180);
            pan(root,MotionEvent.ACTION_DOWN,30,160);
            layout(root,720,340);
            pan(root,MotionEvent.ACTION_MOVE,90,160);
            assertEquals("rotated or resized window",x+35,v.left(),.01f);
            pan(root,MotionEvent.ACTION_UP,90,160);
            pan(root,MotionEvent.ACTION_DOWN,40,180);
            pan(root,MotionEvent.ACTION_MOVE,60,180);
            assertEquals(x+55,v.left(),.01f);
        } finally {d.dismiss();desktop.close();}
    }

    /** Generated 16:9 reference under the live Android panel. No captured pixels. */
    // Sample midway between the 1x and 2x content edges. In all five window shapes it
    // belongs to the desktop at 2x, without reading a control or text pixel.
    private static void assertDoubled(Bitmap frame, boolean zoomed) {
        int w=frame.getWidth(),h=frame.getHeight(),x=w/2,y=h/2;
        float fit=Math.min(w/1920f,h/1080f);
        if(w*1080>h*1920)x=Math.round((w-1920*fit+Math.max(0,w-3840*fit))/4);
        else y=Math.round((h-1080*fit+Math.max(0,h-2160*fit))/4);
        assertEquals(w+"x"+h+" sampled at "+x+","+y,zoomed,
                (frame.getPixel(x,y)&0xffffff)!=0);
    }

    private static void applyZoomReference(OfficeDesktopView desktop) throws Exception {
        int w=1920,h=1080;
        // A synthetic video base and a cursor-only update take the same
        // apply/draw path as a PC picture, without starting a connection.
        byte[] update=java.nio.ByteBuffer.allocate(19).put((byte)1).put((byte)2).putInt(1)
                .putShort((short)w).putShort((short)h).putInt(0).put((byte)0).putInt(0).array();
        try(OfficeDesktopView.Batch batch=new OfficeDesktopView.Batch(OfficeFrame.parse(update),true,false,true)) {
            batch.videoBase=Bitmap.createBitmap(w,h,Bitmap.Config.ARGB_8888);
            Canvas c=new Canvas(batch.videoBase);
            c.drawColor(0xff172532);
            android.graphics.Paint ink=new android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG);
            ink.setColor(0xff32404b);
            ink.setStrokeWidth(2);
            for(int x=0;x<=w;x+=240)c.drawLine(x,0,x,h,ink);
            for(int y=0;y<=h;y+=240)c.drawLine(0,y,w,y,ink);
            ink.setColor(0xffffb468);
            c.drawRect(0,0,w,5,ink);
            c.drawRect(0,h-5,w,h,ink);
            ink.setTextAlign(android.graphics.Paint.Align.CENTER);
            ink.setTextSize(64);
            ink.setColor(0xfffbfbfb);
            c.drawText("合成桌面   1920 × 1080",w*.5f,h*.5f+12,ink);
            ink.setTextSize(40);
            c.drawText("仅核对布局，读数为示例",w*.5f,h*.5f+90,ink);
            desktop.apply(batch);
        }
    }

    @Test public void localZoomPreservesAndCanReduceAnExistingHigherAndroidMagnification() {
        Activity a=Robolectric.buildActivity(Activity.class).setup().get();
        OfficeDesktopView desktop=new OfficeDesktopView(a);
        desktop.setDesktopSize(1920,1080);
        layout(desktop,844,390);
        desktop.beginPinch();
        desktop.pinch(422,195,422,195,6f);
        LocalZoomDialog dialog=new LocalZoomDialog(a,desktop,new FrameLayout(a));
        dialog.show();
        View root=dialog.findViewById(android.R.id.content);
        layout(root,844,390);
        try {
            DesktopViewport v=desktop.viewport();
            assertEquals(6f,v.factor(),.001f);
            assertFalse(required(root,"放大").isEnabled());
            float x=v.left();
            pan(root,MotionEvent.ACTION_DOWN,100,200);
            pan(root,MotionEvent.ACTION_MOVE,120,200);
            pan(root,MotionEvent.ACTION_UP,120,200);
            assertEquals(x+20,v.left(),.05f);
            assertEquals(6f,v.factor(),.001f);
            click(root,"缩小");
            assertEquals(5.5f,v.factor(),.001f);
            contacts(root,MotionEvent.ACTION_DOWN,0,300,210);
            contacts(root,MotionEvent.ACTION_POINTER_DOWN,1,300,210,500,210);
            contacts(root,MotionEvent.ACTION_MOVE,0,200,210,600,210);
            assertEquals(5.5f,v.factor(),.001f);
            contacts(root,MotionEvent.ACTION_MOVE,0,350,210,450,210);
            assertEquals(2.75f,v.factor(),.001f);
            contacts(root,MotionEvent.ACTION_MOVE,0,200,210,600,210);
            assertEquals(4f,v.factor(),.001f);
            click(root,"完成");
            assertEquals(4f,v.factor(),.001f);
        } finally {dialog.dismiss();desktop.close();}
    }

    @Test public void localZoomMatchesApple87ReferenceStates() throws Exception {
        for(int[] size:new int[][]{{390,844},{844,390},{820,1180},{1180,820},{320,568}}) {
            int w=size[0],h=size[1];
            boolean cursor=w==390||w==1180;
            Activity a=Robolectric.buildActivity(Activity.class).setup().get();
            HandyUi.preferences(a).edit().putString("theme",w==390||w==820?"light":"dark").apply();
            OfficeDesktopView desktop=new OfficeDesktopView(a);
            applyZoomReference(desktop);
            layout(desktop,w,h);
            LocalZoomDialog dialog=new LocalZoomDialog(a,desktop,new FrameLayout(a));
            dialog.show();
            try {
                View root=dialog.findViewById(android.R.id.content);
                if(cursor)dialog.cursor(972,431);
                layout(root,w,h);
                View section=(View)required(root,"本机查看 · 单指平移，双指缩放").getParent().getParent();
                android.graphics.Rect bounds=new android.graphics.Rect(0,0,section.getWidth(),section.getHeight());
                ((ViewGroup)root).offsetDescendantRectToMyCoords(section,bounds);
                assertEquals(w-6,bounds.right);
                assertEquals(6,bounds.top);
                assertEquals(262,bounds.width());
                assertEquals(cursor,find(root,"定位光标")!=null);
                assertEquals(58,required(root,"完成").getWidth());
                assertEquals(46,required(root,"完成").getHeight());
                assertEquals(cursor?104:75,bounds.height(),3);
                assertEquals(2f,desktop.viewport().factor(),.001f);
                required(root,"200%");
                render(root,"zoom87-"+w,desktop);
                click(root,"还原");
                assertEquals(1f,desktop.viewport().factor(),.001f);
                Bitmap restored=Bitmap.createBitmap(w,h,Bitmap.Config.ARGB_8888);
                try {
                    restored.eraseColor(0xff000000);
                    desktop.draw(new Canvas(restored));
                    assertDoubled(restored,false);
                } finally {restored.recycle();}
            } finally {dialog.dismiss();desktop.close();}
        }
    }

    private static int optionIndex(AlertDialog d,String name) {
        android.widget.ListAdapter list=d.getListView().getAdapter();
        for(int i=0;i<list.getCount();i++)if(name.equals(list.getItem(i)))return i;
        return -1;
    }

    private static android.widget.Button tool(android.widget.LinearLayout row,String name) {
        android.widget.Button item=new android.widget.Button(row.getContext());
        item.setText(name);
        item.setMinWidth(48);item.setMinimumWidth(48);
        item.setOnClickListener(v->{});
        row.addView(item);
        return item;
    }

    private static int graphic(TextView button) throws Exception {
        var draw=button.getCompoundDrawables()[0];
        assertNotNull("Missing artwork for "+button.getContentDescription(),draw);
        Field id=draw.getClass().getDeclaredField("id");
        id.setAccessible(true);
        return id.getInt(draw);
    }

    private static void assertVisibleBarCaption(TextView button) {
        Bitmap frame=Bitmap.createBitmap(button.getWidth(),button.getHeight(),Bitmap.Config.ARGB_8888);
        try {
            Canvas canvas=new Canvas(frame);
            button.draw(canvas);
            int ink=0;
            for(int x=button.getCompoundPaddingLeft()+1;x<button.getWidth()-button.getCompoundPaddingRight();x++) {
                for(int y=9;y<button.getHeight()-9;y++) {
                    int color=frame.getPixel(x,y);
                    if(android.graphics.Color.alpha(color)>100&&android.graphics.Color.green(color)<130)ink++;
                }
            }
            android.text.Layout line=button.getLayout();
            assertTrue("missing caption: "+button.getText()+" shown as "+line.getText()+
                    " scroll="+button.getScrollX()+" color="+Integer.toHexString(button.getCurrentTextColor())+
                    " lines="+line.getLineCount()+" measured="+line.getLineMax(0)+" height="+line.getHeight()+
                    " left="+line.getLineLeft(0)+" view="+button.getWidth()+" dots="+line.getEllipsisCount(0)+
                    " ink="+ink,ink>20);
        } finally {frame.recycle();}
    }

    @Test public void narrowCompatibilityBarKeepsIconsAndRestoresCaptionsAndOverflowNames() throws Exception {
        Activity a=Robolectric.buildActivity(Activity.class).setup().get();
        HandyUi.preferences(a).edit().putString("theme","light").apply();
        android.widget.LinearLayout row=new android.widget.LinearLayout(a);
        var back=tool(row,"返回");
        var sessions=tool(row,"会话");
        var picture=tool(row,"画面");
        var stats=tool(row,"连接状态");
        var rotate=tool(row,"旋转");
        int[] touches={0};
        picture.setOnClickListener(v->touches[0]++);
        OfficeToolbar bar=new OfficeToolbar(a,row,null,"测试电脑");
        for(int size:new int[]{320,810,240,390,810}) {
            layout(bar,size,48);
            assertEquals(size>400?"测试电脑":"",back.getText().toString());
            assertEquals("返回",back.getContentDescription());
            if(size>400)assertVisibleBarCaption(back);
            assertEquals(size>400?"画面":"",picture.getText().toString());
            assertNotNull(required(bar,"会话"));
            for(var b:new TextView[]{back,sessions,picture,stats,rotate}) {
                assertTrue(graphic(b)!=0);
                if(size<400)assertFalse(b.getContentDescription().toString().isEmpty());
            }
            assertEquals(com.limelight.R.drawable.handy_ui_chart_bar,graphic(stats));
            if(size==240) {
                assertNull(find(bar,"旋转"));
                click(bar,"更多桌面操作");
                var choices=ShadowPopupMenu.getLatestPopupMenu();
                assertNotNull(choices);
                var end=choices.getMenu().findItem(5);
                assertEquals("旋转",end.getTitle().toString());
                assertNotNull(end.getIcon());
                choices.dismiss();
            } else assertNotNull(find(bar,"旋转"));
            assertEquals(0,touches[0]);
            render(bar,"compact-viewer-"+size);
        }
        click(bar,"画面");
        assertEquals(1,touches[0]);
    }

    @Test public void compatibilityIconsTrackControlModeAndKeepTheOwnersClipboardLabel() throws Exception {
        Activity a=Robolectric.buildActivity(Activity.class).setup().get();
        HandyUi.preferences(a).edit().putString("theme","dark").apply();
        android.widget.LinearLayout row=new android.widget.LinearLayout(a);
        tool(row,"返回");
        var clipboard=tool(row,"剪贴板 · 关");
        clipboard.setContentDescription("双向剪贴板，关，点击管理");
        var purpose=tool(row,"控制器");
        var gyro=tool(row,"光标与体感");
        tool(row,"旋转");
        tool(row,"连接状态");
        OfficeToolbar bar=new OfficeToolbar(a,row,null,"");
        layout(bar,390,48);
        int controller=graphic(purpose);
        assertEquals(com.limelight.R.drawable.handy_ui_gyroscope,graphic(gyro));
        assertEquals("双向剪贴板，关，点击管理",clipboard.getContentDescription());
        purpose.setText("纯鼠标");
        layout(bar,390,48);
        assertNotEquals(controller,graphic(purpose));
        int mouse=graphic(purpose);
        render(bar,"compact-mouse-390");
        purpose.setText("纯文字");
        gyro.setVisibility(View.GONE);
        clipboard.setText("剪贴板 · 开");
        clipboard.setContentDescription("双向剪贴板，开，点击管理");
        layout(bar,390,48);
        assertNotEquals(mouse,graphic(purpose));
        assertEquals("纯文字",purpose.getText().toString());
        assertNull(find(bar,"光标与体感"));
        assertEquals("双向剪贴板，开，点击管理",clipboard.getContentDescription());
        render(bar,"compact-text-390");
        layout(bar,844,44);
        render(bar,"compact-text-844");
    }

    @Test @Config(sdk={21,28,35},qualifiers="sw320dp-w320dp-h568dp-port-mdpi")
    @GraphicsMode(GraphicsMode.Mode.LEGACY)
    public void compactBarKeepsTheSameButtonAndPermissionsAcrossResizeOnOlderAndroid() throws Exception {
        Activity a=Robolectric.buildActivity(Activity.class).create().get();
        android.widget.LinearLayout row=new android.widget.LinearLayout(a);
        tool(row,"返回");
        var screen=tool(row,"画面");
        var rotate=tool(row,"旋转");
        var file=tool(row,"文件");
        int[] chosen={0};
        rotate.setOnClickListener(v->chosen[0]++);
        file.setEnabled(false);
        OfficeToolbar bar=new OfficeToolbar(a,row,null,"很长的电脑名称，用于检查单行省略");
        for(int w:new int[]{320,844,240,844,320}) {
            layout(bar,w,48);
            assertSame(rotate,required(bar,"旋转"));
            assertEquals("旋转",rotate.getContentDescription().toString());
            assertEquals(w==844?"旋转":"",rotate.getText().toString());
            assertTrue(graphic(screen)!=0);
            assertTrue(graphic(file)!=0);
            assertSame(file,required(bar,"文件"));
            assertFalse(file.isEnabled());
            assertTrue(rotate.performClick());
        }
        assertEquals(5,chosen[0]);
    }

    @Test public void viewOnlyChartReportsTheCurrentVisibilityAtTheSameWidth() throws Exception {
        OfficeActivity a=Robolectric.buildActivity(OfficeActivity.class).get();
        OfficeActivity.Session session=new OfficeActivity.Session(a,"test.invalid",new TabletUiTest.Token(72));
        FrameLayout root=new FrameLayout(a);
        SessionOverlay overlay=new SessionOverlay(a,root,session.connection,NONE);
        try {
            android.widget.LinearLayout row=new android.widget.LinearLayout(a);
            tool(row,"返回");
            var stats=tool(row,"连接状态");
            OfficeToolbar bar=new OfficeToolbar(a,row,null,"");
            bar.bind(root,overlay,null,true,false);
            for(boolean enabled:new boolean[]{false,true,false}) {
                overlay.setStatsVisible(enabled);
                layout(bar,320,48);
                assertEquals(enabled,stats.isActivated());
                assertEquals(enabled?com.limelight.R.drawable.handy_ui_chart_bar_fill:
                        com.limelight.R.drawable.handy_ui_chart_bar,graphic(stats));
                assertTrue(stats.getContentDescription().toString().contains(enabled?"隐藏":"显示"));
            }
        } finally {overlay.close();session.close();}
    }

    @Test public void oldChoiceCannotOperateAfterTheControlGrantIsReplaced()throws Exception {
        OfficeActivity a=Robolectric.buildActivity(OfficeActivity.class).get();
        OfficeActivity.Session current=new OfficeActivity.Session(a,"test.invalid",new TabletUiTest.Token(60));
        field(a,"session",current);
        field(a,"resumed",true);
        current.firstRendered=true;
        current.controlsEnabled=true;
        var method=OfficeActivity.class.getDeclaredMethod("showActions",String.class,String[].class,Runnable[].class,int.class);
        method.setAccessible(true);
        int[] presses={0};
        try {
            for(boolean expired:new boolean[]{true,false}) {
                method.invoke(a,"操作方式",new String[]{"使用触控"},new Runnable[]{()->presses[0]++},0);
                AlertDialog choice=ShadowAlertDialog.getLatestAlertDialog();
                assertTrue(choice.isShowing());
                if(expired)current.inputGeneration+=2; // suspended and then granted to the same transport
                choice.getListView().performItemClick(null,0,0);
                ShadowLooper.idleMainLooper();
                assertEquals(expired?0:1,presses[0]);
            }
        } finally {current.close();}
    }

    @Test public void compatibilityPhoneAndStatsAreSeparateFromPermissionAndKeyboardState()throws Exception {
        compactSample(390,844,"compactphone",true,false,true);
        compactSample(844,390,"compactside",false,true,false);
    }
    @Test @Config(qualifiers="sw820dp-w1180dp-h820dp-land-mdpi")
    public void compatibilityTabletUsesOnlyTheCurrentToolsInBothDirections()throws Exception {
        compactSample(1180,820,"compactpad",true,true,true);
        compactSample(820,1180,"compacttall",true,false,true);
    }
    @Test public void compatibilityBoundsSurviveExtraLargeTypeAndSmallWindows()throws Exception {
        try {
            org.robolectric.RuntimeEnvironment.setFontScale(1.65f);
            compactSample(390,844,"large-type",true,true,true);
            compactSample(280,220,"small-window",true,false,true);
            compactSample(240,210,"very-small",false,true,true);
        } finally {org.robolectric.RuntimeEnvironment.setFontScale(1f);}
    }
    private static void compactSample(int w,int h,String name,boolean control,boolean dark,boolean permanent)throws Exception {
        OfficeActivity a=Robolectric.buildActivity(OfficeActivity.class).get();
        HandyUi.preferences(a).edit().putString("theme",dark?"dark":"light").apply();
        a.getWindow().getDecorView();
        field(a,"displayOnly",!control);
        OfficeActivity.Session session=new OfficeActivity.Session(a,"test.invalid",new TabletUiTest.Token(68));
        session.firstRendered=true;session.controlsEnabled=control;
        FrameLayout parent=new FrameLayout(a),chrome=new FrameLayout(a);
        parent.setBackgroundColor(0xff000000);
        OfficeDesktopView desktop=new OfficeDesktopView(a);
        parent.addView(desktop);parent.addView(chrome);
        field(a,"desktop",desktop);field(a,"chrome",chrome);field(a,"session",session);
        field(a,"temporaryRoute",!permanent);field(a,"resumed",true);field(a,"windowFocused",true);
        SessionOverlay overlay=new SessionOverlay(a,chrome,session.connection,NONE);
        ControlPanel input=control?new ControlPanel(a,chrome,session.connection,editing->{},session.connection,null):null;
        field(a,"panel",input);field(a,"overlay",overlay);
        if(input!=null){input.setReady(true);input.tabletRail(true);}
        overlay.setReady(control);overlay.setStatsVisible(false);
        OfficeCompactTools compat=new OfficeCompactTools(a,chrome,overlay,input);
        try {
            applyZoomReference(desktop);
            layout(parent,w,h);
            compat.render(true,control,"鼠标");
            compat.rate("999.8 KB/s","20.0 帧/秒","下行 999.8 KB/s · 上行 120 B/s\n解码 24.0 帧/秒\n通道往返 35 ms\n请求画面上限 2048 kbps");
            layout(parent,w,h);
            assertNull(find(chrome,"切换电脑或添加连接"));
            if(control) {
                assertTrue(required(chrome,"输入").getWidth()>=44);
                if(permanent)required(chrome,"快捷键");
            } else {
                required(chrome,"仅查看");
                for(String label:new String[]{"操作方式，鼠标","输入","键盘","快捷键","触控板","组合与语音"})
                    assertNull(label,find(chrome,label));
            }
            if(a.tablet())assertNull(find(chrome,"触控板"));
            View stop=required(chrome,"断开");
            assertEquals(44,stop.getWidth());assertEquals(44,stop.getHeight());
            ViewGroup top=(ViewGroup)stop.getParent();
            ViewGroup card=(ViewGroup)top.getParent();
            assertEquals(w-8,card.getRight());
            assertEquals(8,card.getTop());
            int edge=0;
            for(int i=0;i<top.getChildCount();i++) {
                View button=top.getChildAt(i);
                assertTrue(name+" overlapped "+i,button.getLeft()>=edge);
                assertTrue(name+" outside "+i,button.getRight()<=card.getWidth());
                edge=button.getRight();
            }
            render(parent,name+"87");
            click(chrome,"展开统计详情");
            layout(parent,w,h);
            assertTrue(card.getBottom()<=h-8);
            if("compactphone".equals(name))render(parent,"compactstats87");
            assertNotNull(find(chrome,"收起统计详情"));
            compat.rate("—","—","");
            layout(parent,w,h);
            required(chrome,"等待本次连接的统计数据");
            MobileActionChecks.verify(parent,"compat waiting "+name);
            click(chrome,"收起统计详情");
            if("compactphone".equals(name)) {
                for(int width:new int[]{148,152,175,176,190,192,209,223,224,235,236,240,250,264,270,
                        278,280,282,298,303,310,319,320,330,338,355,360,390,580,595,596,601,650,667,732,844,1024}) {
                    for(int height:new int[]{208,390,840}) {
                        String tag="compact "+width+"x"+height;
                        layout(parent,width,height);
                        compat.render(true,true,"鼠标");
                        layout(parent,width,height);
                        MobileActionChecks.verify(chrome,tag);
                        ViewGroup line=(ViewGroup)required(chrome,"断开").getParent();
                        int end=0;
                        for(int i=0;i<line.getChildCount();i++) {
                            View child=line.getChildAt(i);
                            assertTrue(tag+" outside at "+i,child.getLeft()>=end&&child.getRight()<=line.getWidth());
                            end=child.getRight();
                        }
                    }
                }
                layout(parent,w,h);compat.render(true,true,"鼠标");layout(parent,w,h);
                click(chrome,"触控板");
                layout(parent,w,h);
                required(chrome,"收起触控板");
                click(chrome,"收起触控板");
                android.widget.EditText editor=(android.widget.EditText)required(chrome,"批量输出");
                assertFalse(editor.isSaveEnabled());
                assertFalse(required(chrome,"发送").isEnabled());
                editor.setText("一段本地草稿 / A");
                var inputs=OfficeConnection.class.getDeclaredField("inputs");
                inputs.setAccessible(true);
                OfficeInputQueue queue=(OfficeInputQueue)inputs.get(session.connection);
                assertEquals(0,queue.size());
                View old=required(chrome,"发送");
                click(chrome,"发送");
                assertEquals("一段本地草稿 / A",editor.getText().toString());
                assertEquals(0,queue.size()); // channel not ready
                compat.render(false,true,"鼠标");
                compat.render(true,true,"鼠标");
                editor=(android.widget.EditText)required(chrome,"批量输出");
                assertEquals("一段本地草稿 / A",editor.getText().toString());
                var ready=OfficeConnection.class.getDeclaredField("inputReady");
                ready.setAccessible(true);ready.setBoolean(session.connection,true);
                old.performClick();
                assertEquals(0,queue.size()); // the original toolbar generation has ended
                click(chrome,"发送");
                assertEquals("",editor.getText().toString());
                assertEquals(1,queue.size());
                assertEquals(OfficeAuth.textMessage("一段本地草稿 / A"),
                        new String(queue.poll(),java.nio.charset.StandardCharsets.UTF_8));
                editor.setText("不要重新发送");
                View stale=required(chrome,"发送");
                session.controlsEnabled=false;
                compat.render(true,false,"鼠标");
                stale.performClick();
                session.controlsEnabled=true;
                compat.render(true,true,"鼠标");
                assertEquals("",((android.widget.EditText)required(chrome,"批量输出")).getText().toString());
                assertEquals(0,queue.size());
            }
            compat.render(false,control,"鼠标");
            assertNull(find(chrome,"断开"));assertNull(find(chrome,"输入"));
            compat.render(true,false,"鼠标");
            layout(parent,w,h);
            required(chrome,"仅查看");
            assertNull(find(chrome,"快捷键"));
            assertNull(find(chrome,"输入"));
        } finally {compat.close();if(input!=null)input.close();overlay.close();desktop.close();session.close();}
    }

    @Test public void stretchedBitmapVideoAndTouchAgreeAtEveryZoomInBothDirections()throws Exception {
        for(int[] dims:new int[][]{{390,844,1920,1080},{844,390,1920,1080},{820,1180,1661,1080},
                {1180,820,1080,1920},{240,320,2880,1800},{960,540,1920,1080}}) {
            int w=dims[0],h=dims[1],dw=dims[2],dh=dims[3];
            float fit=Math.min((float)w/dw,(float)h/dh);
            DesktopViewport view=new DesktopViewport();
            view.resize(w,h,dw,dh);
            assertTrue(view.stretch(true));
            assertFalse(view.stretch(true));
            for(float magnify:new float[]{1,1.25f,2,4}) {
                view.adjustZoom(magnify);
                for(float px:new float[]{.2f,w*.25f,w*.5f,w-.2f})for(float py:new float[]{.2f,h*.25f,h*.5f,h-.2f}) {
                    int pixel=view.pixelAt(px,py);
                    assertTrue(pixel>=0);
                    float sourceX=(px-view.left())/view.scale(),sourceY=(py-view.top())/view.scaleY();
                    assertEquals((int)sourceX,pixel&65535);
                    assertEquals((int)sourceY,pixel>>>16);
                    assertEquals(px,view.screenX(sourceX),.002f);
                    assertEquals(py,view.screenY(sourceY),.002f);
                    assertEquals(px,view.videoX()+((w-fit*dw)*.5f+sourceX*fit)*view.videoScaleX(),.003f);
                    assertEquals(py,view.videoY()+((h-fit*dh)*.5f+sourceY*fit)*view.videoScaleY(),.003f);
                }
                assertEquals(-1,view.pixelAt(w,h-1));assertEquals(-1,view.pixelAt(w-1,h));
            }
            view.reset();view.beginPinch();
            view.pinch(w*.25f,h*.75f,w*.25f,h*.75f,2);
            assertEquals(w*.25f,view.screenX(dw*.25f),.01f);
            assertEquals(h*.75f,view.screenY(dh*.75f),.01f);
            DesktopViewport copy=new DesktopViewport();copy.copyFrom(view);
            assertTrue(copy.stretched());
            assertTrue(copy.stretch(false));
            assertEquals(fit,copy.scale(),.00001f);
            assertEquals(fit,copy.scaleY(),.00001f);
            assertEquals(1,copy.videoScaleX(),0);assertEquals(1,copy.videoScaleY(),0);
        }
    }

    // Enter through the same toolbar binding used by a real temporary desktop.
    // The old full-width bar must never reserve space or obscure the first tile.
    @Test public void temporaryDesktopHasReadOnlyTopCornerAndLocalFillOnly()throws Exception {
        OfficeActivity a=Robolectric.buildActivity(OfficeActivity.class).get();
        a.getWindow().getDecorView();
        field(a,"displayOnly",true);
        OfficeActivity.Session session=new OfficeActivity.Session(a,"test.invalid",new TabletUiTest.Token(63));
        session.firstRendered=true;
        FrameLayout parent=new FrameLayout(a),chrome=new FrameLayout(a);
        OfficeDesktopView desktop=new OfficeDesktopView(a);
        parent.addView(desktop);parent.addView(chrome);
        field(a,"desktop",desktop);field(a,"chrome",chrome);field(a,"session",session);
        field(a,"temporaryRoute",true);field(a,"resumed",true);field(a,"windowFocused",true);
        SessionOverlay overlay=new SessionOverlay(a,chrome,session.connection,NONE);
        field(a,"overlay",overlay);
        android.widget.LinearLayout row=new android.widget.LinearLayout(a);
        tool(row,"返回");tool(row,"画面");tool(row,"连接状态");tool(row,"旋转");
        OfficeToolbar bar=new OfficeToolbar(a,row,null,"测试");
        field(a,"toolbarScroll",bar);chrome.addView(bar);
        bar.bind(chrome,overlay,null,true,false,desktop);
        try {
            applyZoomReference(desktop);
            layout(parent,844,390);
            bar.enter();layout(parent,844,390);
            assertEquals(0,desktop.getTop());
            assertEquals(390,desktop.getHeight());
            assertFalse(bar.sessionRailActive());
            required(chrome,"仅查看");
            for(String label:new String[]{"鼠标","快捷键","输入","触控板","虚拟键盘","组合与语音","文件传输"})
                assertNull(label,find(chrome,label));
            assertEquals(44,required(chrome,"断开").getWidth());
            click(chrome,"铺满窗口");layout(parent,844,390);
            assertEquals(0,desktop.screenX(0),.01f);
            assertEquals(0,desktop.screenY(0),.01f);
            assertEquals(844,desktop.screenX(1920),.01f);
            assertEquals(390,desktop.screenY(1080),.01f);
            assertEquals((1079<<16)|1919,desktop.viewport().pixelAt(843.9f,389.9f));
            click(chrome,"恢复等比");layout(parent,844,390);
            assertEquals(-1,desktop.viewport().pixelAt(0,0));
            click(chrome,"展开统计详情");layout(parent,844,390);
            assertEquals(com.limelight.R.drawable.handy_ui_chart_bar_fill,
                    graphic((TextView)required(chrome,"收起统计详情")));
            click(chrome,"收起统计详情");
            assertTrue(bar.status("当前状态","合成诊断"));
            assertFalse(overlay.areStatsVisible());
            required(chrome,"收起统计详情");
            assertTrue(bar.dismissPanel());
            click(chrome,"收起工具栏");
            assertNull(find(chrome,"断开"));
            click(chrome,"展开工具栏");layout(parent,844,390);
            View stale=required(chrome,"断开");
            bar.leave();
            stale.performClick();
            assertFalse(a.isFinishing());
        } finally {bar.leave();overlay.close();desktop.close();session.close();}
    }

    @Test public void smallDesktopNeverMountsTheOldTabletKeyboardDeck()throws Exception {
        OfficeActivity a=Robolectric.buildActivity(OfficeActivity.class).get();
        a.getWindow().getDecorView();
        OfficeActivity.Session session=new OfficeActivity.Session(a,"test.invalid",new TabletUiTest.Token(61));
        session.firstRendered=true;session.controlsEnabled=true;
        FrameLayout chrome=new FrameLayout(a);
        OfficeDesktopView desktop=new OfficeDesktopView(a);
        desktop.setLayoutParams(new FrameLayout.LayoutParams(-1,-1));
        desktop.setDesktopSize(1920,1080);layout(desktop,240,400);
        field(a,"desktop",desktop);field(a,"chrome",chrome);field(a,"session",session);
        field(a,"resumed",true);field(a,"windowFocused",true);
        SessionOverlay overlay=new SessionOverlay(a,chrome,session.connection,NONE);
        ControlPanel panel=new ControlPanel(a,chrome,session.connection,editing->{});
        field(a,"panel",panel);field(a,"overlay",overlay);
        android.widget.LinearLayout row=new android.widget.LinearLayout(a);
        tool(row,"返回");tool(row,"画面");tool(row,"旋转");
        OfficeToolbar bar=new OfficeToolbar(a,row,null,"测试");
        field(a,"toolbarScroll",bar);chrome.addView(bar);
        bar.bind(chrome,overlay,panel,false,false,desktop);
        try {
            layout(chrome,240,400);
            overlay.setReady(true);panel.setReady(true);bar.enter();layout(chrome,240,400);
            assertFalse(bar.sessionRailActive());
            assertEquals(44,required(chrome,"断开").getHeight());
            required(chrome,"输入");
            View prior=required(chrome,"快捷键");
            session.controlsEnabled=false;bar.refresh();layout(chrome,240,400);
            assertNull(find(chrome,"输入"));assertNull(find(chrome,"快捷键"));
            required(chrome,"仅查看");
            prior.performClick();
            assertFalse(panel.isEditing());
            layout(chrome,390,844);bar.refresh();layout(chrome,390,844);
            assertTrue(bar.sessionRailActive());
            assertNull(find(chrome,"铺满窗口"));
        } finally {bar.leave();panel.close();overlay.close();desktop.close();session.close();}
    }

    @Test public void compatibilityZoomWaitsForAFrameAndRejectsRetiredViewOnlyActions() throws Exception {
        OfficeActivity a=Robolectric.buildActivity(OfficeActivity.class).get();
        field(a,"displayOnly",true);
        OfficeActivity.Session session=new OfficeActivity.Session(a,"test.invalid",new TabletUiTest.Token(59));
        OfficeDesktopView desktop=new OfficeDesktopView(a);
        desktop.setDesktopSize(1661,1080);
        layout(desktop,320,220);
        field(a,"desktop",desktop);
        field(a,"session",session);
        field(a,"resumed",true);
        field(a,"windowFocused",true);
        field(a,"chrome",new FrameLayout(a));
        android.widget.LinearLayout row=new android.widget.LinearLayout(a);
        row.addView(new android.widget.Button(a));
        field(a,"toolbarScroll",new OfficeToolbar(a,row,null,""));
        try {
            a.showDisplaySettings();
            AlertDialog first=ShadowAlertDialog.getLatestAlertDialog();
            assertEquals(-1,optionIndex(first,"浏览与缩放"));
            first.dismiss();
            session.firstRendered=true;
            a.showDisplaySettings();
            AlertDialog stale=ShadowAlertDialog.getLatestAlertDialog();
            int at=optionIndex(stale,"浏览与缩放");
            assertTrue(at>=0);
            session.awaitingPicture=true;
            stale.getListView().performItemClick(null,at,at);
            ShadowLooper.idleMainLooper();
            assertEquals(1,desktop.viewport().factor(),.001f);
            session.awaitingPicture=false;
            a.showDisplaySettings();
            AlertDialog ready=ShadowAlertDialog.getLatestAlertDialog();
            at=optionIndex(ready,"浏览与缩放");
            assertTrue(at>=0);
            ready.getListView().performItemClick(null,at,at);
            ShadowLooper.idleMainLooper();
            Field f=OfficeActivity.class.getDeclaredField("localZoom");
            f.setAccessible(true);
            LocalZoomDialog dialog=(LocalZoomDialog)f.get(a);
            assertNotNull(dialog);
            assertTrue(dialog.isShowing());
            assertEquals(2f,desktop.viewport().factor(),.001f);
            assertFalse(session.controlsEnabled);
            assertFalse(session.controlsRequested);
            dialog.dismiss();
            ShadowLooper.idleMainLooper();
            assertNull(f.get(a));
            a.showDisplaySettings();
            AlertDialog again=ShadowAlertDialog.getLatestAlertDialog();
            assertTrue(optionIndex(again,"平移与缩放")>=0);
            assertEquals(-1,optionIndex(again,"浏览与缩放"));
            again.dismiss();
        } finally {desktop.close();session.close();}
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
    private static TabletSessionTools tools(Activity a,FrameLayout root,Runnable settings) {
        TabletSessionTools tools=new TabletSessionTools(a,root,new OfficeActivity.Session.ToolState(),
                NONE,NONE,NONE,NONE,NONE,settings,NONE,null);
        tools.render(true,"鼠标",true);
        assertNull(find(root,"断开"));
        assertNull(find(root,"输入"));
        click(root,"展开工具栏");
        return tools;
    }

    @Test public void closingImeKeepsActionsWithoutExpandingRealShortWindows() {
        Activity a=Robolectric.buildActivity(Activity.class).create().get();
        FrameLayout window=new FrameLayout(a),host=new FrameLayout(a);
        window.addView(host,new FrameLayout.LayoutParams(-1,-1));
        android.view.WindowInsets visible=new android.view.WindowInsets.Builder()
                .setInsets(android.view.WindowInsets.Type.systemBars(),android.graphics.Insets.of(0,24,0,24))
                .setInsets(android.view.WindowInsets.Type.ime(),android.graphics.Insets.of(0,0,0,176))
                .setVisible(android.view.WindowInsets.Type.ime(),true).build();
        window.setPadding(0,24,0,176);
        layout(window,667,320);
        assertEquals(120,host.getHeight());
        // Current content is only 120 dp high, but the post-IME viewport is 272.
        assertTrue(OfficeToolbar.railFits(host,visible));
        assertFalse(OfficeToolbar.railFits(host,null));
        window.setPadding(0,24,0,24);
        layout(window,667,320);
        assertTrue(OfficeToolbar.railFits(host,null));
        layout(window,667,267);
        assertFalse(OfficeToolbar.railFits(host,visible));
        layout(window,667,268);
        assertTrue(OfficeToolbar.railFits(host,visible));
        layout(window,279,320);
        assertFalse(OfficeToolbar.railFits(host,visible));
    }

    private static void checkRailIcon(ViewGroup slot,String label) {
        int expected=switch(label) {
            case "画面" -> com.limelight.R.drawable.handy102_picture;
            case "操作方式，鼠标" -> com.limelight.R.drawable.handy102_mouse;
            case "输入" -> com.limelight.R.drawable.handy102_input;
            case "收起工具栏" -> com.limelight.R.drawable.handy102_point_right;
            case "展开工具栏" -> com.limelight.R.drawable.handy102_point_left;
            default -> throw new AssertionError(label);
        };
        ImageView face=(ImageView)slot.getChildAt(0);
        int size=23;
        assertEquals(label,size,face.getWidth());
        assertEquals(label,size,face.getHeight());
        MobileActionChecks.checkIcon(label,face,expected,
                new android.graphics.PorterDuffColorFilter(0xffffffff,android.graphics.PorterDuff.Mode.SRC_IN));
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
                    {280,220,0},{768,1024,44},{1024,768,0},{568,280,54},
                    {1180,820,0},{820,1180,0},{667,320,0}}) {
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
                    checkRailIcon(slot,label);
                    assertEquals(0xffffffff,((TextView)slot.getChildAt(1)).getCurrentTextColor());
                }
                if(size[0]==390||size[0]==768||size[0]==1180||size[0]==820||size[0]==667)
                    render(root,"open-"+size[0]+"-"+theme);
                click(rail,"收起工具栏");
                layout(root,size[0],size[1]);
                assertNull(find(root,"断开"));
                assertNull(find(rail,"输入"));
                assertEquals(44,rail.getWidth());
                assertEquals(60,rail.getHeight());
                assertEquals(size[0],rail.getX()+rail.getWidth(),.5f);
                assertEquals((size[1]-size[2])/2f,rail.getY()+30,.5f);
                if(size[0]==390)render(root,"folded-"+theme);
                if(size[0]==1180&&size[1]==820)render(root,"compare-screen-"+theme);
                checkRailIcon((ViewGroup)required(rail,"展开工具栏"),"展开工具栏");
                click(rail,"展开工具栏");
            }
            tools.close();
            assertEquals(0,root.getChildCount());
        }
    }

    @Test public void disconnectIsImmediateAndOnlyTheCurrentExpansionCanEndTheDesktop() {
        Activity a=Robolectric.buildActivity(Activity.class).setup().get();
        FrameLayout root=new FrameLayout(a);
        TabletSessionTools tools=tools(a,root,NONE);
        AlertDialog prior=ShadowAlertDialog.getLatestAlertDialog();
        layout(root,844,390);
        View old=required(root,"断开");
        click(root,"收起工具栏");
        old.performClick();
        assertFalse(a.isFinishing());
        click(root,"展开工具栏");
        old.performClick();
        assertFalse(a.isFinishing());
        View second=required(root,"断开");
        tools.render(false,"",false);
        second.performClick();
        tools.render(true,"鼠标",true);
        second.performClick();
        assertFalse(a.isFinishing());
        View previous=required(root,"断开");
        tools.close();
        previous.performClick();
        assertFalse(a.isFinishing());
        tools=tools(a,root,NONE);
        layout(root,844,390);
        click(root,"断开");
        assertTrue(a.isFinishing());
        assertSame(prior,ShadowAlertDialog.getLatestAlertDialog());
        tools.close();
    }

    @Test public void cleanPictureHeaderAndLocalRotationStaySeparateAndDismissedPanelsCannotAct() throws Exception {
        Activity a=Robolectric.buildActivity(Activity.class).create().get();
        FrameLayout root=new FrameLayout(a);
        int[] clicks={0};
        TabletSessionTools tools=tools(a,root,()->clicks[0]++);
        tools.render(true,"鼠标",false);
        layout(root,320,568);
        assertNull(find(root,"输入"));
        assertNull(find(root,"操作方式，鼠标"));
        View rail=root.getChildAt(1);
        assertTrue(tools.show("画面 · 接收 1920 × 1080",new String[]{"设置"},new Runnable[]{NONE},null));
        layout(root,320,568);
        assertNull(find(root,"旋转"));
        assertNull(find(root,"调整分辨率"));
        assertNull(find(root,"还原画面"));
        assertNull(find(root,"设置"));
        View close=required(root,"关闭面板");
        assertEquals(44,close.getWidth());
        assertEquals(44,close.getHeight());
        assertTrue(required(rail,"画面").isSelected());
        View panel=((ViewGroup)root.getChildAt(root.getChildCount()-1)).getChildAt(0);
        assertEquals(8,rail.getX()-panel.getX()-panel.getWidth(),1f);
        render(root,"viewer-320");
        assertTrue(close.performClick());
        assertTrue(required(rail,"画面").performLongClick());
        assertEquals(1,clicks[0]);
        clicks[0]=0;
        assertTrue(tools.show("设置",new String[]{"旋转本机画面"},new Runnable[]{()->clicks[0]++},null));
        layout(root,320,568);
        View old=required(root,"旋转本机画面");
        assertTrue(old.performClick());
        assertEquals(1,clicks[0]);
        assertFalse(required(rail,"画面").isSelected());
        tools.render(true,"鼠标",true);
        String[] sizes=new String[OfficePicture.SIZES.length];
        Runnable[] actions=new Runnable[sizes.length];
        assertEquals(5,sizes.length);
        for(int i=0;i<sizes.length;i++) {
            sizes[i]=OfficePicture.size(i);
            actions[i]=NONE;
        }
        String status="接收 1920 × 1080\n实际 1920 × 1080 · 已按请求切换电脑分辨率";
        assertTrue(tools.show("分辨率\n本次临时调整\n"+status,sizes,actions,null,4));
        for(int i=0;i<sizes.length;i++)assertEquals(i==4,required(root,sizes[i]).isSelected());
        required(root,"本次临时调整");
        required(root,status);
        required(root,"返回画面");
        layout(root,320,568);
        assertEquals(434,flyout(root).getHeight());
        assertEquals(44,required(root,"1440 × 1080 · 4∶3").getHeight());
        render(root,"resolution-320");
        layout(root,1024,768);
        assertEquals(316,flyout(root).getWidth());
        render(root,"resolution-1024");
        compare(root,"resolution",1180,820);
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
                new String[]{"调整分辨率\n实际 1920 × 1080","重置本机画面缩放","设置"},
                new Runnable[]{NONE,NONE,NONE},null));
        layout(root,768,1024);
        assertTrue(required(root,"自动均衡").isSelected());
        assertEquals(346,flyout(root).getHeight());
        View adjust=required(root,"调整分辨率");
        assertSame(adjust.getParent(),required(root,"接收画面").getParent().getParent());
        assertTrue(adjust.getHeight()>=44);
        required(root,"还原画面");
        assertNull(find(root,"旋转"));
        render(root,"picture-768");
        compare(root,"video",1180,820);
        field(a,"rateKbps",512);
        assertTrue(tools.show("画面 · 接收 1280 × 720\n电脑已在本地调整，以本地设置为准",
                new String[]{"设置"},new Runnable[]{NONE},null));
        layout(root,390,844);
        assertEquals(216,flyout(root).getHeight());
        required(root,"当前使用办公优先");
        required(root,"电脑已在本地调整分辨率");
        assertNull(find(root,"调整分辨率"));
        assertNull(find(root,"还原画面"));
        assertNull(find(root,"自动均衡"));
        render(root,"picture-local");
        field(a,"rateKbps",1024);
        assertTrue(tools.show("操作方式 · 滑动移动指针",
                new String[]{"使用鼠标","使用触控","悬停（Hover）· 开","光标大小 · 标准"},
                new Runnable[]{NONE,()->calls[0]++,NONE,NONE},null,0));
        layout(root,390,844);
        required(root,"鼠标与触控");
        assertTrue(required(root,"标准").isSelected());
        assertEquals(298,flyout(root).getHeight());
        render(root,"pointer-390");
        compare(root,"mouse",1180,820);
        compare(root,"shortmouse",667,320);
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
        layout(root,320,240);
        View constrained=flyout(root);
        assertTrue(constrained.getY()>=root.getChildAt(0).getY()+root.getChildAt(0).getHeight()+8);
        assertEquals(162,constrained.getHeight());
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
        assertEquals(View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS,
                root.getChildAt(1).getImportantForAccessibility());
        layout(root,1024,768);
        View panel=((ViewGroup)root.getChildAt(root.getChildCount()-1)).getChildAt(0);
        assertEquals(340,panel.getWidth());
        assertEquals(12,panel.getX(),.5f);
        assertEquals(66,panel.getY(),.5f);
        for(String text:new String[]{"TCP 往返","下载","接收帧率","<1 ms","123 KB/s","17 帧/秒"})
            required(root,text);
        assertNull(find(root,"累计 8 MB"));
        assertNull(find(root,"分阶段诊断"));
        for(String label:new String[]{"TCP 往返","123 KB/s"})
            assertEquals(16f,((TextView)required(root,label)).getTextSize(),.01f);
        render(root,"signal-1024");
        compare(root,"signal",820,650);
        click(root,"详细诊断");
        layout(root,1024,768);
        assertEquals(536,panel.getWidth());
        render(root,"diagnostics-1024");
        compare(root,"diag",820,650);
        required(root,"累计 8 MB");
        required(root,"分阶段诊断");
        assertNull(find(root,"设置"));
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
        click(root,"关闭连接状态");
        assertNotEquals(View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS,
                root.getChildAt(1).getImportantForAccessibility());
        tools.close();
        HandyUi.preferences(a).edit().putString("theme","light").apply();
        tools=tools(a,root,NONE);
        layout(root,320,568);
        assertTrue(tools.status("累计 0 B","暂无样本"));
        layout(root,320,568);
        render(root,"signal-320-light");
        tools.rate("712.6 KB/s","60 帧/秒","累计 8 MB");
        layout(root,320,568);
        for(String item:new String[]{"下载","712.6 KB/s","接收帧率","60 帧/秒"})
            assertEquals(item,1,((TextView)required(root,item)).getLineCount());
        render(root,"signal-320-rate");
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

    @Test public void occupancyUsesOnlySignedStateAndNeverOffersAnExpiredTakeover() {
        long[] now={0};
        String nonce=java.util.Base64.getUrlEncoder().withoutPadding().encodeToString(new byte[32]);
        byte[] next=new byte[32];next[0]=1;
        String token=java.util.Base64.getUrlEncoder().withoutPadding().encodeToString(next);
        for(boolean paused:new boolean[]{false,true}) {
            String stage=paused?"desktop_paused":"desktop_active";
            DesktopRelease offer=DesktopRelease.offer("fixture.invalid",null,null,null,nonce,stage,token,()->now[0]);
            assertNotNull(offer);
            assertEquals(paused,offer.paused);
            assertEquals(55000,offer.remainingMs());
            String action=paused?"在后台保留了「书房电脑」的桌面连接。":"正在控制「书房电脑」。";
            assertEquals("「客厅平板」"+action+"继续将断开它的桌面连接。",
                    DesktopReleaseDialog.occupancy("书房电脑","客厅平板",offer.paused,offer.available()));
            assertEquals("另一台设备"+action+"请稍后重试。",DesktopReleaseDialog.explanation(stage,"书房电脑"));
            now[0]+=TimeUnit.SECONDS.toNanos(55);
            assertFalse(offer.available());
            assertEquals(DesktopRelease.Result.STALE,offer.request(()->fail("expired")));
            assertFalse(DesktopReleaseDialog.occupancy("书房电脑",DesktopPresence.name("invalid@example.test"),
                    offer.paused,offer.available()).contains("断开"));
        }
        for(String reason:new String[]{"controller_active","approval_pending","temporary_access",
                "transfer_active","desktop_transition","host_locked","private detail"}) {
            assertNull(DesktopRelease.offer("fixture.invalid",null,null,null,nonce,reason,token,()->now[0]));
            String hint=DesktopReleaseDialog.explanation(reason,"invalid@example.test");
            assertFalse(hint.contains("断开")||hint.contains("private")||hint.contains("@"));
        }
        assertNull(DesktopRelease.offer("fixture.invalid",null,null,null,nonce,"desktop_active",nonce,()->now[0]));
        assertNull(DesktopRelease.offer("fixture.invalid",null,null,null,nonce,"desktop_paused",null,()->now[0]));
        assertEquals(DesktopNotice.BUSY,DesktopNotice.cause("desktop_transition",-3,false,false,true));
        assertEquals(DesktopNotice.BUSY,DesktopNotice.cause("legacy",-3,false,false,true));
        assertEquals(DesktopNotice.REPLACED,DesktopNotice.cause("desktop_replaced",-3,true,false,false));
        assertEquals(DesktopNotice.IDENTITY,DesktopNotice.cause("identity",-3,false,false,false));
        assertEquals(DesktopNotice.RECOVERY_FAILED,DesktopNotice.cause("retry",-5,false,true,true));
        assertEquals(DesktopNotice.UNKNOWN,DesktopNotice.restored(7));
        assertEquals(DesktopNotice.BUSY,DesktopNotice.restored(DesktopNotice.BUSY.ordinal()+1));
        assertFalse(DesktopNotice.BUSY.reconnect);
        assertEquals("「书房电脑」当前无法恢复这个桌面。请稍后查看设备状态。",DesktopNotice.BUSY.message("书房电脑"));
    }

    @Test public void checkingDialogKeepsBackFocusedAndNeverAcceptsLateOrRepeatedActions() throws Exception {
        var owner=Robolectric.buildActivity(Activity.class).setup();
        Activity page=owner.get();
        List<String> actions=new ArrayList<>();
        String checking="正在核对控制「书房电脑」的设备…";
        String verified=DesktopReleaseDialog.occupancy("书房电脑","客厅平板",true,true);
        try {
            for(int mode=0;mode<3;mode++) {
                AlertDialog dialog=DesktopAlerts.checking(page,checking,()->actions.add("back"));
                ShadowLooper.idleMainLooper(300,TimeUnit.MILLISECONDS);
                View root=dialog.getWindow().getDecorView();
                View back=dialog.getButton(-2),primary=dialog.getButton(-1);
                required(root,checking);
                assertTrue(back.hasFocus());
                assertTrue(back.isEnabled());
                assertFalse(primary.isEnabled());
                if(mode==1)renderOccupancy(dialog,"checking");
                primary.performClick();
                assertTrue(dialog.isShowing());
                if(mode==0) {
                    dialog.cancel();
                    ShadowLooper.idleMainLooper(16,TimeUnit.MILLISECONDS);
                    DesktopAlerts.confirmed(dialog,verified,()->actions.add("stale"));
                    assertFalse(primary.isEnabled());
                } else {
                    DesktopAlerts.confirmed(dialog,verified,()->actions.add("release"));
                    DesktopAlerts.confirmed(dialog,"replaced",()->actions.add("duplicate"));
                    assertTrue(back.hasFocus());
                    assertTrue(primary.isEnabled());
                    assertNull(find(root,checking));
                    required(root,verified);
                    if(mode==1)renderOccupancy(dialog,"paused");
                    if(mode==1)back.performClick();
                    else primary.performClick();
                }
                primary.performClick();
                assertFalse(dialog.isShowing());
            }
            assertEquals(List.of("back","back","release"),actions);
        } finally {owner.pause().stop().destroy();}
    }

    private static void renderOccupancy(AlertDialog dialog,String name) throws Exception {
        ScrollView card=(ScrollView)((ViewGroup)dialog.getWindow().findViewById(android.R.id.content)).getChildAt(0);
        card.measure(View.MeasureSpec.makeMeasureSpec(362,View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(440,View.MeasureSpec.AT_MOST));
        layout(card,362,card.getMeasuredHeight());
        assertTrue(card.getHeight()>=208);
        assertEquals(dialog.getButton(-1).getWidth(),dialog.getButton(-2).getWidth());
        render(card,name);
    }

    @Test public void transitionUsesOneTitleAndRecoveryNeverFlashesOrSurvivesCancellation() throws Exception {
        var owner=Robolectric.buildActivity(Activity.class).setup();
        Activity a=owner.get();
        int[] cancelled={0};
        ConnectionScreen screen=new ConnectionScreen(a,"fixture","远程桌面",NONE,()->cancelled[0]++);
        a.setContentView(screen);
        Bitmap still=Bitmap.createBitmap(390,844,Bitmap.Config.ARGB_8888);
        // An opaque synthetic frame makes the darkening and capsule visible in the preview.
        still.eraseColor(0xff415064);
        try {
            Settings.Global.putFloat(a.getContentResolver(),Settings.Global.ANIMATOR_DURATION_SCALE,1f);
            Settings.Global.putFloat(a.getContentResolver(),Settings.Global.TRANSITION_ANIMATION_SCALE,1f);
            screen.setTemporary(true);
            screen.progress("正在等待首帧","画面准备好后会自动进入桌面。");
            layout(screen,768,1024);
            View heading=required(screen,"正在连接桌面");
            assertEquals(440,((View)heading.getParent()).getWidth());
            assertNull(find(screen,"fixture"));
            assertTrue(required(screen,"取消").getWidth()>=124);
            assertTrue(required(screen,"取消").getHeight()>=48);
            TextView temp=(TextView)required(screen,"临时连接 · 不保存配对");
            assertNotNull(temp.getCompoundDrawablesRelative()[0]);
            render(screen,"waiting-tablet");
            screen.setTemporary(false);
            compare(screen,"loading",820,650);
            layout(screen,568,320);
            assertNull(find(screen,"临时连接 · 不保存配对"));
            assertEquals(View.GONE,((ViewGroup)heading.getParent()).getChildAt(0).getVisibility());
            render(screen,"waiting-short");
            screen.recovering(still,"正在恢复桌面");
            ShadowLooper.idleMainLooper(139,TimeUnit.MILLISECONDS);
            assertNull(find(screen,"取消恢复并断开"));
            screen.hide();
            ShadowLooper.idleMainLooper(500,TimeUnit.MILLISECONDS);
            assertNull(((ImageView)screen.getChildAt(0)).getDrawable());
            screen.recovering(still,"正在恢复桌面");
            ShadowLooper.idleMainLooper(139,TimeUnit.MILLISECONDS);
            assertNull(find(screen,"取消恢复并断开"));
            ShadowLooper.idleMainLooper(1,TimeUnit.MILLISECONDS);
            View cancel=required(screen,"取消恢复并断开");
            View bar=(View)cancel.getParent();
            // The looper may have committed the first animation frame already.
            // Assert the configured fade and its end state, not an intermediate alpha.
            assertTrue(bar.isAttachedToWindow());
            assertEquals(140L,bar.animate().getDuration());
            ShadowLooper.idleMainLooper(320,TimeUnit.MILLISECONDS);
            layout(screen,390,844);
            assertEquals(1f,bar.getAlpha(),.01f);
            assertEquals(.86f,screen.getChildAt(0).getAlpha(),.01f);
            assertEquals(12,bar.getTop());
            assertTrue(cancel.getWidth()>=44&&cancel.getHeight()>=44);
            render(screen,"recovering");
            compare(screen,"recovery",820,650);
            screen.showFailure("certificate",-2,"",false,false);
            screen.setTemporary(true);
            screen.showFailure("authorization",-4,"",false,false);
            required(screen,"请机主确认临时共享和本次权限，并重新核对安全码。电脑身份变化时请先核实身份。");
            assertNull(find(screen,"重新连接"));
            screen.setTemporary(false);
            assertNull(((ImageView)screen.getChildAt(0)).getDrawable());
            assertNull(find(screen,"取消恢复并断开"));
            Settings.Global.putFloat(a.getContentResolver(),Settings.Global.ANIMATOR_DURATION_SCALE,0f);
            screen.recovering(null,"正在恢复桌面");
            assertEquals(1f,bar.getAlpha(),.01f);
            click(screen,"取消恢复并断开");
            cancel.performClick();
            assertEquals(1,cancelled[0]);
            screen.hide();
        } finally {
            Settings.Global.putFloat(a.getContentResolver(),Settings.Global.ANIMATOR_DURATION_SCALE,1f);
            Settings.Global.putFloat(a.getContentResolver(),Settings.Global.TRANSITION_ANIMATION_SCALE,1f);
            screen.hide();
            still.recycle();
            owner.pause().stop().destroy();
        }
    }

    @Test public void compactDragBadgeLeavesTheDropTargetClear() {
        assertEquals(44,DragBadge.badgeTop(220,0,0,1));
        assertEquals(148,DragBadge.badgeTop(820,0,0,1));
        assertEquals(52,DragBadge.badgeTop(844,20,160,1));
        assertEquals(21,DragBadge.badgeTop(844,0,130,1));
        assertEquals(104,DragBadge.badgeTop(1688,40,320,2));
    }

    private static KeyEvent physical(int action,int key,int scan,int modifiers) {
        return new KeyEvent(1,2,action,key,0,modifiers,54,scan,0,InputDevice.SOURCE_KEYBOARD);
    }
    private static void stroke(ExternalKeys.Forwarder route,int key,int scan,int modifiers,Runnable paste) {
        assertTrue(route.route(physical(KeyEvent.ACTION_DOWN,key,scan,modifiers),paste));
        assertTrue(route.route(physical(KeyEvent.ACTION_UP,key,scan,modifiers),paste));
    }

    @Test public void physicalLayoutsCoverAll104PositionsAndRejectInvalidPreferences() {
        int count=0;
        for(int i=0;i<=0x1ff;i++) {
            if(PhysicalKeyEditor.name(i,true)==null)continue;
            assertNotNull(PhysicalKeyEditor.name(i,false));
            count++;
        }
        assertEquals(104,count);
        assertEquals("右 Option",PhysicalKeyEditor.name(0x1b8,true));
        assertEquals("右 Alt",PhysicalKeyEditor.name(0x1b8,false));
        assertEquals("数字键盘 Enter",PhysicalKeyEditor.name(0x19c,true));
        assertEquals("Enter",PhysicalKeyEditor.name(0x11c,true));
        assertEquals("左 Win",PhysicalKeyEditor.name(91,false));
        assertEquals("F15",PhysicalKeyEditor.name(19,true));
        PhysicalKeyEditor.Layout mapping=new PhysicalKeyEditor.Layout();
        mapping.preset(true);
        mapping.assign(0x13b,0x19c);
        PhysicalKeyEditor.Layout saved=PhysicalKeyEditor.Layout.decode(mapping.encode());
        assertEquals(0x11d,saved.target(91));
        assertEquals(0x19d,saved.target(92));
        assertEquals(0x19c,saved.target(0x13b));
        for(Object raw:new Object[]{null,true,"91=285,91=413","91=285,","91=91","91=999","-1=285","91=285,92="})
            assertFalse(PhysicalKeyEditor.Layout.decode(raw).changed());
    }

    @Test public void physicalKeysPreserveSidesAndSharedDestinationsWithoutRemappingLocalPaste() {
        List<Integer> sent=new ArrayList<>();
        ExternalKeys.Forwarder route=new ExternalKeys.Forwarder((key,down)->sent.add(down?key:-key));
        PhysicalKeyEditor.Layout layout=new PhysicalKeyEditor.Layout();
        layout.preset(true);
        layout.assign(0x11e,0x130);
        layout.assign(0x12f,0x11e);
        route.begin(layout,true);
        layout.preset(false);
        int[] pasted={0};
        Runnable paste=()->pasted[0]++;
        stroke(route,KeyEvent.KEYCODE_A,30,KeyEvent.META_META_ON,paste);
        assertEquals(List.of(0x11d,0x130,-0x130,-0x11d),sent);
        sent.clear();
        int meta=KeyEvent.META_META_ON|KeyEvent.META_META_RIGHT_ON;
        assertTrue(route.route(physical(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_META_RIGHT,126,meta),paste));
        stroke(route,KeyEvent.KEYCODE_A,30,KeyEvent.META_META_ON,paste);
        assertTrue(route.route(physical(KeyEvent.ACTION_UP,KeyEvent.KEYCODE_META_RIGHT,126,0),paste));
        assertEquals(List.of(0x19d,0x130,-0x130,-0x19d),sent);
        sent.clear();
        assertTrue(route.route(physical(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_A,30,0),paste));
        assertTrue(route.route(physical(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_B,48,0),paste));
        assertTrue(route.route(physical(KeyEvent.ACTION_UP,KeyEvent.KEYCODE_A,30,0),paste));
        assertEquals(List.of(0x130),sent);
        assertTrue(route.route(physical(KeyEvent.ACTION_UP,KeyEvent.KEYCODE_B,48,0),paste));
        assertEquals(List.of(0x130,-0x130),sent);
        sent.clear();
        route.route(physical(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_META_LEFT,125,KeyEvent.META_META_ON),paste);
        stroke(route,KeyEvent.KEYCODE_V,47,KeyEvent.META_META_ON,paste);
        route.route(physical(KeyEvent.ACTION_UP,KeyEvent.KEYCODE_META_LEFT,125,0),paste);
        assertEquals(1,pasted[0]);assertTrue(sent.isEmpty());
        route.route(physical(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_META_LEFT,125,KeyEvent.META_META_ON),paste);
        assertFalse(route.route(physical(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_TAB,15,KeyEvent.META_META_ON),paste));
        route.route(physical(KeyEvent.ACTION_UP,KeyEvent.KEYCODE_META_LEFT,125,0),paste);
        assertTrue(sent.isEmpty());
        stroke(route,KeyEvent.KEYCODE_V,47,0,paste);
        assertEquals(List.of(0x11e,-0x11e),sent);
        assertEquals(1,pasted[0]);
    }

    @Test public void macControlPasteRespectsThePhysicalSideAndNeverRewritesSavedControlKeys() {
        List<Integer> sent=new ArrayList<>();
        ExternalKeys.Forwarder route=new ExternalKeys.Forwarder((key,down)->sent.add(down?key:-key));
        PhysicalKeyEditor.Layout layout=new PhysicalKeyEditor.Layout();
        int[] pasted={0};
        Runnable paste=()->pasted[0]++;
        int ctrl=KeyEvent.META_CTRL_ON;
        route.begin(layout,true);
        stroke(route,KeyEvent.KEYCODE_V,47,ctrl,paste);
        stroke(route,KeyEvent.KEYCODE_V,47,KeyEvent.META_META_ON,paste);
        assertEquals(2,pasted[0]);assertTrue(sent.isEmpty());
        assertTrue(PasteShortcut.keycap(true,new int[]{0x11d,0x12f}));
        assertTrue(PasteShortcut.keycap(true,new int[]{0x19d,0x12f}));
        assertFalse(PasteShortcut.target(true,new int[]{0x11d,0x12f}));
        assertFalse(PasteShortcut.keycap(true,new int[]{0x11d,0x12a,0x12f}));
        layout.assign(0x19d,0x138);
        assertNull(layout.mappedControlPaste(true,false));
        assertNotNull(layout.mappedControlPaste(false,false)); // No side is ambiguous.
        route.begin(layout,true);
        route.route(physical(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_CTRL_LEFT,29,ctrl),paste);
        stroke(route,KeyEvent.KEYCODE_V,47,ctrl,paste);
        route.route(physical(KeyEvent.ACTION_UP,KeyEvent.KEYCODE_CTRL_LEFT,29,0),paste);
        assertEquals(3,pasted[0]);assertTrue(sent.isEmpty());
        route.route(physical(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_CTRL_RIGHT,97,ctrl),paste);
        stroke(route,KeyEvent.KEYCODE_V,47,ctrl,paste);
        route.route(physical(KeyEvent.ACTION_UP,KeyEvent.KEYCODE_CTRL_RIGHT,97,0),paste);
        assertEquals(List.of(0x138,0x12f,-0x12f,-0x138),sent);
        sent.clear();
        stroke(route,KeyEvent.KEYCODE_V,47,ctrl|KeyEvent.META_CTRL_RIGHT_ON,paste);
        assertEquals(List.of(0x138,0x12f,-0x12f,-0x138),sent);
        sent.clear();
        layout.assign(0x12f,0x11e);
        route.begin(layout,true);
        stroke(route,KeyEvent.KEYCODE_V,47,ctrl,paste);
        assertEquals(List.of(0x11d,0x11e,-0x11e,-0x11d),sent);
        assertEquals(3,pasted[0]);
        sent.clear();
        stroke(route,KeyEvent.KEYCODE_V,47,KeyEvent.META_META_ON,paste);
        assertEquals(4,pasted[0]);assertTrue(sent.isEmpty());
        stroke(route,KeyEvent.KEYCODE_V,47,ctrl|KeyEvent.META_SHIFT_ON,paste);
        assertEquals(List.of(0x11d,0x12a,0x11e,-0x11e,-0x11d,-0x12a),sent);
        assertEquals(4,pasted[0]);
        sent.clear();
        route.begin(layout,false);
        stroke(route,KeyEvent.KEYCODE_V,47,ctrl,paste);
        assertEquals(4,pasted[0]); // A remapped V also stays literal on Windows.
        assertEquals(List.of(0x11d,0x11e,-0x11e,-0x11d),sent);
    }

    @org.robolectric.annotation.Implements(android.app.Activity.class)
    public static class FocusedDesktop extends org.robolectric.shadows.ShadowActivity {
        @org.robolectric.annotation.Implementation public boolean hasWindowFocus(){return true;}
    }
    private static void checkQueuedKeys(OfficeInputQueue queue,int... keys) throws Exception {
        for(int key:keys) {
            byte[] event=queue.poll();
            assertNotNull(event);
            assertEquals("{\"type\":\"key\",\"code\":"+Math.abs(key)+",\"down\":"+(key>0)+"}",
                    new String(event,java.nio.charset.StandardCharsets.UTF_8));
        }
        assertEquals(0,queue.size());
    }
    @Test @Config(shadows=FocusedDesktop.class)
    public void desktopClipboardRoutesThroughActivityAndOnlyAcceptedMappedInputWins() throws Exception {
        OfficeActivity a=Robolectric.buildActivity(OfficeActivity.class).get();
        a.getWindow().getDecorView();
        OfficeActivity.Session session=new OfficeActivity.Session(a,"test.invalid",new TabletUiTest.Token(87));
        field(a,"session",session);field(a,"pcClient","memory");
        field(a,"resumed",true);field(a,"windowFocused",true);
        session.firstRendered=true;session.controlsEnabled=true;
        boolean[] grant={true};
        OfficeConnection link=session.connection;
        for(Object[] pair:new Object[][]{{"inputReady",true},{"pcClipboard",true},{"clipboardDesktop","memory"},
                {"retainedPairing",(java.util.function.BooleanSupplier)()->grant[0]}}) {
            Field f=OfficeConnection.class.getDeclaredField((String)pair[0]);
            f.setAccessible(true);f.set(link,pair[1]);
        }
        Field inputs=OfficeConnection.class.getDeclaredField("inputs");inputs.setAccessible(true);
        OfficeInputQueue queue=(OfficeInputQueue)inputs.get(link);
        var pointer=OfficeActivity.class.getDeclaredMethod("pointerInput",OfficeConnection.class);
        pointer.setAccessible(true);
        org.json.JSONArray shortcuts=new org.json.JSONArray();
        for(String key:new String[]{"X","V"})
            shortcuts.put(new org.json.JSONObject().put("label","action"+key).put("macro","key RCTRL+"+key));
        ComboLibrary.write(a,false,shortcuts);
        ControlPanel panel=new ControlPanel(a,new FrameLayout(a),(RemoteInput)pointer.invoke(a,link),editing->{},null,link);
        field(a,"panel",panel);
        var board=a.getSystemService(android.content.ClipboardManager.class);
        try {
            board.setPrimaryClip(android.content.ClipData.newPlainText("test","old"));
            panel.setReady(true);
            ShadowLooper.idleMainLooper();
            assertTrue(a.ownsLocalPaste(panel,link));
            assertFalse(link.needsWindowsBaseline());
            assertFalse(panel.needsWindowsWrite());
            int ctrl=KeyEvent.META_CTRL_ON|KeyEvent.META_CTRL_RIGHT_ON;
            for(int action:new int[]{KeyEvent.ACTION_DOWN,KeyEvent.ACTION_UP})
                assertTrue(a.dispatchKeyEvent(physical(action,KeyEvent.KEYCODE_V,47,ctrl)));
            checkQueuedKeys(queue,17,86,-86,-17);
            org.robolectric.shadows.ShadowLooper.idleMainLooper(50,java.util.concurrent.TimeUnit.MILLISECONDS);
            board.setPrimaryClip(android.content.ClipData.newPlainText("test","old"));
            assertTrue(panel.needsWindowsWrite());
            session.controlsEnabled=false;
            panel.editShortcut(physical(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_C,46,ctrl),true);
            assertEquals(0,queue.size());
            session.controlsEnabled=true;
            assertTrue(panel.needsWindowsWrite()); // Rejected C must not change the source.
            for(int action:new int[]{KeyEvent.ACTION_DOWN,KeyEvent.ACTION_UP})
                assertTrue(a.dispatchKeyEvent(physical(action,KeyEvent.KEYCODE_C,46,ctrl)));
            checkQueuedKeys(queue,0x19d,0x12e,-0x12e,-0x19d);
            assertFalse(panel.needsWindowsWrite());
            panel.pasteShortcut();panel.pasteShortcut();
            checkQueuedKeys(queue,17,86,-86,-17,17,86,-86,-17);
            Field row=ControlPanel.class.getDeclaredField("customRow");row.setAccessible(true);
            View favorites=(View)row.get(panel);
            board.clearPrimaryClip();
            click(favorites,"actionX");
            checkQueuedKeys(queue,0x80a3,0x8058,-0x8058,-0x80a3);
            click(favorites,"actionV");click(favorites,"actionV");
            checkQueuedKeys(queue,17,86,-86,-17,17,86,-86,-17);
            Field dock=ControlPanel.class.getDeclaredField("dock");dock.setAccessible(true);
            Field host=InputDock.class.getDeclaredField("host");host.setAccessible(true);
            InputDock.Host keyboard=(InputDock.Host)host.get(dock.get(panel));
            org.robolectric.shadows.ShadowLooper.idleMainLooper(50,java.util.concurrent.TimeUnit.MILLISECONDS);
            board.setPrimaryClip(android.content.ClipData.newPlainText("test","old"));
            assertTrue(panel.needsWindowsWrite());
            keyboard.positions(new int[]{0x11d,0x12e});
            keyboard.positions(new int[]{0x11d,0x12f});
            checkQueuedKeys(queue,0x11d,0x12e,-0x12e,-0x11d,17,86,-86,-17);
            assertFalse(panel.needsWindowsWrite());
            grant[0]=false;
            panel.pasteShortcut();
            assertEquals(0,queue.size());
            assertFalse(link.canPasteLocal());
        } finally {panel.close();session.close();}
    }

    @Test public void windowsCopyAndCutKeepEitherPhysicalControlUntilANewerPhoneCopy() {
        for(boolean right:new boolean[]{false,true}) {
            List<Integer> sent=new ArrayList<>();
            ExternalKeys.Forwarder route=new ExternalKeys.Forwarder((key,down)->sent.add(down?key:-key));
            PhysicalKeyEditor.Layout layout=new PhysicalKeyEditor.Layout();
            int key=right?KeyEvent.KEYCODE_CTRL_RIGHT:KeyEvent.KEYCODE_CTRL_LEFT;
            int scan=right?97:29,control=right?0x19d:0x11d;
            int mask=KeyEvent.META_CTRL_ON|(right?KeyEvent.META_CTRL_RIGHT_ON:KeyEvent.META_CTRL_LEFT_ON);
            int[] reads={0},pastes={0};
            Runnable paste=()->pastes[0]++;
            route.begin(layout,false);
            assertTrue(route.route(physical(KeyEvent.ACTION_DOWN,key,scan,mask),paste));
            stroke(route,KeyEvent.KEYCODE_C,46,mask,paste);
            stroke(route,KeyEvent.KEYCODE_X,45,mask,paste);
            KeyEvent down=physical(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_V,47,mask);
            KeyEvent up=physical(KeyEvent.ACTION_UP,KeyEvent.KEYCODE_V,47,mask);
            for(int n=0;n<2;n++) {
                assertTrue(route.route(down,paste,()->{reads[0]++;return false;}));
                assertTrue(route.route(up,paste,()->{throw new AssertionError();}));
            }
            assertEquals(List.of(control,0x12e,-0x12e,0x12d,-0x12d,0x12f,-0x12f,0x12f,-0x12f),sent);
            sent.clear();
            assertTrue(route.route(down,()->{assertEquals(List.of(-control),sent);paste.run();},()->{reads[0]++;return true;}));
            assertTrue(route.route(KeyEvent.changeTimeRepeat(down,3,1),paste,()->{throw new AssertionError();}));
            assertTrue(route.route(up,paste,()->{throw new AssertionError();}));
            stroke(route,KeyEvent.KEYCODE_V,47,mask,paste);
            assertTrue(route.route(physical(KeyEvent.ACTION_UP,key,scan,0),paste));
            assertEquals(List.of(-control,control,0x12f,-0x12f,-control),sent);
            assertEquals(3,reads[0]);assertEquals(1,pastes[0]);

            // On raw keyboards a side and V may only have scan positions.
            sent.clear();
            layout.assign(control,0x138);
            route.begin(layout,false);
            route.route(physical(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_UNKNOWN,scan,0),paste);
            route.route(physical(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_UNKNOWN,47,0),paste,()->{throw new AssertionError();});
            route.route(physical(KeyEvent.ACTION_UP,KeyEvent.KEYCODE_UNKNOWN,47,0),paste);
            route.route(physical(KeyEvent.ACTION_UP,KeyEvent.KEYCODE_UNKNOWN,scan,0),paste);
            assertEquals(List.of(0x138,0x12f,-0x12f,-0x138),sent);
            assertEquals(1,pastes[0]);
        }
    }

    @Test public void desktopCopyRequiresTheMappedLetterAndOnlyTheTargetModifier() {
        for(int key:new int[]{'C','X',(short)0x8043,(short)0x8058,0x12e,0x12d}) {
            assertTrue(PasteShortcut.desktopCopy(false,key,2));
            assertTrue(PasteShortcut.desktopCopy(true,key,8));
            assertFalse(PasteShortcut.desktopCopy(false,key,8));
            assertFalse(PasteShortcut.desktopCopy(true,key,2));
            assertFalse(PasteShortcut.desktopCopy(false,key,3));
            assertFalse(PasteShortcut.desktopCopy(true,key,0));
        }
        for(int key:new int[]{'V',0x12f,0x11d,0x19d,0x11e,0x143,0x158})
            assertFalse(PasteShortcut.desktopCopy(false,key,2));
        PhysicalKeyEditor.Layout layout=new PhysicalKeyEditor.Layout();
        layout.assign(0x12e,0x11e);
        layout.assign(92,0x11d);
        assertTrue(java.util.Arrays.equals(new int[]{0x19d,0x11e},layout.mappedEdit(false,0x12e,false,true)));
        assertTrue(java.util.Arrays.equals(new int[]{0x11d,0x12d},layout.mappedEdit(true,0x12d,false,true)));
        assertNull(layout.mappedEdit(true,0x12d,true,false));
    }

    private static MenuItem menuItem(Menu menu,String title) {
        for(int i=0;i<menu.size();i++) {
            MenuItem item=menu.getItem(i);
            if(title.contentEquals(item.getTitle()))return item;
        }
        throw new AssertionError("菜单缺少 "+title);
    }
    private static void selectMenu(String group,String title) {
        android.widget.PopupMenu popup=ShadowPopupMenu.getLatestPopupMenu();
        Menu menu=popup.getMenu();
        if(group!=null)menu=menuItem(menu,group).getSubMenu();
        MenuItem choice=menuItem(menu,title);
        assertTrue(choice.isEnabled());
        assertTrue(menu.performIdentifierAction(choice.getItemId(),0));
        popup.dismiss();
        ShadowLooper.idleMainLooper(250,TimeUnit.MILLISECONDS);
    }
    @Test public void editorCancelsDraftAndSavesOnlyOnePlatform() throws Exception {
        var owner=Robolectric.buildActivity(Activity.class).setup();
        Activity a=owner.get();
        HandyUi.preferences(a).edit().clear().apply();
        PhysicalKeyEditor.show(HandyUi.of(a),NONE);
        AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
        try {
            ShadowLooper.idleMainLooper(300,TimeUnit.MILLISECONDS);
            View root=dialog.getWindow().getDecorView();
            required(root,"按被控电脑设置键位");
            required(root,"Windows，默认");
            assertFalse(HandyUi.preferences(a).getBoolean(ExternalKeys.VISIBLE,false));
            android.widget.Switch toggle=(android.widget.Switch)required(root,"在桌面显示外接键盘开关");
            assertTrue(toggle.isEnabled()&&toggle.isClickable());
            toggle.performClick();
            assertTrue(toggle.isChecked());
            assertTrue(HandyUi.preferences(a).getBoolean(ExternalKeys.VISIBLE,false));
            render(root,"physical-settings");
            click(root,"Windows，默认");
            ShadowLooper.idleMainLooper(300,TimeUnit.MILLISECONDS);
            assertFalse(required(root,"恢复默认").isEnabled());
            click(root,"选择预设");
            selectMenu(null,"左右 Command 分别对应左右 Ctrl");
            required(root,"右 Command 对应 右 Ctrl");
            click(root,"取消");
            assertFalse(PhysicalKeyEditor.read(a,false).changed());
            click(root,"Mac，默认");
            ShadowLooper.idleMainLooper(300,TimeUnit.MILLISECONDS);
            click(root,"选择预设");
            selectMenu(null,"左右 Command 分别对应左右 Ctrl");
            click(root,"添加普通键");
            selectMenu("字母","A");
            click(root,"A 对应 A");
            selectMenu("功能键","F13");
            required(root,"A 对应 F13");
            click(root,"添加普通键");
            Menu choices=ShadowPopupMenu.getLatestPopupMenu().getMenu();
            assertFalse(menuItem(menuItem(choices,"字母").getSubMenu(),"A").isEnabled());
            ShadowPopupMenu.getLatestPopupMenu().dismiss();
            click(root,"A 对应 F13");
            selectMenu(null,"移除这一行");
            assertNull(find(root,"A 对应 F13"));
            click(root,"添加普通键");
            selectMenu("数字","1");
            click(root,"1 对应 1");
            selectMenu("小键盘","数字键盘 Enter");
            render(root,"physical-editor");
            click(root,"保存");
            assertEquals(0x19c,PhysicalKeyEditor.read(a,true).target(0x102));
            assertEquals(0x11d,PhysicalKeyEditor.read(a,true).target(91));
            assertFalse(PhysicalKeyEditor.read(a,false).changed());
            click(root,"Mac，已自定义");
            click(root,"恢复默认");
            assertFalse(required(root,"恢复默认").isEnabled());
            assertTrue(PhysicalKeyEditor.read(a,true).changed());
            click(root,"保存");
            assertFalse(PhysicalKeyEditor.read(a,true).changed());
            click(root,"完成");
        } finally {
            dialog.dismiss();
            HandyUi.preferences(a).edit().clear().apply();
            owner.pause().stop().destroy();
        }
    }

    private static RemoteInput recordingKeys(java.util.function.IntConsumer record) {
        return recordingEdges((code,down)->record.accept(code));
    }
    private static RemoteInput recordingEdges(java.util.function.BiConsumer<Integer,Boolean> record) {
        return new RemoteInput() {
            public void sendMouseMove(short x,short y){fail();}
            public void sendMouseButtonDown(byte button){fail();}
            public void sendMouseButtonUp(byte button){fail();}
            public void sendMouseScroll(byte clicks){fail();}
            public void sendMouseHighResScroll(short amount){fail();}
            public void sendMouseHighResHScroll(short amount){fail();}
            public void sendUtf8Text(String text){fail();}
            public void sendKeyboardInput(short code,byte direction,byte modifiers,byte flags){
                record.accept(code&0x7fff,direction==com.limelight.nvstream.input.KeyboardPacket.KEY_DOWN);
            }
        };
    }

    @Test public void externalEntryNeedsOptInAndFocusAndAlwaysReleasesOnBlurOrFold() throws Exception {
        var owner=Robolectric.buildActivity(Activity.class).setup();
        Activity a=owner.get();
        FrameLayout root=new FrameLayout(a);
        a.setContentView(root);
        owner.windowFocusChanged(true);
        HandyUi.preferences(a).edit().remove(ExternalKeys.VISIBLE).apply();
        List<Integer> edges=new ArrayList<>();
        ControlPanel panel=new ControlPanel(a,root,recordingKeys(edges::add),editing->{});
        // Enable the fixture's in-memory sink without starting OfficeActivity.
        Field field=ControlPanel.class.getDeclaredField("input");
        field.setAccessible(true);
        ((PanelInput)field.get(panel)).keyboardSupport(true,true);
        panel.setReady(true);
        panel.tabletRail(true);
        TabletSessionTools tools=new TabletSessionTools(a,root,new OfficeActivity.Session.ToolState(),
                NONE,NONE,NONE,NONE,NONE,NONE,NONE,panel);
        try {
            tools.render(true,"鼠标",true);
            click(root,"展开工具栏");
            assertNull(find(root,"外接键"));
            HandyUi.preferences(a).edit().putBoolean(ExternalKeys.VISIBLE,true).apply();
            tools.render(true,"鼠标",true);
            ShadowLooper.idleMainLooper(400,TimeUnit.MILLISECONDS);
            layout(root,390,844);
            TextView external=(TextView)required(root,"外接键");
            assertEquals(64,external.getWidth());
            assertEquals(required(root,"输入").getHeight(),external.getHeight());
            assertFalse(external.isSelected());
            assertTrue(edges.isEmpty());
            render(root,"physical-off");
            click(root,"外接键");
            assertTrue(external.isFocused()&&external.isSelected());
            assertTrue(external.dispatchKeyEvent(physical(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_A,30,0)));
            assertEquals(List.of(0x11e),edges);
            render(root,"physical-on");
            owner.windowFocusChanged(false);
            assertFalse(external.isSelected());
            assertEquals(List.of(0x11e,0x11e),edges);
            owner.windowFocusChanged(true);
            assertFalse(external.isSelected());
            click(root,"外接键");
            assertTrue(external.dispatchKeyEvent(physical(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_B,48,0)));
            click(root,"收起工具栏");
            assertFalse(external.isSelected());
            assertEquals(List.of(0x11e,0x11e,0x130,0x130),edges);
            ShadowLooper.idleMainLooper(400,TimeUnit.MILLISECONDS);
            assertNull(find(root,"外接键"));
            click(root,"展开工具栏");
            click(root,"外接键");
            assertTrue(external.dispatchKeyEvent(physical(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_PERIOD,52,
                    KeyEvent.META_META_ON)));
            assertFalse(external.isSelected());
            assertEquals(4,edges.size());
            tools.render(true,"鼠标",false);
            assertNull(find(root,"外接键"));
            external.performClick();
            assertFalse(external.isSelected());
        } finally {
            tools.close();
            panel.close();
            HandyUi.preferences(a).edit().remove(ExternalKeys.VISIBLE).apply();
            owner.pause().stop().destroy();
        }
    }

    @Test public void shortcutTrayUsesRealDirectionsAndReleasesTheSelectedModifier() throws Exception {
        OfficeActivity a=Robolectric.buildActivity(OfficeActivity.class).get();
        FrameLayout root=new FrameLayout(a);
        List<Integer> keys=new ArrayList<>();
        ControlPanel panel=new ControlPanel(a,root,recordingEdges((code,down)->keys.add(down?code:-code)),editing->{});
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
            assertTrue(keys.isEmpty());
            TextView modifier=(TextView)required(root,"左 Control");
            assertTrue(modifier.performClick());
            assertTrue(modifier.isSelected());
            assertTrue(keys.isEmpty());
            render(root,"shortcuts-390");
            click(root,"向左");
            assertEquals(List.of(162,37,-37,-162),keys);
            assertFalse(modifier.isSelected());
            click(root,"向右");
            assertEquals(List.of(162,37,-37,-162,39,-39),keys);
            click(root,"右 Control");
            click(root,"单独发送修饰键");
            assertEquals(List.of(162,37,-37,-162,39,-39,163,-163),keys);
            click(root,"左 Control");
            click(root,"清空");
            assertFalse(modifier.isSelected());
            click(root,"左 Control");
            panel.setReady(false);
            assertFalse(modifier.isSelected());
            assertFalse(modifier.isEnabled());
            assertEquals(8,keys.size());
        } finally {panel.close();}
    }

    @Test public void parkedComputerSurvivesHomeForTwoSecondsAndExpiresWhenLeftInBackground() throws Exception {
        OfficeActivity page=Robolectric.buildActivity(OfficeActivity.class).get();
        OfficeActivity.Session held=new OfficeActivity.Session(page,"test.invalid",new TabletUiTest.Token(65));
        OfficeSessions.clear();
        held.owner.clear();
        held.tools.toolsCollapsed=false;
        held.tools.railY=.71f;
        // Robolectric may reuse the class loader across separate Applications.
        // Its previous weakly-held activities must not count as this app's windows.
        Field observer=OfficeSessionMenu.class.getDeclaredField("visibility");
        observer.setAccessible(true);
        Object previous=observer.get(null);
        observer.set(null,null);
        try {
            assertFalse(OfficeSessions.park(page,held));
            for(String name:new String[]{"displayPaused","pauseWanted","pauseNegotiated","displayStage","suspended"}) {
                Field f=OfficeConnection.class.getDeclaredField(name);
                f.setAccessible(true);
                f.setBoolean(held.connection,true);
            }
            assertTrue(OfficeSessions.park(page,held));
            var callbacks=(Application.ActivityLifecycleCallbacks)observer.get(null);
            callbacks.onActivityStopped(page);
            ShadowLooper.idleMainLooper(2,TimeUnit.SECONDS);
            assertSame(held,OfficeSessions.find(held.id));
            callbacks.onActivityStarted(page);
            ShadowLooper.idleMainLooper(121,TimeUnit.SECONDS);
            assertSame(held,OfficeSessions.find(held.id));
            assertFalse(held.connection.acceptsDisplayFrames());
            assertFalse(held.tools.toolsCollapsed);
            assertEquals(.71f,held.tools.railY,.001f);
            Activity list=Robolectric.buildActivity(Activity.class).get();
            callbacks.onActivityStarted(list);
            callbacks.onActivityStopped(page);
            ShadowLooper.idleMainLooper(121,TimeUnit.SECONDS);
            assertSame(held,OfficeSessions.find(held.id));
            callbacks.onActivityStopped(list);
            ShadowLooper.idleMainLooper(121,TimeUnit.SECONDS);
            assertNull(OfficeSessions.find(held.id));
            assertTrue(held.closed);
        } finally {
            Object current=observer.get(null);
            if(current!=null) {
                page.getApplication().unregisterActivityLifecycleCallbacks((Application.ActivityLifecycleCallbacks)current);
                page.getApplication().unregisterComponentCallbacks((android.content.ComponentCallbacks)current);
            }
            observer.set(null,previous);
            OfficeSessions.clear();held.close();
        }
    }

    private static OfficeActivity.Session samplePage(Activity list,int index,boolean view,boolean parked,String title)
            throws Exception {
        OfficeActivity page=Robolectric.buildActivity(OfficeActivity.class).get();
        Field name=OfficeActivity.class.getDeclaredField("pcName");
        name.setAccessible(true);name.set(page,title);
        Field viewing=OfficeActivity.class.getDeclaredField("displayOnly");
        viewing.setAccessible(true);viewing.setBoolean(page,view);
        var held=new OfficeActivity.Session(page,"192.0.2."+index,new TabletUiTest.Token(index));
        held.connection.setDisplayOnly(view);
        for(String key:new String[]{"displayPaused","pauseWanted","pauseNegotiated","displayStage","suspended"}) {
            Field field=OfficeConnection.class.getDeclaredField(key);
            field.setAccessible(true);field.setBoolean(held.connection,true);
        }
        if(parked) {
            held.owner.clear();
            assertTrue(OfficeSessions.park(list,held));
        }
        return held;
    }

    @Test public void pickerFitsCompleteRowsAndReopensAtTheLastOfTwoThreeOrSix() throws Exception {
        Activity a=Robolectric.buildActivity(Activity.class).setup().get();
        for(int count:new int[]{2,3,6}) {
            OfficeSessions.clear();
            for(int id=1;id<count;id++)samplePage(a,id,false,true,"host "+id);
            var last=samplePage(a,count,true,false,"last");
            try {
                for(int h:new int[]{620,220,620}) {
                    OfficeSessionMenu.show(a,last);
                    AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
                    try {
                        View root=dialog.getWindow().getDecorView();
                        View content=(View)required(root,"完成").getParent().getParent();
                        int width=h==220?280:318;
                        content.measure(View.MeasureSpec.makeMeasureSpec(width,View.MeasureSpec.EXACTLY),
                                View.MeasureSpec.makeMeasureSpec(h,View.MeasureSpec.AT_MOST));
                        content.layout(0,0,width,content.getMeasuredHeight());
                        View selected=required(content,"当前会话 last，当前，仅显示");
                        ViewGroup rows=(ViewGroup)selected.getParent();
                        assertSame(selected,rows.getChildAt(rows.getChildCount()-1));
                        android.widget.ScrollView area=(android.widget.ScrollView)rows.getParent();
                        int visible=h==220?1:Math.min(5,count);
                        assertEquals(54*visible-6,area.getHeight());
                        assertEquals(54*(count-visible),area.getScrollY());
                        assertEquals(selected.getBottom(),area.getScrollY()+area.getHeight());
                        assertTrue(required(content,"连接另一台电脑").getBottom()<=content.getHeight()-16);
                        if(count==6)render(content,"picker105-last-"+h);
                    } finally {dialog.dismiss();}
                }
            } finally {last.close();OfficeSessions.clear();}
        }
    }

    @Test public void coveredWindowKeepsItsLiveDesktopAfterThreeAndFifteenSeconds() throws Exception {
        OfficeActivity page=Robolectric.buildActivity(OfficeActivity.class).get();
        TabletUiTest.Token identity=new TabletUiTest.Token(86);
        field(page,"pin",identity);
        field(page,"resumed",true);
        OfficeActivity.Session session=new OfficeActivity.Session(page,"test.invalid",identity);
        field(page,"session",session);
        session.firstRendered=session.display=session.controlsEnabled=true;
        try {
            for(String key:new String[]{"pauseNegotiated","displayStage","inputReady"}) {
                Field f=OfficeConnection.class.getDeclaredField(key);
                f.setAccessible(true);f.setBoolean(session.connection,true);
            }
            assertTrue(session.connection.supportsDisplayPause());
            int generation=session.inputGeneration;
            for(int duration:new int[]{3,15}) {
                page.onWindowFocusChanged(false);
                ShadowLooper.idleMainLooper(duration,TimeUnit.SECONDS);
                assertTrue(session.connection.acceptsDisplayFrames());
                assertFalse(session.awaitingPicture||session.closed||session.failed.get());
                assertEquals(generation,session.inputGeneration);
                page.onWindowFocusChanged(true);
                assertTrue(session.connection.acceptsDisplayFrames());
            }
        } finally {session.close();}
    }

    @Test public void shortPickerCentersTheCurrentReadOnlyRowAndKeepsBothActions() throws Exception {
        OfficeSessions.clear();
        try {
            Activity a=Robolectric.buildActivity(Activity.class).setup().get();
            samplePage(a,1,false,true,"studio");
            var active=samplePage(a,2,true,false,"laptop");
            samplePage(a,3,false,true,"office");
            samplePage(a,4,false,true,"computer with a long name");
            samplePage(a,5,false,true,"study");
            for(int width:new int[]{318,280}) {
                HandyUi.preferences(a).edit().putString("theme",width==318?"light":"dark").apply();
                OfficeSessionMenu.show(a,active);
                AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
                try {
                    View root=dialog.getWindow().getDecorView();
                    View content=(View)required(root,"完成").getParent().getParent();
                    int limit=width==318?600:220;
                    content.measure(View.MeasureSpec.makeMeasureSpec(width,View.MeasureSpec.EXACTLY),
                            View.MeasureSpec.makeMeasureSpec(limit,View.MeasureSpec.AT_MOST));
                    content.layout(0,0,width,content.getMeasuredHeight());
                    View current=required(root,"当前会话 laptop，当前，仅显示");
                    required(current,"仅显示");
                    ViewGroup rows=(ViewGroup)current.getParent();
                    assertSame(current,rows.getChildAt(2));
                    android.widget.ScrollView scroll=(android.widget.ScrollView)rows.getParent();
                    assertEquals(width==318?264:48,scroll.getHeight());
                    assertTrue(current.getTop()>=scroll.getScrollY());
                    assertTrue(current.getBottom()<=scroll.getScrollY()+scroll.getHeight());
                    assertTrue(required(root,"完成").getWidth()>=44);
                    assertTrue(required(root,"连接另一台电脑").getBottom()<=content.getHeight()-16);
                    assertNull(find(root,"断开 laptop"));
                    render(content,width==318?"picker87":"pickersmall87");
                } finally {dialog.dismiss();}
            }
            active.close();
        } finally {OfficeSessions.clear();}
    }

    @Test public void pickerOnlySwitchesAndNeverOffersAnIndependentDisconnect() throws Exception {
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
            assertNull(find(root,"断开 "+title));
            assertNull(find(root,"断开"));
            String mode=session.connection.canUseInput()?"显示与控制":"仅显示";
            View select=required(root,"当前会话 "+title+"，当前，"+mode);
            assertTrue(select.isSelected());
            View content=(View)required(root,"完成").getParent().getParent();
            content.measure(View.MeasureSpec.makeMeasureSpec(318,View.MeasureSpec.EXACTLY),
                    View.MeasureSpec.makeMeasureSpec(600,View.MeasureSpec.AT_MOST));
            content.layout(0,0,318,content.getMeasuredHeight());
            render(content,"picker");
            assertTrue(select.getWidth()>=280);
            assertTrue(select.getHeight()>=48);
            click(root,"完成");
            select.performClick();
            assertFalse(dialog.isShowing());
            assertFalse(session.closed);
        } finally {dialog.dismiss();}
    }
}
