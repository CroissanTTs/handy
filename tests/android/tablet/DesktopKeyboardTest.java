package com.limelight.control;

import android.app.Application;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Rect;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.HorizontalScrollView;
import android.widget.ScrollView;
import android.widget.TextView;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;

import java.io.File;
import java.io.FileOutputStream;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

import static org.junit.Assert.*;

/** Detached UI only. No service, target computer, physical keyboard or clipboard. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk=34,application=Application.class,qualifiers="sw768dp-w1024dp-h768dp-land-mdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class DesktopKeyboardTest {
    private static void layout(View view,int w,int h) {
        for(int i=0;i<3;i++) {
            view.forceLayout();
            view.measure(View.MeasureSpec.makeMeasureSpec(w,View.MeasureSpec.EXACTLY),
                    View.MeasureSpec.makeMeasureSpec(h,View.MeasureSpec.EXACTLY));
            view.layout(0,0,w,h);
        }
    }
    private static void render(View view,String name) throws Exception {
        String path=System.getProperty("handyTabletFrames");
        if(path==null)return;
        assertFalse(view.isAttachedToWindow());
        File dir=new File(path);
        if(!dir.isDirectory())assertTrue(dir.mkdirs());
        Bitmap image=Bitmap.createBitmap(view.getWidth(),view.getHeight(),Bitmap.Config.ARGB_8888);
        try(FileOutputStream out=new FileOutputStream(new File(dir,"deck-"+name+".png"))) {
            view.draw(new Canvas(image));
            assertTrue(image.compress(Bitmap.CompressFormat.PNG,100,out));
        } finally {image.recycle();}
    }
    private static View find(View v,String label) {
        if(v.getVisibility()!=View.VISIBLE)return null;
        if(label.equals(String.valueOf(v.getContentDescription()))||
                v instanceof TextView item&&label.contentEquals(item.getText()))return v;
        if(v instanceof ViewGroup group)for(int i=0;i<group.getChildCount();i++) {
            View hit=find(group.getChildAt(i),label);
            if(hit!=null)return hit;
        }
        return null;
    }
    private static View key(View view,String label) {
        View key=find(view,label);
        assertNotNull(label,key);
        return key;
    }
    private static View board(View view) {return key(view,"电脑键盘按键区");}
    private static void click(View v,String label) {
        View item=key(v,label);
        assertTrue(label,item.isEnabled()&&item.performClick());
    }
    private static Rect box(View v,View board) {
        Rect frame=new Rect(0,0,v.getWidth(),v.getHeight());
        ((ViewGroup)board).offsetDescendantRectToMyCoords(v,frame);
        return frame;
    }
    private static void checkHit(View board,View cap) {
        Rect bounds=box(cap,board);
        boolean[] hit={false};
        cap.setOnTouchListener((v,e)->{hit[0]|=e.getActionMasked()==MotionEvent.ACTION_DOWN;return false;});
        for(int action:new int[]{MotionEvent.ACTION_DOWN,MotionEvent.ACTION_CANCEL}) {
            MotionEvent e=MotionEvent.obtain(0,0,action,bounds.exactCenterX(),bounds.exactCenterY(),0);
            try {assertTrue(board.dispatchTouchEvent(e));} finally {e.recycle();}
        }
        assertTrue("center hit: "+cap.getContentDescription(),hit[0]);
        cap.setOnTouchListener(null);
    }
    private static void caps(View v,List<View> all) {
        if(v.isClickable()&&v.getContentDescription()!=null)all.add(v);
        if(v instanceof ViewGroup group)for(int i=0;i<group.getChildCount();i++)caps(group.getChildAt(i),all);
    }
    private static List<View> checkTargets(View board) {
        List<View> all=new ArrayList<>();
        caps(board,all);
        List<Rect> positions=new ArrayList<>();
        List<String> labels=new ArrayList<>();
        for(View key:all) {
            String label=key.getContentDescription().toString();
            Rect pos=box(key,board);
            assertTrue(label+" too small: "+pos,pos.width()>=44&&pos.height()>=44);
            assertTrue(label+" outside layout",pos.left>=0&&pos.top>=0&&pos.right<=board.getWidth()&&pos.bottom<=board.getHeight());
            assertFalse("duplicate "+label,labels.contains(label));
            labels.add(label);
            for(Rect prior:positions)assertFalse(label+" overlaps another cap",Rect.intersects(prior,pos));
            positions.add(pos);
            checkHit(board,key);
        }
        return all;
    }
    @Test public void wideWindowsKeyboardHas104DistinctTargetsAndRealNumpad() throws Exception {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        List<String> sent=new ArrayList<>();
        DesktopKeyboard keyboard=new DesktopKeyboard(activity,keys->sent.add(Arrays.toString(keys)));
        keyboard.open(false,true);
        layout(keyboard,1024,314);
        render(keyboard,"win-wide");
        View board=board(keyboard);
        assertEquals(104,checkTargets(board).size());
        assertEquals(1024,board.getWidth());
        assertEquals(88,key(board,"数字键盘 回车").getHeight());
        assertEquals(88,key(board,"数字键盘 +").getHeight());
        assertTrue(key(board,"数字键盘 0").getWidth()>=88);
        assertTrue(key(board,"主键区 回车").getWidth()>key(board,"A").getWidth()*2);
        assertTrue(key(board,"退格").getWidth()>=88);
        assertTrue(key(board,"Q").getLeft()<key(board,"A").getLeft());
        assertTrue(key(board,"A").getLeft()<key(board,"Z").getLeft());
        assertTrue(key(board,"左 Ctrl").getLeft()<key(board,"左 Win").getLeft());
        assertTrue(key(board,"左 Win").getLeft()<key(board,"左 Alt").getLeft());
        assertTrue(sent.isEmpty());
        for(String k:new String[]{"左 Ctrl","C","右 Ctrl","V","右 Alt","数字键盘 回车",
                "主键区 回车","左 Win","空格","←","数字键盘 4"})click(board,k);
        assertEquals(List.of("[285, 302]","[413, 303]","[440, 412]","[284]","[91, 313]","[459]","[331]"),sent);
    }
    @Test public void macLaptopHasDistinctModifiersAndInvertedT() throws Exception {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        List<String> sent=new ArrayList<>();
        DesktopKeyboard keyboard=new DesktopKeyboard(activity,keys->sent.add(Arrays.toString(keys)));
        keyboard.open(true,true);
        layout(keyboard,844,314);
        render(keyboard,"mac");
        View board=board(keyboard);
        checkTargets(board);
        int left=-1;
        for(String key:new String[]{"左 Control","左 Option","左 Cmd","空格","右 Cmd","右 Option","←","↓","→"}) {
            int x=key(board,key).getLeft();
            assertTrue(key,x>left);left=x;
        }
        assertNull(find(board,"左 Win"));assertNull(find(board,"数字键盘 0"));
        assertEquals(key(board,"↑").getLeft(),key(board,"↓").getLeft());
        assertEquals(key(board,"↑").getBottom(),key(board,"↓").getTop());
        assertTrue(key(board,"退格").getWidth()>2*key(board,"A").getWidth());
        assertTrue(key(board,"右 Shift").getWidth()>key(board,"A").getWidth());
        for(String k:new String[]{"左 Cmd","C","右 Cmd","V","左 Control","←","右 Shift","右 Option","↑"})click(board,k);
        assertEquals(List.of("[91, 302]","[92, 303]","[285, 459]","[310, 440, 456]"),sent);
        click(keyboard,"数字与导航");layout(keyboard,844,314);
        checkTargets(board);
        render(keyboard,"mac-extra");
        click(board,"右 Control");click(board,"数字键盘 回车");
        assertEquals("[413, 412]",sent.get(4));
    }
    @Test public void vEntryFollowsTheHostAndClearsBothSameAndDifferentHostModifiers() throws Exception {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        com.limelight.ui.HandyUi.preferences(activity).edit().putString("theme","light").apply();
        List<String> sent=new ArrayList<>();
        FrameLayout host=new FrameLayout(activity);
        InputDock dock=new InputDock(activity,host,new InputDock.Host() {
            public boolean active(){return true;}
            public void typing(boolean open){}
            public void reserve(int bottom,int end){}
            public boolean canMagnify(){return false;}
            public void magnify(boolean on){fail("unexpected zoom");}
            public void text(String value){fail("unexpected typing");}
            public void key(String value){sent.add(value);}
            public void batch(){fail("batch");}
            public void voice(){fail("voice");}
            public void keys(){fail("keys");}
            public boolean hasPaste(){return true;}
            public boolean canPaste(){return true;}
            public void paste(){fail("remote shortcut must never read the local clipboard");}
            public void error(String error){fail(error);}
            public void positions(int[] keys){sent.add(Arrays.toString(keys));}
        });
        dock.tabletRail(true);dock.setAvailable(true);
        layout(host,1024,768);
        dock.keyboard();layout(host,1024,768);
        click(host,"打开电脑键盘");layout(host,1024,768);
        View win=board(host);
        View stale=key(win,"V");
        click(win,"左 Ctrl");
        assertTrue(key(win,"左 Ctrl").isSelected());
        assertNotNull(find(host,"取消已选修饰键"));
        layout(host,1024,768);render(host,"win-selected-light");
        dock.setMacPeer(true);layout(host,1024,768);
        View mac=board(host);
        assertNull(find(host,"取消已选修饰键"));
        assertNull(find(mac,"左 Win"));
        stale.performClick();
        assertTrue(sent.isEmpty());
        click(mac,"V");
        click(host,"远端粘贴");
        assertEquals(List.of("[303]","CMD+V"),sent);
        for(String name:new String[]{"左 Control","左 Shift","左 Option","左 Cmd"})click(mac,name);
        assertFalse(key(mac,"右 Shift").isEnabled());
        click(host,"取消已选修饰键");
        assertTrue(key(mac,"右 Shift").isEnabled());
        click(mac,"右 Cmd");
        layout(host,1024,768);render(host,"mac-selected-light");
        dock.setMacPeer(false);layout(host,1024,768);
        click(board(host),"C");
        click(host,"远端粘贴");
        assertEquals(List.of("[303]","CMD+V","[302]","CTRL+V"),sent);
        click(board(host),"左 Alt");
        click(host,"收起电脑键盘");layout(host,1024,768);
        click(host,"打开电脑键盘");layout(host,1024,768);
        click(board(host),"Q");
        assertEquals("[272]",sent.get(4));
        dock.close();
    }
    private static void swipe(View target,float x,float y,float dx,float dy) {
        for(int i=0;i<=6;i++) {
            int action=i==0?MotionEvent.ACTION_DOWN:i==6?MotionEvent.ACTION_UP:MotionEvent.ACTION_MOVE;
            MotionEvent e=MotionEvent.obtain(100,100+35L*i,action,x+dx*i/6,y+dy*i/6,0);
            try {assertTrue(target.dispatchTouchEvent(e));} finally {e.recycle();}
        }
    }
    @Test public void scrollingNeverTypesOrMovesThePinnedHeader() throws Exception {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        DesktopKeyboard keyboard=new DesktopKeyboard(activity,keys->fail("scroll typed a key"));
        keyboard.open(true,true);layout(keyboard,390,196);
        View board=board(keyboard);
        HorizontalScrollView x=(HorizontalScrollView)board.getParent();
        ScrollView y=(ScrollView)x.getParent();
        Rect header=box(key(keyboard,"数字与导航"),keyboard);
        swipe(keyboard,310,104,-220,0);
        assertTrue("slide to the right section",x.getScrollX()>0);
        swipe(keyboard,150,173,0,-102);
        assertTrue("reach the lower rows",y.getScrollY()>0);
        int right=x.getScrollX();
        swipe(keyboard,45,103,130,0);
        assertTrue("switch back to a horizontal drag",x.getScrollX()<right);
        assertEquals(header,box(key(keyboard,"数字与导航"),keyboard));
        click(keyboard,"数字与导航");layout(keyboard,390,196);
        assertEquals(0,x.getScrollX());assertEquals(0,y.getScrollY());
        click(board,"右 Control");layout(keyboard,390,196);
        android.view.accessibility.AccessibilityNodeInfo ctrl=key(board,"右 Control").createAccessibilityNodeInfo();
        assertTrue(ctrl.isCheckable()&&ctrl.isChecked());
        assertEquals("向左方向键",key(board,"←").createAccessibilityNodeInfo().getContentDescription().toString());
        click(keyboard,"取消已选修饰键");
        keyboard.close();
    }
    @Test public void narrowPagesScrollAndNeverLeakPendingModifiersAcrossTargets() throws Exception {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        List<String> sent=new ArrayList<>();
        DesktopKeyboard keyboard=new DesktopKeyboard(activity,keys->sent.add(Arrays.toString(keys)));
        for(boolean mac:new boolean[]{false,true}) {
            keyboard.open(mac,true);
            for(boolean extra:new boolean[]{false,true}) {
                if(extra)click(keyboard,"数字与导航");
                for(int[] size:new int[][]{{320,314},{390,314},{640,172},{768,314},{995,314},{996,314},{1366,314}}) {
                    int w=size[0],h=size[1];
                    layout(keyboard,w,h);
                    View board=board(keyboard);
                    HorizontalScrollView across=(HorizontalScrollView)board.getParent();
                    ScrollView up=(ScrollView)across.getParent();
                    if(!extra&&!mac)assertEquals(w>=996,find(board,"数字键盘 0")!=null);
                    if(!extra&&w<680)assertTrue("horizontal scroll",across.canScrollHorizontally(1));
                    if(h<200)assertTrue("vertical scroll",up.canScrollVertically(1));
                    if(extra&&w==320)assertTrue("numeric page fits",board.getWidth()<=320);
                    if(w==320||w==640)checkTargets(board);
                    if(w==320||w==640)render(keyboard,(mac?"mac-":"win-")+(extra?"extra-":"")+w);
                }
            }
        }
        assertTrue(sent.isEmpty());
        keyboard.open(true,true);layout(keyboard,844,314);
        View old=key(board(keyboard),"C");
        click(board(keyboard),"左 Cmd");
        keyboard.open(false,true);layout(keyboard,844,314);
        old.performClick();
        click(board(keyboard),"V");
        assertEquals(List.of("[303]"),sent);
        keyboard.open(true,false);click(keyboard,"数字与导航");layout(keyboard,390,314);
        View disabled=key(board(keyboard),"数字键盘 0，请升级 Mac 端");
        assertFalse(disabled.isEnabled());disabled.performClick();
        assertEquals(1,sent.size());
        click(board(keyboard),"数字键盘 回车");
        assertEquals("[412]",sent.get(1));
        keyboard.close();
    }
}
