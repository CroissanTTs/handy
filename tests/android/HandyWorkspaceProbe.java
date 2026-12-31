package org.handy.fixture;

import android.app.Instrumentation;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.os.Bundle;
import android.view.ContextThemeWrapper;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;

import java.io.FileOutputStream;
import java.lang.reflect.Proxy;
import java.math.BigInteger;
import java.security.Principal;
import java.security.PublicKey;
import java.security.cert.X509Certificate;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.concurrent.atomic.AtomicReference;
import static org.handy.fixture.HandyAppProbe.call;

/** Only detached native views in the throwaway instrumentation build. No service, network or settings activity. */
final class HandyWorkspaceProbe {
    private final Instrumentation lab;
    private final Bundle options, output;
    private final List<String> actions = new ArrayList<>();
    private final List<String> destinations = new ArrayList<>();
    private final List<Object> items=new ArrayList<>();
    private Context context;
    private SharedPreferences prefs;
    private String oldTheme,oldSelection;
    private final List<String> keys=new ArrayList<>();
    private ViewGroup root;
    private int width, height;
    private float scale;

    HandyWorkspaceProbe(Instrumentation lab, Bundle options, Bundle output) {
        this.lab=lab; this.options=options; this.output=output;
    }

    // Deliberately not parseable as a real certificate. The workspace must only hash its DER bytes.
    static final class Token extends X509Certificate {
        final int i;
        Token(int index) {i=index;}
        public byte[] getEncoded() {return new byte[]{0x49,0x44,(byte)i};}
        public String toString() {return "synthetic";}
        public void checkValidity() {} public void checkValidity(Date d) {}
        public void verify(PublicKey k) {} public void verify(PublicKey k, String p) {}
        public Principal getIssuerDN(){return null;} public Principal getSubjectDN(){return null;}
        public int getVersion(){return 0;} public BigInteger getSerialNumber(){return null;}
        public Date getNotAfter(){return null;} public Date getNotBefore(){return null;}
        public byte[] getTBSCertificate(){return null;} public byte[] getSignature(){return null;}
        public String getSigAlgName(){return null;} public String getSigAlgOID(){return null;}
        public byte[] getSigAlgParams(){return null;} public boolean[] getIssuerUniqueID(){return null;}
        public boolean[] getSubjectUniqueID(){return null;} public boolean[] getKeyUsage(){return null;}
        public int getBasicConstraints(){return -1;} public PublicKey getPublicKey(){return null;}
        public boolean hasUnsupportedCriticalExtension(){return false;}
        public Set<String> getCriticalExtensionOIDs(){return null;}
        public Set<String> getNonCriticalExtensionOIDs(){return null;}
        public byte[] getExtensionValue(String key){return null;}
    }

    private void check(boolean valid, String test) {
        if (!valid) {output.putString("check",test); throw new IllegalStateException(test);}
    }
    private void measure() {
        for (int n=0;n<2;n++) {
            root.measure(View.MeasureSpec.makeMeasureSpec(width, View.MeasureSpec.EXACTLY),
                    View.MeasureSpec.makeMeasureSpec(height, View.MeasureSpec.EXACTLY));
            root.layout(0,0,width,height);
        }
    }
    private View find(View v, String label) {
        if (v.getVisibility() != View.VISIBLE) return null;
        if (label.contentEquals(v.getContentDescription()==null?"":v.getContentDescription())) return v;
        if (v instanceof TextView && label.contentEquals(((TextView)v).getText())) return v;
        if (v instanceof ViewGroup) {
            ViewGroup g=(ViewGroup)v;
            for(int i=0;i<g.getChildCount();i++) {
                View child=find(g.getChildAt(i),label);
                if(child!=null)return child;
            }
        }
        return null;
    }
    private void noAddresses(View view) {
        check(!String.valueOf(view.getContentDescription()).contains("192.0.2."),"address-description");
        if (view instanceof TextView)
            check(!((TextView)view).getText().toString().contains("192.0.2."),"address-text");
        if (view instanceof ViewGroup group)
            for(int i=0;i<group.getChildCount();i++) noAddresses(group.getChildAt(i));
    }
    private void click(String label) {
        View found=find(root,label);
        while(found!=null&&!found.isClickable()) found=(View)found.getParent();
        check(found!=null && found.isEnabled(),"missing-"+label);
        check(found.getWidth()>=38*scale-1 && found.getHeight()>=38*scale-1,"size-"+label);
        check(found.performClick(),"tap-"+label);
        measure();
    }

