package com.limelight.control;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Application;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Rect;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.HorizontalScrollView;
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

import java.io.File;
import java.io.FileOutputStream;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

import static org.junit.Assert.*;

/** Local views and dialogs only. No service, target computer, physical keyboard or clipboard. */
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
        HandyUi.preferences(activity).edit().putInt("handy.keyboard.windows.size",104).apply();
        List<String> sent=new ArrayList<>();
        DesktopKeyboard keyboard=new DesktopKeyboard(activity,keys->sent.add(Arrays.toString(keys)));
        keyboard.open(false,true);
        boolean[] toggled={false};
        keyboard.actionPage(true,false,()->toggled[0]=true);
        layout(keyboard,1024,314);
        assertNull(find(keyboard,"扩展"));
        click(keyboard,"操作");
        assertTrue(toggled[0]);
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
        click(keyboard,"扩展");layout(keyboard,844,314);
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
        click(host,"操作");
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
        click(host,"操作");
        click(host,"远端粘贴");
        assertEquals(List.of("[303]","CMD+V","[302]","CTRL+V"),sent);
        click(board(host),"左 Alt");
        click(host,"收起电脑键盘");layout(host,1024,768);
        click(host,"打开电脑键盘");layout(host,1024,768);
        click(board(host),"Q");
        assertEquals("[272]",sent.get(4));
        HandyUi.preferences(activity).edit().putString(KeyboardOptions.REGION,"UK").apply();
        dock.setMacPeer(true);layout(host,1024,768);
        assertFalse(key(board(host),"ISO §，请升级 Mac 端").isEnabled());
        dock.regionalKeys(true);layout(host,1024,768);
        View regional=key(board(host),"ISO §");
        click(board(host),"左 Cmd");click(board(host),"ISO §");
        assertEquals("[91, 342]",sent.get(5));
        dock.regionalKeys(false);layout(host,1024,768);
        regional.performClick();
        assertEquals(6,sent.size());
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
        Rect header=box(key(keyboard,"扩展"),keyboard);
        swipe(keyboard,310,104,-220,0);
        assertTrue("slide to the right section",x.getScrollX()>0);
        swipe(keyboard,150,173,0,-102);
        assertTrue("reach the lower rows",y.getScrollY()>0);
        int right=x.getScrollX();
        swipe(keyboard,45,103,130,0);
        assertTrue("switch back to a horizontal drag",x.getScrollX()<right);
        assertEquals(header,box(key(keyboard,"扩展"),keyboard));
        assertEquals("向左方向键",key(board,"←").createAccessibilityNodeInfo().getContentDescription().toString());
        click(keyboard,"扩展");layout(keyboard,390,196);
        assertEquals(0,x.getScrollX());assertEquals(0,y.getScrollY());
        click(board,"右 Control");layout(keyboard,390,196);
        android.view.accessibility.AccessibilityNodeInfo ctrl=key(board,"右 Control").createAccessibilityNodeInfo();
        assertTrue(ctrl.isCheckable()&&ctrl.isChecked());
        assertNull(find(board,"←"));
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
                if(extra)click(keyboard,"扩展");
                for(int[] size:new int[][]{{320,314},{390,314},{640,172},{768,314},{995,314},{996,314},{1366,314}}) {
                    int w=size[0],h=size[1];
                    layout(keyboard,w,h);
                    View board=board(keyboard);
                    HorizontalScrollView across=(HorizontalScrollView)board.getParent();
                    ScrollView up=(ScrollView)across.getParent();
                    if(!extra&&!mac)assertNull(find(board,"数字键盘 0"));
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
        keyboard.open(true,false);click(keyboard,"扩展");layout(keyboard,390,314);
        View disabled=key(board(keyboard),"数字键盘 0，请升级 Mac 端");
        assertFalse(disabled.isEnabled());disabled.performClick();
        assertEquals(1,sent.size());
        click(board(keyboard),"数字键盘 回车");
        assertEquals("[412]",sent.get(1));
        keyboard.close();
    }

    @Test public void windowsSizeIsLocalAndCannotCarryModifiersAcrossLayoutChanges() throws Exception {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        SharedPreferences prefs=HandyUi.preferences(activity);
        List<String> sent=new ArrayList<>();
        DesktopKeyboard keyboard=new DesktopKeyboard(activity,keys->sent.add(Arrays.toString(keys)));
        keyboard.open(false,true);
        layout(keyboard,1366,314);
        View board=board(keyboard);
        assertEquals(86,checkTargets(board).size());
        assertNull(find(board,"菜单"));
        click(board,"右 Ctrl");click(keyboard,"扩展");layout(keyboard,1366,314);
        assertEquals(18,checkTargets(board).size());
        assertNotNull(find(board,"菜单"));
        assertNull(find(board,"主键区 回车"));
        assertNull(find(board,"右 Ctrl"));
        click(board,"数字键盘 回车");
        assertEquals(List.of("[413, 412]"),sent);
        click(keyboard,"主键盘");layout(keyboard,390,314);
        View stale=key(board,"V");
        click(board,"左 Alt");
        prefs.edit().putInt("handy.keyboard.windows.size",72).apply();
        layout(keyboard,640,172);
        assertEquals(72,checkTargets(board).size());
        assertNull(find(keyboard,"取消已选修饰键"));
        assertNull(find(board,"F1"));
        assertNotNull(find(board,"菜单"));
        stale.performClick();
        click(board,"C");
        assertEquals(List.of("[413, 412]","[302]"),sent);
        render(keyboard,"compact-landscape");
        click(board,"左 Shift");click(keyboard,"扩展");layout(keyboard,320,314);
        assertEquals(32,checkTargets(board).size());
        assertNotNull(find(board,"F12"));
        assertNull(find(board,"菜单"));
        render(keyboard,"compact-extra");
        prefs.edit().putInt("handy.keyboard.windows.size",104).apply();
        layout(keyboard,320,314);
        assertNull(find(keyboard,"扩展"));
        assertEquals(104,checkTargets(board).size());
        click(board,"F12");
        assertEquals("[344]",sent.get(2));
        keyboard.close();
    }

    @Test public void regionalMacKeysNeedBothCapabilitiesAndTheCorrectLayout() throws Exception {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        SharedPreferences prefs=HandyUi.preferences(activity);
        prefs.edit().putString("handy.keyboard.mac.region","JAPAN").apply();
        List<String> sent=new ArrayList<>();
        DesktopKeyboard keyboard=new DesktopKeyboard(activity,keys->sent.add(Arrays.toString(keys)));
        keyboard.open(true,true);
        layout(keyboard,844,314);
        View board=board(keyboard);
        View blocked=key(board,"日元 ¥，请升级 Mac 端");
        assertFalse(blocked.isEnabled());
        blocked.performClick();
        click(board,"左 Cmd");
        keyboard.regional(true);
        layout(keyboard,844,314);
        assertNull(find(keyboard,"取消已选修饰键"));
        assertEquals(88,key(board,"主键区 回车").getHeight());
        assertTrue(key(board,"英数").getRight()<=key(board,"空格").getLeft());
        assertTrue(key(board,"かな").getLeft()>=key(board,"空格").getRight());
        assertNull(find(board,"右 Option"));
        assertNull(find(board,"ISO §"));
        checkTargets(board);
        render(keyboard,"jis");
        click(board,"日元 ¥");click(board,"ろ");click(board,"英数");click(board,"かな");
        assertEquals(List.of("[381]","[371]","[379]","[377]"),sent);
        View stale=key(board,"ろ");
        click(board,"左 Shift");
        prefs.edit().putString("handy.keyboard.mac.region","UK").apply();
        layout(keyboard,844,314);
        checkTargets(board);
        stale.performClick();
        assertNull(find(board,"ろ"));
        click(board,"ISO §");click(board,"右 Cmd");click(board,"ISO §");
        assertEquals("[342]",sent.get(4));
        assertEquals("[92, 342]",sent.get(5));
        render(keyboard,"iso");
        keyboard.regional(false);
        layout(keyboard,844,314);
        assertFalse(key(board,"ISO §，请升级 Mac 端").isEnabled());
        keyboard.open(true,false);keyboard.regional(true);layout(keyboard,844,314);
        assertFalse(key(board,"ISO §，请升级 Mac 端").isEnabled());
        keyboard.open(false,true);keyboard.regional(true);layout(keyboard,844,314);
        assertNull(find(board,"ISO §"));
        assertEquals(6,sent.size());
        keyboard.close();
    }

    @Test public void legendsAreLocalAndCannotRedefineTheWireKey() throws Exception {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        HandyUi ui=HandyUi.of(activity);
        SharedPreferences prefs=HandyUi.preferences(activity);
        KeyboardOptions options=new KeyboardOptions(ui,true);
        assertEquals(DesktopKeys.Region.MAINLAND,options.region);
        assertEquals("中/英",options.legend("CAPSLOCK").main);
        assertEquals("！",options.legend("1").guide);
        assertEquals("⇧",options.legend("SHIFT").main);
        prefs.edit().putString(KeyboardOptions.REGION,"HONG_KONG").apply();
        options=new KeyboardOptions(ui,true);
        assertEquals("caps lock",options.legend("CAPSLOCK").main);
        assertEquals("shift",options.legend("RSHIFT").main);
        prefs.edit().putString(KeyboardOptions.HK,"PINYIN").apply();
        assertEquals("中/英",new KeyboardOptions(ui,true).legend("CAPSLOCK").main);
        prefs.edit().putString(KeyboardOptions.HK,"CANGJIE").putString(KeyboardOptions.SHIFT,"SYMBOL").apply();
        options=new KeyboardOptions(ui,true);
        assertEquals("日",options.legend("A").guide);
        assertEquals("⇧",options.legend("RSHIFT").main);
        assertTrue(KeyboardOptions.saveCaption(prefs,options.region,"A","  B  "));
        assertEquals("B",new KeyboardOptions(ui,true).legend("A").main);
        for(String invalid:List.of("123456789","x\ny","x\ry","x\u2028y","x\ty","x\u0000y","x\u202Ey",
                "a"+"\u0301".repeat(32)))
            assertFalse(KeyboardOptions.saveCaption(prefs,options.region,"A",invalid));
        assertFalse(KeyboardOptions.saveCaption(prefs,options.region,"ISO","B"));
        assertEquals("B",new KeyboardOptions(ui,true).legend("A").main);
        assertEquals("A",new KeyboardOptions(ui,false).legend("A").main);
        List<String> sent=new ArrayList<>();
        DesktopKeyboard keyboard=new DesktopKeyboard(activity,keys->sent.add(Arrays.toString(keys)));
        keyboard.open(true,true);layout(keyboard,844,314);
        click(board(keyboard),"A");
        assertEquals(List.of("[286]"),sent);
        render(keyboard,"hk");
        prefs.edit().putString(KeyboardOptions.REGION,"US").apply();
        assertEquals("A",new KeyboardOptions(ui,true).legend("A").main);
        prefs.edit().putString(KeyboardOptions.REGION,"UK").apply();
        assertEquals("£",new KeyboardOptions(ui,true).legend("3").upper);
        prefs.edit().putString(KeyboardOptions.REGION,"JAPAN").putString(KeyboardOptions.SHIFT,"WORD").apply();
        options=new KeyboardOptions(ui,true);
        assertEquals("た",options.legend("Q").guide);
        assertEquals("shift",options.legend("SHIFT").main);
        assertEquals("@",options.legend("LBRACKET").main);
        prefs.edit().putString(KeyboardOptions.REGION,"HONG_KONG").apply();
        assertEquals("B",new KeyboardOptions(ui,true).legend("A").main);
        assertTrue(KeyboardOptions.saveCaption(prefs,DesktopKeys.Region.HONG_KONG,"A"," "));
        assertEquals("日",new KeyboardOptions(ui,true).legend("A").guide);
        keyboard.close();
    }

    @Test public void keyboardSettingsPreviewAndAppearanceStayLocal() throws Exception {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        HandyUi ui=HandyUi.of(activity);
        KeyboardSettings page=new KeyboardSettings(ui);
        layout(page,380,680);
        assertTrue(key(page,"86 键").isSelected());
        assertTrue(key(page,"机械键盘 黑白").isSelected());
        assertFalse(new KeyboardOptions(ui,false).travel);
        assertEquals(0,KeyboardOptions.depth(false,false,false),0);
        assertEquals(0,KeyboardOptions.depth(true,true,true),0);
        assertEquals(3.5f,KeyboardOptions.depth(false,true,false),0);
        assertEquals(1.5f,KeyboardOptions.depth(true,true,false),0);
        render(page,"settings-win");
        click(page,"72 键");click(page,"机械键盘 雾蓝");
        View travel=key(page,"按键下沉特效");
        assertTrue(travel.isEnabled()&&travel.isClickable());
        travel.performClick(); // CompoundButton toggles before notifying an optional click listener.
        click(page,"Mac");layout(page,380,680);
        assertTrue(new KeyboardOptions(ui,true).travel);
        assertTrue(key(page,"MacBook Pro 深空黑").isSelected());
        click(page,"MacBook Neo 银色");layout(page,380,680);
        int neo=new KeyboardOptions(ui,true).colors.cap;
        click(page,"MacBook Air 银色");layout(page,380,680);
        assertNotEquals(neo,new KeyboardOptions(ui,true).colors.cap);
        click(page,"左 Shift");assertTrue(key(page,"左 Shift").isSelected());
        click(page,"A");assertFalse(key(page,"左 Shift").isSelected());
        render(page,"settings-mac");
        KeyboardSettings reopened=new KeyboardSettings(ui);
        layout(reopened,320,640);
        assertTrue(key(reopened,"72 键").isSelected());
        assertTrue(key(reopened,"机械键盘 雾蓝").isSelected());
        click(reopened,"Mac");
        assertTrue(key(reopened,"MacBook Air 银色").isSelected());
        HandyUi.preferences(activity).edit().putString(KeyboardOptions.MAC_FINISH,"FOG_BLUE")
                .putString(KeyboardOptions.PC_FINISH,"GRAPHITE").putInt(KeyboardOptions.SIZE,87)
                .putString(KeyboardOptions.REGION,"absent").apply();
        page=new KeyboardSettings(ui);
        assertTrue(key(page,"86 键").isSelected());
        assertTrue(key(page,"机械键盘 黑白").isSelected());
        click(page,"Mac");
        assertTrue(key(page,"MacBook Pro 深空黑").isSelected());
        assertEquals(DesktopKeys.Region.MAINLAND,new KeyboardOptions(ui,true).region);
    }

    private static EditText field(View root) {
        if(root instanceof EditText editor)return editor;
        if(root instanceof ViewGroup group)for(int i=0;i<group.getChildCount();i++) {
            EditText editor=field(group.getChildAt(i));
            if(editor!=null)return editor;
        }
        return null;
    }
    private static AlertDialog dialog() {
        ShadowLooper.idleMainLooper();
        AlertDialog alert=ShadowAlertDialog.getLatestAlertDialog();
        assertTrue(alert.isShowing());
        return alert;
    }
    @Test @Config(sdk={21,34},qualifiers="sw320dp-w320dp-h640dp-port-mdpi")
    public void settingsDialogAppliesOnlyValidatedLabelsForTheSelectedRegion() {
        var controller=Robolectric.buildActivity(Activity.class).setup();
        try {
            HandyUi ui=HandyUi.of(controller.get());
            int[] closed={0};
            KeyboardSettings.show(ui,()->closed[0]++);
            AlertDialog settings=dialog();
            View root=settings.getWindow().getDecorView();
            assertTrue(key(root,"86 键").getHeight()>=44);
            assertTrue(key(root,"左 Shift").getWidth()>=44);
            click(root,"Mac");
            click(root,"键盘地区，中国大陆 · 拼音");
            AlertDialog picker=dialog();
            assertTrue(picker.getListView().performItemClick(null,DesktopKeys.Region.JAPAN.ordinal(),0));
            ShadowLooper.idleMainLooper();
            assertFalse(picker.isShowing());
            click(root,"自定义键帽文字");
            AlertDialog keys=dialog();
            View grid=keys.getWindow().getDecorView();
            assertNull(find(grid,"ISO §"));
            assertTrue(key(grid,"かな").getHeight()>=44);
            click(grid,"かな");
            AlertDialog editor=dialog();
            EditText value=field(editor.getWindow().getDecorView());
            assertNotNull(value);
            value.setText("123456789");
            editor.getButton(AlertDialog.BUTTON_POSITIVE).performClick();
            assertNotNull(value.getError());
            assertEquals("",new KeyboardOptions(ui,true).custom("KANA"));
            value.setText("输入");
            editor.getButton(AlertDialog.BUTTON_POSITIVE).performClick();
            ShadowLooper.idleMainLooper();
            assertFalse(editor.isShowing());
            assertEquals("输入",new KeyboardOptions(ui,true).legend("KANA").main);
            click(grid,"输入");
            editor=dialog();
            field(editor.getWindow().getDecorView()).setText("");
            editor.getButton(AlertDialog.BUTTON_POSITIVE).performClick();
            ShadowLooper.idleMainLooper();
            assertEquals("かな",new KeyboardOptions(ui,true).legend("KANA").main);
            keys.dismiss();settings.dismiss();
            ShadowLooper.idleMainLooper();
            assertEquals(1,closed[0]);
        } finally {controller.pause().stop().destroy();}
    }

    @Test @Config(qualifiers="sw320dp-w640dp-h320dp-land-mdpi")
    public void settingsCanScrollPastTheSampleOnShortScreens() throws Exception {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        org.robolectric.RuntimeEnvironment.setFontScale(1.35f);
        HandyUi ui=new HandyUi(activity,false);
        KeyboardSettings page=new KeyboardSettings(ui);
        click(page,"Mac");
        layout(page,320,220);
        render(page,"settings-short");
        View body=key(page,"自定义键帽文字");
        ScrollView scroll=null;
        for(View v=body;v.getParent() instanceof View parent;v=parent)
            if(parent instanceof ScrollView viewport)scroll=viewport;
        assertNotNull(scroll);
        assertTrue(scroll.canScrollVertically(1));
        scroll.scrollTo(0,scroll.getChildAt(0).getHeight());
        assertTrue(box(key(page,"Windows"),page).bottom<=0);
        render(page,"settings-short-end");
        assertTrue(box(body,page).toString(),box(body,page).top>=0&&box(body,page).bottom<=page.getHeight());
        layout(page,320,620);
        assertTrue(box(key(page,"Windows"),page).top>=0);
    }

    private static Bitmap draw(View cap,boolean pressed) {
        cap.setPressed(pressed);
        Bitmap frame=Bitmap.createBitmap(cap.getWidth(),cap.getHeight(),Bitmap.Config.ARGB_8888);
        cap.draw(new Canvas(frame));
        return frame;
    }
    @Test public void flatPressKeepsFeedbackAndTravelOnlyMovesTheInnerCap() {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        HandyUi ui=HandyUi.of(activity);
        for(boolean mac:new boolean[]{false,true})for(boolean travel:new boolean[]{false,true}) {
            HandyUi.preferences(activity).edit().putBoolean(KeyboardOptions.PRESS,travel).apply();
            KeyboardOptions options=new KeyboardOptions(ui,mac);
            DesktopKeyCap cap=new DesktopKeyCap(ui,"SPACE",options,true);
            layout(cap,100,44);
            Bitmap normal=draw(cap,false),pressed=draw(cap,true);
            try {
                assertNotEquals(normal.getPixel(50,22),pressed.getPixel(50,22));
                assertEquals(100,cap.getWidth());assertEquals(44,cap.getHeight());
                assertEquals(0,cap.getTranslationY(),0);
                assertNotEquals(0,normal.getPixel(50,2));
                if(travel&&!options.reduceMotion)assertEquals(0,pressed.getPixel(50,2));
                else assertNotEquals(0,pressed.getPixel(50,2));
            } finally {normal.recycle();pressed.recycle();}
        }
    }

    @Test public void focusLossRotationAndReopeningASamePlatformSessionExpireOldSelections() {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        List<String> sent=new ArrayList<>();
        DesktopKeyboard keyboard=new DesktopKeyboard(activity,keys->sent.add(Arrays.toString(keys)));
        keyboard.open(false,true);layout(keyboard,390,314);
        View board=board(keyboard);
        View old=key(board,"V");
        click(board,"左 Ctrl");
        keyboard.onWindowFocusChanged(false);
        assertNull(find(keyboard,"取消已选修饰键"));
        keyboard.onWindowFocusChanged(true);
        layout(keyboard,390,314);
        old.performClick();
        click(board,"A");
        assertEquals(List.of("[286]"),sent);
        old=key(board,"V");
        click(board,"右 Shift");
        layout(keyboard,844,196);
        old.performClick();
        click(board,"C");
        assertEquals(List.of("[286]","[302]"),sent);
        old=key(board,"V");
        click(board,"左 Win");
        keyboard.open(false,true);
        layout(keyboard,844,196);
        old.performClick();
        click(board,"V");
        assertEquals(List.of("[286]","[302]","[303]"),sent);
        keyboard.close();
    }
}
