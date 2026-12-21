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
        assertEquals(badge?View.VISIBLE:View.GONE,plate.getChildAt(1).getVisibility());
        if(badge)assertNotNull(((ImageView)plate.getChildAt(1)).getDrawable());
    }

    private static final class Commands implements InputDock.Host {
        final List<String> sent=new ArrayList<>();
        boolean allowed=true,full=true;
        int bottom;
        public boolean active(){return true;}
        public void typing(boolean open){}
        public void reserve(int b,int end){bottom=b;}
        public boolean canMagnify(){return false;}
        public void magnify(boolean on){fail();}
        public void text(String value){fail(value);}
        public void key(String value){sent.add(value);}
        public void batch(){sent.add("batch");}
        public void voice(){sent.add("voice");}
        public void keys(){sent.add("keys");}
        public boolean hasPaste(){return true;}
        public boolean fullKeyboard(){return full;}
        public boolean canPaste(){return allowed;}
        public Runnable clipboard(){return allowed?()->sent.add("manage"):null;}
        public void paste(){sent.add("local");}
        public void error(String message){fail(message);}
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    @Config(qualifiers="sw390dp-w390dp-h844dp-port-mdpi")
    public void portraitInputAndShortcutFrames() throws Exception {inputFrames(390,844,"light");}

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    @Config(qualifiers="sw390dp-w844dp-h390dp-land-mdpi")
    public void landscapeInputAndShortcutFrames() throws Exception {inputFrames(844,390,"dark");}

    private void inputFrames(int w,int h,String theme) throws Exception {
        OfficeActivity activity=Robolectric.buildActivity(OfficeActivity.class).get();
        HandyUi.preferences(activity).edit().putString("theme",theme).apply();
        String suffix="-"+w+"x"+h+"-"+theme;
        FrameLayout host=new FrameLayout(activity);
        host.setBackgroundColor(HandyUi.of(activity).base);
        Commands commands=new Commands();
        InputDock dock=new InputDock(activity,host,commands);
        dock.tabletRail(true);dock.setAvailable(true);
        dock.favorite("保存",()->fail("unexpected save"));
        dock.favorite("切换窗口",()->fail("unexpected switch"));
        layout(host,w,h);
        dock.keyboard();layout(host,w,h);
        iconTool(host,"收起键盘",false);
        render(host,"direct"+suffix);
        click(host,"收起键盘");layout(host,w,h);
        iconTool(host,"弹出键盘",true);
        render(host,"docked"+suffix);
        click(host,"打开电脑键盘");layout(host,w,h);
        iconTool(host,"收起电脑键盘",true);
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
        render(page,"shortcut"+suffix);
    }

    @Test public void onlyFavoritesScrollAndHiddenToolsCannotReopenTheKeyboard() {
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

    @Test public void clipboardActionsAreIndependentAndDisappearForModifiersOrRevocation() {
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
        assertEquals("",paste.getText().toString());
        assertNotNull(paste.getCompoundDrawables()[0]);
        assertEquals("配色",((TextView)required(host,"配列与配色")).getText().toString());
        click(host,"粘贴本机文字");click(host,"剪贴板");
        click(host,"左 Ctrl");layout(host,320,640);
        assertNull(find(host,"粘贴本机文字"));assertNull(find(host,"剪贴板"));
        paste.performClick();manage.performClick();
        click(host,"取消已选修饰键");
        commands.allowed=false;dock.refreshPaste();
        assertFalse(paste.isEnabled());assertNull(find(host,"剪贴板"));
        paste.performClick();manage.performClick();
        assertEquals(List.of("local","manage"),commands.sent);
        click(host,"操作");layout(host,320,640);
        click(host,"远端粘贴");
        assertEquals(List.of("local","manage","CTRL+V"),commands.sent);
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
        assertTrue(required(keyboard,"数字与菜单").getWidth()>=80);
        layout(keyboard,390,220);
        assertEquals("配列与配色",palette.getText().toString());
        assertTrue(palette.getCompoundDrawablePadding()>0);
        layout(keyboard,320,220);
        assertEquals("配色",palette.getText().toString());
        assertEquals("配列与配色",palette.getContentDescription().toString());
        keyboard.close();
    }

    @Test public void pageButtonNamesTheDestinationAndCompactBoardUsesFiveRows() {
        Activity activity=Robolectric.buildActivity(Activity.class).get();
        DesktopKeyboard keyboard=new DesktopKeyboard(activity,keys->fail("unexpected input"));
        for(int size:new int[]{72,86,104}) {
            HandyUi.preferences(activity).edit().putInt(KeyboardOptions.SIZE,size).apply();
            keyboard.open(false,true);layout(keyboard,320,260);
            assertEquals(size==72?272:316,keyboard.heightIn(768));
            assertEquals(88,keyboard.heightIn(154));
            if(size==104) {
                assertNotNull(required(keyboard,"104 键"));
                assertNull(find(keyboard,"数字与菜单"));
                assertNull(find(keyboard,"主键盘"));
            } else {
                click(keyboard,size==72?"功能与数字":"数字与菜单");
                layout(keyboard,320,260);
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
            click(page,"手输");
            TextView hideEntry=(TextView)required(page,"收起键盘");
            assertEquals("",hideEntry.getText().toString());assertNotNull(hideEntry.getCompoundDrawables()[0]);
            click(page,"收起键盘");
            click(page,"切换到右侧");click(page,"右 Ctrl");click(page,"字母");click(page,"S");
            assertTrue(required(page,"右 Ctrl").isSelected());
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
}