    private void render(String name) throws Exception { render(name,root); }
    private void render(String name,View content) throws Exception {
        if(!options.getString("render","false").equals("true"))return;
        check(!content.isAttachedToWindow()&&content.getParent()==null,"attached");
        Bitmap bitmap=Bitmap.createBitmap(content.getWidth(),content.getHeight(),Bitmap.Config.ARGB_8888);
        try (FileOutputStream out=context.openFileOutput("synthetic-workspace-"+name+".png",Context.MODE_PRIVATE)) {
            content.draw(new Canvas(bitmap));
            check(bitmap.compress(Bitmap.CompressFormat.PNG,100,out),"render");
        } finally {bitmap.recycle();}
    }

    private void create() throws Exception {
        int w=Integer.parseInt(options.getString("widthDp","412"));
        int h=Integer.parseInt(options.getString("heightDp","892"));
        Context target=lab.getTargetContext();
        Configuration cfg=new Configuration(target.getResources().getConfiguration());
        cfg.screenWidthDp=w;cfg.screenHeightDp=h;cfg.smallestScreenWidthDp=Math.min(w,h);
        cfg.orientation=w>h?Configuration.ORIENTATION_LANDSCAPE:Configuration.ORIENTATION_PORTRAIT;
        cfg.setLocale(Locale.SIMPLIFIED_CHINESE);
        cfg.densityDpi=Integer.parseInt(options.getString("density","240"));
        cfg.fontScale=Float.parseFloat(options.getString("fontScale","1"));
        check(cfg.fontScale>=.75f&&cfg.fontScale<=2&&cfg.densityDpi>=120&&cfg.densityDpi<=480,"scale");
        context=new ContextThemeWrapper(target.createConfigurationContext(cfg),
                Class.forName("com.limelight.R$style").getField("AppTheme").getInt(null));
        scale=context.getResources().getDisplayMetrics().density;
        width=Math.round(w*scale);height=Math.round(h*scale);
        check(w>=320&&h>=220&&width<=2600&&height<=2600,"geometry");
        prefs=context.getSharedPreferences("handy_appearance_v2",Context.MODE_PRIVATE);
        oldTheme=prefs.getString("theme",null);oldSelection=prefs.getString("selection",null);
        prefs.edit().putString("selection","stream/station-0").putString("theme",options.getString("theme","dark")).apply();
        Class<?> home=Class.forName("com.limelight.control.HandyWorkspace");
        Class<?> callback=Class.forName(home.getName()+"$Actions");
        Object events=Proxy.newProxyInstance(callback.getClassLoader(),new Class<?>[]{callback},
                (targetProxy,method,args)->{
                    actions.add(String.valueOf(args[0]));
                    if (args[1]!=null)
                        destinations.add(String.valueOf(args[1].getClass().getField("uuid").get(args[1])));
                    return null;
                });
        root=(ViewGroup)home.getConstructor(Context.class,callback).newInstance(context,events);
        call(root,"searching",new Class<?>[]{boolean.class},false);
        measure();
    }

