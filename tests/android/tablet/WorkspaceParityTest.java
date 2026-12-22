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
        MobileActionChecks.verify(view,name);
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
        for (int[] size:new int[][]{{390,844},{390,844,1},{667,320},{844,390},{810,1080},{1080,810},
                {1180,820},{1180,820,1},{820,1180,1}}) {
            int w=size[0],h=size[1];
            String mode=w==810||w==667||size.length>2?"light":"dark";
            String device=w==390?"phone":w==810?"pad":w==1180||w==820?"reference-"+w:w<1000?"wide-"+w:"landscape";
            Context app=context(w,h,1);
            // This detached configuration only changes the window. The real device model uses
            // application resources, so seed the physical model for each synthetic preview.
            HandyUi.preferences(app).edit().putString("theme",mode)
                    .putString("local",Math.min(w,h)>=600?"droidpad":"android")
                    .remove("selection").remove("preferredComputer").apply();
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

    @Test public void confirmedDiagnosticReadsOneGreetingAndSendsNoDeviceIdentity()throws Exception {
        for (String result:List.of("ok","notNegotiated","wrongIdentity","badFrame")) {
            ComputerDetails fake=computer(1);
            String expected=OfficeAuth.fingerprint(fake.serverCert);
            String host="wrongIdentity".equals(result)?"f".repeat(64):expected;
            String nonce="A".repeat(43);
            byte[] json=("{\"type\":\"hello\",\"host\":\""+host+"\",\"nonce\":\""+nonce+"\"}")
                    .getBytes(java.nio.charset.StandardCharsets.UTF_8);
            byte[] packet=java.nio.ByteBuffer.allocate(json.length+5).putInt(json.length+1).put((byte)'J').put(json).array();
            java.io.ByteArrayOutputStream writes=new java.io.ByteArrayOutputStream();
            java.util.concurrent.atomic.AtomicInteger dials=new java.util.concurrent.atomic.AtomicInteger();
            java.util.concurrent.atomic.AtomicInteger closes=new java.util.concurrent.atomic.AtomicInteger();
            OfficeChannel.Connector connector=(channel,address,pin,securing)->{
                dials.incrementAndGet();
                assertSame(fake.serverCert,pin);
                assertEquals("192.0.2.1",address);
                assertTrue(channel.offerStatus);
                channel.attach(()->closes.incrementAndGet());
                securing.run();
                channel.status=!"notNegotiated".equals(result);
                channel.bind(new java.io.ByteArrayInputStream("badFrame".equals(result)?new byte[0]:packet),
                        writes,timeout->{});
            };
            ConnectionCheck.Timeline timing=new ConnectionCheck.Timeline();
            OfficeChannel channel=new OfficeChannel();
            org.junit.function.ThrowingRunnable read=()->ConnectionCheck.readOnly(
                    channel,connector,"192.0.2.1",fake.serverCert,timing);
            if ("ok".equals(result)) {
                ConnectionCheck.readOnly(channel,connector,"192.0.2.1",fake.serverCert,timing);
                assertTrue(timing.summary().contains("hello 核对完成"));
            } else if ("wrongIdentity".equals(result)) assertThrows(OfficeAuth.PinMismatch.class,read);
            else assertThrows(java.io.IOException.class,read);
            assertEquals(1,dials.get());
            assertEquals(1,closes.get());
            assertEquals(0,writes.size());
            assertFalse(timing.summary().contains("192.0.2.1"));
            assertFalse(timing.summary().contains(expected));
            assertFalse(timing.summary().contains(nonce));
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
        assertNull(find(home,"停止搜索"));
        assertNull(find(home,"查找附近电脑"));
        required(home,"刷新已知设备状态");
        assertTrue(sent.isEmpty());
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void m02LegacyVerifiedHintKeepsConnectionAndClearsOnNewReply()throws Exception {
        String hint="这台电脑未提供状态查询，仍可尝试连接。请更新电脑上的 Handy 并使用常规接收。";
        for(int width:new int[]{390,1024}) {
            Context app=context(width,844,1);
            HandyUi.preferences(app).edit().remove("selection").remove("preferredComputer").apply();
            PcIdentity.Entry pc=DesktopPresenceUiTest.entry(51,51);
            HandyWorkspace home=new HandyWorkspace(app,(op,d,a)->fail(op));
            List<Runnable> queue=new ArrayList<>();
            List<DesktopPresence.State> replies=new ArrayList<>(List.of(
                    DesktopPresence.State.UNSUPPORTED,DesktopPresence.State.IDLE));
            WorkspacePresence model=new WorkspacePresence(queue::add,(e,p)->replies.remove(0),
                    ()->org.robolectric.util.ReflectionHelpers.callInstanceMethod(home,"refreshBadges"));
            org.robolectric.util.ReflectionHelpers.setField(home,"presence",model);
            org.robolectric.util.ReflectionHelpers.setField(home,"pcPeers",List.of(pc));
            home.submit(List.of());layout(home,width,844);
            if(width==390) {
                org.robolectric.util.ReflectionHelpers.setField(home,"detailOpen",true);
                org.robolectric.util.ReflectionHelpers.callInstanceMethod(home,"build");
                layout(home,width,844);
            }
            assertNull(find(home,hint));
            model.show(List.of(pc));DesktopPresenceUiTest.advance(200);
            queue.remove(0).run();DesktopPresenceUiTest.advance(1);
            layout(home,width,844);
            required(home,"不支持查询");required(home,hint);
            assertTrue(button(home,WorkspaceTools.primaryLabel(app)).isEnabled());
            render(home,"status-old-"+width);
            model.refresh();DesktopPresenceUiTest.advance(120);
            required(home,hint);
            if(width>400) {
                required(home,"正在刷新设备状态");
                layout(home,width,844);
                ViewGroup slot=(ViewGroup)required(home,"正在刷新设备状态");
                View progress=slot.getChildAt(1);
                Bitmap first=Bitmap.createBitmap(20,20,Bitmap.Config.ARGB_8888);
                try {
                    progress.draw(new Canvas(first));
                    int ink=0;
                    for(int x=0;x<20;x++)for(int y=0;y<20;y++)if(first.getPixel(x,y)!=0)ink++;
                    assertTrue("progress must have a visible first frame",ink>=32);
                } finally {first.recycle();}
                render(home,"status-progress-"+width);
            }
            queue.remove(0).run();DesktopPresenceUiTest.advance(1);
            assertNull(find(home,hint));required(home,"空闲");
            model.clear();
        }
    }

    @Test public void m02RefreshIgnoresSearchAndSkipsConnectedAndUnpairedComputers()throws Exception {
        OfficeSessions.clear();
        var life=Robolectric.buildActivity(Activity.class).setup();
        try {
            Activity a=life.get();
            HandyUi.preferences(a).edit().remove("selection").remove("preferredComputer").apply();
            List<String> calls=new ArrayList<>();
            List<Runnable> pending=new ArrayList<>();
            ComputerDetails held=computer(3),nearby=computer(4);
            nearby.serverCert=null;
            nearby.pairState=PairingManager.PairState.NOT_PAIRED;
            hold(a,held);
            HandyWorkspace home=new HandyWorkspace(a,(action,device,anchor)->fail(action),false,null,
                    (saved,done)->{
                        for(ComputerDetails d:saved)calls.add(d.uuid);
                        pending.add(done);
                    });
            home.submit(List.of(held,nearby));
            for(String name:new String[]{"resumed","peersReady"}) {
                Field flag=HandyWorkspace.class.getDeclaredField(name);
                flag.setAccessible(true);flag.setBoolean(home,true);
            }
            a.setContentView(home);ShadowLooper.idleMainLooper();
            windowVisible(home,View.VISIBLE);
            layout(home,390,844);
            String label="刷新已知设备状态",busy="正在刷新设备状态";
            ViewGroup refresh=(ViewGroup)required(home,label);
            assertEquals(44,refresh.getWidth());assertEquals(44,refresh.getHeight());
            assertFalse(refresh.isEnabled());assertEquals(.45f,refresh.getAlpha(),.001f);
            home.submit(List.of(computer(1),held,computer(2),nearby));
            EditText search=(EditText)required(home,"搜索名称、代号、地址或机型");
            search.setText("192.0.2.2");
            click(home,label);assertEquals(List.of("test-1","test-2"),calls);
            assertSame(refresh,required(home,busy));
            assertFalse(refresh.isEnabled());assertEquals(Button.class.getName(),refresh.getAccessibilityClassName());
            ImageView icon=(ImageView)refresh.getChildAt(0);
            assertNotNull(icon.getDrawable());assertEquals(View.GONE,icon.getVisibility());
            View spinner=refresh.getChildAt(1);
            assertTrue(spinner instanceof android.widget.ProgressBar);
            assertEquals(View.VISIBLE,spinner.getVisibility());
            refresh.performClick();assertEquals(1,pending.size());
            assertEquals("192.0.2.2",search.getText().toString());
            pending.remove(0).run();ShadowLooper.idleMainLooper();
            assertTrue(required(home,label).isEnabled());
            assertEquals(View.VISIBLE,icon.getVisibility());assertEquals(View.GONE,spinner.getVisibility());
            click(home,"清除搜索");
            click(home,"筛选设备，全部设备  4");
            AlertDialog d=ShadowAlertDialog.getLatestAlertDialog();
            var choices=d.getListView().getAdapter();
            assertEquals(3,choices.getCount());
            assertEquals("全部设备",choices.getItem(0));
            assertEquals("已配对",choices.getItem(1));
            assertEquals("已固定",choices.getItem(2));
            d.dismiss();
        } finally {OfficeSessions.clear();life.pause().stop().destroy();}
    }

    @Test public void m02NearbySearchOnlyRunsFromAddAndStopsOnDismiss() {
        var life=Robolectric.buildActivity(Activity.class).setup();
        try {
            Activity a=life.get();
            List<String> actions=new ArrayList<>();
            HandyWorkspace home=new HandyWorkspace(a,(op,device,anchor)->actions.add(op),false,host->fail());
            a.setContentView(home);layout(home,390,844);
            assertFalse(required(home,"刷新已知设备状态").isEnabled());
            click(home,"添加电脑");
            View form=dialog();
            assertTrue(actions.isEmpty());
            click(form,"查找附近电脑");home.searching(true);
            assertEquals(List.of("searchNearby"),actions);
            required(form,"停止查找");
            home.searchFeedback("测试查找");
            assertNull(find(home,"测试查找"));assertNull(find(home,"停止搜索"));
            ShadowAlertDialog.getLatestAlertDialog().dismiss();ShadowLooper.idleMainLooper();
            assertEquals(List.of("searchNearby","stopSearch"),actions);
        } finally {life.pause().stop().destroy();}
    }

    @Test public void addedComputerIsOnlySelectedUntilTheUserChoosesPair() {
        Context app=context(390,844,1);
        HandyUi.preferences(app).edit().remove("selection").remove("preferredComputer").apply();
        List<String> sent=new ArrayList<>();
        HandyWorkspace home=new HandyWorkspace(app,(action,pc,anchor)->sent.add(action));
        ComputerDetails added=computer(2);
        added.serverCert=null;
        added.pairState=PairingManager.PairState.NOT_PAIRED;
        home.submit(List.of(computer(1),added));
        home.added(added.uuid);
        layout(home,390,844);
        required(home,"192.0.2.2");
        required(home,"附近发现");
        assertTrue(sent.isEmpty());
        click(home,"设备选项");
        required(home,"邀请与诊断");
        assertNull(find(home,"修改名称"));
        assertNull(find(home,"移除配对"));
        assertTrue(home.backToDevices());
        click(home,"配对电脑");
        assertEquals(List.of("pair"),sent);
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void settingsUseTheSameGroupsAndKeepTheAndroidOptionsBelowThem() throws Exception {
        for(int[] size:new int[][]{{620,1000},{390,844},{667,320},{320,488,1},{1024,768,1}}){
            int w=size[0],h=size[1];
            Context app=context(w,h,size.length>2?1.45f:1f);
            String theme=w==620||w==667?"dark":"light";
            HandyUi.preferences(app).edit().putString("theme",theme).remove("auto_reconnect").apply();
            HandyWorkspace home=new HandyWorkspace(app,(action,pc,anchor)->fail(action));
            click(home,"设置");layout(home,w,h);
            ViewGroup form=(ViewGroup)required(home,"本机与连接").getParent();
            int last=-1;
            for(String title:new String[]{"本机与连接","远程桌面","共享剪贴板","输入与操作","关于","Android 选项","设备与连接","应用串流"}) {
                int at=form.indexOfChild(required(home,title));
                assertTrue(title,at>last);
                View card=form.getChildAt(at+1);
                assertTrue(card.getClipToOutline()&&card.getBackground()!=null);
                assertTrue(title+" @ "+w+" = "+card.getWidth(),card.getWidth()<=580&&card.getWidth()>=280);
                last=at;
            }
            for(String name:new String[]{"本机名称","界面外观","画质与流量","普通桌面画质","双指滚动",
                    "快捷键设置","快捷操作","虚拟键盘","外接键盘","应用图标","桌面方向","语音识别","文件传输"}) {
                View action=button(home,name);
                assertTrue(name,action.getHeight()>=44&&action.getWidth()>=44);
                assertFalse(name,action.getContentDescription()==null);
            }
            ViewGroup name=(ViewGroup)button(home,"本机名称");
            assertTrue(name.getChildAt(name.getChildCount()-1) instanceof android.widget.ImageView);
            assertFalse(name.getChildAt(0) instanceof android.widget.ImageView);
            assertEquals(0,((ViewGroup)name.getParent()).indexOfChild(name));
            assertTrue(button(home,"普通桌面画质").getParent()==button(home,"本机外观").getParent());
            assertTrue(button(home,"普通桌面画质").getParent()!=button(home,"画质与流量").getParent());
            android.widget.Switch reconnect=(android.widget.Switch)button(home,"短暂断线后自动重连");
            assertTrue(reconnect.isChecked());
            assertTrue(reconnect.getHeight()>=48);
            assertTrue(reconnect.getTrackDrawable().getIntrinsicWidth()>=48);
            render(home,"grouped-settings-"+w+"-"+theme);
            reconnect.performClick();
            assertFalse(HandyUi.preferences(app).getBoolean("auto_reconnect",true));
            click(home,"完成");
        }
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void picturePageKeepsTheRateAndStrategySeparateAndScrollable()throws Exception {
        var factory=StreamProfiles.class.getDeclaredMethod("desktopMenu",HandyUi.class,boolean.class,Runnable.class,Runnable.class);
        factory.setAccessible(true);
        for (int[] size:new int[][]{{348,540},{260,110,1},{354,224}}) {
            Context context=context(size[0]+40,size[1]+90,size.length>2?1.8f:1);
            HandyUi.preferences(context).edit().putString("theme",size[0]==348?"dark":"light").apply();
            for(boolean pc:new boolean[]{true,false}) {
                StreamProfiles.desktopStrategy(context,pc,"auto");
                StreamProfiles.desktopRate(context,pc,pc?4096:0);
                int[] pressed=new int[2];
                android.widget.ScrollView body=(android.widget.ScrollView)factory.invoke(null,new HandyUi(context),pc,
                        (Runnable)()->pressed[0]++,(Runnable)()->pressed[1]++);
                body.setBackgroundColor(new HandyUi(context).menu);
                layout(body,size[0],size[1]);
                required(body,pc?"画质与流量":"普通桌面画质");
                required(body,"默认画质");
                required(body,"流量控制");
                if(size[1]<=224) assertTrue(body.getChildAt(0).getHeight()>body.getHeight());
                for (String label:new String[]{"画面策略 · 自动均衡",pc?"码率上限 · 4096 kbps":"码率上限 · 自动"}) {
                    View item=required(body,label);
                    assertTrue(item.getHeight()>=44 && item.getWidth()<=size[0]);
                    assertTrue(item.performClick());
                }
                TextView rate=(TextView)required(body,pc?"4096 kbps":"自动");
                assertNotNull(rate.getCompoundDrawablesRelative()[2]);
                assertArrayEquals(new int[]{1,1},pressed);
                if(size[0]==348 && pc)render(body,"picture-page-dark");
            }
        }
    }

    @Test public void clipboardDefaultAndVirtualKeyboardLabelFollowTheDevice() {
        for (int[] size:new int[][]{{390,844},{844,390},{810,1080},{1080,810}}) {
            int w=size[0],h=size[1];
            Context app=context(w,h,1);
            HandyUi.preferences(app).edit().remove("mac_clipboard_sync").remove("theme").apply();
            HandyWorkspace home=new HandyWorkspace(app,(action,pc,anchor)->fail(action));
            click(home,"设置");
            layout(home,w,h);
            required(home,"跟随系统");
            required(home,"虚拟键盘");
            required(home,"配列与配色 · 按键特效");
            android.widget.Switch sync=(android.widget.Switch)required(home,"将新复制的文字同步到 Mac");
            boolean tablet=Math.min(w,h)>=600;
            assertEquals(tablet,sync.isChecked());
            assertTrue(sync.getHeight()>=44);
            sync.performClick();
            assertEquals(!tablet,HandyUi.preferences(app).getBoolean("mac_clipboard_sync",tablet));
            click(home,"完成");
            click(home,"设置");
            assertEquals(!tablet,((android.widget.Switch)required(home,"将新复制的文字同步到 Mac")).isChecked());
        }
    }

    private static android.widget.Switch findSwitch(View view,String label) {
        if (view instanceof android.widget.Switch toggle && label.contentEquals(toggle.getText())) return toggle;
        if (view instanceof ViewGroup group) for (int i=0;i<group.getChildCount();i++) {
            android.widget.Switch match=findSwitch(group.getChildAt(i),label);
            if (match!=null) return match;
        }
        return null;
    }
    private static EditText findInput(View view,String label) {
        if (view instanceof EditText field && label.equals(field.getContentDescription())) return field;
        if (view instanceof ViewGroup group) for (int i=0;i<group.getChildCount();i++) {
            EditText field=findInput(group.getChildAt(i),label);
            if (field!=null) return field;
        }
        return null;
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void deviceNamesKeepTopActionsVisibleAndDiscardStaleEdits()throws Exception {
        var lifecycle=Robolectric.buildActivity(Activity.class).setup();
        try {
            Activity activity=lifecycle.get();
            HandyUi ui=HandyUi.of(activity);
            var prefs=HandyUi.preferences(activity);
            String slot=HandyDevices.key(computer(7).serverCert);
            List<String> sent=new ArrayList<>();
            for (String mode:List.of("local","rename","alias","share")) {
                boolean local=mode.equals("local"),sharing=mode.equals("share"),alias=mode.equals("alias");
                String key=local?DeviceNameBook.LOCAL:slot;
                String before=DeviceNameBook.name(prefs,key);
                AlertDialog editor=DeviceNameEditor.edit(ui,key,alias,sharing,"测试电脑","192.0.2.15",
                        ()->sent.add("saved"),()->false);
                View root=dialog();
                ViewGroup container=editor.findViewById(android.R.id.custom);
                View surface=container.getChildAt(0);
                EditText field=findInput(root,local?"本机名称":"设备名称");
                assertNotNull(field);
                assertFalse(button(root,"保存").isEnabled());
                if (local) assertNull(find(root,"共享发现"));
                else {
                    assertNotNull(findInput(root,"本机代号"));
                    assertNotNull(findSwitch(root,"共享发现"));
                }
                field.setText("测试名称");
                assertTrue(button(root,"保存").isEnabled());
                click(root,"保存");
                ShadowLooper.idleMainLooper();
                assertFalse(editor.isShowing());
                assertTrue(sent.isEmpty());
                assertEquals(before,DeviceNameBook.name(prefs,key));
                assertFalse(surface.isAttachedToWindow());
                layout(surface,390,local?300:800);
                assertTrue(field.getHeight()>=46);
                assertEquals(button(surface,"保存").getTop(),button(surface,"取消").getTop());
                if (alias)assertTrue(findInput(surface,"本机代号").getParent() instanceof View);
                render(surface,"name-"+mode);
                layout(surface,520,300);
                assertTrue(button(surface,"保存").getHeight()>=44);
                if (sharing)render(surface,"name-share-short");
            }
        } finally {lifecycle.pause().stop().destroy();}
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void sharedDiscoveryIsUnpairedAndExplicitAboutWhetherItCanReceive()throws Exception {
        var lifecycle=Robolectric.buildActivity(Activity.class).setup();
        try {
            Activity activity=lifecycle.get();
            HandyWorkspace home=new HandyWorkspace(activity,(action,pc,anchor)->fail(action));
            Method open=HandyWorkspace.class.getDeclaredMethod("sharedEditor",
                    DeviceNameSync.Card.class,String.class,String.class,String.class);
            open.setAccessible(true);
            for (boolean accepts:List.of(true,false)) {
                String id="a".repeat(64);
                var device=new DeviceNameSync.Card(id,"192.0.2.12",accepts?"tower":"phone",accepts,1,0,null);
                open.invoke(home,device,"shared/"+id,accepts?"工作室电脑":"移动设备",accepts?"Windows":"Android");
                View root=dialog();
                AlertDialog current=ShadowAlertDialog.getLatestAlertDialog();
                ViewGroup container=current.findViewById(android.R.id.custom);
                View surface=container.getChildAt(0);
                assertFalse(button(root,"保存").isEnabled());
                assertNull(findInput(root,"设备名称"));
                if (accepts) {
                    assertFalse(button(root,"填入地址").isEnabled());
                    android.widget.Switch checked=findSwitch(root,"已核对地址");
                    assertNotNull(checked);
                    assertTrue(checked.isClickable() && checked.isEnabled() && !checked.isChecked());
                    checked.performClick();
                    assertTrue(checked.isChecked());
                    assertTrue(button(root,"填入地址").isEnabled());
                    findInput(root,"本机代号").setText("测试备注");
                    assertTrue(button(root,"保存代号并填入地址").isEnabled());
                } else {
                    assertNull(find(root,"已核对地址"));
                    assertNull(find(root,"填入地址"));
                }
                click(root,"取消");
                ShadowLooper.idleMainLooper();
                layout(surface,390,540);
                render(surface,accepts?"unpaired-host":"unpaired-controller");
                org.robolectric.shadows.ShadowActivity shadow=org.robolectric.shadow.api.Shadow.extract(activity);
                assertNull(shadow.getNextStartedActivity());
            }
        } finally {lifecycle.pause().stop().destroy();}
    }

    @Test public void editDraftAndRemovalCanBeCancelledWithoutChangingIdentity() {
        var lifecycle=Robolectric.buildActivity(Activity.class).setup();
        try {
            Activity context=lifecycle.get();
            HandyUi ui=HandyUi.of(context);
            ComputerDetails computer=computer(1);
            String slot=HandyDevices.key(computer.serverCert);
            var prefs=HandyUi.preferences(context);
            String alias=DeviceNameBook.alias(prefs,slot);
            boolean sharing=DeviceNameBook.sharing(prefs,slot);
            List<String> sent=new ArrayList<>();
            AlertDialog edit=DeviceNameEditor.edit(ui,slot,true,false,"测试设备","192.0.2.1",
                    ()->sent.add("saved"),()->true);
            View view=dialog();
            assertFalse(button(view,"保存").isEnabled());
            EditText field=findInput(view,"本机代号");
            assertNotNull(field);
            field.setText("新备注");
            required(view,"设备名称");
            android.widget.Switch toggle=(android.widget.Switch)required(view,"共享发现");
            assertTrue(toggle.isEnabled());
            toggle.performClick();
            assertEquals(!sharing,toggle.isChecked());
            assertEquals(sharing,DeviceNameBook.sharing(prefs,slot));
            assertTrue(button(view,"保存").isEnabled());
            click(view,"取消");
            ShadowLooper.idleMainLooper();
            assertEquals(alias,DeviceNameBook.alias(prefs,slot));
            assertEquals(sharing,DeviceNameBook.sharing(prefs,slot));
            PcPairActivity.confirmRemoval(ui,computer.serverCert,null,"测试设备","测试说明",
                    ()->sent.add("remove"),()->sent.add("cancel"));
            View remove=dialog();
            required(remove,"确认移除");
            assertTrue(sent.isEmpty());
            click(remove,"取消");
            ShadowLooper.idleMainLooper();
            assertEquals(List.of("cancel"),sent);
        } finally {lifecycle.pause().stop().destroy();}
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void addComputerDoesNotStartDiscoveryOrConnectWhileReviewingAnInvitation()throws Exception {
        var controller=Robolectric.buildActivity(Activity.class).setup();
        try {
            Activity activity=controller.get();
            for(boolean expanded:new boolean[]{false,true}) {
                HandyWorkspace home=new HandyWorkspace(activity,(action,pc,anchor)->fail(action),false,
                        address->fail("must wait for confirmation"));
                home.searching(false);
                click(home,"添加电脑");
                View form=dialog();
                assertFalse(button(form,"继续").isEnabled());
                required(form,"扫描电脑上的二维码");
                required(form,"查找附近电脑");
                click(form,"使用邀请链接");
                required(form,"粘贴 Handy 二维码中的链接");
                assertFalse(button(form,"核对链接").isEnabled());
                if(!expanded) {
                    click(form,"使用邀请链接");
                    assertNull(find(form,"粘贴 Handy 二维码中的链接"));
                }
                AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
                ViewGroup container=dialog.findViewById(android.R.id.custom);
                View page=container.getChildAt(0);
                dialog.dismiss();ShadowLooper.idleMainLooper();
                assertFalse(page.isAttachedToWindow());
                for(int width:new int[]{320,390,500}) {
                    layout(page,width,740);
                    assertTrue(required(page,"电脑名称或 IP 地址").getHeight()>=46);
                    assertTrue(button(page,"继续").getHeight()>=46);
                    assertTrue(button(page,"取消").getHeight()>=44);
                    assertTrue(button(page,"取消").getWidth()>=44);
                    if (expanded) {
                        assertTrue(required(page,"粘贴 Handy 二维码中的链接").getHeight()>=46);
                        assertTrue(button(page,"核对链接").getHeight()>=46);
                    }
                    render(page,(expanded?"invite-":"add-")+width);
                    if(!expanded&&width==500) {
                        layout(page,520,610);
                        render(page,"compare-add");
                    }
                }
                layout(page,500,310);
                assertEquals(6,button(page,"取消").getTop());
                assertEquals(44,button(page,"取消").getHeight());
                render(page,expanded?"invite-short":"add-short");
            }
        } finally {controller.pause().stop().destroy();}
    }
    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void invitationIsViewOnlyUntilChosenAndForgetsPurposeAndIdentityOnTargetChanges()throws Exception {
        // Never resume. Only the isolated form runs, with no discovery, pairing or saved key.
        var controller=Robolectric.buildActivity(PcPairActivity.class).create();
        PcPairActivity page=controller.get();
        Field active=PcPairActivity.class.getDeclaredField("active");
        active.setAccessible(true);active.setBoolean(page,true);
        try {
            var pin=new TabletUiTest.Token(31);
            var ctor=PcIdentity.class.getDeclaredConstructor(Context.class,String.class,
                    java.security.cert.X509Certificate.class,org.bouncycastle.crypto.params.Ed25519PrivateKeyParameters.class);
            ctor.setAccessible(true);
            String host="192.0.2.233";
            var peer=ctor.newInstance(page,host,pin,new org.bouncycastle.crypto.params.Ed25519PrivateKeyParameters(new byte[32],0));
            Field peers=PcPairActivity.class.getDeclaredField("available");
            peers.setAccessible(true);
            ((List<PcIdentity.Entry>)peers.get(page)).add(new PcIdentity.Entry(peer));
            ViewGroup root=page.findViewById(android.R.id.content);
            layout(root,390,844);
            assertNull(find(root,"本次核对安全码"));
            click(root,"展开临时邀请");
            assertFalse(button(root,"本次核对安全码").isEnabled());
            assertNull(find(root,"添加并核对"));
            EditText address=findInput(root,"电脑名称或 IP 地址");
            assertNotNull(address);
            address.setText(host);
            layout(root,390,844);
            assertTrue("The address itself accepts touches throughout the 46 dp row",address.getHeight()>=46);
            assertNull(find(root,"已配对电脑"));
            String saved="机主已指定这台设备";
            android.widget.Switch toggle=(android.widget.Switch)required(root,saved);
            assertFalse(toggle.isChecked());
            TextView menu=(TextView)required(root,"本次用途   仅显示");
            assertNotNull(menu.getCompoundDrawablesRelative()[2]);
            assertTrue(menu.getHeight()>=44&&toggle.getHeight()>=44);
            View normalHelp=required(root,"默认使用本次安全码。只有机主在临时共享中选中这台设备时才打开。平时可从「我的电脑」直接连接。");
            assertEquals(10,toggle.getTop()-menu.getBottom());
            assertEquals(10,normalHelp.getTop()-toggle.getBottom());
            assertEquals(10,button(root,"本次核对安全码").getTop()-normalHelp.getBottom());
            assertTrue(button(root,"本次核对安全码").isEnabled());
            render(root,"invitation-phone");
            click(root,"本次用途   仅显示");
            ShadowLooper.idleMainLooper();
            AlertDialog picker=ShadowAlertDialog.getLatestAlertDialog();
            assertTrue(picker.isShowing());
            android.widget.ListView choices=picker.getListView();
            assertEquals(3,choices.getCount());
            assertTrue(choices.isItemChecked(0));
            assertEquals("仅显示",choices.getItemAtPosition(0));
            assertEquals("显示与控制",choices.getItemAtPosition(1));
            assertEquals("仅文件",choices.getItemAtPosition(2));
            assertTrue(choices.performItemClick(choices.getChildAt(2),2,choices.getItemIdAtPosition(2)));
            ShadowLooper.idleMainLooper();
            required(root,"本次用途   仅文件");
            assertTrue(toggle.isEnabled());
            toggle.performClick();
            assertTrue(toggle.isChecked());
            required(root,"使用指定身份连接");
            required(root,"需 Windows RC 27 或更高版本。仅按本次授权访问，不共享剪贴板。对方不支持时，请关闭开关并与机主核对本次安全码。");
            layout(root,1180,820);
            assertEquals(440,menu.getWidth());
            render(root,"invitation-tablet");
            layout(root,844,344);
            assertEquals(440,menu.getWidth());
            View header=required(root,"收起临时邀请");
            android.widget.ScrollView viewport=(android.widget.ScrollView)menu.getParent().getParent().getParent();
            viewport.scrollTo(0,header.getTop()-10);
            assertTrue(header.getTop()>=viewport.getScrollY());
            assertTrue(((View)menu.getParent()).getBottom()-viewport.getScrollY()<=viewport.getHeight());
            render(root,"invitation-landscape");
            address.onEditorAction(android.view.inputmethod.EditorInfo.IME_ACTION_GO);
            org.robolectric.shadows.ShadowActivity shadow=org.robolectric.shadow.api.Shadow.extract(page);
            assertNull(shadow.getNextStartedActivity());
            assertNull(find(root,"取消配对"));
            click(root,"收起临时邀请");
            assertFalse(toggle.isChecked());
            click(root,"展开临时邀请");
            required(root,"本次用途   仅显示");
            assertFalse(toggle.isChecked());
            toggle.performClick();
            assertTrue(toggle.isChecked());
            address.setText("192.0.2.15");
            assertFalse(toggle.isChecked());
            assertNull(find(root,saved));
            required(root,"本次用途   仅显示");
            click(root,"本次用途   仅显示");
            ShadowLooper.idleMainLooper();
            android.widget.ListView stale=ShadowAlertDialog.getLatestAlertDialog().getListView();
            address.setText(host);
            stale.performItemClick(stale.getChildAt(1),1,stale.getItemIdAtPosition(1));
            assertFalse(toggle.isChecked());
            required(root,"本次用途   仅显示");
            toggle.performClick();
            assertTrue(toggle.isChecked());
            ((List<PcIdentity.Entry>)peers.get(page)).set(0,new PcIdentity.Entry(peer));
            click(root,"使用指定身份连接");
            required(root,"配对记录已变化，请返回我的电脑重新选择。");
            assertFalse(toggle.isChecked());
            assertNull(shadow.getNextStartedActivity());
            assertNull(find(root,"取消配对"));
            address.setText("bad address:");
            assertFalse(button(root,"本次核对安全码").isEnabled());
            ((List<?>)peers.get(page)).clear();
            click(root,"收起临时邀请");
            required(root,"已配对电脑");
            assertNull(find(root,"本次核对安全码"));
            assertTrue(button(root,"添加并核对").isEnabled());
        } finally {active.setBoolean(page,false);controller.destroy();}
    }

    private static HandyWorkspace devicePage(Activity a,ComputerDetails... devices)throws Exception {
        HandyWorkspace home=new HandyWorkspace(a,(action,device,where)->fail(action));
        home.submit(java.util.Arrays.asList(devices));
        for(String name:new String[]{"resumed","peersReady"}) {
            Field running=HandyWorkspace.class.getDeclaredField(name);
            running.setAccessible(true);running.setBoolean(home,true);
        }
        a.setContentView(home);
        ShadowLooper.idleMainLooper();
        // Headless ViewRoot defaults to GONE even under a resumed Activity.
        windowVisible(home,View.VISIBLE);
        return home;
    }

    private static void windowVisible(HandyWorkspace home,int state) {
        Object info=org.robolectric.util.ReflectionHelpers.getField(home,"mAttachInfo");
        org.robolectric.util.ReflectionHelpers.setField(info,"mWindowVisibility",state);
        home.dispatchWindowVisibilityChanged(state);
        ShadowLooper.idleMainLooper();
    }

    @Test public void tabSequenceSurvivesTakingAndParkingWithoutChangingImageEviction() throws Exception {
        OfficeSessions.clear();
        var life=Robolectric.buildActivity(Activity.class).setup();
        try {
            var a=life.get();
            var one=hold(a,computer(1));var two=hold(a,computer(2));var three=hold(a,computer(3));
            assertSame(one,OfficeSessions.take(one.id));
            assertTrue(OfficeSessions.park(a,one));
            assertEquals(List.of(one,two,three),OfficeSessions.entries());
            var names=OfficeSessionMenu.labels(OfficeSessions.entries());
            assertEquals("随身笔记本 · 1",names.get(1));
            assertEquals("随身笔记本 · 2",names.get(2));
        } finally {OfficeSessions.clear();life.pause().stop().destroy();}
    }

    @Test public void deviceStatusShowsViewerAndNeverUsesAHeldDesktopAtAnotherAddress() throws Exception {
        OfficeSessions.clear();
        var life=Robolectric.buildActivity(Activity.class).setup();
        try {
            Activity a=life.get();
            ComputerDetails device=computer(1);
            var held=hold(a,device);
            HandyWorkspace home=devicePage(a,device);
            home.added(device.uuid);
            layout(home,810,1080);
            required(home,"仅显示");
            View back=button(home,"切回桌面");
            device.localAddress=device.activeAddress=new ComputerDetails.AddressTuple("192.0.2.78",47989);
            home.submit(List.of(device));ShadowLooper.idleMainLooper();
            layout(home,810,1080);
            assertNull(find(home,"切回桌面"));
            back.performClick();
            assertNull(((org.robolectric.shadows.ShadowActivity)org.robolectric.shadow.api.Shadow.extract(a)).getNextStartedActivity());
            assertSame(held,OfficeSessions.find(held.id));
        } finally {OfficeSessions.clear();life.pause().stop().destroy();}
    }

    @Test public void modalSheetsExcludeTabsAndBlockRepeatedAddAndDisconnect()throws Exception {
        OfficeSessions.clear();
        var life=Robolectric.buildActivity(Activity.class).setup();
        try {
            Activity a=life.get();
            ComputerDetails device=computer(1);
            var held=hold(a,device);
            HandyWorkspace home=devicePage(a,device);
            View strip=home.getChildAt(0);
            View plus=required(strip,"添加电脑");
            View end=required(strip,"断开 "+held.title());
            plus.performClick();
            AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
            assertTrue(dialog.isShowing());
            try {
                assertEquals(View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS,
                        strip.getImportantForAccessibility());
                plus.performClick();
                assertSame(dialog,ShadowAlertDialog.getLatestAlertDialog());
                end.performClick();
                assertFalse(held.closed);
            } finally {dialog.dismiss();}
            ShadowLooper.idleMainLooper();
            assertNotEquals(View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS,
                    home.getChildAt(0).getImportantForAccessibility());
        } finally {OfficeSessions.clear();life.pause().stop().destroy();}
    }

    private static AlertDialog noticeCard(HandyWorkspace home)throws Exception {
        ShadowLooper.idleMainLooper();
        Field field=HandyWorkspace.class.getDeclaredField("interruption");
        field.setAccessible(true);
        return (AlertDialog)field.get(home);
    }
    private static View notice(HandyWorkspace home)throws Exception {
        AlertDialog card=noticeCard(home);
        Field covered=HandyWorkspace.class.getDeclaredField("windowCovered");
        covered.setAccessible(true);
        assertNotNull("pending="+(OfficeSessions.pending()!=null)+" shown="+home.isShown()+
                " window="+home.getWindowVisibility()+" covered="+covered.getBoolean(home),card);
        assertTrue(card.isShowing());
        return card.getWindow().getDecorView();
    }

    @Test public void backgroundFailureInHiddenWindowWaitsUntilVisibleAndForgetsInvalidation()throws Exception {
        OfficeSessions.clear();
        var life=Robolectric.buildActivity(Activity.class).setup();
        try {
            Activity a=life.get();
            ComputerDetails first=computer(1),second=computer(2);
            var one=hold(a,first);var two=hold(a,second);
            HandyWorkspace home=devicePage(a,first,second);
            windowVisible(home,View.GONE);
            interrupted(one,DesktopNotice.NETWORK);interrupted(two,DesktopNotice.REPLACED);
            assertNull(noticeCard(home));
            OfficeSessions.invalidate(one.pin,null);
            windowVisible(home,View.VISIBLE);
            View alert=notice(home);
            assertNull(find(alert,"重新连接"));
            click(alert,"返回");
            assertNull(noticeCard(home));
        } finally {OfficeSessions.clear();life.pause().stop().destroy();}
    }

    private static void interrupted(OfficeActivity.Session session,DesktopNotice reason) {
        session.exitReason=reason;
        session.failed.set(true);
        OfficeSessions.failed(session);
        ShadowLooper.idleMainLooper();
    }

    @Test public void downgradedControlReturnsAndRetriesOnlyAsViewer()throws Exception {
        OfficeSessions.clear();
        var life=Robolectric.buildActivity(Activity.class).setup();
        try {
            Activity a=life.get();
            ComputerDetails device=computer(1);
            var paused=hold(a,device,false);
            Field permission=OfficeConnection.class.getDeclaredField("displayOnly");
            permission.setAccessible(true);permission.setBoolean(paused.connection,true);
            assertFalse(paused.displayOnly);
            assertTrue(paused.viewing());
            HandyWorkspace home=devicePage(a,device);
            required(home,"切回 "+paused.title()+"，仅显示，后台");
            org.robolectric.shadows.ShadowActivity local=org.robolectric.shadow.api.Shadow.extract(a);
            assertTrue(OfficeSessions.reopen(a,device.serverCert,null,true));
            assertEquals(paused.id,local.getNextStartedActivity().getStringExtra(OfficeSessions.RESTORE));
            interrupted(paused,DesktopNotice.NETWORK);
            click(notice(home),"重新连接");
            ShadowLooper.idleMainLooper();
            android.content.Intent retry=local.getNextStartedActivity();
            assertNotNull(retry);
            assertTrue(retry.getBooleanExtra(OfficeActivity.EXTRA_DISPLAY_ONLY,false));
        } finally {OfficeSessions.clear();life.pause().stop().destroy();}
    }

    @Test public void backgroundFailureWaitsForSafePageThenRetriesOnlyOriginalViewer()throws Exception {
        OfficeSessions.clear();
        var life=Robolectric.buildActivity(Activity.class).setup();
        try {
            Activity a=life.get();
            ComputerDetails first=computer(1),second=computer(2);
            var one=hold(a,first);var two=hold(a,second);
            HandyWorkspace home=devicePage(a,first,second);
            click(home.getChildAt(0),"添加电脑");
            AlertDialog setup=ShadowAlertDialog.getLatestAlertDialog();
            interrupted(one,DesktopNotice.NETWORK);
            assertTrue(setup.isShowing());
            assertSame(setup,ShadowAlertDialog.getLatestAlertDialog());
            assertNull(noticeCard(home));
            setup.dismiss();
            View alert=notice(home);
            required(alert,"连接中断");
            assertEquals(View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS,home.getImportantForAccessibility());
            required(home,"断开 "+two.title()).performClick();
            assertSame(two,OfficeSessions.find(two.id));
            org.robolectric.shadows.ShadowActivity local=org.robolectric.shadow.api.Shadow.extract(a);
            assertNull(local.getNextStartedActivity());
            click(alert,"重新连接");
            ShadowLooper.idleMainLooper();
            android.content.Intent intent=local.getNextStartedActivity();
            assertNotNull(intent);
            assertEquals(OfficeActivity.class.getName(),intent.getComponent().getClassName());
            assertEquals(one.host,intent.getStringExtra(OfficeActivity.EXTRA_HOST));
            assertArrayEquals(one.pin.getEncoded(),intent.getByteArrayExtra(OfficeActivity.EXTRA_SERVER_CERT));
            assertTrue(intent.getBooleanExtra(OfficeActivity.EXTRA_DISPLAY_ONLY,false));
            assertNull(local.getNextStartedActivity());
            assertSame(two,OfficeSessions.find(two.id));
        } finally {OfficeSessions.clear();life.pause().stop().destroy();}
    }

    @Test public void backgroundFailureStaleAddressOrReplacementCannotReconnect()throws Exception {
        for(boolean replacement:new boolean[]{false,true}) {
            OfficeSessions.clear();
            var life=Robolectric.buildActivity(Activity.class).setup();
            try {
                Activity a=life.get();
                ComputerDetails device=computer(1);
                var lost=hold(a,device);
                HandyWorkspace home=devicePage(a,device);
                interrupted(lost,DesktopNotice.NETWORK);
                View retry=button(notice(home),"重新连接");
                if(replacement)hold(a,device);
                else {
                    device.localAddress=device.activeAddress=new ComputerDetails.AddressTuple("192.0.2.78",47989);
                    home.submit(List.of(device));
                }
                ShadowLooper.idleMainLooper();
                if(replacement)assertNull(noticeCard(home));
                else assertNull(find(notice(home),"重新连接"));
                retry.performClick();
                ShadowLooper.idleMainLooper();
                assertNull(((org.robolectric.shadows.ShadowActivity)org.robolectric.shadow.api.Shadow.extract(a))
                        .getNextStartedActivity());
                assertEquals(replacement?1:0,OfficeSessions.count());
            } finally {OfficeSessions.clear();life.pause().stop().destroy();}
        }
    }

    @Test public void backgroundFailuresQueueBehindFilesAndDismissSeparatelyWithoutPairing()throws Exception {
        OfficeSessions.clear();
        var life=Robolectric.buildActivity(Activity.class).setup();
        try {
            Activity a=life.get();
            ComputerDetails first=computer(1),second=computer(2),third=computer(3);
            var one=hold(a,first);var two=hold(a,second);var three=hold(a,third);
            HandyWorkspace home=devicePage(a,first,second,third);
            Method go=HandyWorkspace.class.getDeclaredMethod("navigate",int.class);
            go.setAccessible(true);
            Field files=HandyWorkspace.class.getDeclaredField("FILES");
            files.setAccessible(true);
            go.invoke(home,files.getInt(null));
            interrupted(one,DesktopNotice.PERMISSION);
            interrupted(two,DesktopNotice.NETWORK);
            assertNull(noticeCard(home));
            assertTrue(home.backToDevices());
            View noRetry=notice(home);
            assertNull(find(noRetry,"重新连接"));
            click(noRetry,"返回");
            View retry=notice(home);
            assertNotSame(noRetry,retry);
            required(retry,"重新连接");
            click(retry,"返回");
            ShadowLooper.idleMainLooper();
            assertNull(noticeCard(home));
            assertNotEquals(View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS,home.getImportantForAccessibility());
            assertSame(three,OfficeSessions.find(three.id));
            assertNull(((org.robolectric.shadows.ShadowActivity)org.robolectric.shadow.api.Shadow.extract(a))
                    .getNextStartedActivity());
        } finally {OfficeSessions.clear();life.pause().stop().destroy();}
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void sessionTabsUseFixedActionsAndViewerStatusInBothThemesAndDirections()throws Exception {
        OfficeSessions.clear();
        var life=Robolectric.buildActivity(Activity.class).setup();
        try {
            Activity a=life.get();
            ComputerDetails first=computer(1),second=computer(2),third=computer(3);
            first.name="studio";second.name="laptop";third.name="computer-long-name";
            var control=hold(a,first,false);
            var viewer=hold(a,second);
            hold(a,third,false);
            Field queue=HandyDevices.class.getDeclaredField("ART");
            queue.setAccessible(true);
            ExecutorService artwork=(ExecutorService)queue.get(null);
            Method build=HandyWorkspace.class.getDeclaredMethod("build");
            build.setAccessible(true);
            HandyDevices.remember(a,first.serverCert,"imac");
            HandyDevices.remember(a,second.serverCert,"laptop");
            HandyDevices.remember(a,third.serverCert,"tower");
            String[] keys={"tabside","tabtall","tabpad","tabphone"};
            for(boolean dark:new boolean[]{false,true}) {
                int index=0;
                for(int[] size:new int[][]{{844,390},{820,1180},{1180,820},{390,844}}) {
                    int w=size[0],h=size[1];
                    String key=keys[index++]+(dark?"dark":"");
                    HandyUi.preferences(a).edit().putString("theme",dark?"dark":"light")
                            .putString("local",Math.min(w,h)>=600?"droidpad":"android")
                            .remove("selection").remove("preferredComputer").apply();
                    HandyWorkspace home=new HandyWorkspace(a,(action,device,where)->fail(action));
                    home.searching(false);
                    home.submit(List.of(first,second,third));
                    layout(home,w,h);
                    build.invoke(home);
                    home.added(first.uuid);
                    layout(home,w,h);
                    artwork.submit(()->{}).get(10,TimeUnit.SECONDS);
                    ShadowLooper.idleMainLooper();
                    layout(home,w,h);
                    ViewGroup strip=(ViewGroup)home.getChildAt(0);
                    assertEquals(52,strip.getHeight());
                    assertTrue(required(strip,"设备").isSelected());
                    View plus=required(strip,"添加电脑");
                    assertEquals(44,plus.getWidth());
                    required(strip,"切回 "+control.title()+"，后台");
                    required(strip,"切回 "+viewer.title()+"，仅显示，后台");
                    View primary=button(home,"切回桌面");
                    assertTrue("height "+key,primary.getHeight()>=56);
                    assertTrue("width "+key,primary.getWidth()<=440);
                    required(home,"已连接");
                    render(home,"session-"+key+"87");
                    if(w==390&&dark) {
                        a.setContentView(home);
                        ShadowLooper.idleMainLooper();
                        for(String name:new String[]{"resumed","peersReady"}) {
                            Field flag=HandyWorkspace.class.getDeclaredField(name);
                            flag.setAccessible(true);flag.setBoolean(home,true);
                        }
                        windowVisible(home,View.VISIBLE);
                        first.state=ComputerDetails.State.OFFLINE;
                        home.submit(List.of(first,second,third));
                        interrupted(control,DesktopNotice.RECOVERY_FAILED);
                        View lost=notice(home);
                        assertNull(find(lost,"重新连接"));
                        layout(home,w,h);build.invoke(home);layout(home,w,h);
                        renderFailure(home,noticeCard(home),w,h);
                        click(lost,"返回");
                        assertNull(noticeCard(home));
                        assertSame(viewer,OfficeSessions.find(viewer.id));
                        a.setContentView(new View(a));
                    }
                }
            }
        } finally {OfficeSessions.clear();life.pause().stop().destroy();}
    }

    // Compose the actual two Android windows at the measured dim amount.
    private static void renderFailure(HandyWorkspace home,AlertDialog alert,int w,int h)throws Exception {
        View card=((ViewGroup)alert.getWindow().findViewById(android.R.id.content)).getChildAt(0);
        card.measure(View.MeasureSpec.makeMeasureSpec(w-40,View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(h-40,View.MeasureSpec.AT_MOST));
        int ch=card.getMeasuredHeight();
        layout(card,w-40,ch);
        MobileActionChecks.verify(card,"session-parkfailure87");
        String path=System.getProperty("handyTabletFrames");
        if(path==null)return;
        Bitmap frame=Bitmap.createBitmap(w,h,Bitmap.Config.ARGB_8888);
        try(FileOutputStream output=new FileOutputStream(new File(path,"workspace-session-parkfailure87.png"))) {
            Canvas canvas=new Canvas(frame);
            home.draw(canvas);
            canvas.drawColor(Math.round(255*alert.getWindow().getAttributes().dimAmount)<<24);
            canvas.translate(20,(h-ch)/2f);
            card.draw(canvas);
            assertTrue(frame.compress(Bitmap.CompressFormat.PNG,100,output));
        } finally {frame.recycle();}
    }

    private static OfficeActivity.Session hold(Activity list,ComputerDetails device) throws Exception {
        return hold(list,device,true);
    }
    private static OfficeActivity.Session hold(Activity list,ComputerDetails device,boolean viewer) throws Exception {
        OfficeActivity page=Robolectric.buildActivity(OfficeActivity.class).get();
        Field name=OfficeActivity.class.getDeclaredField("pcName");
        name.setAccessible(true);name.set(page,device.name);
        Field viewing=OfficeActivity.class.getDeclaredField("displayOnly");
        viewing.setAccessible(true);viewing.setBoolean(page,viewer);
        OfficeActivity.Session held=new OfficeActivity.Session(page,device.activeAddress.address,device.serverCert);
        held.owner.clear();
        for(String key:new String[]{"displayPaused","pauseWanted","pauseNegotiated","displayStage","suspended"}) {
            Field field=OfficeConnection.class.getDeclaredField(key);
            field.setAccessible(true);field.setBoolean(held.connection,true);
        }
        assertTrue(OfficeSessions.park(list,held));
        return held;
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void homeStripProtectsOtherDesktopsAndStaleTabsEvenWhenACountIsReused() throws Exception {
        OfficeSessions.clear();
        var lifecycle=Robolectric.buildActivity(Activity.class).setup();
        Activity activity=lifecycle.get();
        try {
            ComputerDetails first=computer(1),second=computer(2);
            var a=hold(activity,first);
            var b=hold(activity,second);
            HandyUi.preferences(activity).edit().putString("theme","light").apply();
            HandyWorkspace home=new HandyWorkspace(activity,(action,pc,anchor)->fail(action));
            home.submit(List.of(first,second));
            Field running=HandyWorkspace.class.getDeclaredField("resumed");
            running.setAccessible(true);running.setBoolean(home,true);
            Method build=HandyWorkspace.class.getDeclaredMethod("build");
            build.setAccessible(true);
            for(int[] size:new int[][]{{320,568},{844,390},{1024,768},{810,1080},{390,844}}) {
                layout(home,size[0],size[1]);build.invoke(home);layout(home,size[0],size[1]);
                ViewGroup strip=(ViewGroup)home.getChildAt(0);
                assertEquals(52,strip.getHeight());
                assertTrue(required(strip,"设备").isSelected());
                assertEquals(44,required(strip,"添加电脑").getWidth());
                assertEquals(44,required(strip,"断开 "+a.title()).getHeight());
                assertEquals(44,required(strip,"断开 "+a.title()).getWidth());
                assertTrue(required(strip,"切回 "+b.title()+"，仅显示，后台").getWidth()>=44);
                assertNull(find(strip,"会话 2"));
                render(home,"session-strip-"+size[0]);
                if(size[0]==810) {
                    home.added(first.uuid);layout(home,810,1080);
                    required(home,"切回桌面");
                    render(home,"session-detail-810");
                    assertTrue(home.backToDevices());
                }
            }
            activity.setContentView(home);
            ShadowLooper.idleMainLooper();
            View old=required(home,"断开 "+a.title());
            View staleResume=required(home,"切回 "+b.title()+"，仅显示，后台");
            OfficeSessions.discard(a);
            var replacement=hold(activity,first);
            assertEquals(2,OfficeSessions.count());
            old.performClick();
            staleResume.performClick();
            ShadowLooper.idleMainLooper();
            assertTrue(a.closed);
            assertFalse(replacement.closed||b.closed);
            assertNotSame(old,required(home,"断开 "+replacement.title()));
            org.robolectric.shadows.ShadowActivity shadow=org.robolectric.shadow.api.Shadow.extract(activity);
            assertNull(shadow.getNextStartedActivity());
            click(home,"断开 "+replacement.title());
            ShadowLooper.idleMainLooper();
            assertTrue(replacement.closed);
            assertFalse(b.closed);
            assertSame(b,OfficeSessions.find(b.id));
            assertEquals(1,OfficeSessions.count());
            View end=required(home,"断开 "+b.title());
            click(home,"切回 "+b.title()+"，仅显示，后台");
            end.performClick();
            assertFalse(b.closed);
            android.content.Intent target=shadow.getNextStartedActivity();
            assertEquals(b.id,target.getStringExtra(OfficeSessions.RESTORE));
            assertEquals(1,target.getExtras().size());
            assertNull(shadow.getNextStartedActivity());
            OfficeSessions.discard(b);
            ShadowLooper.idleMainLooper();
            assertNull(find(home,"断开 "+b.title()));
        } finally {OfficeSessions.clear();lifecycle.pause().stop().destroy();}
    }

    @Test public void primaryActionKeepsTheOriginalViewerGrantAndCannotReopenAReplacement() throws Exception {
        OfficeSessions.clear();
        var lifecycle=Robolectric.buildActivity(Activity.class).setup();
        Activity activity=lifecycle.get();
        try {
            ComputerDetails first=computer(1);
            var a=hold(activity,first);
            HandyWorkspace home=new HandyWorkspace(activity,(action,pc,anchor)->fail(action));
            home.submit(List.of(first));
            home.added(first.uuid);
            Field running=HandyWorkspace.class.getDeclaredField("resumed");
            running.setAccessible(true);running.setBoolean(home,true);
            activity.setContentView(home);
            ShadowLooper.idleMainLooper();
            View stale=button(home,"切回桌面");
            OfficeSessions.discard(a);
            var other=hold(activity,first);
            ShadowLooper.idleMainLooper();
            org.robolectric.shadows.ShadowActivity shadow=org.robolectric.shadow.api.Shadow.extract(activity);
            stale.performClick();
            assertNull(shadow.getNextStartedActivity());
            click(home,"切回桌面");
            android.content.Intent target=shadow.getNextStartedActivity();
            assertEquals(other.id,target.getStringExtra(OfficeSessions.RESTORE));
            assertTrue(OfficeSessions.find(other.id).displayOnly);
            assertEquals(1,target.getExtras().size());
        } finally {OfficeSessions.clear();lifecycle.pause().stop().destroy();}
    }

    @Test public void desktopDirectionIsLocalAndCanGoBackToTheDeviceDefault() throws Exception {
        var controller=Robolectric.buildActivity(Activity.class).setup();
        var a=controller.get();
        try {
            var prefs=a.getSharedPreferences("remote_panel",Context.MODE_PRIVATE);
            prefs.edit().remove("desktop_direction").apply();
            HandyWorkspace home=new HandyWorkspace(a,(action,pc,anchor)->fail(action));
            click(home,"设置");layout(home,390,844);
            assertEquals(android.content.pm.ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE,OfficeActivity.desktopDirection(a,false));
            assertEquals(android.content.pm.ActivityInfo.SCREEN_ORIENTATION_USER,OfficeActivity.desktopDirection(a,true));
            int initial=a.getRequestedOrientation();
            for(int i:new int[]{2,1,3,0}) {
                click(home,"桌面方向");
                android.widget.ListView rows=ShadowAlertDialog.getLatestAlertDialog().getListView();
                assertEquals(4,rows.getCount());
                rows.performItemClick(null,i,rows.getItemIdAtPosition(i));
                layout(home,390,844);
                int portrait=android.content.pm.ActivityInfo.SCREEN_ORIENTATION_PORTRAIT;
                int auto=android.content.pm.ActivityInfo.SCREEN_ORIENTATION_USER;
                int wide=android.content.pm.ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE;
                assertEquals(i==2?portrait:i==3?auto:wide,OfficeActivity.desktopDirection(a,false));
                assertEquals(i==2?portrait:i==1?wide:auto,OfficeActivity.desktopDirection(a,true));
                assertEquals(initial,a.getRequestedOrientation());
            }
            prefs.edit().putInt("desktop_direction",99).apply();
            assertEquals(android.content.pm.ActivityInfo.SCREEN_ORIENTATION_USER,OfficeActivity.desktopDirection(a,true));
            prefs.edit().remove("desktop_direction").apply();
        } finally {controller.pause().stop().destroy();}
    }

    @Test public void pairingShowsOnlyCancelForOrdinaryDesktopButKeepsLocalVisitReview() throws Exception {
        var controller=Robolectric.buildActivity(PcPairActivity.class).create();
        PcPairActivity page=controller.get();
        Field active=PcPairActivity.class.getDeclaredField("active");
        Field pending=PcPairActivity.class.getDeclaredField("pending");
        Field timing=PcPairActivity.class.getDeclaredField("timing");
        Field generation=PcPairActivity.class.getDeclaredField("generation");
        Method show=PcPairActivity.class.getDeclaredMethod("showCode",int.class,String.class,String.class,PcPairing.class);
        for(Field f:new Field[]{active,pending,timing,generation})f.setAccessible(true);
        show.setAccessible(true);
        active.setBoolean(page,true);
        try {
            for(boolean temporary:new boolean[]{false,true}) {
                var attempt=new PcPairing(page,"192.0.2.81",47993,temporary,PcIdentity.Purpose.CONTROL);
                Field sent=PcPairing.class.getDeclaredField("displayed");
                Field displayed=PcPairing.class.getDeclaredField("visible");
                sent.setAccessible(true);displayed.setAccessible(true);
                sent.setBoolean(attempt,true);
                pending.set(page,attempt);
                timing.set(page,new ConnectionCheck.Timeline());
                int id=generation.getInt(page);
                show.invoke(page,id,"192.0.2.81","测试占位",attempt);
                View panel=dialog();
                AlertDialog prompt=ShadowAlertDialog.getLatestAlertDialog();
                required(panel,"核对安全码");
                required(panel,"测试占位");
                assertTrue((prompt.getWindow().getAttributes().flags &
                        android.view.WindowManager.LayoutParams.FLAG_SECURE)!=0);
                assertEquals(temporary,find(panel,"一致，确认")!=null);
                panel.getViewTreeObserver().dispatchOnPreDraw();
                ShadowLooper.idleMainLooper(40,java.util.concurrent.TimeUnit.MILLISECONDS);
                assertEquals(temporary?1L:0L,((java.util.concurrent.CountDownLatch)displayed.get(attempt)).getCount());
                assertTrue(prompt.getButton(AlertDialog.BUTTON_NEGATIVE).performClick());
                ShadowLooper.idleMainLooper();
                assertNull(pending.get(page));
                assertFalse(prompt.isShowing());
                show.invoke(page,id,"192.0.2.81","过期",attempt);
                assertSame(prompt,ShadowAlertDialog.getLatestAlertDialog());
                assertFalse(prompt.isShowing());
            }
        } finally {active.setBoolean(page,false);controller.destroy();}
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void invitationProgressKeepsOldAddressAndUnrelatedActionsCoveredUntilCancellation()throws Exception {
        var controller=Robolectric.buildActivity(PcPairActivity.class).create();
        PcPairActivity page=controller.get();
        Field active=PcPairActivity.class.getDeclaredField("active");
        Field pending=PcPairActivity.class.getDeclaredField("pending");
        Field timing=PcPairActivity.class.getDeclaredField("timing");
        Method overlay=PcPairActivity.class.getDeclaredMethod("showConnecting",PcPairing.class);
        active.setAccessible(true);pending.setAccessible(true);timing.setAccessible(true);overlay.setAccessible(true);
        active.setBoolean(page,true);
        try {
            ViewGroup content=page.findViewById(android.R.id.content);
            layout(content,390,844);
            View previous=null;
            for(PcIdentity.Purpose purpose:PcIdentity.Purpose.values()) {
                // Build the UI without starting any transport or generating a code.
                var attempt=new PcPairing(page,"192.0.2.81",47993,true,purpose);
                pending.set(page,attempt);
                timing.set(page,new ConnectionCheck.Timeline());
                overlay.invoke(page,attempt);
                layout(content,390,844);
                required(content,purpose==PcIdentity.Purpose.FILES?"正在连接文件":"正在连接桌面");
                required(content,"临时连接 · 不保存配对");
                assertNull(find(content,"添加并核对"));
                assertNull(find(content,"输入电脑地址"));
                if(previous!=null)previous.performClick();
                assertSame(attempt,pending.get(page));
                previous=button(content,"取消");
                if(purpose==PcIdentity.Purpose.VIEW)render(content,"invitation-connecting");
                previous.performClick();
                assertNull(pending.get(page));
                required(content,"输入电脑地址");
            }
        } finally {active.setBoolean(page,false);controller.destroy();}
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void savedPeerSheetsCanBeDismissedWithoutStartingOrChangingAConnection()throws Exception {
        var controller=Robolectric.buildActivity(Activity.class).setup();
        try {
            Activity activity=controller.get();
            HandyWorkspace home=new HandyWorkspace(activity,(action,pc,anchor)->fail(action));
            var pin=new TabletUiTest.Token(35);
            HandyDevices.remember(activity,pin,"tower");
            PictureSettings.viewport(activity,pin,true);
            var ctor=PcIdentity.class.getDeclaredConstructor(Context.class,String.class,
                    java.security.cert.X509Certificate.class,org.bouncycastle.crypto.params.Ed25519PrivateKeyParameters.class);
            ctor.setAccessible(true);
            String address="192.0.2.233";
            // In memory only, no enrollment, network or persistent identity.
            var peer=ctor.newInstance(activity,address,pin,
                    new org.bouncycastle.crypto.params.Ed25519PrivateKeyParameters(new byte[32],0));
            Field peers=HandyWorkspace.class.getDeclaredField("pcPeers");
            peers.setAccessible(true);
            peers.set(home,List.of(new PcIdentity.Entry(peer)));
            home.submit(List.of());
            String label=OfficeTitles.name(activity,pin,address,address);
            layout(home,390,844);
            click(home,"选择 "+label+"，检测中");
            click(home,"设备选项");
            // Use an actual tablet configuration. A detached phone view cannot deliver
            // the posted resize that normally follows a system configuration change.
            Context tablet=context(820,1180,1);
            HandyWorkspace pad=new HandyWorkspace(tablet,(action,pc,anchor)->fail(action));
            peers.set(pad,List.of(new PcIdentity.Entry(peer)));
            pad.submit(List.of());
            layout(pad,820,1180);
            click(pad,"选择 "+label+"，检测中");
            click(pad,"设备选项");
            layout(pad,820,1180);
            for (String[] group:new String[][]{{"画面","修改名称","本机备注","共享发现"},
                    {"连接方式","邀请与诊断","重新授权","移除配对"}}) {
                View previous=null;
                for(String title:group) {
                    View tile=button(pad,title);
                    assertEquals(title,146,tile.getWidth(),1);
                    assertTrue(title,tile.getHeight()>=112);
                    if (previous!=null) {
                        assertSame(previous.getParent(),tile.getParent());
                        assertEquals(12,tile.getLeft()-previous.getRight());
                    }
                    previous=tile;
                }
            }
            render(pad,"peer-options-820");
            layout(pad,820,650);
            render(pad,"compare-menu");
            for(String action:List.of("重新授权","画面")) {
                boolean authorization=action.equals("重新授权");
                click(home,action);
                View form=dialog();
                required(form,authorization?"桌面控制":"画面策略");
                if(authorization)required(form,"文件传输");
                if(!authorization)required(form,"桌面分辨率");
                AlertDialog current=ShadowAlertDialog.getLatestAlertDialog();
                ViewGroup container=current.findViewById(android.R.id.custom);
                View page=container.getChildAt(0);
                if (!authorization) {
                    click(form,"更多设置");
                    click(form,"30 帧/秒");
                    assertTrue(button(form,"30 帧/秒").isSelected());
                    required(form,"保存");
                }
                click(form,authorization?"返回":"取消");
                ShadowLooper.idleMainLooper();
                assertFalse(current.isShowing());
                assertFalse(page.isAttachedToWindow());
                layout(page,390,authorization?360:720);
                if (authorization) {
                    View desktop=button(page,"桌面控制"),files=button(page,"文件传输");
                    assertEquals(112,desktop.getHeight());
                    assertEquals(12,files.getLeft()-desktop.getRight());
                    assertEquals(desktop.getTop(),files.getTop());
                } else {
                    assertEquals(button(page,"取消").getTop(),button(page,"保存").getTop());
                    assertTrue(button(page,"保存").getHeight()>=44);
                    assertTrue(button(page,"保存").getWidth()>=44);
                }
                render(page,authorization?"renew":"display");
                layout(page,520,610);
                render(page,authorization?"renew-tablet":"display-tablet");
                if(authorization) {
                    // The Android dialog caps the sheet at 560 dp including its gutters.
                    // Center the actual view on the 820 x 650 reference surface.
                    android.widget.FrameLayout surface=new android.widget.FrameLayout(tablet);
                    surface.setBackgroundColor(0xff415064);
                    container.removeView(page);
                    surface.addView(page,new android.widget.FrameLayout.LayoutParams(
                            560,ViewGroup.LayoutParams.WRAP_CONTENT,android.view.Gravity.CENTER));
                    layout(surface,820,650);
                    assertTrue(button(page,"桌面控制").getWidth()>=240);
                    assertEquals(560,page.getWidth());
                    render(surface,"compare-renew");
                    surface.removeView(page);
                }
                layout(page,520,310);
                render(page,authorization?"renew-short":"display-short");
                org.robolectric.shadows.ShadowActivity shadow=org.robolectric.shadow.api.Shadow.extract(activity);
                assertNull(shadow.getNextStartedActivity());
            }
            var saved=new PcIdentity.Entry(peer);
            for (PcIdentity.Purpose purpose:List.of(PcIdentity.Purpose.CONTROL,PcIdentity.Purpose.FILES)) {
                click(home,"重新授权");
                View tile=button(dialog(),purpose==PcIdentity.Purpose.CONTROL?"桌面控制":"文件传输");
                tile.performClick();
                tile.performClick();
                org.robolectric.shadows.ShadowActivity shadow=org.robolectric.shadow.api.Shadow.extract(activity);
                android.content.Intent request=shadow.getNextStartedActivity();
                assertNotNull(request);
                assertEquals(PcPairActivity.class.getName(),request.getComponent().getClassName());
                assertEquals(purpose,PcPairActivity.takeRenewal(request,saved));
                assertNull(PcPairActivity.takeRenewal(request,saved));
                assertNull(shadow.getNextStartedActivity());
                android.content.Intent stale=PcPairActivity.renewal(activity,saved,purpose);
                stale.putExtra(PcPairActivity.REVIEW_RENEW,"other");
                assertNull(PcPairActivity.takeRenewal(stale,saved));
                // No record was enrolled. Reject the stale action before opening a socket.
                PcPairing attempt=new PcPairing(activity,address,0,false,purpose,saved);
                assertThrows(java.security.GeneralSecurityException.class,()->attempt.run(code->fail("unexpected pairing")));
            }
            assertThrows(IllegalArgumentException.class,()->PcPairActivity.renewal(activity,saved,PcIdentity.Purpose.VIEW));
        } finally {controller.pause().stop().destroy();}
    }
    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void inviteNeedsCompleteFingerprintAndExplicitReviewBeforeAnyDispatch()throws Exception {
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
            View form=dialog();
            EditText address=(EditText)required(form,"电脑名称或 IP 地址");
            address.setText("https://invalid.test/path");
            assertFalse(button(form,"继续").isEnabled());
            address.setText("192.0.2.22");
            assertTrue(button(form,"继续").isEnabled());
            click(form,"使用邀请链接");
            EditText tentative=(EditText)required(form,"粘贴 Handy 二维码中的链接");
            tentative.setText(prefix);
            click(form,"核对链接");
            required(form,"邀请链接缺少完整证书指纹");
            click(form,"使用邀请链接");
            assertEquals("",tentative.getText().toString());
            assertNull(find(form,"粘贴 Handy 二维码中的链接"));
            click(form,"使用邀请链接");
            View content=dialog();
            EditText input=(EditText)required(content,"粘贴 Handy 二维码中的链接");
            input.setText(prefix+"&fp="+fingerprint);
            click(content,"核对链接");
            assertTrue(sent.isEmpty());
            assertEquals("",input.getText().toString());
            assertNotNull(find(content,"192.0.2.9:47989"));
            assertNull(find(content,"电脑名称或 IP 地址"));
            required(content,"重新选择");
            ViewGroup holder=ShadowAlertDialog.getLatestAlertDialog().findViewById(android.R.id.custom);
            View proposed=holder.getChildAt(0);
            View send=button(content,"使用此地址");
            send.performClick();send.performClick();
            assertEquals(1,sent.size());
            ShadowLooper.idleMainLooper();
            layout(proposed,390,480);
            render(proposed,"invite-review");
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

    @Test public void resultsDistinguishUnconfirmedFromSavedAndNeverRetryOnDismiss()throws Exception {
        FileTransferActivity files=Robolectric.buildActivity(FileTransferActivity.class).get();
        fileField("computer").set(files,"文件测试");
        fileField("host").set(files,"192.0.2.83");
        fileCall(files,"buildUi",new Class<?>[]{});
        FileTransfer.Location folder=new FileTransfer.Location("fixture","授权目录",true,List.of());
        FileTransfer.Page roots=new FileTransfer.Page();
        roots.files.add(new FileTransfer.Entry("授权目录",0,true,folder));
        fileField("folder").set(files,folder);
        fileField("roots").set(files,roots);
        fileField("grantWritable").setBoolean(files,true);
        fileField("writable").setBoolean(files,true);
        FileBrowser.Batch batch=new FileBrowser.Batch(3);
        batch.results.add(new FileBrowser.Result("文档 (1).txt",null));
        batch.results.add(new FileBrowser.Result(null,new FileTransfer.Problem("upload_unconfirmed")));
        batch.succeeded=1;
        fileCall(files,"complete",new Class<?>[]{Exception.class,FileBrowser.Batch.class,List.class,List.class,String.class},
                null,batch,List.of("文档.txt","核对.txt"),null,"授权目录");
        View review=dialog();
        required(review,"已保存为 文档 (1).txt");
        required(review,"回执未确认，请核对后再操作");
        required(review,"未开始");
        click(review,"关闭");
        ShadowLooper.idleMainLooper();
        View root=files.findViewById(android.R.id.content);
        layout(root,390,844);
        required(root,"刷新核对");
        assertFalse(((View)fileField("upload").get(files)).isEnabled());
        click(root,"收起提示");
        assertNull(fileField("unconfirmed").get(files));
        assertNull(fileField("active").get(files));
        assertTrue(((String)fileField("receipts").get(files)).contains("待核对 1 个"));
        click(root,"上次传输结果");
        required(dialog(),"回执未确认，请核对后再操作");
        fileCall(files,"resetLocations",new Class<?>[]{Exception.class},new FileTransfer.Problem("authorization"));
        assertNull(fileField("resultDialog").get(files));
        assertNull(fileField("receipts").get(files));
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
        assertTrue(button(review,"上传到这里").isEnabled());
        assertSame(chosen,fileField("uploads").get(files));
        click(review,"取消上传");
        ShadowLooper.idleMainLooper();
        assertNull(fileField("uploadReview").get(files));
        assertNull(fileField("uploads").get(files));
        assertNull(fileField("active").get(files));
        assertEquals(0,fileField("picking").getInt(files));
    }

    private static void fileSurface(ViewGroup root,int width,int height) {
        View screen=root.getChildAt(0);
        // Detached views don't drain the View.post queue. Run the same
        // follow-up layout as FileTransferActivity's size change listener.
        layout(root,width,height);
        screen.requestLayout();
        ShadowLooper.idleMainLooper();
        layout(root,width,height);
    }

    private static void fileLayout(ViewGroup root,int width,int height) throws Exception {
        fileSurface(root,width,height);
        View select=required(root,"多选");
        assertTrue("missing header in "+width+"x"+height,select.getWidth()>0&&select.getHeight()>=44);
        View title=required(root,"文件传输");
        assertEquals("center the page title over both panes",width,title.getLeft()+title.getRight()+2*((View)title.getParent()).getLeft(),1);
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void transferOnlyPageKeepsTitleAndControlsWhenResized()throws Exception {
        FileTransferActivity files=Robolectric.buildActivity(FileTransferActivity.class).get();
        HandyUi.preferences(files).edit().putString("theme","dark").apply();
        fileField("computer").set(files,"文件传输");
        fileField("host").set(files,"192.0.2.89");
        fileCall(files,"buildUi",new Class<?>[]{});
        FileTransfer.Location folder=new FileTransfer.Location("transfer","传输目录",true,List.of());
        FileTransfer.Page roots=new FileTransfer.Page();
        roots.files.add(new FileTransfer.Entry("传输目录",0,true,folder));
        FileTransfer.Page page=new FileTransfer.Page();
        page.files.add(new FileTransfer.Entry("合成目录",0,true,null));
        page.files.add(new FileTransfer.Entry("很长的文件名称-中英文混合-001.bin",0));
        page.files.add(new FileTransfer.Entry("样本.bin",0));
        fileField("folder").set(files,folder);
        fileField("roots").set(files,roots);
        fileField("page").set(files,page);
        fileField("grantWritable").setBoolean(files,true);
        fileField("writable").setBoolean(files,true);
        fileCall(files,"busy",new Class<?>[]{boolean.class},false);
        fileCall(files,"showHint",new Class<?>[]{});
        ViewGroup root=files.findViewById(android.R.id.content);
        for(int[] size:new int[][]{{1180,820},{820,1180},{390,844},{320,488},{667,320}}) {
            fileLayout(root,size[0],size[1]);
            assertNull(find(root,"所有位置"));
            assertNull(find(root,"只读"));
            assertTrue(((TextView)fileField("status").get(files)).getText().toString().contains("仅传输目录"));
            for(String action:new String[]{"上传文件","刷新目录","刷新位置"}) {
                TextView v=(TextView)required(root,action);
                assertTrue(action+" @ "+size[0],v.isEnabled() && v.getHeight()>=44 && v.getWidth()>=44);
                assertTrue(action,v.getRight()<=((View)v.getParent()).getWidth());
                assertEquals(action,0,v.getLayout().getEllipsisCount(v.getLineCount()-1));
            }
            assertSame(page,fileField("page").get(files));
            assertNull(fileField("active").get(files));
            if(size[0]>=800 || size[0]==390) render(root,"files-reference-"+size[0]+"-dark");
        }
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void invitationFileRevocationClearsActionsAndDoesNotSuggestPermanentRights()throws Exception {
        revokedFilePage(new FileTransfer.Problem("authorization"),false);
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void invitationFileIdentityChangeRetiresChooserAndOldViewsAcrossRotation()throws Exception {
        javax.net.ssl.SSLHandshakeException handshake=new javax.net.ssl.SSLHandshakeException("fixture");
        handshake.initCause(new OfficeAuth.PinMismatch());
        assertTrue(FileTransferActivity.invalidatesLocation(new java.io.IOException(handshake)));
        assertFalse(FileTransferActivity.identityLost(new javax.net.ssl.SSLException("lost connection")));
        assertFalse(FileTransferActivity.identityLost(new java.net.SocketTimeoutException()));
        revokedFilePage(handshake,true);
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void interruptedInvitationRetiresOnlyTheTemporaryFilePage()throws Exception {
        java.net.SocketTimeoutException timeout=new java.net.SocketTimeoutException("fixture");
        for(Exception failure:List.of(timeout,new java.io.EOFException(),new java.net.ConnectException(),
                new java.io.IOException(new javax.net.ssl.SSLException("fixture")),new java.net.UnknownHostException())) {
            assertTrue(FileTransferActivity.connectionLost(failure));
            assertFalse(FileTransferActivity.deniedAccess(failure));
            assertFalse(FileTransferActivity.identityLost(failure));
        }
        assertFalse(FileTransferActivity.connectionLost(new java.io.IOException("local provider")));
        for (String code:List.of("cancelled","phone_storage","local_source","upload_unconfirmed","authorization"))
            assertFalse(FileTransferActivity.connectionLost(new FileTransfer.Problem(code)));
        assertFalse(FileTransferActivity.connectionLost(new java.io.IOException(new OfficeAuth.PinMismatch())));
        FileTransfer.Problem cleanup=new FileTransfer.Problem("cleanup_failed");
        cleanup.initCause(new java.net.SocketException("fixture"));
        assertTrue(FileTransferActivity.connectionLost(cleanup));
        revokedFilePage(timeout,false);
        revokedFilePage(cleanup,false);
        FileTransferActivity regular=listedFiles();
        fileCall(regular,"resetLocations",new Class<?>[]{Exception.class},timeout);
        assertFalse((boolean)fileCall(regular,"visitEnded",new Class<?>[]{}));
        assertTrue(((View)fileField("retry").get(regular)).isEnabled());
    }

    private void revokedFilePage(Exception denied,boolean identityChange)throws Exception {
        boolean transport=FileTransferActivity.connectionLost(denied);
        FileTransferActivity files=Robolectric.buildActivity(FileTransferActivity.class).get();
        var pin=new TabletUiTest.Token(90);
        var identity=PcIdentity.beginPair(files,"192.0.2.88",true);
        var one=identity.temporary(pin,"A".repeat(43),PcIdentity.Purpose.FILES);
        PcIdentity.Temporary.claim(one.offer(),true);
        try {
            fileField("computer").set(files,"临时邀请 · 仅文件");
            fileField("host").set(files,"192.0.2.88");
            fileField("invitation").set(files,one);
            fileCall(files,"buildUi",new Class<?>[]{});
            ViewGroup root=files.findViewById(android.R.id.content);
            FileTransfer.Location folder=new FileTransfer.Location("fixture","本次目录",true,List.of());
            FileTransfer.Page roots=new FileTransfer.Page();
            roots.files.add(new FileTransfer.Entry("本次目录",0,true,folder));
            FileTransfer.Page page=new FileTransfer.Page();
            page.files.add(new FileTransfer.Entry("样本.txt",12));
            fileField("folder").set(files,folder);
            fileField("roots").set(files,roots);
            fileField("page").set(files,page);
            fileCall(files,"busy",new Class<?>[]{boolean.class},false);
            fileLayout(root,390,844);
            assertNotNull(find(root,"样本.txt"));
            int request=fileField("PICK_UPLOAD").getInt(null);
            fileField("picking").setInt(files,request);
            fileField("checkingPicker").setBoolean(files,true);
            fileField("selecting").setBoolean(files,true);
            fileField("unconfirmed").set(files,"本次目录 / 样本.txt");
            fileField("uploads").set(files,new java.util.ArrayList<>(List.of(android.net.Uri.parse("content://example/fixture"))));
            fileCall(files,"resetLocations",new Class<?>[]{Exception.class},denied);
            String reason=(String)fileCall(files,"failure",new Class<?>[]{Exception.class},denied);
            assertTrue(reason,reason.contains(transport?"向机主确认邀请":"临时共享"));
            assertEquals(transport,fileField("visitInterrupted").getBoolean(files));
            if (transport) assertFalse(reason.contains("失效"));
            if ("cleanup_failed".equals(denied.getMessage())) assertTrue(reason.contains("不完整的文件"));
            if(identityChange)assertTrue(reason.contains("身份"));
            assertFalse(reason.contains("设备与权限"));
            fileCall(files,"showStatus",new Class<?>[]{String.class,boolean.class},reason,true);
            assertEquals(0,fileField("picking").getInt(files));
            files.onActivityResult(request,android.app.Activity.RESULT_OK,
                    new android.content.Intent().setData(android.net.Uri.parse("content://example/late")));
            assertNull(fileField("uploads").get(files));
            assertNull(fileField("unconfirmed").get(files));
            assertFalse(fileField("checkingPicker").getBoolean(files));
            assertFalse(fileField("selecting").getBoolean(files));
            assertNull(fileField("active").get(files));
            for(int[] size:new int[][]{{844,344},{1180,820},{390,844}}) {
                fileSurface(root,size[0],size[1]);
                assertNull(find(root,"多选"));
                assertNull(find(root,"样本.txt"));
                assertNull(fileField("folder").get(files));
                assertTrue(((FileTransfer.Page)fileField("roots").get(files)).files.isEmpty());
                required(root,transport?"临时文件连接中断":"本次文件访问未获准或已结束");
                assertNull(find(root,"刷新状态"));
                assertFalse(((View)fileField("refresh").get(files)).isEnabled());
                assertEquals(View.GONE,((View)fileField("controls").get(files)).getVisibility());
                assertEquals(View.GONE,((View)fileField("rail").get(files)).getVisibility());
                required(root,"关闭");
                required(root,reason);
                assertFalse(((View)fileField("retry").get(files)).isEnabled());
                if(identityChange && size[0]==1180)render(root,"invitation-files-identity-ended");
            }
            if(transport) {
                if(denied instanceof java.net.SocketTimeoutException)render(root,"invitation-files-interrupted");
            } else if(!identityChange)render(root,"invitation-files-ended");
        } finally {one.close();}
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void invitationFileConnectionCoversActionsUntilReadyAndDisarmsAnOldCancel()throws Exception {
        // Do not call onCreate, openFirstPage or a transport. This covers the UI lifetime only.
        FileTransferActivity files=Robolectric.buildActivity(FileTransferActivity.class).get();
        fileField("computer").set(files,"测试电脑");
        fileField("host").set(files,"192.0.2.86");
        fileCall(files,"buildUi",new Class<?>[]{});
        ViewGroup root=files.findViewById(android.R.id.content);
        View content=root.getChildAt(0);
        fileCall(files,"showConnecting",new Class<?>[]{});
        layout(root,390,844);
        assertEquals(View.INVISIBLE,content.getVisibility());
        required(root,"正在连接文件");
        View old=button(root,"取消");
        assertTrue(old.getHeight()>=48 && old.getWidth()>=124);
        render(root,"file-connecting");
        fileCall(files,"hideConnecting",new Class<?>[]{});
        assertEquals(View.VISIBLE,content.getVisibility());
        assertNull(find(root,"正在连接文件"));
        old.performClick();
        assertFalse(files.isFinishing());
        fileCall(files,"showConnecting",new Class<?>[]{});
        layout(root,844,344);
        required(root,"正在连接文件");
        click(root,"取消");
        assertTrue(files.isFinishing());
    }

    private static FileTransferActivity listedFiles()throws Exception {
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
        fileCall(files,"showHint",new Class<?>[]{});
        return files;
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void fileLocationsShowOnlyApplicableActionsAndDropOldPathMenus()throws Exception {
        FileTransferActivity files=listedFiles();
        FileTransfer.Location volume=(FileTransfer.Location)fileField("folder").get(files);
        FileTransfer.Page roots=(FileTransfer.Page)fileField("roots").get(files);
        FileTransfer.Page page=(FileTransfer.Page)fileField("page").get(files);
        ViewGroup root=files.findViewById(android.R.id.content);
        fileField("device").setBoolean(files,true);
        fileField("grantWritable").setBoolean(files,true);
        fileField("folder").set(files,null);
        fileField("page").set(files,roots);
        fileCall(files,"busy",new Class<?>[]{boolean.class},false);
        fileSurface(root,390,660);
        TextView location=(TextView)fileField("target").get(files);
        assertEquals("所有位置",location.getText().toString());
        assertEquals(android.text.TextUtils.TruncateAt.MIDDLE,location.getEllipsize());
        assertFalse(location.isEnabled());
        assertEquals(View.GONE,((View)fileField("upload").get(files)).getVisibility());
        assertEquals(View.GONE,((View)fileField("access").get(files)).getVisibility());
        assertTrue(button(root,"刷新位置").isEnabled());
        render(root,"files-roots");
        FileTransfer.Location here=volume.child("资料").child("当前目录");
        fileField("folder").set(files,here);
        fileField("page").set(files,page);
        fileCall(files,"busy",new Class<?>[]{boolean.class},false);
        fileLayout(root,390,660);
        assertEquals(here.breadcrumb(),location.getText().toString());
        assertTrue(location.isEnabled() && location.getHeight()>=44);
        assertEquals(android.text.TextUtils.TruncateAt.START,location.getEllipsize());
        assertEquals(View.VISIBLE,((View)fileField("access").get(files)).getVisibility());
        assertFalse(button(root,"上传文件").isEnabled());
        render(root,"files-readonly-child");
        android.widget.PopupMenu menu=(android.widget.PopupMenu)fileCall(files,"ancestorMenu",
                new Class<?>[]{FileTransfer.Location.class},here);
        fileField("pathMenu").set(files,menu);
        assertEquals(4,menu.getMenu().size());
        String[] labels={"所有位置","授权目录","资料","当前目录"};
        for(int i=0;i<labels.length;i++) assertEquals(labels[i],menu.getMenu().getItem(i).getTitle());
        fileCall(files,"resetLocations",new Class<?>[]{Exception.class},new FileTransfer.Problem("authorization"));
        assertNull(fileField("pathMenu").get(files));
        assertFalse(menu.getMenu().performIdentifierAction(2,0));
        assertNull(fileField("active").get(files));
        assertNull(fileField("folder").get(files));
    }

    @Test public void revokeDismissesDownloadReviewAndInvalidatesItsConfirmation()throws Exception {
        FileTransferActivity files=listedFiles();
        FileTransfer.Page page=(FileTransfer.Page)fileField("page").get(files);
        ViewGroup root=files.findViewById(android.R.id.content);
        fileLayout(root,390,844);
        click(root,"多选");
        fileCall(files,"open",new Class<?>[]{FileTransfer.Entry.class},page.files.get(1));
        click(root,"下载 (1)");
        View confirm=button(dialog(),"选保存位置");
        AlertDialog review=(AlertDialog)fileField("downloadReview").get(files);
        assertTrue(review.isShowing());
        fileCall(files,"resetLocations",new Class<?>[]{Exception.class},new FileTransfer.Problem("authorization"));
        ShadowLooper.idleMainLooper();
        assertFalse(review.isShowing());
        assertNull(fileField("downloadReview").get(files));
        confirm.performClick();
        ShadowLooper.idleMainLooper();
        assertEquals(0,fileField("picking").getInt(files));
        assertNull(fileField("approvedDownloads").get(files));
        assertNull(fileField("active").get(files));
    }

    @Test public void singleFileOpensOneSystemFolderPickerWithoutEnteringSelection()throws Exception {
        FileTransferActivity files=listedFiles();
        FileTransfer.Page page=(FileTransfer.Page)fileField("page").get(files);
        FileBrowser.Selection selected=(FileBrowser.Selection)fileField("selected").get(files);
        org.robolectric.shadows.ShadowActivity shadow=org.robolectric.shadow.api.Shadow.extract(files);
        fileCall(files,"open",new Class<?>[]{FileTransfer.Entry.class},page.files.get(1));
        android.content.Intent pick=shadow.getNextStartedActivity();
        assertNotNull(pick);
        assertEquals(android.content.Intent.ACTION_OPEN_DOCUMENT_TREE,pick.getAction());
        assertEquals(0,pick.getFlags() & android.content.Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
        assertNull(fileField("downloadReview").get(files));
        assertEquals(0,selected.size());
        assertFalse(fileField("selecting").getBoolean(files));
        int one=fileField("DOWNLOAD_ONE").getInt(null);
        assertEquals(one,fileField("picking").getInt(files));
        assertEquals(Boolean.TRUE,fileCall(files,"currentDownload",new Class<?>[]{int.class},one));
        List<?> approved=(List<?>)fileField("approvedDownloads").get(files);
        assertEquals(1,approved.size());
        assertSame(page.files.get(1),((FileBrowser.Download)approved.get(0)).file);
        fileCall(files,"open",new Class<?>[]{FileTransfer.Entry.class},page.files.get(2));
        assertNull(shadow.getNextStartedActivity());
        files.onActivityResult(fileField("DOWNLOAD_TREE").getInt(null),Activity.RESULT_CANCELED,null);
        assertSame(approved,fileField("approvedDownloads").get(files));
        page.files.set(1,new FileTransfer.Entry("甲.txt",17));
        assertEquals(Boolean.FALSE,fileCall(files,"currentDownload",new Class<?>[]{int.class},one));
        fileCall(files,"resetLocations",new Class<?>[]{Exception.class},new FileTransfer.Problem("authorization"));
        assertNull(fileField("approvedDownloads").get(files));
        files.onActivityResult(one,Activity.RESULT_OK,
                new android.content.Intent().setData(android.net.Uri.parse("content://example/late")));
        assertNull(fileField("active").get(files));
        assertEquals(0,selected.size());
    }

    @Test public void explicitMultiSelectReviewsEvenOneAndNeverSubstitutesAnotherRow()throws Exception {
        FileTransferActivity files=listedFiles();
        FileTransfer.Page page=(FileTransfer.Page)fileField("page").get(files);
        FileTransfer.Location folder=(FileTransfer.Location)fileField("folder").get(files);
        FileBrowser.Selection selected=(FileBrowser.Selection)fileField("selected").get(files);
        ViewGroup root=files.findViewById(android.R.id.content);
        fileLayout(root,390,844);
        org.robolectric.shadows.ShadowActivity shadow=org.robolectric.shadow.api.Shadow.extract(files);
        click(root,"多选");
        fileCall(files,"open",new Class<?>[]{FileTransfer.Entry.class},page.files.get(1));
        assertNull(shadow.getNextStartedActivity());
        click(root,"下载 (1)");
        View review=dialog();
        required(review,"甲.txt");
        assertNull(shadow.getNextStartedActivity());
        click(review,"选保存位置");
        ShadowLooper.idleMainLooper();
        assertEquals(android.content.Intent.ACTION_OPEN_DOCUMENT_TREE,shadow.getNextStartedActivity().getAction());
        int group=fileField("DOWNLOAD_TREE").getInt(null);
        assertEquals(Boolean.TRUE,fileCall(files,"currentDownload",new Class<?>[]{int.class},group));
        selected.clear();
        selected.toggle(folder,page.files.get(2));
        assertEquals(Boolean.FALSE,fileCall(files,"currentDownload",new Class<?>[]{int.class},group));
        assertEquals(Boolean.FALSE,fileCall(files,"currentDownload",new Class<?>[]{int.class},
                fileField("DOWNLOAD_ONE").getInt(null)));
        assertNull(fileField("active").get(files));
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void multipleFileReviewsKeepTheirOwnFolderAndNeverOpenAPickerOnCancel()throws Exception {
        FileTransferActivity files=listedFiles();
        FileTransfer.Page page=(FileTransfer.Page)fileField("page").get(files);
        FileTransfer.Location folder=(FileTransfer.Location)fileField("folder").get(files);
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
        assertFalse(fileField("selecting").getBoolean(files));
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

    // Bind page results directly. No Activity lifecycle, provider, real URI or network.
    private static void fileResult(FileTransferActivity files,FileTransfer session,FileTransfer.Page roots,
                                   FileTransfer.Location target,FileTransfer.Page page,int start,String notice)throws Exception {
        Runnable bind=(Runnable)fileCall(files,"display",new Class<?>[]{FileTransfer.class,FileTransfer.Page.class,
                FileTransfer.Location.class,FileTransfer.Page.class,int.class,String.class},
                session,roots,target,page,start,notice);
        bind.run();
        assertNull(fileField("active").get(files));
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void fileSelectionReviewAndNarrowerGrantsKeepTheCurrentFolderClear()throws Exception {
        for(int[] size:new int[][]{{667,320},{393,785},{844,390},{1180,820},{820,1180}}) {
            int w=size[0],h=size[1];
            FileTransferActivity files=Robolectric.buildActivity(FileTransferActivity.class).get();
            HandyUi.preferences(files).edit().putString("theme",w==844||w==820?"dark":"light").apply();
            fileField("computer").set(files,"工作室主机");
            fileField("host").set(files,"192.0.2.83");
            fileCall(files,"buildUi",new Class<?>[]{});
            ViewGroup root=files.findViewById(android.R.id.content);
            FileTransfer session=new FileTransfer();
            session.protocol=FileTransfer.Protocol.V2;
            session.device=session.writable=true;
            FileTransfer.Location transfer=new FileTransfer.Location("transfer","传输目录",true,List.of());
            FileTransfer.Location volume=new FileTransfer.Location("disk","工作磁盘",true,List.of());
            FileTransfer.Location dest=volume.child("收件箱");
            FileTransfer.Page roots=new FileTransfer.Page();
            roots.files.add(new FileTransfer.Entry(transfer.label,0,true,transfer));
            roots.files.add(new FileTransfer.Entry(volume.label,0,true,volume));
            fileResult(files,session,roots,null,roots,0,"");
            fileSurface(root,w,h);
            if(w==393)render(root,"transfer-roots-"+w);
            FileTransfer.Page first=new FileTransfer.Page();
            first.files.add(new FileTransfer.Entry("收件箱",0,true,null));
            first.files.add(new FileTransfer.Entry("项目说明.txt",1252));
            first.more=true;
            fileResult(files,session,roots,volume,first,0,"");
            fileSurface(root,w,h);
            click(root,"多选");
            click(root,"本页全选");
            FileTransfer.Page second=new FileTransfer.Page();
            second.files.add(new FileTransfer.Entry("会议记录.txt",3671));
            fileResult(files,session,roots,volume,second,2,"");
            fileSurface(root,w,h);
            click(root,"本页全选");
            fileResult(files,session,roots,volume,first,0,"");
            fileSurface(root,w,h);
            FileBrowser.Selection selected=(FileBrowser.Selection)fileField("selected").get(files);
            assertTrue(selected.checked(volume,first.files.get(1)));
            assertTrue(selected.checked(volume,second.files.get(0)));
            assertTrue(button(root,"下载 (2)").isEnabled());
            if(w==393||w==844||w==1180)render(root,"transfer-selected-"+w);
            click(root,"取消多选");
            assertEquals(0,selected.size());
            if(w==393||w==844)continue;
            ArrayList<android.net.Uri> uploads=new ArrayList<>(List.of(android.net.Uri.EMPTY,android.net.Uri.EMPTY));
            fileField("uploads").set(files,uploads);
            FileTransfer.Page inbox=new FileTransfer.Page();
            inbox.files.add(new FileTransfer.Entry("项目说明.txt",1210));
            fileResult(files,session,roots,dest,inbox,0,"");
            fileSurface(root,w,h);
            assertSame(uploads,fileField("uploads").get(files));
            assertTrue(button(root,"上传到这里").isEnabled());
            assertEquals(dest.breadcrumb(),((TextView)fileField("target").get(files)).getText().toString());
            if(w==667||w==1180)render(root,"transfer-destination-"+w);
            if(w==1180)continue;

            // Inject just the post-upload list result, without starting an upload.
            fileField("uploads").set(files,null);
            fileField("receipts").set(files,"已上传 2 个");
            inbox.files.add(new FileTransfer.Entry("项目说明 (1).txt",1252));
            inbox.files.add(new FileTransfer.Entry("会议记录.txt",3671));
            fileResult(files,session,roots,dest,inbox,0,"已上传 2 个");
            fileSurface(root,w,h);
            assertTrue(required(root,"上次传输结果").isEnabled());
            render(root,"transfer-receipt-"+w);

            // This destination disappeared. A different writable root is not a substitute.
            fileField("uploads").set(files,uploads);
            FileTransfer.Page limited=new FileTransfer.Page();
            limited.files.add(roots.files.get(0));
            session.device=false;
            fileResult(files,session,limited,transfer,new FileTransfer.Page(),0,"");
            fileSurface(root,w,h);
            assertNull(fileField("uploads").get(files));
            assertNull(fileField("receipts").get(files));
            assertNull(find(root,"上传到这里"));
            assertNull(find(root,"项目说明.txt"));
            assertTrue(((TextView)fileField("status").get(files)).getText().toString().contains("目标权限已变"));
            render(root,"transfer-revoked-"+w);
        }
    }
}
