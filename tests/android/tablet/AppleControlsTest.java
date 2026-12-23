package com.limelight.control;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Application;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.ClipDescription;
import android.widget.EditText;
import android.widget.Button;
import java.util.ArrayList;
import java.util.List;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.os.SystemClock;
import android.provider.Settings;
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

import java.lang.reflect.Field;
import java.io.File;
import java.io.FileOutputStream;
import java.util.concurrent.TimeUnit;

import static org.junit.Assert.*;

/** Detached synthetic views. No transport is started and no real desktop, IME or clipboard is used. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk=34,application=Application.class,qualifiers="sw390dp-w390dp-h844dp-port-mdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class AppleControlsTest {
    private static void layout(View root,int w,int h) {
        for(int i=0;i<4;i++) {
            root.forceLayout();
            root.measure(View.MeasureSpec.makeMeasureSpec(w,View.MeasureSpec.EXACTLY),
                    View.MeasureSpec.makeMeasureSpec(h,View.MeasureSpec.EXACTLY));
            root.layout(0,0,w,h);
        }
    }
    private static void render(View root,String name) throws Exception {
        MobileActionChecks.verify(root,name);
        String path=System.getProperty("handyTabletFrames");
        if(path==null)return;
        File dir=new File(path);
        assertTrue(dir.isDirectory()||dir.mkdirs());
        Bitmap frame=Bitmap.createBitmap(root.getWidth(),root.getHeight(),Bitmap.Config.ARGB_8888);
        try(FileOutputStream out=new FileOutputStream(new File(dir,"apple82-"+name+".png"))) {
            Canvas canvas=new Canvas(frame);
            canvas.drawColor(0xff415064);
            root.draw(canvas);
            assertTrue(frame.compress(Bitmap.CompressFormat.PNG,100,out));
        } finally {frame.recycle();}
    }
    private static View find(View root,String name) {
        if(root.getVisibility()!=View.VISIBLE)return null;
        if(name.contentEquals(root.getContentDescription()==null?"":root.getContentDescription())||
                root instanceof TextView t&&!"待确认文字".equals(name)&&name.contentEquals(t.getText()))return root;
        if(root instanceof ViewGroup group)for(int i=0;i<group.getChildCount();i++) {
            View v=find(group.getChildAt(i),name);
            if(v!=null)return v;
        }
        return null;
    }
    private static View button(View root,String name) {
        View result=find(root,name);assertNotNull(name,result);return result;
    }
    private static void tap(View root,String name) {
        View v=button(root,name);assertTrue(name,v.isEnabled());assertTrue(name,v.performClick());
    }
    private static void advance(long ms){ShadowLooper.idleMainLooper(ms,TimeUnit.MILLISECONDS);}
    @Test public void selectsOnlySupportedPhoneModesAndDefaultsSafely() {
        Activity phone=Robolectric.buildActivity(Activity.class).get();
        assertEquals("desktop",WorkspaceTools.primaryAction(phone));
        String[] actions={"desktop","view","controller","text"};
        String[] names={"连接桌面","连接 · 仅显示","连接 · 仅控制","连接 · 纯文字输入"};
        for(int i=0;i<4;i++){
            HandyUi.preferences(phone).edit().putInt("phone_work_mode",i).commit();
            assertEquals(actions[i],WorkspaceTools.primaryAction(phone));
            assertEquals(names[i],WorkspaceTools.primaryLabel(phone));
        }
        HandyUi.preferences(phone).edit().putInt("phone_work_mode",-1).commit();
        assertEquals("desktop",WorkspaceTools.primaryAction(phone));
        HandyUi.preferences(phone).edit().putInt("phone_work_mode",4).commit();
        assertEquals("desktop",WorkspaceTools.primaryAction(phone));
    }
    @Test @Config(qualifiers="sw768dp-w1024dp-h768dp-land-mdpi")
    public void tabletDoesNotImportPhoneMode(){
        Activity tablet=Robolectric.buildActivity(Activity.class).get();
        HandyUi.preferences(tablet).edit().putInt("phone_work_mode",3).commit();
        assertEquals("desktop",WorkspaceTools.primaryAction(tablet));
        assertEquals("连接桌面",WorkspaceTools.primaryLabel(tablet));
    }
    @Test public void trafficBelongsToTheBoundChannelEvenOnPartialRead() throws Exception {
        OfficeChannel desktop=new OfficeChannel(),files=new OfficeChannel();
        byte[] packet={0,0,0,3,'J','{','}'};
        byte[] source={0,0,0,3,'J','{','}',0,0};
        var sink=new java.io.ByteArrayOutputStream();
        desktop.bind(new java.io.ByteArrayInputStream(source),sink,ms->{});
        files.bind(new java.io.ByteArrayInputStream(packet),new java.io.ByteArrayOutputStream(),ms->{});
        assertEquals(0,desktop.receivedBytes());assertEquals(0,desktop.sentBytes());
        files.packets.readPacket(1000);
        files.write(new byte[]{'{','}'},Long.MAX_VALUE);
        assertEquals(0,desktop.receivedBytes());assertEquals(0,desktop.sentBytes());
        desktop.packets.readPacket(1000);
        desktop.write(new byte[]{'{','}'},Long.MAX_VALUE);
        assertEquals(packet.length,desktop.receivedBytes());
        assertEquals(sink.size(),desktop.sentBytes());
        assertArrayEquals(packet,sink.toByteArray());
        try {desktop.packets.readPacket(1000);fail("truncated header");}
        catch(java.io.EOFException expected){assertEquals(source.length,desktop.receivedBytes());}
    }
    @Test public void localScriptOnlyConvertsTheNewRecognitionAndStopsCountdown(){
        Activity page=Robolectric.buildActivity(Activity.class).get();
        SpeechUi ui=new SpeechUi(page);
        SpeechUi.Sheet sheet=ui.new Sheet();
        Button start=ui.button("开始录音",true,()->{});
        sheet.prepare(start);
        EditText draft=new EditText(page);
        sheet.input.addView(draft);
        sheet.actions(draft,new Button(page),new Button(page),new Button(page),new Button(page));
        String suggestion="未安装 Whisper 离线模型，可使用系统听写或键盘输入。";
        sheet.update(true,true,SpeechSession.Mode.WHISPER,false,false);
        assertNotNull(find(sheet,suggestion));
        assertFalse(start.isEnabled());assertEquals(.5f,start.getAlpha(),.001f);
        assertNull(find(sheet,"中文输出"));
        for(var mode:List.of(SpeechSession.Mode.LOCAL,SpeechSession.Mode.SYSTEM,SpeechSession.Mode.ONLINE,
                SpeechSession.Mode.LIVE)){
            sheet.update(true,true,mode,false,false);
            assertTrue(start.isEnabled());assertNull(find(sheet,"中文输出"));
            sheet.update(true,true,mode,true,false);
            assertNull(find(sheet,suggestion));assertNull(find(sheet,"中文输出"));
        }
        sheet.update(true,false,SpeechSession.Mode.WHISPER,true,false);
        assertFalse(start.isEnabled());
        sheet.update(true,true,SpeechSession.Mode.WHISPER,true,true);
        assertFalse(start.isEnabled());
        sheet.update(true,true,SpeechSession.Mode.WHISPER,true,false);
        assertTrue(start.isEnabled());assertEquals(1f,start.getAlpha(),.001f);
        assertEquals("漢語",sheet.convertLocalResult("漢語"));
        tap(sheet,"简体");assertEquals("汉语",sheet.convertLocalResult("漢語"));
        draft.setText("原稿 漢語");
        tap(sheet,"繁体");assertEquals("漢語",sheet.convertLocalResult("汉语"));
        assertEquals("原稿 漢語",draft.getText().toString());
        sheet.update(false,true,SpeechSession.Mode.WHISPER,true,false);
        assertFalse(button(sheet,"保留原字").isEnabled());
        sheet.startTimer();assertNotNull(find(sheet,"剩余 25 秒"));
        sheet.stopTimer();assertNull(find(sheet,"剩余 25 秒"));
    }
    private static RemoteInput recording(List<Integer> codes) {
        return new RemoteInput(){
            public void sendMouseMove(short x,short y){fail();}
            public void sendMouseButtonDown(byte button){fail();}
            public void sendMouseButtonUp(byte button){fail();}
            public void sendMouseScroll(byte clicks){fail();}
            public void sendMouseHighResScroll(short amount){fail();}
            public void sendMouseHighResHScroll(short amount){fail();}
            public void sendUtf8Text(String text){fail("No text expected");}
            public void sendKeyboardInput(short key,byte direction,byte mods,byte flags){codes.add(key&0x7fff);}
        };
    }
    @Test public void compatibilityTrayNeverHoldsAModifierAndUsesEachSideOnce() throws Exception {
        var owner=Robolectric.buildActivity(Activity.class).setup();
        Activity page=owner.get();
        FrameLayout root=new FrameLayout(page);page.setContentView(root);owner.windowFocusChanged(true);
        List<Integer> codes=new ArrayList<>();
        ControlPanel panel=new ControlPanel(page,root,recording(codes),active->{});
        try {
            panel.setReady(true);panel.setMacPeer(true);
            layout(root,390,844);tap(root,"展开快捷键和组合操作");tap(root,"按键");
            layout(root,390,844);
            tap(root,"右 Control");tap(root,"左 Shift");
            assertTrue(codes.isEmpty());
            render(root,"compat-chord");
            tap(root,"向左");
            assertEquals(List.of(163,160,37,37,160,163),codes);codes.clear();
            tap(root,"向右");
            assertEquals(List.of(39,39),codes);codes.clear();
            tap(root,"左 Cmd");tap(root,"清空");
            assertFalse(button(root,"单独发送修饰键").isEnabled());
            tap(root,"右 Option");tap(root,"单独发送修饰键");
            assertEquals(List.of(165,165),codes);codes.clear();
            tap(root,"右 Cmd");tap(root,"收起快捷键");tap(root,"展开快捷键和组合操作");
            tap(root,"按键");tap(root,"向左");assertEquals(List.of(37,37),codes);
        } finally {panel.close();owner.pause().stop().destroy();}
    }
    @Test public void textOnlyHasOneRowWithVoiceAndCollapseButNoDesktopShortcuts()throws Exception {
        OfficeActivity page=Robolectric.buildActivity(OfficeActivity.class).get();
        FrameLayout root=new FrameLayout(page);
        int[] voice={0};
        InputDock dock=new InputDock(page,root,new InputDock.Host(){
            public boolean textOnly(){return true;}
            public boolean active(){return true;}
            public boolean canMagnify(){return false;}
            public void typing(boolean yes){}
            public void reserve(int bottom,int end){}
            public void magnify(boolean on){fail();}
            public void text(String text){fail();}
            public void key(String key){fail();}
            public void batch(){fail();}
            public void voice(){voice[0]++;}
            public void keys(){fail();}
            public boolean hasPaste(){return false;}
            public boolean canPaste(){return false;}
            public void paste(){fail();}
            public void error(String message){fail(message);}
        });
        dock.setAvailable(true);
        for(int[] size:new int[][]{{390,844},{844,390},{768,1024},{1024,768}}) {
            layout(root,size[0],size[1]);dock.keyboard();layout(root,size[0],size[1]);
            View typing=button(root,"实时输入，拼音选词后发送");
            assertTrue(typing.isClickable());
            assertEquals(44,typing.getHeight());
            for(String name:List.of("语音输入","收起键盘")){
                View v=button(root,name);assertEquals(44,v.getWidth());assertEquals(44,v.getHeight());
            }
            for(String name:List.of("打开电脑键盘","快捷键设置","粘贴本机","单独发送修饰键"))
                assertNull(name,find(root,name));
            assertEquals(44,root.getChildAt(0).getHeight());
            render(root,"text-"+size[0]);
            tap(root,"收起键盘");assertFalse(dock.typing());
        }
        dock.keyboard();tap(root,"语音输入");assertEquals(1,voice[0]);assertFalse(dock.typing());
        dock.close();
    }
    @Test public void onlyNewForegroundMacTextSurvivesDebounceAndTargetChanges() {
        var owner=Robolectric.buildActivity(Activity.class).setup();
        Activity page=owner.get();
        ClipboardManager manager=page.getSystemService(ClipboardManager.class);
        List<String> sent=new ArrayList<>();
        boolean[] valid={true};
        DesktopCopySync sync=new DesktopCopySync(page,new DesktopCopySync.Target(){
            public boolean current(){return valid[0];}
            public void write(String value,long version,java.util.function.BooleanSupplier current){
                assertEquals(manager.getPrimaryClipDescription().getTimestamp(),version);
                assertTrue(version>0&&current.getAsBoolean());sent.add(value);
            }
        });
        HandyUi.preferences(page).edit().putBoolean("mac_clipboard_sync",true).commit();
        java.util.function.Consumer<String> copy=value->{
            advance(40);
            manager.setPrimaryClip(ClipData.newPlainText("test",value));advance(1);
        };
        try {
            copy.accept("old");sync.refresh();advance(300);
            assertTrue(sent.isEmpty());
            copy.accept("one");copy.accept("two\t  \n");
            advance(100);assertTrue(sent.isEmpty());advance(100);
            assertEquals(List.of("two\t  \n"),sent);
            copy.accept("superseded by desktop cut");
            sync.preferDesktop(manager.getPrimaryClipDescription().getTimestamp());
            advance(300);
            assertEquals(List.of("two\t  \n"),sent); // No stale mirror after the target copy.
            copy.accept("superseded by desktop cut");advance(300);
            assertEquals(List.of("two\t  \n","superseded by desktop cut"),sent);
            sent.clear();
            copy.accept("superseded");
            ClipData sensitive=ClipData.newPlainText("test","private");
            android.os.PersistableBundle flags=new android.os.PersistableBundle();
            flags.putBoolean(ClipDescription.EXTRA_IS_SENSITIVE,true);
            sensitive.getDescription().setExtras(flags);
            manager.setPrimaryClip(sensitive);advance(300);
            copy.accept("not paired");valid[0]=false;advance(300);sync.stop();
            valid[0]=true;sync.refresh();advance(300);
            copy.accept("background");sync.stop();advance(300);
            sync.refresh();copy.accept("disabled");
            HandyUi.preferences(page).edit().putBoolean("mac_clipboard_sync",false).commit();
            advance(300);
            assertTrue(sent.isEmpty());
        } finally {sync.stop();owner.pause().stop().destroy();}
    }
    @Test public void changingOperationClosesTheVoiceDraftAndNeverStartsCapture() throws Exception {
        var owner=Robolectric.buildActivity(Activity.class).setup();
        Activity page=owner.get();
        FrameLayout root=new FrameLayout(page);page.setContentView(root);owner.windowFocusChanged(true);
        ControlPanel panel=new ControlPanel(page,root,recording(new ArrayList<>()),editing->{});
        try {
            panel.setReady(true);
            var open=ControlPanel.class.getDeclaredMethod("voiceDialog",boolean.class);
            open.setAccessible(true);open.invoke(panel,false);advance(32);
            AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
            View window=dialog.getWindow().getDecorView();
            // A dialog has a separate ViewRoot in the headless window manager.
            Object info=org.robolectric.util.ReflectionHelpers.getField(window,"mAttachInfo");
            org.robolectric.util.ReflectionHelpers.setField(info,"mHasWindowFocus",true);
            window.dispatchWindowFocusChanged(true);
            assertNull(find(window,"剪贴板"));
            EditText draft=(EditText)button(window,"待确认文字");
            assertFalse(button(window,"确认发送").isEnabled());
            draft.setText("核对后再发送");
            assertTrue(button(window,"确认发送").isEnabled());
            tap(window,"清空");assertEquals(0,draft.length());
            draft.setText("准备分享本周的进展。");
            assertTrue(draft.getMinHeight()>=120||draft.getLayoutParams().height>=120);
            render(window,"voice");
            tap(window,"组合");advance(32);
            assertEquals(0,draft.length());assertNull(find(window,"开始录音"));
            assertNotNull(find(window,"执行"));
            render(window,"combo");
            tap(window,"语音");advance(32);
            assertEquals(0,((EditText)button(window,"待确认文字")).length());
            tap(window,"关闭操作面板");
            assertFalse(dialog.isShowing());
        } finally {panel.close();owner.pause().stop().destroy();}
    }
    @Test @Config(qualifiers="sw820dp-w1180dp-h820dp-land-mdpi")
    public void busyPromptOnTabletUsesTheCurrentTwoActionCard() throws Exception {
        var controller=Robolectric.buildActivity(Activity.class).setup();
        Activity a=controller.get();
        HandyUi.preferences(a).edit().putString("theme","dark").commit();
        AlertDialog dialog=DesktopAlerts.show(a,"设备使用中","另一台设备正在控制「工作室主机」。继续将断开它的桌面连接。",
                ()->fail("no action"),"断开并连接",()->fail("no takeover"));
        try {
            advance(320);
            int width=dialog.getWindow().getAttributes().width;
            assertEquals(396,width);
            View card=((ViewGroup)dialog.getWindow().findViewById(android.R.id.content)).getChildAt(0);
            card.measure(View.MeasureSpec.makeMeasureSpec(width,View.MeasureSpec.EXACTLY),
                    View.MeasureSpec.makeMeasureSpec(820,View.MeasureSpec.AT_MOST));
            layout(card,width,card.getMeasuredHeight());
            assertEquals(dialog.getButton(-2).getWidth(),dialog.getButton(-1).getWidth(),1f);
            assertEquals("返回",dialog.getButton(-2).getText().toString());
            assertEquals("断开并连接",dialog.getButton(-1).getText().toString());
            render(card,"busy-tablet");
            String folder=System.getProperty("handyTabletFrames");
            if(folder==null)return;
            Bitmap image=Bitmap.createBitmap(1180,820,Bitmap.Config.ARGB_8888);
            try(FileOutputStream output=new FileOutputStream(new File(folder,"apple82-compare-busy.png"))){
                Canvas c=new Canvas(image);
                c.drawColor(0xff415064);
                c.drawColor(0x66000000);
                c.translate((1180-width)/2f,(820-card.getHeight())/2f);
                card.draw(c);
                assertTrue(image.compress(Bitmap.CompressFormat.PNG,100,output));
            } finally {image.recycle();}
        } finally {
            dialog.dismiss();
            controller.pause().stop().destroy();
        }
    }
    @Test public void alertsUseOneSafeExitAndNeverDoubleSubmit()throws Exception {
        var controller=Robolectric.buildActivity(Activity.class).setup();
        Activity page=controller.get();
        int[] action={0,0};
        Settings.Global.putFloat(page.getContentResolver(),Settings.Global.ANIMATOR_DURATION_SCALE,0f);
        try {
            for(String theme:new String[]{"light","dark"}) {
                HandyUi.preferences(page).edit().putString("theme",theme).commit();
                for(boolean busy:new boolean[]{false,true}) {
                    String title=busy?"设备使用中":"连接中断";
                    String reason=busy?"「客厅平板」正在控制「书房电脑」。继续将断开它的桌面连接。":"与「书房电脑」的连接已断开，请检查网络后重新连接。";
                    AlertDialog dialog=DesktopAlerts.show(page,title,reason,
                            ()->action[0]++,busy?"断开并连接":"重新连接",()->action[1]++);
                    ShadowLooper.idleMainLooper(16,TimeUnit.MILLISECONDS);
                    View back=dialog.getButton(-2),go=dialog.getButton(-1);
                    assertTrue(back.hasFocus());
                    assertEquals(.4f,dialog.getWindow().getAttributes().dimAmount,.01f);
                    assertEquals(362,dialog.getWindow().getAttributes().width);
                    ScrollView scroll=(ScrollView) ((ViewGroup)dialog.getWindow().findViewById(android.R.id.content)).getChildAt(0);
                    scroll.measure(View.MeasureSpec.makeMeasureSpec(362,View.MeasureSpec.EXACTLY),View.MeasureSpec.makeMeasureSpec(440,View.MeasureSpec.AT_MOST));
                    layout(scroll,362,scroll.getMeasuredHeight());
                    assertTrue(scroll.getHeight()>=208);
                    assertTrue(back.getHeight()>=46&&go.getHeight()>=46);
                    render(scroll,(busy?"occupied-":"interrupted-")+theme);
                    if(busy)dialog.cancel();else go.performClick();
                    ShadowLooper.idleMainLooper(16,TimeUnit.MILLISECONDS);
                    go.performClick();
                    assertFalse(dialog.isShowing());
                }
            }
            assertArrayEquals(new int[]{2,2},action);
            AlertDialog denied=DesktopAlerts.show(page,"设备使用中","另一台设备在审批中",()->action[0]++,null,null);
            assertEquals(View.GONE,denied.getButton(-1).getVisibility());
            denied.getButton(-1).performClick();
            assertTrue(denied.isShowing());
            denied.dismiss();
            assertArrayEquals(new int[]{2,2},action);
        } finally {
            Settings.Global.putFloat(page.getContentResolver(),Settings.Global.ANIMATOR_DURATION_SCALE,1f);
            controller.pause().stop().destroy();
        }
    }
    @Test @Config(qualifiers="sw390dp-w390dp-h844dp-port-night-mdpi")
    public void followsSystemByDefaultAndPreservesExplicitChoice(){
        Activity page=Robolectric.buildActivity(Activity.class).get();
        HandyUi.preferences(page).edit().remove("theme").commit();
        assertTrue(HandyUi.isDark(page));
        HandyUi.preferences(page).edit().putString("theme","light").commit();
        assertFalse(HandyUi.isDark(page));
    }
    @Test public void brightDeviceDefaultsToIvory(){
        Activity page=Robolectric.buildActivity(Activity.class).get();
        HandyUi.preferences(page).edit().remove("theme").commit();
        assertFalse(HandyUi.isDark(page));
        HandyUi.preferences(page).edit().putString("theme","dark").commit();
        assertTrue(HandyUi.of(page).dark);
    }
}