    private void fill() throws Exception {
        measure();render("empty");
        Class<?> details=Class.forName("com.limelight.nvstream.http.ComputerDetails");
        Class<?> addr=Class.forName(details.getName()+"$AddressTuple");
        Class<?> art=Class.forName("com.limelight.control.HandyDevices");
        String[] kinds={"tower","pro","laptop","imac","server"};
        String[] titles={"工作室主机","MacBook Pro","随身笔记本","iMac","文件服务器"};
        for(int i=0;i<kinds.length;i++) {
            Token pin=new Token(i);
            String key=(String)call(art,"key",new Class<?>[]{X509Certificate.class},pin);
            check(!prefs.contains(key)&&!prefs.contains("used/"+key),"fixture-key");
            keys.add(key);
            call(art,"remember",new Class<?>[]{Context.class,X509Certificate.class,String.class},
                    context,pin,kinds[i]);
            Object pc=details.getConstructor().newInstance();
            details.getField("uuid").set(pc,"station-"+i);
            details.getField("name").set(pc,titles[i]);
            details.getField("serverCert").set(pc,pin);
            Object address=addr.getConstructor(String.class,int.class).newInstance("192.0.2."+(16+i),47989);
            details.getField("localAddress").set(pc,address);
            if(i<3)details.getField("activeAddress").set(pc,address);
            for(String name:new String[]{"state","pairState"}) {
                var field=details.getField(name);
                String status=name.equals("state")?(i<3?"ONLINE":"OFFLINE"):"PAIRED";
                field.set(pc,field.getType().getField(status).get(null));
            }
            items.add(pc);
        }
        // The discovery service reports the same snapshot repeatedly before the next tap.
        call(root,"submit",new Class<?>[]{List.class},items);
        call(root,"submit",new Class<?>[]{List.class},items);
        measure();
    }

    private void returnToList() throws Exception {
        if((Boolean)HandyAppProbe.get(root,"separateDetail")) {
            check((Boolean)call(root,"backToDevices"),"detail-back");
            measure();
            check(find(root,"连接桌面")==null,"no-implicit-details");
        }
    }
    private void verifyTabletFiles() throws Exception {
        int before=actions.size();
        check(find(root,"文件传输")!=null,"selected-peer-files");
        View old=find(root,"浏览 MacBook Pro 的文件");
        returnToList();
        check(find(root,"选择 MacBook Pro，状态未知").isSelected(),"tablet-selection-retained");
        click("选择 工作室主机，状态未知");
        check(old!=null&&old.performClick()&&actions.size()==before,"tablet-old-target");
        click("浏览 工作室主机 的文件");
        check("files".equals(actions.get(before))&&"station-0".equals(destinations.get(before)),"tablet-first-target");
        returnToList();
        click("选择 随身笔记本，状态未知");
        click("浏览 随身笔记本 的文件");
        check("files".equals(actions.get(before+1))&&"station-2".equals(destinations.get(before+1)),"tablet-second-target");
        noAddresses(root);
        render("files");
        returnToList();
        click("选择 MacBook Pro，状态未知");
        output.putInt("fileActions",actions.size()-before);
    }
    private void verifyFileTargets() throws Exception {
        int before=actions.size();
        returnToList();
        click("选择 工作室主机，状态未知");
        click("浏览 工作室主机 的文件");
        returnToList();
        check("files".equals(actions.get(before)) && "station-0".equals(destinations.get(before)),"row-files");
        ((android.widget.EditText)HandyAppProbe.get(root,"searchInput")).setText("192.0.2.17");
        measure();
        check(find(root,"选择 工作室主机，状态未知")==null && find(root,"选择 MacBook Pro，状态未知")!=null,
                "address-search");
        noAddresses((View)HandyAppProbe.get(root,"list"));
        click("选择 MacBook Pro，状态未知");
        returnToList();
        click("设置");
        click("文件传输");
        check(find(root,"连接桌面")==null && find(root,"鼠标与键盘")==null &&
                HandyAppProbe.get(root,"hero")==null,"no-file-hero");
        check(find(root,"返回电脑")!=null && find(root,"已配对")!=null &&
                find(root,"查看 文件服务器 的详情")!=null &&
                find(root,"浏览 文件服务器 的文件")==null,"file-devices");
        check(actions.size()==before+1,"no-default-files");
        noAddresses(root);
        render("files");
        View stale=find(root,"浏览 工作室主机 的文件");
        check(stale!=null && !stale.isSelected(),"file-row");
        Object first=items.get(0);
        var cert=first.getClass().getField("serverCert");
        Object pin=cert.get(first);
        cert.set(first,new Token(93));
        call(root,"submit",new Class<?>[]{List.class},items);
        check(stale.performClick() && actions.size()==before+1,"replaced-certificate");
        cert.set(first,pin);
        call(root,"submit",new Class<?>[]{List.class},items);
        measure();
        click("浏览 随身笔记本 的文件");
        check(actions.size()==before+2 && "files".equals(actions.get(before+1)) &&
                "station-2".equals(destinations.get(before+1)),"file-device");
        check(find(root,"返回电脑")!=null,"return-to-files");
        click("返回电脑");
        check(find(root,"选择 MacBook Pro，状态未知").isSelected(),"desktop-selection-retained");
        check("192.0.2.17".equals(HandyAppProbe.get(root,"query")),"desktop-search-retained");
        click("清除搜索");
        if ((Boolean)HandyAppProbe.get(root,"separateDetail")) click("选择 MacBook Pro，状态未知");
        output.putInt("fileActions",actions.size()-before);
    }

