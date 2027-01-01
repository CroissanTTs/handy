package com.limelight.control;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Application;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.view.View;
import android.view.ViewGroup;
import android.view.inputmethod.EditorInfo;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.TextView;

import com.limelight.ui.HandyUi;

import org.json.JSONArray;
import org.json.JSONObject;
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
import java.util.List;

import static org.junit.Assert.*;

/** handy-77/session-ui.json, DirectTyping.swift and ShortcutButtons.swift.
 * Synthetic drafts and local view callbacks only. Never access a clipboard or peer. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk=34,application=Application.class,qualifiers="sw320dp-w320dp-h640dp-port-mdpi")
public class KeyboardParityTest {
    private static void layout(View v,int w,int h) {
        for(int i=0;i<3;i++) {
            v.forceLayout();
            v.measure(View.MeasureSpec.makeMeasureSpec(w,View.MeasureSpec.EXACTLY),
                    View.MeasureSpec.makeMeasureSpec(h,View.MeasureSpec.EXACTLY));
            v.layout(0,0,w,h);
        }
    }
    private static View find(View v,String label) {
        if(v.getVisibility()!=View.VISIBLE)return null;
        if(label.equals(String.valueOf(v.getContentDescription()))||
                v instanceof TextView text&&label.contentEquals(text.getText()))return v;
        if(v instanceof ViewGroup group)for(int i=0;i<group.getChildCount();i++) {
            View hit=find(group.getChildAt(i),label);
            if(hit!=null)return hit;
        }
        return null;
    }
    private static View required(View root,String name) {
        View found=find(root,name);
        assertNotNull(name,found);
        return found;
    }
    private static void click(View root,String name) {
        View v=required(root,name);
        while(!v.isClickable()&&v.getParent() instanceof View parent)v=parent;
        assertTrue(name,v.isEnabled()&&v.performClick());
    }
    private static void render(View view,String name) throws Exception {
        MobileActionChecks.verify(view,name);
        String path=System.getProperty("handyTabletFrames");
        if(path==null)return;
        assertFalse(view.isAttachedToWindow());
        File dir=new File(path);
        if(!dir.isDirectory())assertTrue(dir.mkdirs()||dir.isDirectory());
        Bitmap bitmap=Bitmap.createBitmap(view.getWidth(),view.getHeight(),Bitmap.Config.ARGB_8888);
        try(FileOutputStream stream=new FileOutputStream(new File(dir,"keyboard-"+name+".png"))) {
            view.draw(new Canvas(bitmap));
            assertTrue(bitmap.compress(Bitmap.CompressFormat.PNG,100,stream));
        } finally {bitmap.recycle();}
    }
    private static void iconTool(View root,String name,boolean badge) {
        View v=required(root,name);
        assertTrue(name,v instanceof SessionArt77.Tool);
        assertEquals(44,v.getWidth());assertEquals(44,v.getHeight());
        ViewGroup plate=(ViewGroup)((ViewGroup)v).getChildAt(0);
        assertEquals(36,plate.getWidth());assertEquals(34,plate.getHeight());
        assertNotNull(((ImageView)plate.getChildAt(0)).getDrawable());
        int edge=name.equals("快捷键设置")?20:name.equals("语音输入")?21:23;
        assertEquals(name,edge,plate.getChildAt(0).getWidth());
        assertEquals(name,edge,plate.getChildAt(0).getHeight());
        assertEquals(badge?View.VISIBLE:View.GONE,plate.getChildAt(1).getVisibility());
        if(badge)assertNotNull(((ImageView)plate.getChildAt(1)).getDrawable());
        // The selected V toggles the physical layout. Only the end button hides input.
        int face=switch(name) {
            case "快捷键设置" -> com.limelight.R.drawable.handy77_sliders;
            case "语音输入" -> com.limelight.R.drawable.handy77_mic;
            case "收起键盘","收起虚拟键盘" -> com.limelight.R.drawable.handy77_keyboard_hide;
            case "打开电脑键盘","收起电脑键盘","弹出键盘" -> com.limelight.R.drawable.handy77_keyboard;
            default -> throw new AssertionError("Missing icon reference for "+name);
        };
        MobileActionChecks.checkIcon(name,(ImageView)plate.getChildAt(0),face);
        if(badge)MobileActionChecks.checkIcon(name,(ImageView)plate.getChildAt(1),name.equals("弹出键盘")
                ?com.limelight.R.drawable.handy77_badge_show:com.limelight.R.drawable.handy77_badge_v);
    }

    private static final class Commands implements InputDock.Host {
        final List<String> sent=new ArrayList<>();
        boolean allowed=true,full=true;
        int positionCount;
        int[] last; public void positions(int[] codes){positionCount++;last=codes.clone();}
        Runnable onPanel;
        int bottom;
        public boolean active(){return true;}
        public void typing(boolean open){}
        public void reserve(int b,int end){bottom=b;}
        public boolean canMagnify(){return false;}
        public void magnify(boolean on){fail();}
        public void text(String value){fail(value);}
        public void key(String value){sent.add(value);}
        public void batch(){sent.add("batch");}
        public void voice(){sent.add("voice");if(onPanel!=null)onPanel.run();}
        public void keys(){sent.add("keys");if(onPanel!=null)onPanel.run();}
        public boolean hasPaste(){return true;}
        public boolean fullKeyboard(){return full;}
        public boolean canPaste(){return allowed;}
        public Runnable clipboard(){return allowed?()->sent.add("manage"):null;}
        public void paste(){sent.add("local");}
        public void error(String message){fail(message);}
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void streamingKeyboardUsesTheDesktopCollapseArtworkAndNeverSendsAKey() throws Exception {
        Activity activity=Robolectric.buildActivity(Activity.class).get();
        HandyUi.preferences(activity).edit().putString("theme","light").apply();
        Commands commands=new Commands();
        FrameLayout root=new FrameLayout(activity);
        root.setBackgroundColor(HandyUi.of(activity).base);
        InputDock dock=new InputDock(activity,root,commands);
        dock.setAvailable(true);
        for (int[] size:new int[][]{{320,560},{390,740}}) {
            int w=size[0],h=size[1];
            layout(root,w,h);
            click(root,"展开输入菜单");layout(root,w,h);
            TextView collapse=(TextView)required(root,"收起输入菜单");
            assertEquals("",collapse.getText().toString());
            assertNotNull(collapse.getCompoundDrawables()[0]);
            assertTrue(collapse.getHeight()>=44 && collapse.getWidth()>=44);
            click(root,"虚拟键盘");layout(root,w,h);
            iconTool(root,"收起虚拟键盘",false);
            View entry=required(root,"实时输入，拼音选词后发送");
            assertTrue(entry.isClickable()&&entry.getHeight()>=44);
            View old=required(root,"收起虚拟键盘");
            render(root,"stream-"+w);
            click(root,"收起虚拟键盘");layout(root,w,h);
            assertNull(find(root,"收起虚拟键盘"));
            assertNotNull(find(root,"展开输入菜单"));
            old.performClick();layout(root,w,h);
            assertEquals(0,commands.bottom);
            assertTrue(commands.sent.isEmpty());
        }
        dock.close();
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    @Config(qualifiers="sw320dp-w667dp-h320dp-land-mdpi")
    public void compactCompatibilityKeysKeepTouchSizeAcrossNarrowWindows() throws Exception {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        HandyUi.preferences(activity).edit().putString("theme","dark").apply();
        Commands commands=new Commands();
        FrameLayout root=new FrameLayout(activity);
        root.setBackgroundColor(HandyUi.of(activity).base);
        InputDock dock=new InputDock(activity,root,commands);
        dock.setAvailable(true);
        dock.keyboard();
        for (int w:new int[]{667,390,320,667}) {
            layout(root,w,320);
            int previous=-1;
            for(String label:new String[]{"快捷键设置","打开电脑键盘","语音输入","收起键盘"}) {
                iconTool(root,label,label.equals("打开电脑键盘"));
                View v=required(root,label);
                int left=0;
                for(View current=v;current!=root;current=(View)current.getParent())
                    left+=current.getLeft()-current.getScrollX();
                assertTrue(label+" @ "+w+" left="+left,left>=previous && left+v.getWidth()<=w);
                previous=left+v.getWidth();
            }
            if(w==390) render(root,"compat-390");
        }
        click(root,"收起键盘");layout(root,667,320);
        assertNull(find(root,"收起键盘"));
        assertTrue(commands.sent.isEmpty());
        dock.close();
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    @Config(qualifiers="sw390dp-w390dp-h844dp-port-mdpi")
    public void portraitInputAndShortcutFrames() throws Exception {inputFrames(390,844,"light");}

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    @Config(qualifiers="sw390dp-w844dp-h390dp-land-mdpi")
    public void landscapeInputAndShortcutFrames() throws Exception {inputFrames(844,390,"dark");}

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    @Config(qualifiers="sw768dp-w810dp-h1080dp-port-mdpi")
    public void portraitTabletInputAndShortcutFrames() throws Exception {inputFrames(810,1080,"light");}

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    @Config(qualifiers="sw620dp-w1024dp-h620dp-land-mdpi")
    public void landscapeTabletInputAndShortcutFrames() throws Exception {inputFrames(1024,620,"dark");}

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    @Config(qualifiers="sw820dp-w1180dp-h820dp-land-mdpi")
    public void referenceTabletUsesAnEmptyFavoritesArea() throws Exception {inputFrames(1180,820,"dark");}

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    @Config(qualifiers="sw320dp-w667dp-h320dp-land-mdpi")
    public void referenceShortPhoneUsesAnEmptyFavoritesArea() throws Exception {inputFrames(667,320,"dark");}

    private void inputFrames(int w,int h,String theme) throws Exception {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        HandyUi.preferences(activity).edit().putString("theme",theme).apply();
        String suffix="-"+w+"x"+h+"-"+theme;
        FrameLayout host=new FrameLayout(activity);
        host.setBackgroundColor(HandyUi.of(activity).base);
        Commands commands=new Commands();
        InputDock dock=new InputDock(activity,host,commands);
        dock.tabletRail(true);dock.setAvailable(true);
        if(w!=1180&&w!=667) {
            dock.favorite("保存",()->fail("unexpected save"));
            dock.favorite("切换窗口",()->fail("unexpected switch"));
        }
        layout(host,w,h);
        dock.keyboard();layout(host,w,h);
        if(w==1180||w==667)assertNull(find(host,"切换窗口"));
        iconTool(host,"收起键盘",false);
        render(host,"direct"+suffix);
        click(host,"收起键盘");layout(host,w,h);
        iconTool(host,"弹出键盘",true);
        render(host,"docked"+suffix);
        click(host,"收起功能栏");layout(host,w,h);
        assertNull(find(host,"弹出键盘"));
        assertNull(find(host,"切换窗口"));
        required(host,"展开功能栏");
        render(host,"folded"+suffix);
        click(host,"展开功能栏");layout(host,w,h);
        click(host,"打开电脑键盘");layout(host,w,h);
        iconTool(host,"收起电脑键盘",true);
        assertNull("Standard V header must match iOS",find(host,"操作"));
        assertNull(find(host,"返回已保存的快捷键"));
        required(host,"配列与配色");
        render(host,"v"+suffix);
        dock.close();
        assertTrue(commands.sent.isEmpty());
        ComboLibrary.write(activity,false,new JSONArray());
        ShortcutList page=new ShortcutList(activity,false,()->fail("unexpected commit"));
        click(page,"新建快捷键");layout(page,w,h);
        click(page,"左 Ctrl");click(page,"字母");click(page,"S");
        EditText name=(EditText)required(page,"快捷键名称");
        name.setText("保存");
        assertTrue(name.requestFocus());
        layout(page,w,h);
        assertNotNull(required(page,"收起键盘"));
        assertTrue(required(page,"完成").isEnabled());
        assertTrue(name.getHeight()>=50);
        render(page,"shortcut"+suffix);
    }

    @Test public void shortcutEditorFollowsPhysicalModifierOrderOnBothSides() {
        Activity activity=Robolectric.buildActivity(Activity.class).get();
        for(boolean mac:new boolean[]{false,true}) {
            EditText field=new EditText(activity);
            ShortcutKeyboard keyboard=new ShortcutKeyboard(activity,mac,field);
            for(boolean right:new boolean[]{false,true}) {
                if(right)click(keyboard,"切换到右侧");
                layout(keyboard,390,844);
                String side=right?"右 ":"左 ";
                String[] expected=mac?new String[]{"Control","Shift","Option","Cmd"}:
                        new String[]{"Ctrl","Shift","Alt","Win"};
                ViewGroup row=(ViewGroup)required(keyboard,side+expected[0]).getParent();
                assertEquals(4,row.getChildCount());
                for(int n=0;n<expected.length;n++) {
                    assertSame(row.getChildAt(n),required(keyboard,side+expected[n]));
                    assertTrue(row.getChildAt(n).getHeight()>=44);
                }
                // On right-side modifiers the text-only chord preview also
                // reads "右 Shift". Only the actual key is actionable.
                View shift=row.getChildAt(1);
                assertTrue(shift.isEnabled()&&shift.performClick());
                assertTrue(shift.isSelected());
                assertEquals(right?"RSHIFT":"SHIFT",field.getText().toString());
                assertTrue(shift.performClick());
                assertFalse(shift.isSelected());
                assertEquals("",field.getText().toString());
            }
        }
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void onlyFavoritesScrollAndHiddenToolsCannotReopenTheKeyboard() {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        for(String theme:new String[]{"light","dark"}) {
            HandyUi.preferences(activity).edit().putString("theme",theme).apply();
            Commands commands=new Commands();
            FrameLayout host=new FrameLayout(activity);
            InputDock dock=new InputDock(activity,host,commands);
            dock.tabletRail(true);dock.setAvailable(true);
            dock.favorite("保存",()->commands.sent.add("user"));
            for(int[] size:new int[][]{{320,640},{640,320},{768,1024},{1024,768}}) {
                int w=size[0],h=size[1];
                dock.keyboard();layout(host,w,h);
                for(String label:new String[]{"快捷键设置","语音输入","收起键盘"})iconTool(host,label,false);
                iconTool(host,"打开电脑键盘",true);
                assertNull(find(host,"复制"));assertNull(find(host,"远端粘贴"));
                assertNull(find(host,"选词确认即发送"));
                View favorite=required(host,"保存");
                assertTrue(favorite.getWidth()>=44);assertEquals(44,favorite.getHeight());
                click(host,"收起键盘");layout(host,w,h);
                assertEquals(44,commands.bottom);
                iconTool(host,"弹出键盘",true);
                View open=required(host,"打开电脑键盘"),voice=required(host,"语音输入");
                click(host,"收起功能栏");layout(host,w,h);
                assertEquals(44,commands.bottom);
                assertNull(find(host,"保存"));assertNull(find(host,"弹出键盘"));
                favorite.performClick();open.performClick();voice.performClick();
                assertFalse(dock.typing());assertTrue(commands.sent.isEmpty());
                click(host,"展开功能栏");layout(host,w,h);
                click(host,"弹出键盘");layout(host,w,h);
                iconTool(host,"收起键盘",false);
                dock.fold();layout(host,w,h);
            }
            dock.close();
        }
    }

    @Test public void overlayReturnsToTheSameBoardButCannotKeepAChordOrSendAnOldClick() {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        FrameLayout host=new FrameLayout(activity);
        Commands commands=new Commands();
        InputDock dock=new InputDock(activity,host,commands);
        dock.tabletRail(true);dock.setAvailable(true);dock.keyboard();layout(host,640,360);
        click(host,"打开电脑键盘");layout(host,640,360);
        View keys=required(host,"电脑键盘按键区");
        View horizontal=(View)keys.getParent(),vertical=(View)horizontal.getParent();
        View old=required(keys,"A");
        click(keys,"左 Ctrl");
        assertTrue(required(keys,"左 Ctrl").isSelected());
        horizontal.scrollTo(100,0);vertical.scrollTo(0,35);
        int x=horizontal.getScrollX(),y=vertical.getScrollY();
        assertEquals(0,x);
        assertTrue(y>0);
        dock.onBlur();layout(host,640,360);
        assertTrue(dock.typing());
        assertSame(keys,required(host,"电脑键盘按键区"));
        assertFalse(required(keys,"左 Ctrl").isSelected());
        View keyboard=(View)vertical.getParent();
        assertEquals(View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS,
                keyboard.getImportantForAccessibility());
        old.performClick();
        assertEquals(0,commands.positionCount);
        // A new foreground input generation can accept a fresh press only.
        dock.setAvailable(true);layout(host,640,360);
        assertEquals(View.IMPORTANT_FOR_ACCESSIBILITY_AUTO,keyboard.getImportantForAccessibility());
        assertEquals(x,horizontal.getScrollX());assertEquals(y,vertical.getScrollY());
        old.performClick();
        assertEquals(0,commands.positionCount);
        click(keys,"A");
        assertEquals(1,commands.positionCount);assertEquals(1,commands.last.length);
        dock.setAvailable(false);layout(host,640,360);
        assertNull(find(host,"电脑键盘按键区"));
        dock.close();
    }

    @Test public void returnRestoresOnlyTheToolNotAChordOrLocalIme() {
        for(int mode:new int[]{1,2,3}) {
            OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
            FrameLayout host=new FrameLayout(activity);
            Commands commands=new Commands();
            InputDock dock=new InputDock(activity,host,commands);
            dock.tabletRail(true);dock.setAvailable(true);dock.keyboard();layout(host,844,390);
            if(mode==1) {
                click(host,"打开电脑键盘");layout(host,844,390);
                click(required(host,"电脑键盘按键区"),"左 Ctrl");
            } else if(mode==3) {
                click(host,"收起键盘");layout(host,844,390);
                click(host,"收起功能栏");
            }
            dock.onBlur();layout(host,844,390);
            int held=dock.keyboardMode();
            assertEquals(mode,held);
            dock.setAvailable(false);dock.restoreKeyboard(held);layout(host,844,390);
            assertEquals(0,dock.keyboardMode());
            dock.setAvailable(true);dock.restoreKeyboard(held);layout(host,844,390);
            assertEquals(mode,dock.keyboardMode());
            if(mode==1) {
                assertFalse(required(required(host,"电脑键盘按键区"),"左 Ctrl").isSelected());
            } else {
                assertFalse(dock.typing());
                assertNotNull(required(host,mode==2?"弹出键盘":"展开功能栏"));
            }
            assertEquals(0,commands.positionCount);
            assertTrue(commands.sent.isEmpty());
            dock.close();
        }
    }

    @Test public void legacyMacDisablesOnlyFavoritesThatNeedUnavailableKeys() {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        FrameLayout host=new FrameLayout(activity);
        Commands commands=new Commands();
        commands.full=false;
        InputDock dock=new InputDock(activity,host,commands);
        dock.tabletRail(true);dock.setMacPeer(true);dock.setAvailable(true);
        dock.favorite("保存","key CMD+S",()->commands.sent.add("save"));
        dock.favorite("分步","text F13\nkey F13",()->commands.sent.add("steps"));
        dock.keyboard();layout(host,768,1024);
        click(host,"保存");
        View steps=required(host,"分步");
        assertFalse(steps.isEnabled());assertTrue(steps.getAlpha()<1f);
        steps.performClick();assertEquals(List.of("save"),commands.sent);
        commands.full=true;dock.regionalKeys(false);
        assertTrue(steps.isEnabled());assertEquals(1f,steps.getAlpha(),0f);
        click(host,"分步");
        commands.full=false;steps.performClick();
        dock.setMacPeer(false);steps.performClick();
        assertEquals(List.of("save","steps"),commands.sent);
        dock.close();
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void optionalAndroidToolsCanBeEnabledAndRemovedInTheOpenKeyboard() throws Exception {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        Commands commands=new Commands();
        FrameLayout host=new FrameLayout(activity);
        InputDock dock=new InputDock(activity,host,commands);
        dock.tabletRail(true);dock.setAvailable(true);dock.keyboard();layout(host,844,390);
        click(host,"打开电脑键盘");layout(host,844,390);
        int rail=required(host,"电脑键盘按键区").getHeight();
        assertNull(find(host,"操作"));
        for(boolean enabled:new boolean[]{true,false}) {
            click(host,"配列与配色");dock.onBlur();ShadowLooper.idleMainLooper();
            View sheet=ShadowAlertDialog.getLatestAlertDialog().getWindow().getDecorView();
            click(sheet,"展开 Android 扩展");ShadowLooper.idleMainLooper();
            View toggle=required(sheet,"在电脑键盘显示「操作」");
            assertTrue(toggle instanceof android.widget.Switch);
            assertEquals(!enabled,((android.widget.Switch)toggle).isChecked());
            assertTrue(toggle.isClickable()&&toggle.isEnabled());
            toggle.performClick();
            assertEquals(enabled,((android.widget.Switch)toggle).isChecked());
            click(sheet,"完成");ShadowLooper.idleMainLooper();layout(host,844,390);
            assertEquals(enabled,HandyUi.preferences(activity).getBoolean(KeyboardOptions.EXTENDED_ACTIONS,false));
            assertEquals(rail,required(host,"电脑键盘按键区").getHeight());
            if(enabled) {
                click(host,"操作");layout(host,844,390);
                required(host,"放大编辑，打开批量输出");
                render(host,"extras-enabled");
            } else {
                assertNull(find(host,"返回已保存的快捷键"));
                assertNull(find(host,"操作"));
                assertNull(find(host,"放大编辑，打开批量输出"));
                required(host,"剪贴板");
            }
            assertTrue(commands.sent.isEmpty());
        }
        dock.close();
    }

    private static android.graphics.Rect toolBounds(ViewGroup root,View control) {
        android.graphics.Rect bounds=new android.graphics.Rect(0,0,control.getWidth(),control.getHeight());
        root.offsetDescendantRectToMyCoords(control,bounds);
        assertTrue(control.getContentDescription()+" "+bounds,bounds.width()>=44&&bounds.height()==44
                &&bounds.left>=0&&bounds.right<=root.getWidth()&&bounds.top>=0&&bounds.bottom<=root.getHeight());
        return bounds;
    }

    private static void headerSequence(ViewGroup root,int top,String... labels) {
        int right=0;
        for(String label:labels) {
            android.graphics.Rect bounds=toolBounds(root,required(root,label));
            assertEquals(label,top,bounds.top);
            assertTrue(label+" overlaps previous action at "+right+" "+bounds,bounds.left>=right);
            right=bounds.right;
        }
    }

    private void headerSample(int w,int h,boolean mac,boolean grant,String name) throws Exception {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        HandyUi.preferences(activity).edit().putString("theme",w==390?"light":"dark").apply();
        Commands host=new Commands();host.allowed=grant;
        FrameLayout root=new FrameLayout(activity);
        root.setBackgroundColor(HandyUi.of(activity).base);
        InputDock dock=new InputDock(activity,root,host);
        dock.setMacPeer(mac);dock.tabletRail(true);dock.setAvailable(true);
        layout(root,w,h);dock.keyboard();layout(root,w,h);
        click(root,"打开电脑键盘");layout(root,w,h);
        iconTool(root,"收起电脑键盘",true);
        iconTool(root,"收起键盘",false);
        boolean paged=DesktopKeys.needsPages(mac,86,w,44,3);
        String page=paged?"字母":mac?"导航与数字":"数字与菜单";
        int top=toolBounds(root,required(root,page)).top;
        assertEquals(paged?4:12,toolBounds(root,required(root,page)).left);
        if(paged)headerSequence(root,top,"字母","功能","数字","配列与配色");
        headerSequence(root,top-44,"快捷键设置","收起电脑键盘","语音输入","收起键盘");
        assertEquals(paged?"":w<370?"配色":"配列与配色",((TextView)required(root,"配列与配色")).getText().toString());
        if(grant) {
            headerSequence(root,top,page,"配列与配色","粘贴本机文字","剪贴板");
            TextView local=(TextView)required(root,"粘贴本机文字");
            assertNotNull(local.getCompoundDrawables()[0]);
            assertEquals(44,local.getWidth());
            android.graphics.Rect management=toolBounds(root,required(root,"剪贴板"));
            android.graphics.Rect paste=toolBounds(root,local);
            assertTrue(management.width()>=(paged?44:58));
            assertEquals(paged?4:12,w-management.right);
            assertEquals(paged?0:4,management.left-paste.right);
            assertEquals(paged?0:4,paste.left-toolBounds(root,required(root,"配列与配色")).right);
        } else {
            headerSequence(root,top,page,"配列与配色");
            assertNull(find(root,"粘贴本机文字"));assertNull(find(root,"剪贴板"));
        }
        View keys=required(root,"电脑键盘按键区");
        while(!(keys instanceof DesktopKeyboard))keys=(View)keys.getParent();
        android.graphics.Rect bounds=new android.graphics.Rect(0,0,keys.getWidth(),keys.getHeight());
        root.offsetDescendantRectToMyCoords(keys,bounds);
        assertEquals(top,bounds.top);assertEquals(h,bounds.bottom);
        if(name!=null)render(root,"header87-"+name);
        click(root,mac?"左 Control":"左 Ctrl");layout(root,w,h);
        headerSequence(root,top,page,"配列与配色","取消已选修饰键","单发修饰键");
        assertNull(find(root,"粘贴本机文字"));assertNull(find(root,"剪贴板"));
        if(w==320&&grant&&!mac)render(root,"header87-modifier");
        click(root,"取消已选修饰键");
        dock.close();
        assertTrue(host.sent.isEmpty());
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void headerMatchesPhoneAndTabletArtworkAndHoldsThe370PointBoundary() throws Exception {
        headerSample(1180,820,false,true,"keyboard");
        headerSample(820,1180,false,true,"tallkeys");
        headerSample(320,568,false,true,"mini");
        headerSample(390,844,false,true,"phonekeys");
        headerSample(667,320,false,true,"sidekeys");
        headerSample(320,568,false,false,"nopaste");
        headerSample(320,568,true,true,"macmini");
        headerSample(1180,820,true,true,"macdock");
        for(int width:new int[]{369,370,371})headerSample(width,568,false,true,null);
    }

    @Test @Config(sdk={21,34})
    public void headerRejectsOldActionsAcrossPeerGrantAndKeyboardChanges() {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        Commands commands=new Commands();
        FrameLayout root=new FrameLayout(activity);
        InputDock dock=new InputDock(activity,root,commands);
        dock.tabletRail(true);dock.setAvailable(true);
        layout(root,320,568);dock.keyboard();layout(root,320,568);
        click(root,"打开电脑键盘");layout(root,320,568);
        for(int step=0;step<4;step++) {
            View paste=required(root,"粘贴本机文字"),editor=required(root,"剪贴板");
            switch(step) {
                case 0 -> dock.setMacPeer(true);
                case 1 -> {
                    commands.allowed=false;dock.refreshPaste();
                    paste.performClick();editor.performClick();
                    commands.allowed=true;dock.refreshPaste();
                }
                case 2 -> {
                    click(root,"收起键盘");layout(root,320,568);
                    click(root,"打开电脑键盘");
                }
                case 3 -> {
                    click(root,"左 Control");layout(root,320,568);
                    click(root,"取消已选修饰键");
                }
            }
            layout(root,320,568);
            paste.performClick();editor.performClick();
            assertEquals("retired buttons at transition "+step,List.of(),commands.sent);
            click(root,"粘贴本机文字");click(root,"剪贴板");
            assertEquals(List.of("local","manage"),commands.sent);commands.sent.clear();
        }
        click(root,"左 Control");layout(root,320,568);
        View send=required(root,"单发修饰键"),clear=required(root,"取消已选修饰键");
        dock.setMacPeer(false);layout(root,320,568);
        click(root,"左 Ctrl");layout(root,320,568);
        send.performClick();clear.performClick();
        assertEquals(0,commands.positionCount);
        required(root,"单发修饰键");
        click(root,"单发修饰键");
        assertEquals(1,commands.positionCount);
        dock.close();
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void clipboardActionsAreIndependentAndDisappearForModifiersOrRevocation() {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        FrameLayout host=new FrameLayout(activity);
        Commands commands=new Commands();
        InputDock dock=new InputDock(activity,host,commands);
        dock.tabletRail(true);dock.setAvailable(true);dock.keyboard();layout(host,320,640);
        click(host,"打开电脑键盘");layout(host,320,640);
        iconTool(host,"收起电脑键盘",true);
        assertTrue(required(host,"收起电脑键盘").isSelected());
        TextView paste=(TextView)required(host,"粘贴本机文字");
        View manage=required(host,"剪贴板");
        assertTrue(manage.getWidth()>=44&&manage.getHeight()>=44);
        assertNotNull(((TextView)manage).getCompoundDrawables()[0]);
        assertEquals("",paste.getText().toString());
        assertNotNull(paste.getCompoundDrawables()[0]);
        assertEquals("",((TextView)required(host,"配列与配色")).getText().toString());
        click(host,"粘贴本机文字");click(host,"剪贴板");
        click(host,"左 Ctrl");layout(host,320,640);
        assertNull(find(host,"粘贴本机文字"));assertNull(find(host,"剪贴板"));
        paste.performClick();manage.performClick();
        click(host,"取消已选修饰键");
        commands.allowed=false;dock.refreshPaste();
        assertFalse(paste.isEnabled());assertNull(find(host,"粘贴本机文字"));assertNull(find(host,"剪贴板"));
        paste.performClick();manage.performClick();
        assertEquals(List.of("local","manage"),commands.sent);
        assertNull(find(host,"操作"));
        HandyUi.preferences(activity).edit().putBoolean(KeyboardOptions.EXTENDED_ACTIONS,true).apply();
        ShadowLooper.runUiThreadTasks();layout(host,320,640);
        click(host,"操作");layout(host,320,640);
        click(host,"远端粘贴");
        assertEquals(List.of("local","manage","CTRL+V"),commands.sent);
        dock.close();
    }

    @Test @Config(sdk={21,34})
    public void optionalActionRowRetiresLocalPasteAndKeepsRemoteShortcutSeparate() {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        HandyUi.preferences(activity).edit().putBoolean(KeyboardOptions.EXTENDED_ACTIONS,true).apply();
        Commands commands=new Commands();
        FrameLayout root=new FrameLayout(activity);
        InputDock dock=new InputDock(activity,root,commands);
        dock.tabletRail(true);dock.setAvailable(true);
        layout(root,390,844);dock.keyboard();layout(root,390,844);
        click(root,"打开电脑键盘");layout(root,390,844);
        click(root,"操作");layout(root,390,844);
        View first=required(root,"粘贴本机");
        commands.allowed=false;dock.refreshPaste();layout(root,390,844);
        assertNull(find(root,"粘贴本机"));
        assertNull(find(root,"粘贴本机，当前连接不可用"));
        click(root,"远端粘贴");
        assertEquals(List.of("CTRL+V"),commands.sent);
        commands.sent.clear();
        commands.allowed=true;dock.refreshPaste();layout(root,390,844);
        View second=required(root,"粘贴本机");
        first.performClick();
        assertTrue(commands.sent.isEmpty());
        click(root,"左 Ctrl");layout(root,390,844);
        assertNull(find(root,"粘贴本机"));
        click(root,"取消已选修饰键");layout(root,390,844);
        second.performClick();
        assertTrue(commands.sent.isEmpty());
        click(root,"粘贴本机");
        assertEquals(List.of("local"),commands.sent);
        View third=required(root,"粘贴本机");
        dock.setMacPeer(true);layout(root,390,844);
        click(root,"操作");layout(root,390,844);
        third.performClick();
        assertEquals(List.of("local"),commands.sent);
        dock.close();
    }

    @Test public void paletteUsesFullHitAreaAndRestoresItsCaptionWhenSpaceReturns() {
        Activity activity=Robolectric.buildActivity(Activity.class).get();
        DesktopKeyboard keyboard=new DesktopKeyboard(activity,keys->fail("header sent input"));
        keyboard.open(false,true);
        keyboard.actionPage(true,false,()->{});
        keyboard.clipboardState(true,true,true);
        layout(keyboard,280,220);
        TextView palette=(TextView)required(keyboard,"配列与配色");
        assertEquals("",palette.getText().toString());
        assertNotNull(palette.getCompoundDrawables()[0]);
        assertEquals(44,palette.getWidth());assertEquals(44,palette.getHeight());
        click(keyboard,"左 Ctrl");layout(keyboard,280,220);
        assertEquals("",palette.getText().toString());
        assertTrue(required(keyboard,"切换键盘页面，当前字母").getWidth()>=44);
        click(keyboard,"切换键盘页面，当前字母");layout(keyboard,280,220);
        required(keyboard,"F1");
        click(keyboard,"切换键盘页面，当前功能");layout(keyboard,280,220);
        required(keyboard,"数字键盘 0");
        layout(keyboard,1024,220);
        assertEquals("配列与配色",palette.getText().toString());
        assertTrue(palette.getCompoundDrawablePadding()>0);
        layout(keyboard,320,220);
        assertEquals("",palette.getText().toString());
        assertEquals("配列与配色",palette.getContentDescription().toString());
        keyboard.close();
    }

    @Test public void pageButtonNamesTheDestinationAndCompactBoardUsesFiveRows() {
        Activity activity=Robolectric.buildActivity(Activity.class).get();
        DesktopKeyboard keyboard=new DesktopKeyboard(activity,keys->fail("unexpected input"));
        for(int size:new int[]{72,86,104}) {
            HandyUi.preferences(activity).edit().putInt(KeyboardOptions.SIZE,size).apply();
            keyboard.open(false,true);layout(keyboard,320,260);
            assertEquals(272,keyboard.heightIn(768));
            assertEquals(size==72?272:316,keyboard.heightIn(768,1080));
            assertEquals(88,keyboard.heightIn(154));
            click(keyboard,"数字");
            layout(keyboard,320,272);
            assertTrue(required(keyboard,"数字").isSelected());
            assertNotNull(required(keyboard,"数字键盘 回车"));
            click(keyboard,"字母");
            layout(keyboard,1080,316);
            if(size==104) {
                assertNotNull(required(keyboard,"104 键"));
                assertNull(find(keyboard,"数字与菜单"));
                assertNull(find(keyboard,"主键盘"));
            } else {
                click(keyboard,size==72?"功能与数字":"数字与菜单");
                layout(keyboard,1080,316);
                assertTrue(required(keyboard,"主键盘").isSelected());
                assertNotNull(required(keyboard,"数字键盘 回车"));
            }
            keyboard.close();
        }
        keyboard.open(true,true);layout(keyboard,768,316);
        click(keyboard,"导航与数字");layout(keyboard,768,316);
        click(keyboard,"主键盘");layout(keyboard,768,316);
        assertNotNull(required(keyboard,"左 Cmd"));
        keyboard.close();
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void panelsReturnToTheParkedStripOnlyOnTheSameSession() {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        FrameLayout root=new FrameLayout(activity);
        Commands commands=new Commands();
        InputDock dock=new InputDock(activity,root,commands);
        dock.tabletRail(true);dock.setAvailable(true);
        Runnable[] restore={null};
        commands.onPanel=()->{
            assertNotNull(required(root,"弹出键盘"));
            restore[0]=dock.afterPanel();
            assertNotNull(restore[0]);
            dock.fold();
        };
        dock.keyboard();layout(root,390,844);
        View proxy=required(root,"实时输入，拼音选词后发送");
        assertEquals(1,proxy.getWidth());assertEquals(1,proxy.getHeight());
        assertFalse(proxy.isClickable());
        assertNull(dock.afterPanel());
        click(root,"快捷键设置");assertNull(find(root,"弹出键盘"));
        restore[0].run();layout(root,390,844);
        iconTool(root,"弹出键盘",true);
        click(root,"打开电脑键盘");click(root,"语音输入");
        dock.setAvailable(false);dock.setAvailable(true);
        restore[0].run();layout(root,390,844);
        assertNull(find(root,"弹出键盘"));
        assertEquals(List.of("keys","voice"),commands.sent);
        dock.close();
    }

    @Test public void documentsKeepWhitespaceAndNeverBypassTheDesktopOrCompositionGuard() {
        var controller=Robolectric.buildActivity(Activity.class).setup();
        try {
            Activity activity=controller.get();
            List<String> sent=new ArrayList<>(),documents=new ArrayList<>();
            LiveImeView editor=new LiveImeView(activity,new LiveImeView.Listener(){
                public boolean active(){return true;}
                public void text(String v){sent.add(v);}
                public void key(String k){sent.add(k);}
                public Runnable systemPaste(){return ()->fail("must not read the system clipboard");}
                public boolean document(String v){documents.add(v);return true;}
                public void onDismiss(){}
                public void onError(String message){fail(message);}
            });
            activity.setContentView(editor);controller.windowFocusChanged(true);
            editor.open();
            var connection=editor.onCreateInputConnection(new EditorInfo());
            assertNotNull(connection);
            assertTrue(connection.setComposingText("ni",1));
            assertFalse(editor.canUseShortcut());assertFalse(editor.canPasteDocument());
            assertFalse(editor.requestPaste());
            connection.commitText("m  n",1);
            assertTrue(documents.isEmpty());assertTrue(sent.isEmpty());
            assertTrue(connection.commitText("你",1));
            assertTrue(editor.canUseShortcut());
            for(String text:new String[]{"a  b"," \t\n\n ","a\r\nb","a\u2028b"}) {
                assertTrue(connection.commitText(text,1));
                assertEquals(text,documents.get(documents.size()-1));
            }
            assertFalse(LiveImeView.isDocument("\n"));assertFalse(LiveImeView.isDocument("\t"));
            assertFalse(LiveImeView.isDocument("a b"));
            assertTrue(connection.commitText("\n",1));
            assertEquals(List.of("你","ENTER"),sent);
            connection.beginBatchEdit();assertFalse(editor.canUseShortcut());
            connection.endBatchEdit();assertTrue(editor.canUseShortcut());
            editor.close();
            assertFalse(connection.commitText("late  paste",1));
            assertEquals(4,documents.size());
        } finally {controller.pause().stop().destroy();}
    }

    @Test public void fiveKeyLimitKeepsReplacementAndDeselectAvailable() {
        Activity activity=Robolectric.buildActivity(Activity.class).get();
        EditText field=new EditText(activity);
        ShortcutKeyboard picker=new ShortcutKeyboard(activity,false,field);
        layout(picker,390,760);
        picker.setChord("CTRL+ALT+SHIFT+WIN+A");
        click(picker,"切换到右侧");click(picker,"字母");layout(picker,390,760);
        assertFalse(required(picker,"右 Ctrl").isEnabled());
        assertTrue(required(picker,"B").isEnabled());
        click(picker,"B");
        assertEquals("CTRL+ALT+SHIFT+WIN+B",field.getText().toString());
        click(picker,"B");click(picker,"右 Ctrl");
        assertFalse(required(picker,"A").isEnabled());
        assertTrue(required(picker,"右 Ctrl").isEnabled());
        required(picker,"A").performClick();
        assertEquals("CTRL+ALT+SHIFT+WIN+RCTRL",field.getText().toString());
        click(picker,"清空");
        assertFalse(required(picker,"清空").isEnabled());
    }

    @Test public void nameDismissAndManualEntryNeverCommitOrDestroyTheComposer() throws Exception {
        var controller=Robolectric.buildActivity(Activity.class).setup();
        try {
            Activity activity=controller.get();
            ComboLibrary.write(activity,false,new JSONArray());
            int[] saves={0};
            ShortcutList page=new ShortcutList(activity,false,()->saves[0]++);
            activity.setContentView(page);
            click(page,"新建快捷键");layout(page,320,640);
            assertFalse(required(page,"完成").isEnabled());
            EditText name=(EditText)required(page,"快捷键名称");
            assertTrue(name.requestFocus());name.setText("示例");
            TextView hide=(TextView)required(page,"收起键盘");
            assertEquals("",hide.getText().toString());
            assertNotNull(hide.getCompoundDrawables()[0]);
            click(page,"收起键盘");layout(page,640,320);
            assertSame(name,required(page,"快捷键名称"));assertFalse(name.isFocused());
            assertNull(find(page,"收起键盘"));
            assertTrue(name.requestFocus());name.onEditorAction(EditorInfo.IME_ACTION_DONE);
            assertFalse(name.isFocused());
            assertNull(find(page,"手输"));
            click(page,"更多输入方式");
            click(page,"手输");
            TextView hideEntry=(TextView)required(page,"收起键盘");
            assertEquals("",hideEntry.getText().toString());assertNotNull(hideEntry.getCompoundDrawables()[0]);
            click(page,"收起键盘");
            click(page,"切换到右侧");click(page,"右 Ctrl");click(page,"字母");click(page,"S");
            assertTrue(required(page,"右 Ctrl").isSelected());
            required(page,"右 Ctrl + S");
            click(page,"收起更多输入方式");
            assertNull(find(page,"手输"));
            assertEquals("示例",name.getText().toString());
            assertEquals(0,ComboLibrary.read(activity,false).length());
            click(page,"完成");layout(page,320,640);
            assertNotNull(required(page,"修改尚未保存"));
            assertEquals(0,saves[0]);assertEquals(0,ComboLibrary.read(activity,false).length());
            click(page,"保存全部快捷操作");
            assertEquals(1,saves[0]);
            assertEquals("key RCTRL+S",ComboLibrary.read(activity,false).getJSONObject(0).getString("macro"));
        } finally {controller.pause().stop().destroy();}
    }

    @Test public void emptyAndPendingBatchCannotSendAndLineBreaksStayIntact() {
        Activity activity=Robolectric.buildActivity(Activity.class).get();
        int[] sends={0};
        BatchEditor batch=new BatchEditor(activity,"示例电脑",new BatchEditor.Draft(),false,new BatchEditor.Host(){
            public void send(){sends[0]++;}
            public void speech(){fail("unexpected speech");}
            public void dismiss(){fail("unexpected dismiss");}
        });
        layout(batch,320,440);
        View send=required(batch,"发送");
        assertFalse(send.isEnabled());send.performClick();
        EditText edit=(EditText)required(batch,"批量输出编辑区");
        edit.setText(" \n\n ");
        assertTrue(send.isEnabled());send.performClick();
        batch.pending(true);layout(batch,640,120);
        assertFalse(send.isEnabled());send.performClick();
        batch.pending(false);
        assertEquals(1,sends[0]);assertTrue(send.isEnabled());
        assertSame(edit,required(batch,"批量输出编辑区"));
        assertEquals(" \n\n ",batch.draft().text.toString());
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void recipeEditingPreservesShortcutsAndDraftAcrossBothWindowModes() throws Exception {
        Activity activity=Robolectric.buildActivity(Activity.class).get();
        JSONArray values=new JSONArray()
                .put(new JSONObject().put("label","复制").put("macro","key CTRL+C"))
                .put(new JSONObject().put("label","示例组合").put("macro","text hello\nwait 100"));
        ComboLibrary.write(activity,false,values);
        ComboWorkspace page=new ComboWorkspace(activity,false,false,null);
        layout(page,390,640);
        assertNull(find(page,"执行"));assertNull(find(page,"复制"));assertNull(find(page,"我的组合"));
        assertFalse(required(page,"删除").isEnabled());
        click(page,"示例组合");
        assertTrue(required(page,"示例组合").isSelected());
        EditText name=(EditText)required(page,"组合名称");
        EditText steps=(EditText)required(page,"组合步骤");
        assertEquals("text hello\nwait 100",steps.getText().toString());
        assertTrue(steps.getHeight()>=94);
        click(page,"添加文字");assertTrue(page.pending());
        render(page,"recipes-390");
        layout(page,1024,620);
        assertSame(steps,required(page,"组合步骤"));
        assertTrue(steps.getHeight()>=198&&name.getHeight()>=44);
        assertNotNull(required(page,"我的组合"));
        assertTrue(required(page,"示例组合").isSelected());
        render(page,"recipes-1024");
        click(page,"保存");
        assertFalse(page.pending());
        JSONArray saved=ComboLibrary.read(activity,false);
        assertEquals("key CTRL+C",saved.getJSONObject(0).getString("macro"));
        assertEquals("text hello\nwait 100\n文字 你好",saved.getJSONObject(1).getString("macro"));
        click(page,"新建组合");assertEquals("",name.getText().toString());
        name.setText("第二组");click(page,"添加按键");click(page,"添加等待");
        assertEquals("按键 CTRL+S\n等待 200",steps.getText().toString());
        click(page,"保存");
        assertEquals(3,ComboLibrary.read(activity,false).length());
        steps.setText("wait invalid");click(page,"保存");
        assertTrue(page.pending());assertEquals("wait invalid",steps.getText().toString());
        assertEquals("按键 CTRL+S\n等待 200",ComboLibrary.read(activity,false).getJSONObject(2).getString("macro"));
        page.dispose();
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void settingsActionEditorUsesTheTabletPaneAndPreservesTypingAcrossSizes() throws Exception {
        Activity activity=Robolectric.buildActivity(Activity.class).get();
        com.limelight.ui.HandyUi.preferences(activity).edit().putString("theme","dark").apply();
        JSONArray values=new JSONArray()
                .put(new JSONObject().put("label","复制").put("macro","key CTRL+C"))
                .put(new JSONObject().put("label","示例组合").put("macro","key CTRL+S\nwait 200"));
        ComboLibrary.write(activity,false,values);
        ShortcutList page=new ShortcutList(activity,false,()->fail("save"),()->fail("cancel"),true);
        layout(page,1180,820);
        assertNull(find(page,"执行"));
        assertNotNull(required(page,"连接后可在桌面执行组合"));
        click(page,"示例组合");
        EditText steps=(EditText)required(page,"组合步骤");
        for (int[] size:new int[][]{{1180,820},{820,1180},{390,844},{320,488},{280,450},{667,320},{1024,768}}) {
            layout(page,size[0],size[1]);
            assertSame(steps,required(page,"组合步骤"));
            assertEquals("key CTRL+S\nwait 200",steps.getText().toString());
            if(size[0]==1180)assertEquals(1180-192-64,steps.getWidth());
            assertTrue(required(page,"示例组合").isSelected());
            for(String name:new String[]{"快捷键设置","添加按键","添加文字","添加等待","保存","删除","分步编辑"}) {
                View button=required(page,name);
                assertTrue(name+" @ "+size[0],button.getHeight()>=44 && button.getWidth()>=44);
                assertTrue(name,button.getRight()<=((View)button.getParent()).getWidth());
            }
            for(String[] pair:new String[][]{{"添加按键","添加等待"},{"添加等待","添加文字"},{"保存","删除"},{"删除","分步编辑"}}) {
                View first=required(page,pair[0]),second=required(page,pair[1]);
                assertTrue(pair[1]+" @ "+size[0],second.getLeft()-first.getRight()>=8 || second.getTop()-first.getBottom()>=6);
            }
            if(size[0]==1180 || size[0]==390 || size[0]==280)render(page,"actions-"+size[0]+"-dark");
        }
        click(page,"快捷键设置");layout(page,1024,768);
        required(page,"添加快捷键");
        page.requestClose();layout(page,390,844);
        required(page,"连接后可在桌面执行组合");
        assertEquals(values.toString(),ComboLibrary.read(activity,false).toString());
    }

    @Test public void recipePlaybackBlocksEditsAndTextOnlyRejectsHandTypedKeys() throws Exception {
        Activity activity=Robolectric.buildActivity(Activity.class).get();
        List<String> events=new ArrayList<>();
        ComboWorkspace.Host host=new ComboWorkspace.Host(){
            public void execute(Macro macro){events.add("run "+macro.steps.size());}
            public void stop(){events.add("stop");}
        };
        ComboWorkspace page=new ComboWorkspace(activity,false,true,host);
        assertFalse(required(page,"添加按键").isEnabled());
        assertNull(find(page,"分步编辑"));
        EditText steps=(EditText)required(page,"组合步骤");
        steps.setText("文字 一\n按键 CTRL+S");
        click(page,"执行");
        assertTrue(events.isEmpty());assertTrue(steps.isEnabled());
        steps.setText("文字 一\n等待 200");click(page,"执行");
        page.progress(2,2);
        assertNotNull(required(page,"正在执行第 2 步，共 2 步"));
        assertFalse(steps.isEnabled());assertFalse(required(page,"保存").isEnabled());
        click(page,"停止");assertTrue(steps.isEnabled());
        assertEquals(List.of("run 2","stop"),events);
        click(page,"执行");page.progress(0,0);
        assertTrue(required(page,"执行").isEnabled());assertFalse(required(page,"添加按键").isEnabled());
        page.dispose();
    }

    @Test public void localFiltersPreserveUnrelatedRecipesAndDiscardNeverWrites() throws Exception {
        var controller=Robolectric.buildActivity(Activity.class).setup();
        try {
            Activity activity=controller.get();
            JSONArray original=new JSONArray()
                    .put(new JSONObject().put("label","流程").put("macro","text example\nwait 100"))
                    .put(new JSONObject().put("label","快捷").put("macro","key CTRL+A"));
            ComboLibrary.write(activity,false,original);
            int[] cancelled={0};
            ShortcutList page=new ShortcutList(activity,false,()->fail("unexpected save"),()->cancelled[0]++);
            activity.setContentView(page);layout(page,320,640);
            assertNull(find(page,"流程"));assertNotNull(required(page,"快捷"));
            click(page,"快捷");click(page,"B");click(page,"完成");
            assertTrue(page.pending());page.requestClose();
            AlertDialog confirmation=ShadowAlertDialog.getLatestAlertDialog();
            assertTrue(confirmation.isShowing());
            confirmation.getButton(AlertDialog.BUTTON_POSITIVE).performClick();
            ShadowLooper.idleMainLooper();
            assertEquals(1,cancelled[0]);assertFalse(page.pending());
            assertEquals(original.toString(),ComboLibrary.read(activity,false).toString());
            ShortcutList actions=new ShortcutList(activity,false,()->{},()->{},true);
            assertNotNull(required(actions,"流程"));assertNull(find(actions,"快捷"));
            click(actions,"新建快捷操作");actions.requestClose();
            assertFalse(actions.pending());
        } finally {controller.pause().stop().destroy();}
    }

    @Test @Config(sdk={21,34})
    public void queuedModifierActionBelongsToTheExactSelectionEvenWhenRestored() {
        for(boolean mac:new boolean[]{false,true}) {
            OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
            Commands host=new Commands();
            FrameLayout root=new FrameLayout(activity);
            InputDock dock=new InputDock(activity,root,host);
            dock.setMacPeer(mac);dock.tabletRail(true);dock.setAvailable(true);
            layout(root,844,390);dock.keyboard();layout(root,844,390);
            click(root,"打开电脑键盘");layout(root,844,390);
            click(root,mac?"左 Control":"左 Ctrl");layout(root,844,390);
            View oneSend=required(root,"单发修饰键"),oneClear=required(root,"取消已选修饰键");
            click(root,"右 Shift");layout(root,844,390);
            View twoSend=required(root,"单发修饰键"),twoClear=required(root,"取消已选修饰键");
            oneSend.performClick();
            assertEquals("an older send must not take a different chord",0,host.positionCount);
            oneClear.performClick();
            assertSame(twoClear,required(root,"取消已选修饰键"));
            click(root,"右 Shift");layout(root,844,390);
            oneClear.performClick();twoClear.performClick();
            oneSend.performClick();twoSend.performClick();
            assertEquals(0,host.positionCount);
            View beforeGrantSend=required(root,"单发修饰键");
            View beforeGrantClear=required(root,"取消已选修饰键");
            host.allowed=false;dock.refreshPaste();
            host.allowed=true;dock.refreshPaste();layout(root,844,390);
            beforeGrantSend.performClick();beforeGrantClear.performClick();
            assertEquals(0,host.positionCount);
            required(root,"取消已选修饰键");
            click(root,"左 Shift");layout(root,844,390);
            View current=required(root,"单发修饰键");
            assertTrue(current.performClick());current.performClick();
            assertEquals(1,host.positionCount);
            assertArrayEquals(new int[]{DesktopKeys.position("CTRL"),DesktopKeys.position("SHIFT")},host.last);
            assertTrue(host.sent.isEmpty());
            assertNotNull(required(root,"粘贴本机文字"));
            dock.close();
        }
    }
}
