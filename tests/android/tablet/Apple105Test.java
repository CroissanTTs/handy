package com.limelight.control;

import android.app.Activity;
import android.app.Application;
import android.content.Context;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import static org.junit.Assert.*;

/** Only detached workspaces, never a paired desktop or a user microphone. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk=34,application=Application.class,qualifiers="sw390dp-w390dp-h844dp-port-mdpi")
public class Apple105Test {
    private Activity a() {
        return Robolectric.buildActivity(Activity.class).create().get();
    }
    private static void layout(View page,int w,int h) {
        for(int i=0;i<3;i++) {
            page.measure(View.MeasureSpec.makeMeasureSpec(w,View.MeasureSpec.EXACTLY),
                    View.MeasureSpec.makeMeasureSpec(h,View.MeasureSpec.EXACTLY));
            page.layout(0,0,w,h);
        }
    }
    private static View find(View root,String name) {
        if(root.getVisibility()!=View.VISIBLE)return null;
        if(name.equals(root.getContentDescription())||root instanceof TextView&&name.equals(((TextView)root).getText().toString()))return root;
        if(root instanceof ViewGroup group)for(int i=0;i<group.getChildCount();i++) {
            View found=find(group.getChildAt(i),name);
            if(found!=null)return found;
        }
        return null;
    }
    private static View require(View root,String name) {
        View v=find(root,name);
        assertNotNull(name,v);
        return v;
    }
    private static void tap(View page,String name) {
        View hit=require(page,name);
        while(!hit.isClickable()&&hit.getParent() instanceof View)hit=(View)hit.getParent();
        assertTrue(name,hit.isEnabled()&&hit.performClick());
    }
    @Test public void onlyUntouchedLibrariesOfferTheSixDefaults() throws Exception {
        Activity a=a();
        for(boolean mac:new boolean[]{false,true}) {
            var prefs=a.getSharedPreferences(ComboLibrary.store(mac),Context.MODE_PRIVATE);
            prefs.edit().clear().commit();
            JSONArray initial=ComboLibrary.read(a,mac);
            assertEquals(6,initial.length());
            assertFalse(prefs.contains("layout_v1"));
            String[] codes={mac?"CMD+SPACE":"WIN+S","CTRL+U",mac?"CMD+C":"CTRL+C",mac?"CMD+V":"CTRL+V","TAB","ENTER"};
            for(int i=0;i<6;i++)assertEquals("key "+codes[i],initial.getJSONObject(i).getString("macro"));
            assertEquals("search",initial.getJSONObject(0).getString("icon"));
            assertEquals("paste",initial.getJSONObject(3).getString("icon"));
            assertTrue(PasteShortcut.saved(mac,Macro.parse(initial.getJSONObject(3).getString("macro"))));
            ComboLibrary.write(a,mac,new JSONArray());
            assertEquals(0,ComboLibrary.read(a,mac).length());
        }
    }
    @Test public void presetsAppendOnlyMissingDraftEntriesOnTheCurrentTarget() throws Exception {
        Activity a=a();
        JSONArray original=new JSONArray().put(ComboLibrary.entry("自有操作","key ENTER",false))
                .put(ComboLibrary.entry("复制","key F4",false))
                .put(ComboLibrary.entry("查找","key META+S",false));
        ComboLibrary.write(a,false,original);
        ComboLibrary.write(a,true,new JSONArray());
        int[] saves={0};
        ShortcutList page=new ShortcutList(a,false,()->saves[0]++);
        layout(page,390,680);
        tap(page,"预设");layout(page,390,680);
        assertFalse(require(page,"已添加，系统搜索").isEnabled());
        assertFalse(require(page,"已添加，复制").isEnabled());
        tap(page,"全部添加");layout(page,390,680);
        tap(page,"返回");layout(page,390,680);
        assertEquals(original.toString(),ComboLibrary.read(a,false).toString());
        assertEquals(0,saves[0]);
        tap(page,"保存全部快捷操作");
        assertEquals(1,saves[0]);
        JSONArray items=ComboLibrary.read(a,false);
        assertEquals(6,items.length());
        for(int i=0;i<3;i++)assertEquals(original.get(i).toString(),items.get(i).toString());
        assertEquals("key CTRL+U",items.getJSONObject(3).getString("macro"));
        assertEquals("key CTRL+V",items.getJSONObject(4).getString("macro"));
        assertEquals("key TAB",items.getJSONObject(5).getString("macro"));
        assertEquals(0,ComboLibrary.read(a,true).length());
    }
    @Test public void iconIsOnlyPresentationAndDoesNotChangePaste() throws Exception {
        Activity a=a();
        ComboLibrary.write(a,true,new JSONArray().put(ComboLibrary.entry("粘贴","key CMD+V",true)));
        ShortcutList page=new ShortcutList(a,true,()->{});
        layout(page,390,720);
        tap(page,"粘贴");layout(page,390,720);
        tap(page,"图标，复制");tap(page,"完成");layout(page,390,720);
        assertFalse(ComboLibrary.read(a,true).getJSONObject(0).has("icon"));
        tap(page,"保存全部快捷操作");
        JSONObject stored=ComboLibrary.read(a,true).getJSONObject(0);
        assertEquals("copy",stored.getString("icon"));
        assertTrue(PasteShortcut.saved(true,Macro.parse(stored.getString("macro"))));
        assertEquals("粘贴",ComboLibrary.title(stored,true));
    }
    @Test public void presetGridResizesAndLimitsOnlyTheFullDraft() throws Exception {
        Activity a=a();
        JSONArray saved=new JSONArray();
        for(int i=0;i<47;i++)saved.put(ComboLibrary.entry("操作 "+i,"key F8",false));
        ComboLibrary.write(a,false,saved);
        ShortcutList list=new ShortcutList(a,false,()->{});
        layout(list,390,680);
        tap(list,"预设");
        for(int[] size:new int[][]{{320,568},{844,278},{390,700},{280,400}}) {
            layout(list,size[0],size[1]);
            View card=require(list,"添加，系统搜索");
            assertTrue(card.getWidth()>=130&&card.getHeight()>=108);
            assertTrue(card.getRight()<=size[0]);
            assertFalse(require(list,"全部添加").isEnabled());
            assertTrue(require(list,"添加，复制").isEnabled());
        }
        tap(list,"添加，复制");layout(list,390,680);
        assertFalse(require(list,"已添加，复制").isEnabled());
        assertFalse(require(list,"添加，系统搜索").isEnabled());
        tap(list,"返回");layout(list,390,680);
        assertEquals(47,ComboLibrary.read(a,false).length());
        tap(list,"保存全部快捷操作");
        JSONArray result=ComboLibrary.read(a,false);
        assertEquals(48,result.length());
        assertEquals("key CTRL+C",result.getJSONObject(47).getString("macro"));
    }
    @Test public void compactIconsRetainModifiersAndRespectCustomText() throws Exception {
        Activity a=a();
        for(String suffix:new String[]{"LEFT","RIGHT","UP","DOWN","TAB","ENTER"}) {
            JSONObject keys=ComboLibrary.entry("","key CTRL+"+suffix,false);
            TextView button=new TextView(a);
            ShortcutArt.favorite(button,keys,false);
            assertEquals("Ctrl+",button.getText().toString());
            assertEquals(21,button.getCompoundDrawablesRelative()[2].getBounds().width());
            assertEquals(0,ShortcutArt.resource(ComboLibrary.entry("自定义","key CTRL+"+suffix,false)));
            keys.put("icon","text");
            assertEquals(0,ShortcutArt.resource(keys));
        }
        ShortcutArt.Picker picker=new ShortcutArt.Picker(a);
        layout(picker,320,44);
        View icon=require(picker,"图标，复制");
        assertTrue(icon.getHeight()>=44&&icon.getWidth()>=44);
    }
    private static void set(Object instance,String key,Object value) throws Exception {
        java.lang.reflect.Field field=instance.getClass().getDeclaredField(key);
        field.setAccessible(true);
        field.set(instance,value);
    }
    /** Synthetic capability flags only. Never click Start or open an audio device. */
    @Test public void microphoneRequiresTheDisplayedAuthorizedSessionAndShowsRetryInBothEntries() throws Exception {
        OfficeActivity page=Robolectric.buildActivity(OfficeActivity.class).get();
        TabletUiTest.Token token=new TabletUiTest.Token(83);
        set(page,"pin",token);
        set(page,"pcName","模拟工作电脑");
        set(page,"resumed",true);
        android.widget.FrameLayout root=new android.widget.FrameLayout(page) {
            @Override public boolean isShown() {return true;}
        };
        layout(root,320,412);
        set(page,"chrome",root);
        OfficeActivity.Session owner=new OfficeActivity.Session(page,"test.invalid",token);
        set(page,"session",owner);
        owner.firstRendered=owner.display=owner.controlsEnabled=true;
        OfficeMicrophone mic=new OfficeMicrophone(page);
        try {
            assertNull(mic.action(owner,root,()->{}));
            OfficeConnection c=owner.connection;
            for(String key:new String[]{"savedPcPeer","version4","pcInput","authenticatedVersion2",
                    "inputBound","desiredDisplay","displayStage","micPainted","inputReady"})set(c,key,true);
            set(c,"secondary",new OfficeChannel());
            set(c,"retainedPairing",(java.util.function.BooleanSupplier)()->true);
            assertNull(mic.action(owner,root,()->{}));
            set(c,"micParent","sample");
            assertTrue(page.canShowMicrophone(owner));
            View action=mic.action(owner,root,()->{});
            layout(action,320,52);
            assertTrue(action.getMinimumHeight()>=44);
            assertNotNull(require(action,"开启麦克风"));
            for(String key:new String[]{"windowsLogin","displayOnly","controllerOnly","temporaryPcPeer","pauseWanted"}) {
                set(c,key,true);
                assertNull(key,mic.action(owner,root,()->{}));
                set(c,key,false);
            }
            set(c,"retainedPairing",(java.util.function.BooleanSupplier)()->false);
            assertNull(mic.action(owner,root,()->{}));
            set(c,"retainedPairing",(java.util.function.BooleanSupplier)()->true);
            set(mic,"retry",owner);set(mic,"reason","模拟连接已关闭");
            for(int i=0;i<2;i++) {
                View retry=mic.action(owner,root,()->{});
                assertNotNull(require(retry,"重试麦克风"));
                assertNotNull(require(retry,"模拟连接已关闭"));
            }
            owner.controlsEnabled=false;
            assertNull(mic.action(owner,root,()->{}));
        } finally {mic.detach();owner.close();}
    }
    @Test public void microphoneBadgeFitsNarrowWindowsAndStopsWithoutSpeechOrAudio() throws Exception {
        OfficeActivity page=Robolectric.buildActivity(OfficeActivity.class).get();
        OfficeMicrophone mic=new OfficeMicrophone(page);
        OfficeActivity.Session owner=new OfficeActivity.Session(page,"test.invalid",new TabletUiTest.Token(96));
        android.widget.FrameLayout root=new android.widget.FrameLayout(page);
        String name="一台用于验证窄窗口和特别长名字的办公电脑";
        try {
            for(int width:new int[]{280,390,768}) {
                layout(root,width,320);
                set(mic,"active",owner);
                java.lang.reflect.Method show=OfficeMicrophone.class.getDeclaredMethod("showBadge",android.widget.FrameLayout.class,String.class);
                show.setAccessible(true);
                show.invoke(mic,root,name);
                layout(root,width,320);
                View chip=root.getChildAt(0);
                assertTrue(chip.getHeight()>=44&&chip.getWidth()<=width-24&&chip.getTop()>=44);
                assertEquals(android.text.TextUtils.TruncateAt.MIDDLE,((TextView)require(chip,name)).getEllipsize());
                assertNotNull(require(chip,"连接中 · 取消"));
                set(mic,"live",true);
                var update=OfficeMicrophone.class.getDeclaredMethod("updateBadge",com.limelight.ui.HandyUi.class,String.class);
                update.setAccessible(true);update.invoke(mic,com.limelight.ui.HandyUi.of(page),name);
                layout(root,width,320);
                assertNotNull(require(chip,"静音"));
                assertTrue(chip.performClick());
                assertEquals(0,root.getChildCount());
            }
        } finally {mic.detach();owner.close();}
    }
    @Test public void listeningAndSpeechEntryCannotShareTheMic() {
        assertTrue(SpeechPanel.reserveRemoteMic());
        try {assertFalse(SpeechPanel.reserveRemoteMic());}finally {SpeechPanel.freeRemoteMic();}
        assertTrue(SpeechPanel.reserveRemoteMic());
        SpeechPanel.freeRemoteMic();
    }
}