    private void verifyUpdates() throws Exception {
        int before=actions.size();
        Class<?> pc=Class.forName("com.limelight.PcView");
        Class<?> details=items.get(0).getClass();
        Object copy=details.getConstructor(details).newInstance(items.get(0));
        Class<?>[] pair={details,details};
        check((Boolean)call(pc,"sameComputer",pair,copy,items.get(0)),"remove-copy");
        Class<?>[] checks={boolean.class,details,details,details};
        Object live=items.get(0);
        check((Boolean)call(pc,"approvalMatches",checks,true,live,live,copy),"approval-live");
        check(!(Boolean)call(pc,"approvalMatches",checks,true,live,null,copy),"approval-after-delete");
        check(!(Boolean)call(pc,"approvalMatches",checks,false,live,live,copy),"service-lost");
        check(!(Boolean)call(pc,"approvalMatches",checks,true,live,copy,copy),"removed-and-added");
        Object newAddress=details.getConstructor(details).newInstance(live);
        details.getField("activeAddress").set(newAddress,details.getField("activeAddress").get(items.get(1)));
        check(!(Boolean)call(pc,"approvalMatches",checks,true,live,live,newAddress),"stale-address");
        details.getField("name").set(copy,"MacBook Pro");
        check(!(Boolean)call(pc,"sameComputer",pair,copy,items.get(1)),"distinct-same-name");
        details.getField("uuid").set(copy,"new-host");
        Object sheet=call(root,"nearbySheet");
        View page=(View)HandyAppProbe.get(sheet,"page");
        check(find(page,"输入电脑地址")!=null,"sheet-manual");
        call(root,"searching",new Class<?>[]{boolean.class},true);
        check(find(page,"正在搜索附近的电脑…")!=null,"sheet-search");
        details.getField("pairState").set(copy,null);
        details.getField("serverCert").set(copy,null);
        items.add(copy);
        call(root,"submit",new Class<?>[]{List.class},items);
        List<?> targets=(List<?>)HandyAppProbe.get(root,"targets");
        String nearby=(String)HandyAppProbe.get(targets.get(targets.size()-1),"title");
        check(nearby.startsWith("MacBook Pro · ") && find(page,nearby)!=null &&
                !nearby.equals(HandyAppProbe.get(targets.get(1),"title")),"new-peer");
        noAddresses(root);
        noAddresses(page);
        items.remove(copy);
        call(root,"submit",new Class<?>[]{List.class},items);
        check(find(page,nearby)==null,"removed-peer");
        call(root,"searching",new Class<?>[]{boolean.class},false);
        check(find(page,"查找附近电脑")!=null && find(page,"停止查找")==null &&
                find(page,"正在搜索附近的电脑…")==null,"sheet-done");
        Object chosen=items.get(1);
        var state=details.getField("state");
        state.set(chosen,state.getType().getField("UNKNOWN").get(null));
        call(root,"submit",new Class<?>[]{List.class},items);
        check(find(root,"刷新状态")!=null&&find(root,"连接桌面")==null,"stale-pair");
        Class<?> ident=Class.forName("com.limelight.control.PcIdentity");
        Class<?> entry=Class.forName(ident.getName()+"$Entry");
        // Construct a throwaway PC identity in memory only. No keystore, addresses or real credentials.
        var ctor=ident.getDeclaredConstructor(Context.class,String.class,X509Certificate.class,
                Class.forName("org.bouncycastle.crypto.params.Ed25519PrivateKeyParameters"));
        ctor.setAccessible(true);
        var keyType=ctor.getParameterTypes()[3];
        Object key=keyType.getConstructor(byte[].class,int.class).newInstance(new byte[32],0);
        Object fake=ctor.newInstance(context,"192.0.2.233",new Token(35),key);
        var constructor=entry.getDeclaredConstructor(ident);
        constructor.setAccessible(true);
        var peers=root.getClass().getDeclaredField("pcPeers");
        peers.setAccessible(true);
        peers.set(root,java.util.Collections.singletonList(constructor.newInstance(fake)));
        call(root,"submit",new Class<?>[]{List.class},items);
        measure();
        String label=(String)call(Class.forName("com.limelight.control.OfficeTitles"),"name",
                new Class<?>[]{Context.class,X509Certificate.class,String.class,String.class},
                context,new Token(35),"192.0.2.233","192.0.2.233");
        check(label.startsWith("电脑 · "),"saved-peer-safe-name");
        returnToList();
        click("选择 "+label+"，检测中");
        check(find(root,"连接桌面")!=null&&find(root,"浏览 "+label+" 的文件")!=null,"saved-peer");
        noAddresses(root);
        check(actions.size()==before,"no-auto-connect");
    }

