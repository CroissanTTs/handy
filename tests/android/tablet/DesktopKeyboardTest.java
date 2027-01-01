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

/** Apple 80, handy-design-v2.html#v80-keys and A-058.
 * Local views and dialogs only. No service, target computer, physical keyboard or clipboard. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk=34,application=Application.class,qualifiers="sw768dp-w1024dp-h768dp-land-mdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class DesktopKeyboardTest {
    @Test public void m17ExpansionOnThe390PointReferenceKeepsTheMainKeyboardAction() throws Exception {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        for(boolean compact:new boolean[]{true,false}) {
            int height=272;
            HandyUi.preferences(activity).edit().putString("theme",compact?"light":"dark")
                    .putString(KeyboardOptions.PC_FINISH,compact?"LAVENDER":"CLASSIC")
                    .putInt(KeyboardOptions.SIZE,compact?72:86)
                    .putBoolean(KeyboardOptions.PRESS,compact).apply();
            DesktopKeyboard kb=new DesktopKeyboard(activity,keys->fail("preview must not type"));
            try {
                kb.open(false,true);
                kb.clipboardActions(()->fail("no clipboard"),()->fail("no clipboard"));
                kb.clipboardState(true,true,true);
                layout(kb,390,height);
                click(kb,"数字");
                layout(kb,390,height);
                assertEquals(44,key(kb,"字母").getHeight());
                assertTrue(key(kb,"数字").isSelected());
                key(kb,"配列与配色");
                key(kb,"粘贴本机文字");
                key(kb,"剪贴板");
                render(kb,compact?"compare-extra72":"compare-extra86");
                click(kb,"字母");
                assertNotNull(key(board(kb),"Q"));
            } finally {kb.close();}
        }
    }
    @Test @Config(sdk={21,34})
    public void m18StartsWithFiveLocalKeysAndOneSettingsPage() throws Exception {
        Activity activity=Robolectric.buildActivity(Activity.class).get();
        for(boolean dark:new boolean[]{false,true})for(boolean mac:new boolean[]{false,true}) {
            HandyUi ui=new HandyUi(activity,dark);
            HandyUi.preferences(activity).edit().putString(KeyboardOptions.MAC_FINISH,"BLUSH")
                    .putString(KeyboardOptions.PC_FINISH,"FOG_BLUE").putBoolean(KeyboardOptions.PRESS,true).apply();
            KeyboardSettings page=new KeyboardSettings(ui,mac,true);
            int w=mac?540:390,h=mac?710:844;
            layout(page,w,h);
            assertNull(find(page,"查看完整配列"));
            assertNull(find(page,"返回配色"));
            assertTrue(key(page,mac?"Mac":"Windows").isSelected());
            View sample=key(page,"试按键帽，不发送输入");
            List<View> keys=checkTargets(sample);
            String[] labels={"左 Shift","A","C","V","主键区 回车"};
            assertEquals(labels.length,keys.size());
            for(int i=0;i<keys.size();i++) {
                Rect bounds=box(keys.get(i),page);
                assertSame(key(sample,labels[i]),keys.get(i));
                assertEquals(52,bounds.height());
                assertTrue(bounds.width()<=(i==0||i==4?132:84));
                if(i>0)assertEquals(box(keys.get(i-1),page).right,bounds.left);
            }
            View tab=key(page,"Windows");
            assertTrue(box(key(page,"配列与配色"),page).bottom<=box(tab,page).top);
            assertTrue(box(key(page,"完成"),page).bottom<=box(tab,page).top);
            assertTrue(key(page,mac?"MacBook Neo 桃粉色":"机械键盘 雾蓝").isSelected());
            assertTrue(box(tab,page).width()>=(w-52)/2);
            assertTrue(box(tab,page).bottom<=box(sample,page).top);
            View layoutTitle=key(page,mac?"键盘地区":"键盘配列");
            View effect=key(page,"按键下沉特效");
            assertEquals(54,((android.widget.Switch)effect).getTrackDrawable().getIntrinsicWidth());
            assertEquals(28,((android.widget.Switch)effect).getTrackDrawable().getIntrinsicHeight());
            View palette=key(page,mac?"MacBook Neo":"键盘配色");
            assertTrue(box(sample,page).bottom<=box(layoutTitle,page).top);
            assertTrue(box(layoutTitle,page).bottom<=box(effect,page).top);
            assertTrue(box(effect,page).bottom<=box(palette,page).top);
            assertNull(find(page,mac?"键盘配列":"键盘地区"));
            if(mac)assertTrue(box(palette,page).top<box(key(page,"键帽文字"),page).top);
            if(android.os.Build.VERSION.SDK_INT==34)
                render(page,"m18-"+(mac?"bookprefs":"pcprefs")+(dark?"-dark":"-light"));
            click(sample,"左 Shift");
            assertTrue(key(sample,"左 Shift").isSelected());
            click(sample,"C");
            assertFalse(key(sample,"左 Shift").isSelected());
            click(sample,"左 Shift");
            click(page,mac?"Windows":"Mac");layout(page,w,h);
            assertFalse(key(page,"左 Shift").isSelected());
            assertNull(find(page,"在电脑键盘显示「操作」"));
            click(page,"Android 扩展");layout(page,w,h);
            assertNotNull(key(page,"在电脑键盘显示「操作」"));
            assertEquals(13,checkTargets(key(page,"扩展试按键帽，不发送输入")).size());
            if(android.os.Build.VERSION.SDK_INT==34&&!dark&&!mac){
                View extra=key(page,"扩展试按键帽，不发送输入");
                extra.requestRectangleOnScreen(new Rect(0,0,extra.getWidth(),extra.getHeight()),true);
                render(page,"m18-expanded");
            }
            click(page,"Android 扩展");layout(page,w,h);
            assertNull(find(page,"扩展试按键帽，不发送输入"));
        }
    }
    private static void layout(View view,int w,int h) {
        for(int i=0;i<3;i++) {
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
            int min=key instanceof DesktopKeyCap cap&&cap.paged?Math.min(44,(board.getWidth()-6)/10):44;
            assertTrue(label+" too small: "+pos,pos.width()>=min&&pos.height()>=44);
            assertTrue(label+" outside layout",pos.left>=0&&pos.top>=0&&pos.right<=board.getWidth()&&pos.bottom<=board.getHeight());
            assertFalse("duplicate "+label,labels.contains(label));
            labels.add(label);
            for(Rect prior:positions)assertFalse(label+" overlaps another cap",Rect.intersects(prior,pos));
            positions.add(pos);
            checkHit(board,key);
        }
        return all;
    }
    @Test public void v2KeyboardsPreserveClipboardActionsAndRegionalLegends() throws Exception {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        var prefs=HandyUi.preferences(activity);
        List<String> sent=new ArrayList<>();
        for(String variant:List.of("72","86","104","MAINLAND","US","UK","HONG_KONG","JAPAN")) {
            boolean mac=Character.isLetter(variant.charAt(0));
            String finish=switch(variant) {
                case "72" -> "FOG_BLUE";
                case "86" -> "CLASSIC";
                case "104" -> "CARBON";
                case "UK" -> "BLUSH";
                case "JAPAN" -> "CITRUS";
                case "HONG_KONG" -> "INDIGO";
                case "US" -> "MIDNIGHT";
                default -> "GRAPHITE";
            };
            prefs.edit().putBoolean(KeyboardOptions.PRESS,!variant.equals("86")&&!variant.equals("MAINLAND"))
                    .putString(mac?KeyboardOptions.MAC_FINISH:KeyboardOptions.PC_FINISH,finish).apply();
            if(mac)prefs.edit().putString(KeyboardOptions.REGION,variant).apply();
            else prefs.edit().putInt(KeyboardOptions.SIZE,Integer.parseInt(variant)).apply();
            DesktopKeyboard keyboard=new DesktopKeyboard(activity,keys->fail("preview must not type"));
            keyboard.open(mac,true);
            if(mac)keyboard.regional(true);
            keyboard.clipboardActions(()->sent.add("local"),()->sent.add("remote"));
            keyboard.clipboardState(true,true,true);
            boolean compact=variant.equals("72");
            int width=compact?810:1080;
            layout(keyboard,width,compact?272:316);
            KeyboardOptions options=new KeyboardOptions(HandyUi.of(activity),mac);
            assertEquals(mac?"":"空格",options.legend("SPACE").main);
            var arrow=DesktopKeyCap.class.getDeclaredField("direction");
            arrow.setAccessible(true);
            for(String name:List.of("←","↑","↓","→"))
                assertNotNull(variant+name,arrow.get(key(board(keyboard),name)));
            View local=key(keyboard,"粘贴本机文字"),remote=key(keyboard,"剪贴板");
            assertEquals(44,local.getHeight());
            assertEquals(44,remote.getHeight());
            assertFalse(Rect.intersects(box(local,keyboard),box(remote,keyboard)));
            assertTrue(box(remote,keyboard).right<=width);
            assertTrue(box(local,keyboard).left>=0);
            render(keyboard,"reference-"+variant.toLowerCase(java.util.Locale.ROOT));
            sent.clear();
            click(keyboard,"粘贴本机文字");click(keyboard,"剪贴板");
            assertEquals(List.of("local","remote"),sent);
            click(board(keyboard),mac?"左 Cmd":"左 Ctrl");
            assertNull(find(keyboard,"粘贴本机文字"));
            assertNull(find(keyboard,"剪贴板"));
            click(keyboard,"取消已选修饰键");
            if(!variant.equals("104")) {
                click(keyboard,mac?"导航与数字":compact?"功能与数字":"数字与菜单");
                layout(keyboard,width,compact?272:316);
                render(keyboard,"reference-"+variant.toLowerCase(java.util.Locale.ROOT)+"-extra");
            }
            keyboard.close();
        }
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
        assertNull(find(keyboard,"数字与菜单"));
        assertNotNull(key(keyboard,"配列与配色"));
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
        click(keyboard,"导航与数字");layout(keyboard,844,314);
        checkTargets(board);
        render(keyboard,"mac-extra");
        click(board,"右 Control");click(board,"数字键盘 回车");
        assertEquals("[413, 412]",sent.get(4));
    }
    @Test public void vEntryFollowsTheHostAndClearsBothSameAndDifferentHostModifiers() throws Exception {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        HandyUi.preferences(activity).edit().putBoolean(KeyboardOptions.EXTENDED_ACTIONS,true).apply();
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
        assertNull(find(host,"配列与配色"));
        click(host,"打开电脑键盘");layout(host,1024,768);
        assertNotNull(key(host,"配列与配色"));
        click(board(host),"左 Ctrl");
        click(host,"配列与配色");
        dock.onBlur();
        AlertDialog appearance=dialog();
        View sheet=appearance.getWindow().getDecorView();
        assertTrue(key(sheet,"Windows").isSelected());
        click(key(sheet,"试按键帽，不发送输入"),"C");
        click(sheet,"完成");
        ShadowLooper.idleMainLooper();
        layout(host,1024,768);
        assertTrue(dock.typing());
        assertNull(find(host,"取消已选修饰键"));
        assertTrue(sent.isEmpty());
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
        Rect header=box(key(keyboard,"功能"),keyboard);
        swipe(keyboard,310,104,-220,0);
        assertEquals(0,x.getScrollX());
        swipe(keyboard,150,173,0,-102);
        assertTrue("reach the lower rows",y.getScrollY()>0);
        swipe(keyboard,45,103,130,0);
        assertEquals(0,x.getScrollX());
        assertEquals(header,box(key(keyboard,"功能"),keyboard));
        assertEquals("向左方向键",key(board,"←").createAccessibilityNodeInfo().getContentDescription().toString());
        click(keyboard,"功能");layout(keyboard,390,196);
        assertEquals(0,x.getScrollX());assertEquals(0,y.getScrollY());
        click(board,"右 Control");layout(keyboard,390,196);
        android.view.accessibility.AccessibilityNodeInfo ctrl=key(board,"右 Control").createAccessibilityNodeInfo();
        assertTrue(ctrl.isCheckable()&&ctrl.isChecked());
        assertNull(find(board,"←"));
        click(keyboard,"取消已选修饰键");
        keyboard.close();
    }
    @Test public void fittedPagesNeverScrollSidewaysOrLeakPendingModifiersAcrossTargets() throws Exception {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        List<String> sent=new ArrayList<>();
        DesktopKeyboard keyboard=new DesktopKeyboard(activity,keys->sent.add(Arrays.toString(keys)));
        for(boolean mac:new boolean[]{false,true}) {
            keyboard.open(mac,true);
            for(boolean extra:new boolean[]{false,true}) {
                if(extra)click(keyboard,mac?"导航与数字":"数字与菜单");
                for(int[] size:new int[][]{{320,314},{390,314},{640,172},{768,314},{995,314},{996,314},{1366,314}}) {
                    int w=size[0],h=size[1];
                    layout(keyboard,w,h);
                    View board=board(keyboard);
                    HorizontalScrollView across=(HorizontalScrollView)board.getParent();
                    ScrollView up=(ScrollView)across.getParent();
                    if(!extra&&!mac)assertNull(find(board,"数字键盘 0"));
                    assertFalse("horizontal scroll",across.canScrollHorizontally(1));
                    assertFalse(across.canScrollHorizontally(-1));
                    assertTrue(board.getWidth()<=w);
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
        keyboard.open(true,false);click(keyboard,"导航与数字");layout(keyboard,390,314);
        View disabled=key(board(keyboard),"数字键盘 0，请升级 Mac 端");
        assertFalse(disabled.isEnabled());disabled.performClick();
        assertEquals(1,sent.size());
        click(board(keyboard),"数字键盘 回车");
        assertEquals("[412]",sent.get(1));
        keyboard.close();
    }

    @Test public void pagedKeyboardKeepsTheSameLetterRowsAndOneChordAcrossPages() throws Exception {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        List<String> sent=new ArrayList<>();
        DesktopKeyboard kb=new DesktopKeyboard(activity,keys->sent.add(Arrays.toString(keys)));
        for(boolean mac:new boolean[]{false,true}) {
            String host=mac?"mac":"windows";
            kb.open(mac,true);
            kb.clipboardState(true,true,true);
            layout(kb,390,272);
            View deck=board(kb);
            assertTrue(key(kb,"字母").isSelected());
            assertEquals(39,checkTargets(deck).size());
            assertEquals(box(key(deck,"主键区 回车"),deck).centerX(),box(key(deck,"→"),deck).centerX());
            assertEquals(box(key(deck,"↑"),deck).centerX(),box(key(deck,"↓"),deck).centerX());
            assertEquals(192,key(deck,"空格").getWidth());
            assertEquals(0,deck.getScrollX());
            render(kb,"fit-"+host+"-letters");
            View stale=key(deck,"V");
            click(deck,mac?"左 Cmd":"左 Win");
            click(kb,"功能");layout(kb,390,272);
            stale.performClick();
            assertTrue(sent.isEmpty());
            assertNull(find(deck,"数字键盘 0"));
            click(deck,"F2");
            assertEquals(List.of("[91, 316]"),sent);
            sent.clear();
            layout(kb,390,272);
            render(kb,"fit-"+host+"-functions");
            click(deck,mac?"右 Control":"右 Ctrl");
            click(kb,"数字");layout(kb,390,272);
            assertNull(find(deck,"F2"));
            click(deck,"数字键盘 回车");
            assertEquals(List.of("[413, 412]"),sent);
            sent.clear();
            layout(kb,390,272);
            render(kb,"fit-"+host+"-numbers");
            click(kb,"字母");layout(kb,390,272);
            click(deck,"左 Shift");
            click(deck,mac?"左 Control":"左 Ctrl");
            click(deck,mac?"左 Option":"左 Alt");
            click(deck,mac?"左 Cmd":"左 Win");
            click(kb,"功能");layout(kb,390,272);
            assertFalse(key(deck,"右 Shift").isEnabled());
            click(kb,"取消已选修饰键");
            assertTrue(key(deck,"右 Shift").isEnabled());
            assertTrue(sent.isEmpty());
            kb.close();
        }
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
        click(board,"右 Ctrl");click(keyboard,"数字与菜单");layout(keyboard,1366,314);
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
        assertEquals(39,checkTargets(board).size());
        assertNull(find(keyboard,"取消已选修饰键"));
        assertNull(find(board,"F1"));
        assertNull(find(board,"菜单"));
        stale.performClick();
        click(board,"C");
        assertEquals(List.of("[413, 412]","[302]"),sent);
        render(keyboard,"compact-landscape");
        click(board,"左 Shift");click(keyboard,"功能");layout(keyboard,320,314);
        assertEquals(28,checkTargets(board).size());
        assertNotNull(find(board,"F12"));
        assertNotNull(find(board,"菜单"));
        assertNull(find(board,"数字键盘 0"));
        render(keyboard,"compact-extra");
        prefs.edit().putInt("handy.keyboard.windows.size",104).apply();
        layout(keyboard,320,314);
        assertNull(find(keyboard,"数字与菜单"));
        assertEquals(39,checkTargets(board).size());
        assertTrue(key(keyboard,"字母").isSelected());
        click(keyboard,"功能");layout(keyboard,320,314);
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
        assertEquals(5,checkTargets(key(page,"试按键帽，不发送输入")).size());
        assertEquals(View.ACCESSIBILITY_LIVE_REGION_POLITE,key(page,"机械键盘 · 黑白").getAccessibilityLiveRegion());
        assertTrue(key(page,"机械键盘 黑白").isSelected());
        assertFalse(new KeyboardOptions(ui,false).travel);
        assertEquals(0,KeyboardOptions.depth(false,false,false),0);
        assertEquals(0,KeyboardOptions.depth(true,true,true),0);
        assertEquals(3.5f,KeyboardOptions.depth(false,true,false),0);
        assertEquals(1.5f,KeyboardOptions.depth(true,true,false),0);
        render(page,"settings-win");
        assertTrue(key(page,"86 键").isSelected());
        click(page,"72 键");
        click(page,"机械键盘 雾蓝");
        assertEquals(View.ACCESSIBILITY_LIVE_REGION_POLITE,key(page,"机械键盘 · 雾蓝").getAccessibilityLiveRegion());
        View travel=key(page,"按键下沉特效");
        assertTrue(travel.isEnabled()&&travel.isClickable());
        travel.performClick(); // CompoundButton toggles before notifying an optional click listener.
        click(page,"Mac");layout(page,380,680);
        assertTrue(new KeyboardOptions(ui,true).travel);
        assertTrue(key(page,"MacBook Pro 深空黑").isSelected());
        click(page,"MacBook Neo 银色");layout(page,380,680);
        int neo=new KeyboardOptions(ui,true).colors.cap;
        assertEquals(View.ACCESSIBILITY_LIVE_REGION_POLITE,key(page,"MacBook Neo · 银色").getAccessibilityLiveRegion());
        click(page,"MacBook Air 银色");layout(page,380,680);
        assertEquals(View.ACCESSIBILITY_LIVE_REGION_POLITE,key(page,"MacBook Air · 银色").getAccessibilityLiveRegion());
        assertNotEquals(neo,new KeyboardOptions(ui,true).colors.cap);
        render(page,"settings-mac");
        layout(page,380,680);
        click(page,"左 Shift");assertTrue(key(page,"左 Shift").isSelected());
        click(page,"A");assertFalse(key(page,"左 Shift").isSelected());
        assertEquals("Shift 键显示为符号",key(page,"⇧").getContentDescription());
        assertEquals("Shift 键显示为英文",key(page,"shift").getContentDescription());
        render(page,"settings-layout");
        KeyboardSettings reopened=new KeyboardSettings(ui);
        layout(reopened,320,640);
        assertTrue(key(reopened,"机械键盘 雾蓝").isSelected());
        assertTrue(key(reopened,"72 键").isSelected());
        click(reopened,"Mac");
        assertTrue(key(reopened,"MacBook Air 银色").isSelected());
        HandyUi.preferences(activity).edit().putString(KeyboardOptions.MAC_FINISH,"FOG_BLUE")
                .putString(KeyboardOptions.PC_FINISH,"GRAPHITE").putInt(KeyboardOptions.SIZE,87)
                .putString(KeyboardOptions.REGION,"absent").apply();
        page=new KeyboardSettings(ui);
        assertTrue(key(page,"机械键盘 黑白").isSelected());
        assertTrue(key(page,"86 键").isSelected());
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
            assertNotNull(key(root,"配列与配色"));
            ShadowLooper.idleMainLooper(240,java.util.concurrent.TimeUnit.MILLISECONDS);
            View trial=key(key(root,"试按键帽，不发送输入"),"主键区 回车");
            Rect visible=new Rect();
            assertTrue(trial.getGlobalVisibleRect(visible));
            assertEquals(visible.toString(),trial.getWidth(),visible.width());
            assertNull(find(root,"查看完整配列"));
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
            assertFalse(editor.getButton(AlertDialog.BUTTON_POSITIVE).isEnabled());
            value.setText("123456789");
            assertTrue(editor.getButton(AlertDialog.BUTTON_POSITIVE).isEnabled());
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
            assertFalse(editor.getButton(AlertDialog.BUTTON_POSITIVE).isEnabled());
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
        body.requestRectangleOnScreen(new Rect(0,0,body.getWidth(),body.getHeight()),true);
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
    @Test public void keyTravelReversesFromItsPaintedPositionWithoutMovingTheHitTarget() throws Exception {
        var host=Robolectric.buildActivity(android.app.Activity.class).setup();
        var page=host.get();
        try {
            HandyUi ui=new HandyUi(page,false);
            HandyUi.preferences(page).edit().putBoolean(KeyboardOptions.PRESS,true).apply();
            var field=DesktopKeyCap.class.getDeclaredField("travel");
            field.setAccessible(true);
            for(boolean mac:new boolean[]{true,false}) {
                DesktopKeyCap cap=new DesktopKeyCap(ui,"SPACE",new KeyboardOptions(ui,mac),true);
                page.setContentView(cap);
                layout(cap,100,44);
                cap.setPressed(true);
                var animator=(android.animation.ValueAnimator)field.get(cap);
                assertNotNull(animator);
                assertEquals(45,animator.getDuration());
                animator.setCurrentPlayTime(45);
                float depth=mac?1.5f:3.5f;
                assertEquals(depth,(float)animator.getAnimatedValue(),.001f);
                cap.setPressed(false);
                assertEquals(95,animator.getDuration());
                animator.setCurrentPlayTime(34);
                float mid=(float)animator.getAnimatedValue();
                assertTrue(mid>0&&mid<depth);
                cap.setPressed(true);
                animator.setCurrentPlayTime(0);
                assertEquals(mid,(float)animator.getAnimatedValue(),.001f);
                assertEquals(0,cap.getTranslationY(),0);
                assertEquals(44,cap.getHeight());
                page.setContentView(new View(page));
                assertFalse(animator.isStarted());
            }
        } finally {host.pause().stop().destroy();}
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
        click(keyboard,"功能");layout(keyboard,390,314);
        old=key(board,"F1");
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

    @Test public void liveAppearanceOpensTheTargetPageAndNeverSendsTrialKeys() {
        var controller=Robolectric.buildActivity(Activity.class).setup();
        try {
            Activity activity=controller.get();
            List<String> sent=new ArrayList<>();
            DesktopKeyboard keyboard=new DesktopKeyboard(activity,keys->sent.add(Arrays.toString(keys)));
            activity.setContentView(keyboard);
            for(boolean mac:new boolean[]{true,false}) {
                keyboard.open(mac,true);
                ShadowLooper.idleMainLooper();
                View stale=key(board(keyboard),"Q");
                click(board(keyboard),mac?"左 Cmd":"左 Ctrl");
                click(keyboard,"配列与配色");
                AlertDialog settings=dialog();
                View root=settings.getWindow().getDecorView();
                assertTrue(key(root,mac?"Mac":"Windows").isSelected());
                View sample=key(root,"试按键帽，不发送输入");
                List<View> trial=new ArrayList<>();
                caps(sample,trial);
                assertEquals(5,trial.size());
                for(View cap:trial)assertTrue(cap.performClick());
                stale.performClick();
                click(root,mac?"MacBook Neo 柑橘黄色":"机械键盘 松绿");
                assertTrue(key(root,mac?"MacBook Neo 柑橘黄色":"机械键盘 松绿").isSelected());
                click(root,"完成");ShadowLooper.idleMainLooper();
                assertFalse(settings.isShowing());
                assertNull(find(keyboard,"取消已选修饰键"));
                stale.performClick();
                assertTrue(sent.isEmpty());
                click(board(keyboard),"Q");
                assertEquals(List.of("[272]"),sent);
                sent.clear();
            }
            click(keyboard,"配列与配色");
            AlertDialog settings=dialog();
            keyboard.open(true,true);ShadowLooper.idleMainLooper();
            assertFalse(settings.isShowing());
            click(keyboard,"配列与配色");
            settings=dialog();
            View root=settings.getWindow().getDecorView();
            assertNull(find(root,"查看完整配列"));
            click(root,"自定义键帽文字");
            AlertDialog caps=dialog();
            click(caps.getWindow().getDecorView(),"A");
            AlertDialog caption=dialog();
            keyboard.close();ShadowLooper.idleMainLooper();
            assertFalse(caption.isShowing());
            assertFalse(caps.isShowing());
            assertFalse(settings.isShowing());
            assertTrue(sent.isEmpty());
        } finally {controller.pause().stop().destroy();}
    }

    @Test public void changingColorsKeepsTheCurrentPageAndScrollButChangingLayoutResetsIt() {
        var controller=Robolectric.buildActivity(Activity.class).setup();
        try {
            Activity activity=controller.get();
            DesktopKeyboard keyboard=new DesktopKeyboard(activity,keys->fail("settings sent input"));
            activity.setContentView(keyboard,new ViewGroup.LayoutParams(320,184));
            keyboard.open(false,true);
            ShadowLooper.idleMainLooper();
            HorizontalScrollView across=(HorizontalScrollView)board(keyboard).getParent();
            ScrollView vertical=(ScrollView)across.getParent();
            across.scrollTo(75,0);
            vertical.scrollTo(0,32);
            click(keyboard,"配列与配色");
            View settings=dialog().getWindow().getDecorView();
            click(settings,"机械键盘 复古米白");
            click(settings,"完成");
            ShadowLooper.idleMainLooper();
            assertEquals(0,across.getScrollX());
            assertEquals(32,vertical.getScrollY());
            click(keyboard,"数字");
            click(keyboard,"配列与配色");
            settings=dialog().getWindow().getDecorView();
            key(settings,"按键下沉特效").performClick();
            assertTrue(new KeyboardOptions(HandyUi.of(activity),false).travel);
            click(settings,"完成");
            ShadowLooper.idleMainLooper();
            assertTrue(key(keyboard,"数字").isSelected());
            assertNotNull(key(board(keyboard),"数字键盘 0"));
            click(keyboard,"配列与配色");
            settings=dialog().getWindow().getDecorView();
            assertNull(find(settings,"查看完整配列"));
            click(settings,"104 键");
            click(settings,"完成");
            ShadowLooper.idleMainLooper();
            assertNull(find(keyboard,"数字与菜单"));
            assertNotNull(key(board(keyboard),"主键区 回车"));
            assertNull(find(board(keyboard),"数字键盘 0"));
            click(keyboard,"数字");
            ShadowLooper.idleMainLooper();
            assertNotNull(key(board(keyboard),"数字键盘 0"));
            keyboard.close();
        } finally {controller.pause().stop().destroy();}
    }

    @Test
    public void narrowAndWidePreviewsShowTheWholeSampleAndTheNamedPalette() throws Exception {
        Activity activity=Robolectric.buildActivity(Activity.class).get();
        for(boolean dark:new boolean[]{false,true})for(boolean mac:new boolean[]{false,true}) {
            KeyboardSettings page=new KeyboardSettings(new HandyUi(activity,dark));
            if(mac)click(page,"Mac");
            for(int width:new int[]{320,360,540,620}) {
                layout(page,width,width>400?440:590);
                View sample=key(page,"试按键帽，不发送输入");
                Rect first=box(key(sample,"左 Shift"),page);
                Rect last=box(key(sample,"V"),page);
                Rect enter=box(key(sample,"主键区 回车"),page);
                assertTrue(first.toString(),first.width()>=44&&first.height()==52&&first.left>=0);
                assertTrue(last+" in "+width,last.right<=width);
                assertTrue(enter.toString(),enter.width()>=44&&enter.bottom==first.bottom&&enter.right<=width);
                int chosen=0;
                int firstRow=0,top=Integer.MAX_VALUE;
                int neo=0,air=0,pro=0;
                for(KeyboardOptions.Finish finish:KeyboardOptions.Finish.values()) {
                    if(mac!=finish.mac())continue;
                    View tile=key(page,finish.family.title+" "+finish.title);
                    assertTrue(tile.getWidth()>=44&&tile.getHeight()>=44);
                    int y=box(tile,page).top;
                    if(y<top){top=y;firstRow=0;}
                    if(top==y)firstRow++;
                    var chip=(KeyboardSettings.Swatch)((TextView)tile).getCompoundDrawables()[1];
                    assertEquals(42,chip.getBounds().width());
                    assertEquals(42,chip.getBounds().height());
                    assertEquals(finish.colors(dark).plate,chip.colors.plate);
                    if(finish.family==KeyboardOptions.Family.NEO)neo=y;
                    if(finish.family==KeyboardOptions.Family.AIR)air=y;
                    if(finish.family==KeyboardOptions.Family.PRO)pro=y;
                    if(tile.isSelected())chosen++;
                }
                if(mac)assertTrue(neo<air&&air<pro);
                assertEquals(mac?4:3,firstRow);
                assertEquals(1,chosen);
                if(width==320||width==620)render(page,"v80-"+(mac?"mac":"win")+"-"+width+(dark?"-dark":"-light"));
            }
        }
    }

    @Test public void compactHeaderAlwaysKeepsSeparateActionsAndAtLeast44dp() throws Exception {
        Activity activity=Robolectric.buildActivity(Activity.class).get();
        DesktopKeyboard keyboard=new DesktopKeyboard(activity,keys->fail("header sent input"));
        keyboard.open(false,true);
        keyboard.actionPage(true,false,()->{});
        for(int width:new int[]{280,320,390,640,844,1024}) {
            layout(keyboard,width,220);
            click(board(keyboard),"左 Ctrl");
            layout(keyboard,width,220);
            List<Rect> occupied=new ArrayList<>();
            List<String> visible=new ArrayList<>(List.of("取消已选修饰键","单发修饰键","配列与配色","操作"));
            if(width<308)visible.add("切换键盘页面，当前字母");
            else if(width<809)visible.addAll(List.of("字母","功能","数字"));
            else visible.add("数字与菜单");
            for(String label:visible) {
                Rect bounds=box(key(keyboard,label),keyboard);
                assertTrue(label+" at "+width+" "+bounds,bounds.width()>=44&&bounds.height()>=44&&
                        bounds.left>=0&&bounds.right<=width);
                for(Rect earlier:occupied)assertFalse(Rect.intersects(earlier,bounds));
                occupied.add(bounds);
            }
            if(width==280||width==390)render(keyboard,"v80-header-"+width);
            keyboard.cancel();
        }
        keyboard.close();
    }

    @Test public void reducedMotionKeepsTheHighlightAndModifierLatchWithoutMovingKeys() {
        Activity activity=Robolectric.buildActivity(Activity.class).get();
        // Robolectric's in-memory settings provider only.
        android.provider.Settings.Global.putFloat(activity.getContentResolver(),
                android.provider.Settings.Global.ANIMATOR_DURATION_SCALE,0);
        HandyUi.preferences(activity).edit().putBoolean(KeyboardOptions.PRESS,true).apply();
        HandyUi ui=HandyUi.of(activity);
        assertTrue(new KeyboardOptions(ui,false).reduceMotion);
        assertNotNull(key(new KeyboardSettings(ui),"系统已开启减弱动态效果，当前仅显示高亮。"));
        DesktopKeyboard keyboard=new DesktopKeyboard(activity,keys->fail("local latch sent input"));
        keyboard.open(false,true);layout(keyboard,844,314);
        View cap=key(board(keyboard),"左 Shift");
        click(board(keyboard),"左 Shift");
        Bitmap before=draw(cap,false),pressed=draw(cap,true);
        try {
            assertTrue(cap.isSelected());
            assertNotEquals(before.getPixel(48,12),pressed.getPixel(48,12));
            assertNotEquals(0,pressed.getPixel(48,2));
            assertEquals(0,cap.getTranslationY(),0);
        } finally {before.recycle();pressed.recycle();keyboard.close();}
    }

    @Test public void travelCanReverseAndNeverDelaysAKey() {
        var controller=Robolectric.buildActivity(Activity.class).setup();
        try {
            Activity activity=controller.get();
            HandyUi.preferences(activity).edit().putBoolean(KeyboardOptions.PRESS,true).apply();
            assertTrue(HandyMotion.enabled(activity));
            List<String> sent=new ArrayList<>();
            DesktopKeyboard keyboard=new DesktopKeyboard(activity,keys->sent.add(Arrays.toString(keys)));
            activity.setContentView(keyboard);
            keyboard.open(false,true);
            ShadowLooper.idleMainLooper(240,java.util.concurrent.TimeUnit.MILLISECONDS);
            View space=key(board(keyboard),"空格");
            Rect initial=box(space,keyboard);
            Bitmap rest=draw(space,false),start=draw(space,true);
            assertNotEquals(rest.getPixel(50,22),start.getPixel(50,22));
            assertNotEquals(0,start.getPixel(50,2));
            space.performClick();
            assertEquals(List.of("[313]"),sent);
            ShadowLooper.idleMainLooper(120,java.util.concurrent.TimeUnit.MILLISECONDS);
            Bitmap down=draw(space,true);
            assertEquals(0,down.getPixel(50,2));
            space.setPressed(false);
            ShadowLooper.idleMainLooper(24,java.util.concurrent.TimeUnit.MILLISECONDS);
            space.setPressed(true);
            ShadowLooper.idleMainLooper(24,java.util.concurrent.TimeUnit.MILLISECONDS);
            space.setPressed(false);
            ShadowLooper.idleMainLooper(120,java.util.concurrent.TimeUnit.MILLISECONDS);
            Bitmap end=draw(space,false);
            assertTrue(rest.sameAs(end));
            assertEquals(initial,box(space,keyboard));
            assertEquals(1,sent.size());
            rest.recycle();start.recycle();down.recycle();end.recycle();
            keyboard.close();
        } finally {controller.pause().stop().destroy();}
    }

    @Test @Config(instrumentedPackages="com.limelight.nvstream.jni",shadows=LauncherIconUiTest.NoNativeAudio.class)
    public void localSettingsEntryOpensTheSameTrialAndUpdatesItsSummary() {
        var controller=Robolectric.buildActivity(Activity.class).setup();
        try {
            Activity activity=controller.get();
            HandyUi ui=HandyUi.of(activity);
            android.widget.LinearLayout body=ui.column();
            new WorkspaceTools(ui,new HandyDevices(activity),(a,t,v)->fail("unexpected action"),
                    ()->fail("unexpected navigation")).populate(body,true,false,null);
            activity.setContentView(body);
            ShadowLooper.idleMainLooper();
            assertEquals("Windows 86 键 · Mac 中国大陆 · 拼音",KeyboardSettings.summary(ui));
            click(body,"虚拟键盘，配列与配色 · 按键特效");
            AlertDialog dialog=dialog();
            View content=dialog.getWindow().getDecorView();
            assertTrue(key(content,"Windows").isSelected());
            assertNotNull(key(content,"试按键帽，不发送输入"));
            click(content,"104 键");click(content,"完成");
            ShadowLooper.idleMainLooper();
            assertFalse(dialog.isShowing());
            assertEquals("Windows 104 键 · Mac 中国大陆 · 拼音",KeyboardSettings.summary(ui));
            assertNotNull(key(body,"虚拟键盘，配列与配色 · 按键特效"));
        } finally {controller.pause().stop().destroy();}
    }

    private static ScrollView verticalParent(View child) {
        for(View v=child;v.getParent() instanceof View parent;v=parent)
            if(parent instanceof ScrollView scroller)return scroller;
        return null;
    }

    @Test @Config(sdk={21,34})
    public void m18MovesThePreviewWithTheAvailableHeightAt480dp() throws Exception {
        Activity activity=Robolectric.buildActivity(Activity.class).get();
        HandyUi ui=new HandyUi(activity,true);
        for(boolean mac:new boolean[]{false,true}) {
            KeyboardSettings page=new KeyboardSettings(ui,mac,true);
            String layoutName=mac?"键盘地区":"键盘配列";
            for(int height:new int[]{479,480,479,480}) {
                layout(page,620,height);
                View sample=key(page,"试按键帽，不发送输入");
                View platform=key(page,mac?"Mac":"Windows");
                ScrollView scroll=verticalParent(key(page,layoutName));
                assertNotNull(scroll);
                scroll.scrollTo(0,0);
                int top=box(sample,page).top;
                assertTrue(platform.isSelected());
                assertTrue(box(platform,page).bottom<=top);
                assertTrue(box(sample,page).bottom<=box(key(page,layoutName),page).top);
                assertEquals(height<480?scroll:null,verticalParent(platform));
                assertEquals(height<480?scroll:null,verticalParent(sample));
                assertTrue(scroll.canScrollVertically(1));
                scroll.scrollTo(0,scroll.getChildAt(0).getHeight());
                assertTrue(scroll.getScrollY()>0);
                if(height<480)assertEquals(top-scroll.getScrollY(),box(sample,page).top);
                else assertEquals(top,box(sample,page).top);
                if(android.os.Build.VERSION.SDK_INT==34)
                    render(page,"m18-scroll-"+height+(mac?"-mac":"-windows"));
            }
        }
    }

    @Test public void mainReturnUsesATintedVectorWithoutReplacingWordsOrCustomCaptions() throws Exception {
        Activity activity=Robolectric.buildActivity(Activity.class).get();
        for(boolean dark:new boolean[]{false,true}) {
            HandyUi ui=new HandyUi(activity,dark);
            var prefs=HandyUi.preferences(activity);
            for(DesktopKeys.Region region:DesktopKeys.Region.values()) {
                for(KeyboardOptions.HongKong hk:KeyboardOptions.HongKong.values()) {
                    prefs.edit().putString(KeyboardOptions.REGION,region.name())
                            .putString(KeyboardOptions.HK,hk.name()).apply();
                    KeyboardOptions opts=new KeyboardOptions(ui,true);
                    boolean word=region==DesktopKeys.Region.US||region==DesktopKeys.Region.HONG_KONG&&
                            hk!=KeyboardOptions.HongKong.PINYIN;
                    assertEquals("return",opts.legend("ENTER").main);
                    assertEquals(word?null:"return",opts.legend("ENTER").symbol);
                    assertNull(opts.legend("NUMENTER").symbol);
                    assertNull(new KeyboardOptions(ui,false).legend("ENTER").symbol);
                    if(!word)for(boolean sample:new boolean[]{false,true}) {
                        DesktopKeyCap cap=new DesktopKeyCap(ui,"ENTER",opts,true,sample);
                        layout(cap,88,52);
                        for(boolean selected:new boolean[]{false,true}) {
                            cap.setSelected(selected);
                            Bitmap frame=draw(cap,false);
                            int cx=sample?44:71;
                            int ink=selected?ui.onAccent:opts.colors.special!=0?0xffffffff:opts.colors.ink;
                            int colored=0;
                            for(int y=16;y<=35;y++)for(int x=cx-10;x<cx+10;x++)
                                if(frame.getPixel(x,y)==ink)colored++;
                            assertTrue("return icon lost its template tint: "+region+" / "+colored,colored>=8);
                        }
                    }
                    if(region!=DesktopKeys.Region.HONG_KONG)break;
                }
            }
        }
    }

    @Test public void m18FiveKeyPreviewUsesLocalLegendsAndClearsShift() throws Exception {
        Activity activity=Robolectric.buildActivity(Activity.class).get();
        HandyUi ui=new HandyUi(activity,false);
        var prefs=HandyUi.preferences(activity);
        var legend=DesktopKeyCap.class.getDeclaredField("legend");
        legend.setAccessible(true);
        // Same physical keys as Apple positions 56, 0, 8, 9 and 36.
        int[] expected={0x12a,0x11e,0x12e,0x12f,0x11c};
        for(String caption:new String[]{"","确认"}) {
            assertTrue(KeyboardOptions.saveCaption(prefs,DesktopKeys.Region.MAINLAND,"ENTER",caption));
            KeyboardSettings page=new KeyboardSettings(ui);
            for(boolean mac:new boolean[]{false,true}) {
                if(mac)click(page,"Mac");
                layout(page,390,480);
                View sample=key(page,"试按键帽，不发送输入");
                List<View> keys=checkTargets(sample);
                assertEquals(expected.length,keys.size());
                for(int i=0;i<expected.length;i++)
                    assertEquals(expected[i],((DesktopKeyCap)keys.get(i)).position);
                KeyboardOptions.Legend last=(KeyboardOptions.Legend)legend.get(keys.get(4));
                assertEquals(mac?(caption.isEmpty()?"return":caption):"Enter",last.main);
                assertEquals(mac&&caption.isEmpty()?"return":null,last.symbol);
                View shift=keys.get(0);
                assertFalse(shift.isSelected());
                assertTrue(shift.performClick()&&shift.isSelected());
                assertTrue(shift.performClick()&&!shift.isSelected());
                for(int i=1;i<keys.size();i++) {
                    assertTrue(shift.performClick()&&shift.isSelected());
                    assertTrue(keys.get(i).performClick());
                    assertFalse(shift.isSelected());
                }
                assertTrue(shift.performClick()&&shift.isSelected());
                if(mac&&caption.length()>0)render(page,"m18-mac-custom-shift");
            }
        }
    }
}
