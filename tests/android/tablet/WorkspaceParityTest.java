package com.limelight.control;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Application;
import android.content.Context;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.drawable.BitmapDrawable;
import android.view.ContextThemeWrapper;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.TextView;

import com.limelight.nvstream.http.ComputerDetails;
import com.limelight.nvstream.http.PairingManager;
import com.limelight.ui.HandyUi;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;
import org.robolectric.annotation.LooperMode;
import org.robolectric.shadows.ShadowAlertDialog;
import org.robolectric.shadows.ShadowLooper;

import java.io.File;
import java.io.FileOutputStream;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.TimeUnit;

import static org.junit.Assert.*;

/** Detached synthetic fixtures only. No discovery service, network transport, camera or document provider. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk=34,application=Application.class,qualifiers="sw390dp-w390dp-h844dp-port-mdpi",
        instrumentedPackages="com.limelight.nvstream.jni",shadows=LauncherIconUiTest.NoNativeAudio.class)
@LooperMode(LooperMode.Mode.PAUSED)
public class WorkspaceParityTest {
    private Context context(int width,int height,float scale) {
        Context app=RuntimeEnvironment.getApplication();
        Configuration config=new Configuration(app.getResources().getConfiguration());
        config.screenWidthDp=width;config.screenHeightDp=height;
        config.smallestScreenWidthDp=Math.min(width,height);
        config.densityDpi=160;config.fontScale=scale;
        config.orientation=width>height?Configuration.ORIENTATION_LANDSCAPE:Configuration.ORIENTATION_PORTRAIT;
        return new ContextThemeWrapper(app.createConfigurationContext(config),android.R.style.Theme_Material_NoActionBar);
    }
    private ComputerDetails computer(int index) {
        ComputerDetails device=new ComputerDetails();
        device.name=index==1?"工作电脑":"随身笔记本";
        device.uuid="test-"+index;
        device.state=ComputerDetails.State.ONLINE;
        device.serverCert=new TabletUiTest.Token(index);
        device.pairState=PairingManager.PairState.PAIRED;
        device.localAddress=device.activeAddress=new ComputerDetails.AddressTuple("192.0.2."+index,47989);
        return device;
    }
    private static void layout(View view,int width,int height) {
        for (int i=0;i<3;i++) {
            view.forceLayout();
            view.measure(View.MeasureSpec.makeMeasureSpec(width,View.MeasureSpec.EXACTLY),
                    View.MeasureSpec.makeMeasureSpec(height,View.MeasureSpec.EXACTLY));
            view.layout(0,0,width,height);
        }
    }
    private static View find(View view,String label) {
        if (view.getVisibility()!=View.VISIBLE) return null;
        if (label.equals(String.valueOf(view.getContentDescription()))
                || view instanceof TextView text && label.contentEquals(text.getText())) return view;
        if (view instanceof ViewGroup group) for (int n=0;n<group.getChildCount();n++) {
            View child=find(group.getChildAt(n),label);
            if (child!=null) return child;
        }
        return null;
    }
    private static View required(View view,String label) {
        View found=find(view,label);
        assertNotNull(label,found);
        return found;
    }
    private static View button(View view,String label) {
        View target=required(view,label);
        while (!target.isClickable() && target.getParent() instanceof View parent) target=parent;
        assertTrue(label,target.isClickable());
        return target;
    }
    private static void click(View view,String label) {
        View target=button(view,label);
        assertTrue(label,target.isEnabled() && target.performClick());
    }
    private static View dialog() {
        ShadowLooper.idleMainLooper();
        AlertDialog current=ShadowAlertDialog.getLatestAlertDialog();
        assertNotNull(current);
        assertTrue(current.isShowing());
        return current.getWindow().getDecorView();
    }

    private static ImageView artwork(View view,String asset) {
        if (view instanceof ImageView image && asset.equals(image.getTag())) return image;
        if (view instanceof ViewGroup group) for (int i=0;i<group.getChildCount();i++) {
            ImageView match=artwork(group.getChildAt(i),asset);
            if (match!=null) return match;
        }
        return null;
    }

    private static void verifyImage(View root,String kind,boolean detail) {
        String path="assets/devices/"+(detail?"png/":"small/")+kind+".png";
        ImageView image=artwork(root,path);
        assertNotNull(path,image);
        assertTrue(path,image.getDrawable() instanceof BitmapDrawable);
        Bitmap decoded=((BitmapDrawable)image.getDrawable()).getBitmap();
        assertEquals(path,detail?840:144,decoded.getWidth());
        assertEquals(path,detail?492:84,decoded.getHeight());
    }

    private static void render(View view,String name)throws Exception {
        String path=System.getProperty("handyTabletFrames");
        if (path==null) return;
        assertFalse(view.isAttachedToWindow());
        File dir=new File(path);
        if (!dir.isDirectory()) assertTrue(dir.mkdirs());
        Bitmap bitmap=Bitmap.createBitmap(view.getWidth(),view.getHeight(),Bitmap.Config.ARGB_8888);
        try (FileOutputStream output=new FileOutputStream(new File(dir,"workspace-"+name+".png"))) {
            view.draw(new Canvas(bitmap));
            assertTrue(bitmap.compress(Bitmap.CompressFormat.PNG,100,output));
        } finally {bitmap.recycle();}
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void rememberedModelsFollowThePairingAndFullArtworkReplacesThePreview()throws Exception {
        Field queue=HandyDevices.class.getDeclaredField("ART");
        queue.setAccessible(true);
        ExecutorService artwork=(ExecutorService)queue.get(null);
        String[] names={"工作室主机","MacBook Pro","随身笔记本","iMac"};
        String[] kinds={"tower","pro","laptop","imac"};
        for (int[] size:new int[][]{{390,844},{390,844,1},{667,320},{844,390},{810,1080},{1080,810}}) {
            int w=size[0],h=size[1];
            String mode=w==810||w==667||size.length>2?"light":"dark";
            String device=w==390?"phone":w==810?"pad":w<1000?"wide-"+w:"landscape";
            Context app=context(w,h,1);
            HandyUi.preferences(app).edit().putString("theme",mode).remove("selection").remove("preferredComputer").apply();
            List<ComputerDetails> sample=new ArrayList<>();
            for (int i=0;i<kinds.length;i++) {
                ComputerDetails pc=computer(i+1);
                pc.name=names[i];
                HandyDevices.remember(app,pc.serverCert,kinds[i]);
                sample.add(pc);
            }
            HandyWorkspace home=new HandyWorkspace(app,(action,pc,anchor)->fail("unexpected "+action));
            home.searching(false);
            home.submit(sample);
            layout(home,w,h);
            for (String kind:kinds) verifyImage(home,kind,false);
            TextView count=(TextView)required(home,"筛选设备，全部设备  4");
            assertTrue(count.getWidth()>=44 && count.getWidth()<150 && count.getHeight()>=44);
            assertNotNull(count.getCompoundDrawablesRelative()[2]);
            if (w<h) render(home,device+"-list-"+mode);
            click(home,"选择 MacBook Pro，状态未知");
            layout(home,w,h);
            // Real UI posts the full-size decode asynchronously. Synchronize the detached capture only.
            artwork.submit(()->{}).get(10,TimeUnit.SECONDS);
            ShadowLooper.idleMainLooper();
            layout(home,w,h);
            verifyImage(home,"pro",true);
            render(home,device+"-detail-"+mode);
            click(home,"设备选项");
            layout(home,w,h);
            render(home,device+"-options-"+mode);
            assertTrue(home.backToDevices());
            if (w<h) assertTrue(home.backToDevices());
            click(home,"设置");
            layout(home,w,h);
            required(home,"语音识别");
            required(home,"快捷键设置");
            render(home,device+"-settings-"+mode);
            click(home,"文件传输");
            layout(home,w,h);
            required(home,"浏览 MacBook Pro 的文件");
            render(home,device+"-files-"+mode);
        }
    }

    @Test public void widthThresholdsFollowTheWindowNotTheDeviceClass() {
        assertTrue(HandyWorkspace.singleColumn(768,1024,1));
        assertTrue(HandyWorkspace.singleColumn(735,520,1));
        assertFalse(HandyWorkspace.singleColumn(736,520,1));
        assertTrue(HandyWorkspace.singleColumn(599,300,1));
        assertFalse(HandyWorkspace.singleColumn(600,260,1));
        assertFalse(HandyWorkspace.singleColumn(640,439,1));
        assertTrue(HandyWorkspace.singleColumn(640,440,1));
        assertTrue(HandyWorkspace.singleColumn(1024,768,1.55f));
        assertEquals(270,HandyWorkspace.directoryWidth(640));
        assertEquals(297,HandyWorkspace.directoryWidth(1024));
        assertEquals(356,HandyWorkspace.directoryWidth(1440));
        assertEquals(4,HandyWorkspace.optionColumns(452,false));
        assertEquals(3,HandyWorkspace.optionColumns(342,false));
        assertEquals(2,HandyWorkspace.optionColumns(320,false));
        assertEquals(1,HandyWorkspace.optionColumns(320,true));
    }

    @Test public void bothThemesUseOneDeviceAndPreventImplicitOrStaleConnections() {
        for (int[] size:new int[][]{{320,640},{390,844},{640,320},{844,390},{768,1024},{1024,768}}) {
            int w=size[0],h=size[1];
            for (String theme:List.of("light","dark")) {
                Context app=context(w,h,1);
                HandyUi.preferences(app).edit().putString("theme",theme).remove("selection").remove("preferredComputer").apply();
                List<String> sent=new ArrayList<>();
                HandyWorkspace home=new HandyWorkspace(app,(action,pc,anchor)->sent.add(action+"/"+pc.uuid));
                home.submit(List.of(computer(1),computer(2)));
                layout(home,w,h);
                assertTrue(button(home,"添加电脑").getHeight()>=48);
                assertTrue(button(home,"设置").getHeight()>=44);
                assertTrue(button(home,"选择 工作电脑，状态未知").getHeight()>=72);
                click(home,"选择 工作电脑，状态未知");
                layout(home,w,h);
                assertTrue(sent.isEmpty());
                View stale=button(home,"浏览 工作电脑 的文件");
                assertTrue(stale.getHeight()>=52);
                assertTrue(button(home,"连接桌面").getHeight()>=56);
                click(home,"连接桌面");
                click(home,"鼠标与键盘");
                click(home,"浏览 工作电脑 的文件");
                assertEquals(List.of("desktop/test-1","controller/test-1","files/test-1"),sent);
                click(home,"设备选项");
                layout(home,w,h);
                for (String label:List.of("画面","修改名称","本机备注","共享发现","连接方式","移除配对","独立鼠标","仅显示"))
                    assertTrue(label,button(home,label).getHeight()>=44);
                assertTrue(home.backToDevices());
                if (HandyWorkspace.singleColumn(w,h,1)) assertTrue(home.backToDevices());
                layout(home,w,h);
                click(home,"选择 随身笔记本，状态未知");
                assertTrue(stale.performClick());
                assertEquals(3,sent.size());
                click(home,"浏览 随身笔记本 的文件");
                assertEquals("files/test-2",sent.get(3));
            }
        }
    }

    @Test public void searchPinAndSecondaryEditorsDoNotConnectOrLoseTheSearch() {
        Context app=context(390,844,1);
        List<String> sent=new ArrayList<>();
        HandyWorkspace home=new HandyWorkspace(app,(action,pc,anchor)->sent.add(action));
        home.submit(List.of(computer(1),computer(2)));
        layout(home,390,844);
        EditText search=(EditText)required(home,"搜索名称、代号、地址或机型");
        search.setText("192.0.2.2");
        assertNull(find(home,"选择 工作电脑，状态未知"));
        click(home,"选择 随身笔记本，状态未知");
        click(home,"固定这台电脑");
        assertNotNull(find(home,"取消固定"));
        assertTrue(home.backToDevices());
        assertNotNull(find(home,"选择 随身笔记本，状态未知，已固定"));
        click(home,"设置");
        for (String editor:List.of("快捷键设置","快捷操作")) {
            click(home,editor);
            assertNotNull(find(home,editor));
            assertTrue(home.backToDevices());
            assertNotNull(find(home,"本机与连接"));
        }
        click(home,"完成");
        assertEquals("192.0.2.2",((EditText)required(home,"搜索名称、代号、地址或机型")).getText().toString());
        click(home,"清除搜索");
        assertNotNull(find(home,"选择 工作电脑，状态未知"));
        assertTrue(sent.isEmpty());
        click(home,"停止搜索");
        home.searching(false);
        click(home,"刷新设备状态并搜索局域网");
        assertEquals(List.of("stopSearch","refresh"),sent);
    }

    @Test public void inviteNeedsCompleteFingerprintAndExplicitReviewBeforeAnyDispatch() {
        String prefix="lanremote://add?host=192.0.2.9&port=47989";
        String fingerprint="a".repeat(64);
        for (String value:List.of(prefix,prefix+"&fp=a",prefix+"&fp="+fingerprint+"&host=other",
                prefix+"&fp="+fingerprint+"#not-allowed","https://example.invalid")) {
            assertThrows(IllegalArgumentException.class,()->HandyWorkspace.checkedInvitation(value));
        }
        var controller=Robolectric.buildActivity(Activity.class).setup();
        try {
            List<HostAddress> sent=new ArrayList<>();
            HandyWorkspace home=new HandyWorkspace(controller.get(),(action,pc,anchor)->fail(action),false,sent::add);
            click(home,"添加电脑");
            click(dialog(),"使用邀请链接");
            View content=dialog();
            EditText input=(EditText)required(content,"粘贴 Handy 二维码中的链接");
            input.setText(prefix+"&fp="+fingerprint);
            click(content,"核对链接");
            assertTrue(sent.isEmpty());
            assertEquals("",input.getText().toString());
            assertNotNull(find(content,"192.0.2.9:47989"));
            View send=button(content,"使用此地址");
            send.performClick();send.performClick();
            assertEquals(1,sent.size());
            assertEquals(fingerprint,sent.get(0).fingerprint);
            assertEquals("192.0.2.9:47989",sent.get(0).authority());
        } finally {controller.pause().stop().destroy();}
    }

    @Test public void fileRailAndScrollingRespectSplitWindowsAndAccessibility() {
        assertEquals(0,new FileTransferActivity.Layout(735,800,1).railWidth);
        assertEquals(0,new FileTransferActivity.Layout(844,390,1).railWidth);
        assertEquals(168,new FileTransferActivity.Layout(736,520,1).railWidth);
        assertEquals(180,new FileTransferActivity.Layout(820,1180,1).railWidth);
        assertEquals(192,new FileTransferActivity.Layout(1024,768,1).railWidth);
        assertEquals(0,new FileTransferActivity.Layout(1024,768,1.6f).railWidth);
        assertTrue(new FileTransferActivity.Layout(844,390,1).shortWindow);
        assertTrue(new FileTransferActivity.Layout(1024,768,1.6f).shortWindow);
        assertFalse(new FileTransferActivity.Layout(390,844,1).shortWindow);
    }

    private static Field fileField(String name)throws Exception {
        Field field=FileTransferActivity.class.getDeclaredField(name);
        field.setAccessible(true);
        return field;
    }
    private static Object fileCall(FileTransferActivity activity,String method,Class<?>[] types,Object... args)throws Exception {
        Method call=FileTransferActivity.class.getDeclaredMethod(method,types);
        call.setAccessible(true);
        return call.invoke(activity,args);
    }

    @Test public void unavailableUploadLabelsDoNotBlockReviewOrSendAnythingOnCancel()throws Exception {
        FileTransferActivity files=Robolectric.buildActivity(FileTransferActivity.class).get();
        fileField("computer").set(files,"文件测试");
        fileField("host").set(files,"192.0.2.83");
        fileCall(files,"buildUi",new Class<?>[]{});
        FileTransfer.Location destination=new FileTransfer.Location("fixture","上传测试",true,List.of());
        fileField("folder").set(files,destination);
        fileField("writable").setBoolean(files,true);
        // URI validation fails before any document provider is contacted.
        ArrayList<android.net.Uri> chosen=new ArrayList<>(List.of(android.net.Uri.EMPTY));
        fileField("uploads").set(files,chosen);
        fileCall(files,"confirmUpload",new Class<?>[]{});
        View review=dialog();
        TextView summary=review.findViewById(android.R.id.message);
        assertTrue(summary.getText().toString().contains(destination.breadcrumb()));
        assertTrue(summary.getText().toString().contains("已选 1 个本机文件"));
        assertTrue(button(review,"确认上传").isEnabled());
        assertSame(chosen,fileField("uploads").get(files));
        click(review,"取消上传");
        ShadowLooper.idleMainLooper();
        assertNull(fileField("uploadReview").get(files));
        assertNull(fileField("uploads").get(files));
        assertNull(fileField("active").get(files));
        assertEquals(0,fileField("picking").getInt(files));
    }

    private static void fileLayout(ViewGroup root,int width,int height) throws Exception {
        View screen=root.getChildAt(0);
        // Detached views don't drain the View.post queue. Run the same
        // follow-up layout as FileTransferActivity's size change listener.
        layout(root,width,height);
        screen.requestLayout();
        ShadowLooper.idleMainLooper();
        layout(root,width,height);
        View select=required(root,"多选");
        assertTrue("missing header in "+width+"x"+height,select.getWidth()>0&&select.getHeight()>=44);
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void singleAndMultipleFileReviewsKeepTheirOwnFolderAndNeverOpenAPickerOnCancel()throws Exception {
        // Deliberately do not call create()/start()/resume(). The real lifecycle loads a paired host.
        FileTransferActivity files=Robolectric.buildActivity(FileTransferActivity.class).get();
        fileField("computer").set(files,"文件测试");
        fileField("host").set(files,"192.0.2.83");
        fileCall(files,"buildUi",new Class<?>[]{});
        FileTransfer.Location folder=new FileTransfer.Location("fixture","授权目录",false,List.of());
        FileTransfer.Page roots=new FileTransfer.Page();
        roots.files.add(new FileTransfer.Entry("授权目录",0,true,folder));
        FileTransfer.Page page=new FileTransfer.Page();
        page.files.add(new FileTransfer.Entry("文档",0,true,null));
        page.files.add(new FileTransfer.Entry("甲.txt",15));
        page.files.add(new FileTransfer.Entry("乙.txt",32));
        fileField("folder").set(files,folder);
        fileField("roots").set(files,roots);
        fileField("page").set(files,page);
        fileCall(files,"busy",new Class<?>[]{boolean.class},false);
        ViewGroup root=files.findViewById(android.R.id.content);
        fileLayout(root,390,844);
        assertFalse(((Button)fileField("upload").get(files)).isEnabled());
        assertNotNull(find(root,"只读"));
        render(root,"files-phone");
        fileLayout(root,1024,768);
        render(root,"files-tablet");
        fileLayout(root,844,390);
        render(root,"files-landscape");
        fileLayout(root,390,844);
        FileBrowser.Selection selected=(FileBrowser.Selection)fileField("selected").get(files);
        fileCall(files,"open",new Class<?>[]{FileTransfer.Entry.class},page.files.get(1));
        View single=dialog();
        assertNotNull(find(single,"甲.txt"));
        assertEquals(1,selected.size());
        click(single,"取消");
        ShadowLooper.idleMainLooper();
        assertEquals(0,fileField("picking").getInt(files));
        click(root,"取消多选");
        assertEquals(0,selected.size());
        click(root,"多选");
        click(root,"本页全选");
        assertEquals(2,selected.size());
        root.getChildAt(0).requestLayout();
        layout(root,390,844);
        assertTrue(required(root,"下载 (2)").getWidth()>0);
        render(root,"files-selection");
        click(root,"下载 (2)");
        View review=dialog();
        click(review,"从清单移除 甲.txt");
        assertEquals(1,selected.size());
        assertTrue(selected.checked(folder,page.files.get(2)));
        assertFalse(selected.checked(folder,page.files.get(1)));
        click(review,"取消");
        assertEquals(0,fileField("picking").getInt(files));
        assertNull(fileField("active").get(files));
        fileCall(files,"resetLocations",new Class<?>[]{Exception.class},new FileTransfer.Problem("authorization"));
        assertEquals(0,selected.size());
        assertNull(fileField("folder").get(files));
        assertNull(find(root,"甲.txt"));
        assertNull(find(root,"乙.txt"));
        ShadowLooper.idleMainLooper();
        layout(root,390,844);
        assertNull(find(root,"甲.txt"));
        assertNull(find(root,"乙.txt"));
        assertEquals(View.GONE,((View)fileField("path").get(files)).getVisibility());
        assertEquals(View.GONE,((View)fileField("rail").get(files)).getVisibility());
    }
}