    private void profiles() throws Exception {
        Context sandbox=new android.content.ContextWrapper(context) {
            @Override public Context getApplicationContext() {return this;}
            @Override public SharedPreferences getSharedPreferences(String name,int mode) {
                if (!"office_policy".equals(name)&&!"pc_media".equals(name))
                    throw new IllegalStateException("Unexpected profile store");
                return super.getSharedPreferences("test-only-profiles-"+name,mode);
            }
        };
        SharedPreferences desktop=sandbox.getSharedPreferences("office_policy",0);
        SharedPreferences pc=sandbox.getSharedPreferences("pc_media",0);
        desktop.edit().clear().apply();pc.edit().clear().apply();
        try {
            Class<?> profiles=Class.forName("com.limelight.control.StreamProfiles");
            Class<?>[] summary={Context.class,boolean.class};
            Class<?>[] rate={Context.class,boolean.class,int.class};
            Class<?>[] strategy={Context.class,boolean.class,String.class};
            Class<?> office=Class.forName("com.limelight.control.OfficeActivity");
            int[] limits={256,512,1024,2048,4096};
            for (boolean peer:new boolean[]{true,false}) {
                String[] choices=(String[])call(office,"rateChoices",new Class<?>[]{boolean.class},peer);
                check(choices.length==limits.length+(peer?0:1),"rate-list");
                for(int i=0;i<choices.length;i++) {
                    int kbps=peer?limits[i]:i==0?0:limits[i-1];
                    check(choices[i].contains(kbps==0?"自动":kbps+" kbps"),"rate-label");
                    check((Integer)call(office,"selectedRate",new Class<?>[]{boolean.class,int.class},peer,i)==kbps,
                            "rate-choice");
                }
            }
            check("自动均衡 · 自动限速".equals(call(profiles,"desktopSummary",summary,sandbox,false)),"auto-profile");
            check("自动均衡 · 4096 kbps".equals(call(profiles,"desktopSummary",summary,sandbox,true)),"pc-default");
            check(pc.getAll().isEmpty()&&desktop.getAll().isEmpty(),"read-only-defaults");
            call(profiles,"desktopRate",rate,sandbox,false,2048);
            call(profiles,"desktopStrategy",strategy,sandbox,false,"video");
            check(pc.getAll().isEmpty()&&desktop.getInt("rate_kbps",0)==2048,"only-ordinary-store");
            // Existing installs have a PC rate but no strategy. Reading or changing
            // the new strategy must never upgrade their chosen traffic cap.
            for (int saved:limits) {
                pc.edit().clear().putInt("rate_kbps",saved).apply();
                String caption=call(profiles,"desktopSummary",summary,sandbox,true).toString();
                check(caption.contains("自动均衡")&&caption.contains(saved+" kbps")
                        &&(caption.contains("兼容画面")==(saved<1024)),"pc-legacy-"+saved);
                check(!pc.contains("strategy"),"no-implicit-upgrade");
                for(String mode:new String[]{"office","video","auto"}) {
                    call(profiles,"desktopStrategy",strategy,sandbox,true,mode);
                    check(mode.equals(pc.getString("strategy",""))&&pc.getInt("rate_kbps",0)==saved,
                            "pc-save-"+mode);
                    check(mode.equals(call(profiles,"desktopStrategy",summary,sandbox,true)),"pc-read-"+mode);
                }
            }
            call(profiles,"desktopStrategy",strategy,sandbox,true,"office");
            call(profiles,"desktopRate",rate,sandbox,true,1024);
            check("office".equals(pc.getString("strategy",""))&&pc.getInt("rate_kbps",0)==1024,"pc-limits");
            check(call(profiles,"desktopSummary",summary,sandbox,true).toString().contains("办公优先"),"pc-summary");
            check("video".equals(desktop.getString("strategy",""))&&desktop.getInt("rate_kbps",0)==2048,"desktop-kept");
            check(call(profiles,"desktopSummary",summary,sandbox,false).toString().contains("视频优先"),"profile-summary");
            call(profiles,"desktopRate",rate,sandbox,false,0);
            call(profiles,"desktopStrategy",strategy,sandbox,false,"auto");
            check("office".equals(pc.getString("strategy",""))&&pc.getInt("rate_kbps",0)==1024,"pc-kept");
            try {
                call(profiles,"desktopRate",rate,sandbox,true,0);
                check(false,"pc-auto-rate");
            } catch(java.lang.reflect.InvocationTargetException invalid) {
                check(invalid.getCause() instanceof IllegalArgumentException,"pc-rate-validation");
            }
            check(pc.getInt("rate_kbps",0)==1024,"pc-reject-zero");
            try {
                call(profiles,"desktopStrategy",strategy,sandbox,true,"invalid");
                check(false,"unknown-strategy");
            } catch(java.lang.reflect.InvocationTargetException invalid) {
                check(invalid.getCause() instanceof IllegalArgumentException,"pc-mode-validation");
            }
            check("office".equals(pc.getString("strategy","")),"pc-reject-mode");
            pc.edit().putString("strategy","unknown").putInt("rate_kbps",0).apply();
            check("自动均衡 · 4096 kbps".equals(call(profiles,"desktopSummary",summary,sandbox,true)),"pc-invalid");
            pc.edit().putInt("strategy",1).putString("rate_kbps","bad").apply();
            check("自动均衡 · 4096 kbps".equals(call(profiles,"desktopSummary",summary,sandbox,true)),"pc-types");
        } finally {desktop.edit().clear().apply();pc.edit().clear().apply();}
    }

