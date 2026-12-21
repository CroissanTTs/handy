package com.limelight.control;

import android.app.Activity;
import android.app.Application;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.view.View;
import android.view.ViewGroup;
import android.widget.EditText;
import android.widget.TextView;
import java.io.File;
import java.io.FileOutputStream;
import java.util.function.BiConsumer;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;
import static org.junit.Assert.*;

/** Simulated UI, no system clipboard, remote desktop or local user content. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk=34,application=Application.class,qualifiers="sw390dp-w390dp-h844dp-port-mdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class DesktopClipboardEditorTest {
    private static final class Memory implements DesktopClipboardEditor.Host {
        boolean active=true;
        String local="原文",write;
        int count,reads,copies,cancels,styles;
        BiConsumer<Boolean,String> reply;
        public boolean current(){return active;}
        public String readLocal(){reads++;return local;}
        public boolean copyLocal(String value){copies++;local=value;return true;}
        public void request(String text,int style,BiConsumer<Boolean,String> done){
            count++;write=text;styles=style;reply=done;
        }
        public void cancel(){cancels++;}
        public void close(){active=false;}
    }
    private final Memory memory=new Memory();
    private DesktopClipboardEditor panel;
    private EditText editor;
    private View find(View view,String title) {
        if(view.getVisibility()!=View.VISIBLE)return null;
        if(title.contentEquals(String.valueOf(view.getContentDescription()))||
                view instanceof TextView label&&title.contentEquals(label.getText()))return view;
        if(view instanceof ViewGroup group)for(int i=0;i<group.getChildCount();i++){
            View found=find(group.getChildAt(i),title);
            if(found!=null)return found;
        }
        return null;
    }
    private View get(String title) {View v=find(panel,title);assertNotNull(title,v);return v;}
    private void click(String title) {View v=get(title);assertTrue(title,v.isEnabled()&&v.performClick());}
    private void open(boolean read,boolean style) {
        Activity activity=Robolectric.buildActivity(Activity.class).get();
        String theme=activity.getResources().getConfiguration().screenWidthDp>=768?"light":"dark";
        com.limelight.ui.HandyUi.preferences(activity).edit().putString("theme",theme).apply();
        panel=new DesktopClipboardEditor(activity,read,style,memory);
        editor=(EditText)get("剪贴板文字草稿");
        assertFalse(editor.isSaveEnabled());
        assertEquals(0,memory.count+memory.copies+memory.reads);
        assertFalse(get("写入远端剪贴板").isEnabled());
    }
    private void render(int width,int height,String name) throws Exception {
        for(int i=0;i<2;i++) {
            panel.measure(View.MeasureSpec.makeMeasureSpec(width,View.MeasureSpec.EXACTLY),
                    View.MeasureSpec.makeMeasureSpec(height,View.MeasureSpec.AT_MOST));
            panel.layout(0,0,width,panel.getMeasuredHeight());
        }
        for(String title:new String[]{"关闭剪贴板","粘贴本机文字","读远端文字","粗体","斜体","下划线","写入远端剪贴板","复制纯文字到本机"}){
            if(name.equals("write-only")&&("粗体".equals(title)||"斜体".equals(title)||"下划线".equals(title))) {
                assertNull(find(panel,title));continue;
            }
            View b=get(title);
            assertTrue(title,b.getWidth()>=44&&b.getHeight()>=44);
            if(b instanceof TextView t&&t.getText().length()>0)assertEquals(title,0,t.getLayout().getEllipsisCount(0));
        }
        MobileActionChecks.verify(panel,name);
        String location=System.getProperty("handyTabletFrames");
        if(location==null)return;
        File folder=new File(location);if(!folder.isDirectory())assertTrue(folder.mkdirs());
        Bitmap bitmap=Bitmap.createBitmap(width,panel.getHeight(),Bitmap.Config.ARGB_8888);
        bitmap.eraseColor(com.limelight.ui.HandyUi.of(panel.getContext()).menu);
        panel.draw(new Canvas(bitmap));
        try(FileOutputStream out=new FileOutputStream(new File(folder,"clipboard-"+name+".png"))){
            assertTrue(bitmap.compress(Bitmap.CompressFormat.PNG,100,out));
        } finally {bitmap.recycle();}
    }
    @Test public void readsRequireAConfirmedReplacementAndDoNotChangeTheLocalClipboard() throws Exception {
        open(true,true);
        click("粘贴本机文字");assertEquals(1,memory.reads);
        click("读远端文字");get("用远端剪贴板文字替换草稿？");
        click("保留草稿");assertEquals(0,memory.count);
        click("读远端文字");click("读取并替换");
        assertEquals(1,memory.count);assertNull(memory.write);
        assertFalse(get("写入远端剪贴板").isEnabled());
        memory.reply.accept(true,"示例文字\nHello");
        memory.reply.accept(true,"重复");
        assertEquals("示例文字\nHello",editor.getText().toString());
        assertEquals(0,memory.copies);
        click("粗体");click("下划线");
        render(358,704,"phone");
        click("写入远端剪贴板");
        assertEquals(5,memory.styles);assertEquals("示例文字\nHello",memory.write);
        memory.reply.accept(true,"已写入远端剪贴板");
        assertEquals("原文",memory.local);
        click("复制纯文字到本机");
        assertEquals(1,memory.copies);assertEquals("示例文字\nHello",memory.local);
        panel.dispose();
        assertEquals(0,editor.length());
    }
    @Test @Config(qualifiers="sw768dp-w1024dp-h768dp-land-notnight-mdpi")
    public void styleSelectionAndDistinctTextCommandsInTabletLandscape() throws Exception {
        open(true,true);
        editor.setText("含空格的中英文  Test");
        click("斜体");
        assertTrue(get("斜体").isSelected());
        render(540,690,"tablet");
        render(278,215,"small");
    }
    @Test public void anOlderPeerCannotTriggerAFileReadOrAStyledWrite() throws Exception {
        open(false,false);
        assertFalse(get("读远端文字").isEnabled());
        get("对方未提供纯文字读取。仍可编辑草稿并写入远端剪贴板。");
        assertNull(find(panel,"每次只交换一次。读取远端会替换下方草稿，不会自动改写本机剪贴板。"));
        editor.setText("可正常写入的草稿");
        assertTrue(get("写入远端剪贴板").isEnabled());
        assertTrue(get("粘贴本机文字").isEnabled());
        render(390,640,"write-only");
        assertNull(find(panel,"粗体"));
        editor.setText("中".repeat(5462));
        assertFalse(get("写入远端剪贴板").isEnabled());
        editor.setText("🙂".repeat(4096));
        assertTrue(get("写入远端剪贴板").isEnabled());
        editor.setText("a\0b");assertFalse(get("写入远端剪贴板").isEnabled());
        assertEquals(0,memory.count);
    }
    @Test public void noDelayedResultSurvivesCancelLossOfFocusSwitchOrDisposal() {
        open(true,true);
        click("读远端文字");
        var previous=memory.reply;
        click("取消");click("读远端文字");
        previous.accept(true,"迟到");assertEquals(0,editor.length());
        panel.onWindowFocusChanged(false);
        memory.reply.accept(true,"后台");assertEquals(2,memory.cancels);
        assertEquals(0,editor.length());
        click("读远端文字");memory.active=false;memory.reply.accept(true,"旧电脑");
        assertEquals(0,editor.length());panel.dispose();
        assertEquals(3,memory.cancels);assertEquals(0,memory.copies+memory.reads);
    }
}