    private void profileMenu() throws Exception {
        // Build the real menu off screen with inert actions. No dialog or connection is opened.
        Class<?> profiles=Class.forName("com.limelight.control.StreamProfiles");
        Object ui=HandyAppProbe.get(root,"ui");
        int[] taps=new int[2];
        android.widget.ScrollView menu=(android.widget.ScrollView)call(profiles,"desktopMenu",
                new Class<?>[]{ui.getClass(),boolean.class,Runnable.class,Runnable.class},
                ui,true,(Runnable)()->taps[0]++,(Runnable)()->taps[1]++);
        int w=Math.min(width,Math.round(300*scale)), h=Math.round(110*scale);
        menu.measure(View.MeasureSpec.makeMeasureSpec(w,View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(h,View.MeasureSpec.EXACTLY));
        menu.layout(0,0,w,h);
        check(menu.getChildAt(0).getHeight()>h,"short-menu-scroll");
        String mode=(String)call(profiles,"desktopStrategy",new Class<?>[]{Context.class,boolean.class},context,true);
        String text=(String)call(Class.forName("com.limelight.control.OfficeActivity"),
                "strategyText",new Class<?>[]{String.class},mode);
        int cap=(int)call(profiles,"desktopRate",new Class<?>[]{Context.class,boolean.class},context,true);
        String[] options={"画面策略 · "+text,"码率上限 · "+cap+" kbps"};
        for (int i=0;i<options.length;i++) {
            View row=find(menu,options[i]);
            check(row!=null&&row.getHeight()>=Math.round(44*scale)&&row.getWidth()<=w,"profile-target");
            check(row.performClick()&&taps[i]==1,"profile-action");
        }
        check(taps[0]==1&&taps[1]==1,"two-profile-actions");
        // Render the actual menu content, without capturing a system dialog or a window.
        int fullWidth=Math.min(width,Math.round(350*scale));
        menu.setBackgroundColor((int)HandyAppProbe.get(ui,"menu"));
        menu.measure(View.MeasureSpec.makeMeasureSpec(fullWidth,View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(0,View.MeasureSpec.UNSPECIFIED));
        menu.layout(0,0,fullWidth,menu.getMeasuredHeight());
        check(menu.getHeight()>h&&menu.getChildAt(0).getHeight()<=menu.getHeight(),"full-profile-menu");
        render("pc-display",menu);
    }

    private void verify() throws Exception {
        measure();render("home");
        check(find(root,"添加电脑")!=null,"add");
        boolean separate=(Boolean)HandyAppProbe.get(root,"separateDetail");
        click("选择 MacBook Pro，状态未知");
        check(actions.isEmpty(),"no-implicit-session");
        if(!separate)check(find(root,"选择 MacBook Pro，状态未知").isSelected(),"highlight-after-repeat");
        check(find(root,"连接桌面")!=null,"desktop");
        click("连接桌面");click("鼠标与键盘");click("浏览 MacBook Pro 的文件");
        check(actions.equals(java.util.Arrays.asList("desktop","controller","files")),"destinations");
        check(destinations.equals(java.util.Collections.nCopies(3,"station-1")),"selected-uuid");
        output.putInt("actions",actions.size());
        if(separate)verifyFileTargets();else verifyTabletFiles();
        verifyUpdates();
        returnToList();
        click("设置");render("settings");
        click("快捷操作");render("shortcuts");click("取消");
        check(find(root,"本机与连接")!=null,"return-to-settings");
        profiles();
        profileMenu();
        output.putBoolean("complete",true);
    }
    private void openShortcut(boolean mac,String title,String source) throws Exception {
        Class<?> type=Class.forName("com.limelight.control.ComboEditor");
        java.lang.reflect.Constructor<?> ctor=type.getDeclaredConstructor(
                Context.class,String.class,String.class,boolean.class);
        ctor.setAccessible(true);
        root=(ViewGroup)ctor.newInstance(context,title,source,mac);
        measure();
    }
    private void tapKey(String label) throws Exception {
        View keyboard=(View)HandyAppProbe.get(root,"keyboard");
        View found=find((View)HandyAppProbe.get(keyboard,"rows"),label);
        if(found==null)found=find(keyboard,label);
        check(found!=null&&found.isClickable()&&found.isEnabled(),"key-"+label);
        check(found.getWidth()>=22*scale-1&&found.getHeight()>=29*scale-1,"cap-"+label);
        check(found.performClick(),"pick-"+label);
        measure();
    }
    private void shortcuts() throws Exception {
        openShortcut(true,"聚焦搜索","");
        tapKey("空格");tapKey("左 Cmd");
        check(find(root,"Cmd + 空格")!=null&&find(root,"左 Cmd").isSelected(),"preview-mac");
        render("picker-mac");
        check("key CMD+SPACE".equals(call(root,"source")),"single-key");
        openShortcut(false,"","按键 CTRL+C");
        tapKey("左 Shift");tapKey("字母");tapKey("S");
        check(find(root,"Ctrl + Shift + S")!=null,"preview-win");
        render("picker-win");
        check("key CTRL+SHIFT+S".equals(call(root,"source"))&&
                "".equals(call(root,"label"))&&
                "自动命名 · Ctrl+Shift+S".contentEquals(((android.widget.EditText)HandyAppProbe.get(root,"name")).getHint()),
                "replace-only");
        openShortcut(true,"切换桌面","");
        tapKey("常用");tapKey("Control + ←");
        check("key CTRL+LEFT".equals(call(root,"source")),"mac-space-left");
        openShortcut(true,"选中右侧按键","key CMD+S");
        tapKey("清空");tapKey("切换为右侧修饰键");tapKey("右 Control");
        tapKey("右 Cmd");tapKey("数字");tapKey("/");tapKey("功能");tapKey("F12");
        check(find(root,"Ins")==null,"no-mac-insert");
        render("picker-right");
        check("key RCTRL+RCMD+F12".equals(call(root,"source")),"side-page");
        openShortcut(false,"两次操作","key CTRL+A\nwait 150");
        tapKey("左 Ctrl");tapKey("字母");tapKey("C");
        check("key CTRL+A\nwait 150\nkey CTRL+C".equals(call(root,"source")),"preserve-steps");
        openShortcut(true,"","");
        tapKey("字母");tapKey("Q");tapKey("Q");
        check(call(root,"source")==null,"empty");
        check(actions.isEmpty(),"no-network-actions");
        output.putBoolean("buttons",true);
    }
    void run() throws Exception {
        boolean picker="true".equals(options.getString("shortcutKeys","false"));
        AtomicReference<Throwable> failure=new AtomicReference<>();
        lab.runOnMainSync(()->{try {create();}catch(Throwable e){failure.set(e);}});
        if(picker&&failure.get()==null) {
            lab.runOnMainSync(()->{try {shortcuts();}catch(Throwable e){failure.set(e);}});
        }
        if (!picker&&failure.get()==null) {
            android.os.SystemClock.sleep(380);
            lab.runOnMainSync(()->{try {fill();}catch(Throwable e){failure.set(e);}});
        }
        if (!picker&&failure.get()==null) {
            // Allow the real asynchronous full illustration to replace its thumbnail.
            android.os.SystemClock.sleep(380);
            lab.runOnMainSync(()->{try {verify();}catch(Throwable e){failure.set(e);}});
        }
        if(prefs!=null) {
            SharedPreferences.Editor restore=prefs.edit().putString("theme",oldTheme).putString("selection",oldSelection);
            for(String key:keys)restore.remove(key).remove("used/"+key);
            restore.commit();
        }
        if (failure.get()!=null) {
            output.putString("workspaceProblem",failure.get().getClass().getSimpleName());
            throw new IllegalStateException("Workspace fixture failed",failure.get());
        }
    }
}
