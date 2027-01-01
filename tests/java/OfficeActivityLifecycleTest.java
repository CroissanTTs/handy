import java.nio.file.Files;
import java.nio.file.Path;
import java.net.URLClassLoader;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.Map;
import javax.tools.ToolProvider;

/** Real Activity controller, fake Android/widgets/media/connection. No device or OS input. */
public final class OfficeActivityLifecycleTest {
    /** Shared inert platform fixtures for the separate no-video mouse Activity test. */
    public static Map<String,String> baseSources() {
        Map<String,String> sources=new LinkedHashMap<>();
        sources.put("android/net/ConnectivityManager.java","package android.net;public class ConnectivityManager {public static ConnectivityManager instance;public boolean metered;public boolean isActiveNetworkMetered(){return metered;}}");
        sources.put("android/content/Context.java","package android.content;public class Context {public static final int MODE_PRIVATE=0;public static final String CONNECTIVITY_SERVICE=\"connectivity\",SENSOR_SERVICE=\"sensor\";public Object getSystemService(String n){return CONNECTIVITY_SERVICE.equals(n)?android.net.ConnectivityManager.instance:android.hardware.SensorManager.instance;}public SharedPreferences getSharedPreferences(String n,int m){return new SharedPreferences();}public android.content.res.Resources getResources(){return new android.content.res.Resources();}public Context getApplicationContext(){return this;}}");
        sources.put("com/limelight/R.java","package com.limelight;public class R {public static class array {public static int remote_desktop_resolutions=123;}}");
        sources.put("android/preference/PreferenceManager.java","package android.preference;public class PreferenceManager {public static android.content.SharedPreferences getDefaultSharedPreferences(android.content.Context c){return new android.content.SharedPreferences();}}");
        sources.put("android/content/SharedPreferences.java","package android.content;public class SharedPreferences {public static String resolution;public String getString(String k,String d){return \"office_desktop_resolution\".equals(k)&&resolution!=null?resolution:d;}public int getInt(String k,int d){return d;}public Editor edit(){return new Editor();}public static class Editor {public Editor putString(String k,String v){if(\"office_desktop_resolution\".equals(k))resolution=v;return this;}public Editor putInt(String k,int v){return this;}public void apply(){}}}");
        sources.put("android/content/Intent.java","""
            package android.content;
            public class Intent {
                public Class<?> target;
                private final java.util.Map<String,Object> extras=new java.util.HashMap<>();
                public Intent(){}public Intent(Context c,Class<?> target){this.target=target;}
                public Intent putExtra(String k,Object value){extras.put(k,value);return this;}
                public boolean hasExtra(String key){return extras.containsKey(key);}
                public boolean getBooleanExtra(String k,boolean d){return (Boolean)extras.getOrDefault(k,d);}
                public String getStringExtra(String s){return (String)extras.get(s);}
                public byte[] getByteArrayExtra(String s){return (byte[])extras.get(s);}
            }
            """);
        sources.put("android/content/DialogInterface.java","package android.content;public interface DialogInterface {void dismiss();interface OnClickListener{void onClick(DialogInterface d,int n);}interface OnCancelListener{void onCancel(DialogInterface d);}interface OnDismissListener{void onDismiss(DialogInterface d);}}");
        sources.put("android/content/res/Resources.java","package android.content.res;public class Resources {public String[] getStringArray(int id){return new String[]{\"current\",\"1080p\"};}public static android.util.DisplayMetrics metrics=new android.util.DisplayMetrics();public android.util.DisplayMetrics getDisplayMetrics(){return metrics;}public Configuration getConfiguration(){return new Configuration();}}");
        sources.put("android/content/res/Configuration.java","package android.content.res;public class Configuration {public static final int ORIENTATION_LANDSCAPE=2;public int orientation=2;}");
        sources.put("android/content/pm/ActivityInfo.java","package android.content.pm;public class ActivityInfo {public static final int SCREEN_ORIENTATION_PORTRAIT=1,SCREEN_ORIENTATION_LANDSCAPE=0,SCREEN_ORIENTATION_SENSOR_LANDSCAPE=6;}");
        sources.put("android/util/DisplayMetrics.java","package android.util;public class DisplayMetrics {public float density=1;public int widthPixels=800,heightPixels=400;}");
        sources.put("android/graphics/Color.java","package android.graphics;public class Color {public static final int BLACK=0xff000000;}");
        sources.put("android/os/Bundle.java","package android.os;public class Bundle {java.util.Map<String,Integer> m=new java.util.HashMap<>();public void putInt(String k,int v){m.put(k,v);}public int getInt(String k,int d){return m.getOrDefault(k,d);}}");
        sources.put("android/os/Looper.java","package android.os;public class Looper {public static Looper getMainLooper(){return new Looper();}}");
        sources.put("android/os/SystemClock.java","package android.os;public class SystemClock {public static long now=1000;public static long uptimeMillis(){return now;}}");
        sources.put("android/os/Handler.java","""
            package android.os;
            public class Handler {
                static final java.util.ArrayList<Entry> queue=new java.util.ArrayList<>();
                record Entry(Runnable run,Object token){}
                record Later(Runnable run,Object token,long when){}
                private static final java.util.ArrayList<Later> later=new java.util.ArrayList<>();
                public static boolean timers;
                public Handler(Looper l){}
                public boolean postAtTime(Runnable r,Object token,long time){synchronized(queue){
                    if(time<=SystemClock.uptimeMillis())queue.add(new Entry(r,token));
                    else if(timers)later.add(new Later(r,token,time));
                    return true;
                }}
                public void removeCallbacksAndMessages(Object token){synchronized(queue){
                    queue.removeIf(e->token==null||e.token==token);later.removeIf(e->token==null||e.token==token);
                }}
                public static void advance(long ms) {
                    SystemClock.now+=ms;
                    synchronized(queue){later.removeIf(e->{
                        if(e.when>SystemClock.now)return false;
                        queue.add(new Entry(e.run,e.token));return true;
                    });}
                    drain();
                }
                public static void drain(){while(true){Entry e;synchronized(queue){if(queue.isEmpty())return;e=queue.remove(0);}e.run.run();}}
            }
            """);
        sources.put("android/view/KeyEvent.java","""
            package android.view;
            public class KeyEvent {
                public static final int ACTION_DOWN=0,ACTION_UP=1,KEYCODE_PASTE=279,KEYCODE_V=50,KEYCODE_C=31,KEYCODE_X=52,META_CTRL_ON=4096,META_META_ON=65536;
                public int action,repeat,mods,code=KEYCODE_V;public boolean cancelled;
                public int getKeyCode(){return code;}public int getAction(){return action;}
                public int getRepeatCount(){return repeat;}public boolean isCanceled(){return cancelled;}
                public boolean hasNoModifiers(){return mods==0;}public boolean hasModifiers(int mask){return mods==mask;}
            }
            """);
        sources.put("android/view/View.java","""
            package android.view;
            public class View {
                public static final int VISIBLE=0,INVISIBLE=4,GONE=8;
                public interface OnClickListener {void onClick(View v);}
                public interface OnTouchListener {boolean onTouch(View v,Object e);}
                public int visibility;public Object layout;public View parent;public boolean enabled=true;public OnClickListener click;
                public View(android.content.Context c){}
                public boolean onCheckIsTextEditor(){return false;}
                public boolean focused=true;
                public boolean isShown(){return visibility==VISIBLE;}
                public boolean hasWindowFocus(){return focused;}
                public void setFilterTouchesWhenObscured(boolean value){}
                public void setFocusableInTouchMode(boolean value){}
                public boolean requestFocus(){return true;}
                public void setTextColor(int value){}
                public void setContentDescription(String value){}
                public void setSaveFromParentEnabled(boolean value){}
                public void setClickable(boolean value){}
                public void setGravity(int gravity){}
                public int getPaddingTop(){return 0;}public int getPaddingLeft(){return 0;}public int getPaddingRight(){return 0;}
                public void setClipToPadding(boolean value){}
                public void removeView(View child){child.parent=null;}
                public interface OnLayoutChangeListener {void onLayoutChange(View view,int l,int t,int r,int b,int pl,int pt,int pr,int pb);}
                public void addOnLayoutChangeListener(OnLayoutChangeListener listener){}
                public void removeOnLayoutChangeListener(OnLayoutChangeListener listener){}
                public float requestedHz;
                public void setRequestedFrameRate(float value){
                    if(android.os.Build.VERSION.SDK_INT<35)throw new AssertionError("old Android frame-rate API");
                    requestedHz=value;
                }
                public android.graphics.RenderEffect effect;
                public void setRenderEffect(android.graphics.RenderEffect value){effect=value;}
                public void invalidate(){}
                public int getWidth(){return 1920;}public int getHeight(){return 1080;}
                public boolean isHardwareAccelerated(){return true;}
                protected void onSizeChanged(int w,int h,int ow,int oh){}
                public void setVisibility(int v){visibility=v;}public int getVisibility(){return visibility;}
                public void setBackgroundColor(int c){}public void setPadding(int a,int b,int c,int d){}
                public void setOnClickListener(OnClickListener c){click=c;}public void setEnabled(boolean v){enabled=v;}
                public void setOnTouchListener(OnTouchListener t){}
                public Object getLayoutParams(){return layout;}public void setLayoutParams(Object l){layout=l;}public View getParent(){return parent;}
            }
            """);
        sources.put("android/view/ViewGroup.java","package android.view;public class ViewGroup extends View {public ViewGroup(android.content.Context c){super(c);}public void addView(View v){v.parent=this;}public void addView(View v,Object p){v.parent=this;v.layout=p;}public void removeAllViews(){}public static class LayoutParams {public int width,height;public LayoutParams(int w,int h){width=w;height=h;}}}");
        sources.put("android/view/Gravity.java","package android.view;public class Gravity {public static final int TOP=1,START=2,BOTTOM=4,CENTER_VERTICAL=8;}");
        sources.put("android/view/WindowManager.java","package android.view;public class WindowManager {public Display getDefaultDisplay(){return new Display();}public static class Display{public float getRefreshRate(){return 59.94f;}public int getRotation(){return 0;}}public static class LayoutParams {public static final int FLAG_KEEP_SCREEN_ON=1;}}");
        sources.put("android/view/Window.java","package android.view;public class Window {public void addFlags(int f){}public void clearFlags(int f){}}");
        sources.put("android/widget/FrameLayout.java","package android.widget;public class FrameLayout extends android.view.ViewGroup {public FrameLayout(android.content.Context c){super(c);}public static class LayoutParams extends android.view.ViewGroup.LayoutParams {public int topMargin,bottomMargin,end;public int getMarginEnd(){return end;}public void setMarginEnd(int margin){end=margin;}public LayoutParams(int w,int h){super(w,h);}public LayoutParams(int w,int h,int g){super(w,h);}}}");
        sources.put("android/widget/LinearLayout.java","package android.widget;public class LinearLayout extends android.view.ViewGroup {public LinearLayout(android.content.Context c){super(c);}}");
        sources.put("com/limelight/control/OfficeToolbar.java","package com.limelight.control;public class OfficeToolbar extends android.widget.HorizontalScrollView {boolean popup; boolean popupVisible(){return popup;}public OfficeToolbar(android.app.Activity a,android.widget.LinearLayout row,android.widget.Button secondary,String name){super(a);addView(row);}public void bind(android.widget.FrameLayout h,SessionOverlay o,ControlPanel p,boolean v,boolean c,android.view.View... media){}public void enter(){}public void leave(){}public void typing(boolean v){}public void refresh(){}public void desktopSize(int width,int height){}}");
        sources.put("android/widget/HorizontalScrollView.java","package android.widget;public class HorizontalScrollView extends FrameLayout {public HorizontalScrollView(android.content.Context c){super(c);}public void setHorizontalScrollBarEnabled(boolean v){}}");
        sources.put("android/widget/Button.java","package android.widget;public class Button extends android.view.View {public String text;public Button(android.content.Context c){super(c);}public void setText(String s){text=s;}public void setTextSize(int s){}public void setMinWidth(int w){}public void setMinimumWidth(int w){}public void setAllCaps(boolean b){}}");
        sources.put("android/app/Activity.java","""
            package android.app;
            public class Activity extends android.content.Context {
                public android.view.View focus;public boolean focusedViewHandled;
                public android.view.View getCurrentFocus(){return focus;}
                public boolean dispatchKeyEvent(android.view.KeyEvent event){return focusedViewHandled;}
                public void onCreate(android.os.Bundle b){}protected void onResume(){}protected void onPause(){}protected void onStop(){}protected void onDestroy(){}
                public void onRequestPermissionsResult(int request,String[] permissions,int[] grants){}
                public void onBackPressed(){}public void onWindowFocusChanged(boolean b){}public void onConfigurationChanged(android.content.res.Configuration c){}
                public android.content.Intent intent=new android.content.Intent(),launched;
                public void startActivity(android.content.Intent value){launched=value;}
                public android.view.WindowManager getWindowManager(){return new android.view.WindowManager();}public android.view.Window getWindow(){return new android.view.Window();}public android.content.Intent getIntent(){return intent;}
                public void setContentView(android.view.View v){}public void finish(){}public boolean isFinishing(){return false;}public boolean isDestroyed(){return false;}public int requested=-1;public void setRequestedOrientation(int n){requested=n;}protected void onSaveInstanceState(android.os.Bundle out){}
            }
            """);
        sources.put("android/app/AlertDialog.java","""
            package android.app;
            public class AlertDialog implements android.content.DialogInterface {
                public static android.content.DialogInterface.OnClickListener selection;
                public static android.content.DialogInterface.OnClickListener positive,neutral,negative;
                public static int selected;
                public static String[] options;
                public static void choose(int n){selection.onClick(new AlertDialog(),n);}
                public static void chooseByName(String prefix) {
                    int match=-1;
                    for(int i=0;i<options.length;i++)if(options[i].startsWith(prefix)) {
                        if(match>=0)throw new AssertionError("Ambiguous choice "+prefix);
                        match=i;
                    }
                    if(match<0)throw new AssertionError("Missing choice "+prefix);
                    choose(match);
                }
                public static final int BUTTON_POSITIVE=-1,BUTTON_NEGATIVE=-2,BUTTON_NEUTRAL=-3;
                public String message="";
                private boolean showing;
                public boolean isShowing(){return showing;}
                private android.content.DialogInterface.OnDismissListener dismiss;
                private final android.widget.Button detail=new android.widget.Button(null);
                private final android.widget.Button confirm=new android.widget.Button(null);
                private final android.widget.Button cancel=new android.widget.Button(null);
                public void setOnDismissListener(android.content.DialogInterface.OnDismissListener d){dismiss=d;}
                public void setMessage(String v){message=v;}
                public android.widget.Button getButton(int which){return which==BUTTON_POSITIVE?confirm:which==BUTTON_NEGATIVE?cancel:detail;}
                public void show(){showing=true;}public void dismiss(){showing=false;if(dismiss!=null)dismiss.onDismiss(this);}
                public static class Builder {
                    public Builder(Activity a){}public Builder setTitle(String t){return this;}public Builder setMessage(String t){return this;}
                    public Builder setPositiveButton(String t,android.content.DialogInterface.OnClickListener l){positive=l;return this;}
                    public Builder setNegativeButton(String t,android.content.DialogInterface.OnClickListener l){negative=l;return this;}
                    public Builder setNeutralButton(String t,android.content.DialogInterface.OnClickListener l){neutral=l;return this;}
                    public Builder setSingleChoiceItems(String[] t,int n,android.content.DialogInterface.OnClickListener l){options=t;selected=n;selection=l;return this;}
                    public Builder setOnCancelListener(android.content.DialogInterface.OnCancelListener l){return this;}
                    public AlertDialog create(){return new AlertDialog();}public AlertDialog show(){return create();}
                }
            }
            """);
        sources.put("com/limelight/control/ClientDiagnostics.java","package com.limelight.control;public class ClientDiagnostics {public static final java.util.List<Object[]> records=new java.util.ArrayList<>();public static ClientDiagnostics get(android.content.Context c){return new ClientDiagnostics();}public void record(Object...a){records.add(a);}public void flush(Object...a){}}");
        sources.put("com/limelight/utils/UiHelper.java","package com.limelight.utils;public class UiHelper {public static void applyControlInsets(android.view.View v){}}");
        sources.put("com/limelight/control/DeviceNames.java","""
            package com.limelight.control;
            final class DeviceNames {
                static int started, ended;
                static final class Session {
                    boolean closed;
                    void close(){ if(!closed){closed=true;ended++;} }
                }
                static Session connected(Object app,String host,Object certificate,String client) {
                    started++;
                    return new Session();
                }
            }
            """);
        sources.put("com/limelight/control/PcIdentity.java","""
            package com.limelight.control;
            class PcIdentity {
                static final String EXTRA_CLIENT="com.limelight.control.PcClient";
                static final String EXTRA_TEMPORARY="com.limelight.control.PcTemporary";
                enum Purpose { VIEW, CONTROL, FILES }
                static final class Temporary {
                    Purpose purpose=Purpose.CONTROL;
                    static Temporary pending;
                    final String host="temporary.invalid",client="d".repeat(64);
                    final java.security.cert.X509Certificate pin;
                    boolean closed;
                    Temporary(java.security.cert.X509Certificate pin){this.pin=pin;pending=this;}
                    static void discard(String token){pending=null;}
                    static Temporary claim(String token)throws java.io.IOException{
                        if(pending==null||!"ticket".equals(token))throw new java.io.IOException();
                        Temporary value=pending;pending=null;return value;
                    }
                    String auth(String host,String nonce,String codec,String session){return "one-time";}
                    void close(){closed=true;}
                }
                static PcIdentity open(android.content.Context c,String h,java.security.cert.X509Certificate p,String id){return new PcIdentity();}
                static java.util.function.BooleanSupplier clipboardSession(String client){return ()->true;}
                String auth(String host,String nonce,String codec,String session){return "pc_auth";}
            }
            """);
        sources.put("com/limelight/control/HandyDevices.java","""
            package com.limelight.control;
            public class HandyDevices {
                public static String automatic(android.content.Context c){return "droidpad";}
                public static String localKind(android.content.Context c){throw new AssertionError("Local appearance on wire");}
                public static String remembered;
                public static void remember(android.content.Context c,java.security.cert.X509Certificate p,String type){remembered=type;}
            }
            """);
        sources.put("com/limelight/control/StreamProfiles.java","""
            package com.limelight.control;
            final class StreamProfiles {
                static String desktopStrategy(android.content.Context c,boolean pc){return "auto";}
                static int desktopRate(android.content.Context c,boolean pc){return pc?4096:0;}
            }
            """);
        sources.put("com/limelight/control/OfficePcVideo.java","""
            package com.limelight.control;
            final class OfficePcVideo {
                static boolean available(){return true;}
                static boolean reject;
                static Object copy(OfficeVideoSurface surface,int w,int h)throws java.io.IOException{
                    if(reject)throw new java.io.IOException("synthetic surface lost");
                    return new Object();
                }
            }
            """);
        sources.put("com/limelight/control/ChineseUi.java","""
            package com.limelight.control;
            final class ChineseUi {static String desktopConflict(String s){return null;}}
            """);
        sources.put("com/limelight/control/DesktopAlerts.java","""
            package com.limelight.control;
            import android.app.AlertDialog;
            import android.app.Activity;
            final class DesktopAlerts {
                static String title,detail;
                static AlertDialog checking(Activity page,String message,Runnable back){
                    return show(page,"设备使用中",message,back,null,null);
                }
                static void confirmed(AlertDialog dialog,String message,Runnable accept){
                    detail=message;AlertDialog.positive=(d,n)->accept.run();
                }
                static String target(String name){return name==null?"这台电脑":name;}
                static AlertDialog show(Activity page,String heading,String message,Runnable back,String action,Runnable accept){
                    title=heading;detail=message;AlertDialog.positive=AlertDialog.neutral=null;
                    AlertDialog.Builder dialog=new AlertDialog.Builder(page).setNegativeButton("返回",(d,n)->back.run());
                    if(accept!=null)dialog.setPositiveButton(action,(d,n)->accept.run());
                    return dialog.show();
                }
            }
            """);
        sources.put("com/limelight/control/DesktopRelease.java","""
            package com.limelight.control;
            final class DesktopRelease {
                final boolean paused=false;
                enum Result { RELEASED, STALE, IDENTITY, UNCONFIRMED }
                interface Binding {void verify() throws Exception;}
                volatile Result outcome=Result.RELEASED;
                volatile int calls;
                boolean cancelled;
                boolean available(){return !cancelled&&calls==0;}
                long remainingMs(){return 55000;}
                String owner(Binding binding){return "书房平板";}
                void cancel(){cancelled=true;}
                Result request(Binding verifier){
                    try{verifier.verify();}catch(Exception error){throw new AssertionError(error);}
                    calls++;return outcome;
                }
            }
            """);
        sources.put("com/limelight/control/OfficeConnection.java","""
            package com.limelight.control;
            public class OfficeConnection implements RemoteInput {
                public String deviceType;
                public void deviceKind(String kind){deviceType=kind;}
                public interface Listener {
                    default void onDeviceKind(String kind){}
                    default boolean canDecodePcVideo(){return false;}
                    void onReady(int w,int h);void onFrame(OfficeFrame f);void onVideo(OfficeVideoFrame f);
                    default void onUnsupportedVideo(long seq,int width,int height,boolean reset){}
                    default void onUnsupportedVideo(long seq,int width,int height,boolean reset,boolean regional){onUnsupportedVideo(seq,width,height,reset);}
                    default void onSecuring(){}
                    default void onInputReady(){}
                    default void onDisplayPaused(boolean paused,long epoch){}
                    default void onSourceChanged(long epoch){}
                    default void onDisplayResumed(long epoch){}
                    void onState(int w,int h,boolean d,boolean a,String r);void onCapabilities(boolean v);
                    void onError(String s,int c,String m);void onClosed();default void onStatus(OfficeStatus s){}
                }
                public boolean version2=true,closed,controllerOnly,displayOnly;public String strategy;public int rateKbps;public int videoErrors;
                boolean login,restart;
                int restartRequests;
                void setSavedMobilePeer(){}
                boolean isWindowsLogin(){return login;}
                boolean canRestartWindows(){return restart;}
                boolean requestRestart(){restartRequests++;return true;}
                public void setDisplayOnly(boolean value){displayOnly=value;}
                public boolean split=true,inputBound=true;
                public boolean isVersion4(){return split&&!controllerOnly;}
                interface PcProof {String auth(String host,String nonce,String codec,String session) throws java.io.IOException,java.security.GeneralSecurityException;}
                boolean pc,pcInput=true,pcFiles=true;
                public PcProof boundProof;
                public void setPcPeer(PcProof proof){pc=true;split=false;boundProof=proof;}
                void setTemporaryPcPeer(PcProof proof){setPcPeer(proof);pcFiles=false;}
                boolean manualDesktop,ended;
                DesktopRelease release;
                void setSavedPcPeer(PcProof proof,boolean manual,java.util.function.BooleanSupplier guard){setPcPeer(proof);manualDesktop=manual;}
                boolean remoteEnded(){return ended;}
                DesktopRelease takeDesktopRelease(){DesktopRelease v=release;release=null;return v;}
                public boolean canReconfigure(){return !pc&&version2;}
                boolean resolution;
                int requestW,requestH,resolutionCalls;
                boolean canChangeResolution(){return pc&&pcWindows&&resolution&&canUseInput()&&!controllerOnly;}
                boolean requestResolution(int w,int h){
                    if(!canChangeResolution()||w==requestW&&h==requestH)return false;
                    requestW=w;requestH=h;resolutionCalls++;return true;
                }
                int requestWidth(){return requestW;}
                int requestHeight(){return requestH;}
                boolean pcWindows;
                public boolean isMacPeer(){return pc&&!pcWindows;}
                boolean pcVideoNegotiated(){return pc&&split;}
                boolean usesDictionary(){return split;}
                public boolean canUseInput(){return pcInput&&!displayOnly;}
                public boolean canUseFiles(){return pcFiles&&!displayOnly&&!controllerOnly;}
                String deliverySummary(){return "更新 30 次/秒 · 操作往返 4 ms";}
                public boolean isInputChannelReady(){return canUseInput()&&(!isVersion4()||inputBound);}
                long desktopBytes(boolean download){return download?91:63;}
                boolean pauseCapable, paused;long epoch;
                public final java.util.List<Boolean> pauseRequests=new java.util.ArrayList<>();
                public boolean supportsDisplayPause(){return pauseCapable;}
                public boolean setDisplayPaused(boolean desired){
                    if(!pauseCapable)return false;
                    pauseRequests.add(desired);
                    if(desired)epoch++;
                    paused=desired;return true;
                }
                public boolean acceptsDisplayFrames(){return !paused&&!closed;}
                boolean canParkDesktop(){return pauseCapable&&paused&&suspended&&!closed&&!ended;}
                public long displayEpoch(){return epoch;}
                boolean suspended; public void suspendInput(boolean value){suspended=value;}
                public final java.util.List<Long> acks=new java.util.ArrayList<>();
                public final java.util.List<String> configs=new java.util.ArrayList<>(),inputs=new java.util.ArrayList<>();
                public OfficeConnection(android.content.Context c,String h,java.security.cert.X509Certificate p,Listener l){}
                public boolean highRefreshEnabled(){return screenHz>=59;}public float screenHz;public void setScreenRefreshRate(float hz){screenHz=hz;}public void setControllerOnly(boolean v){controllerOnly=v;}public void configurePolicy(String s,int r,boolean compact){strategy=s;rateKbps=r;}public boolean supportsCompact(){return true;}public boolean isVersion3(){return true;}public void start(){}public void close(){closed=true;}public boolean isVersion2(){return version2;}
                public void configureDesktop(int w,int h,boolean d,boolean a,boolean v){configs.add(w+","+h+","+d+","+a+","+v);}
                public int presented;public void acknowledgeFrame(long s){acknowledgeFrame(s,true);}public void acknowledgeFrame(long s,boolean shown){if(shown)presented++;acks.add(s);}public void reportVideoError(){videoErrors++;}
                public int actionX,actionY;
                void positionForAction(int x,int y){actionX=x;actionY=y;}
                public void sendMouseAbsolute(int x,int y){inputs.add("absolute:"+x+","+y);}public void sendMouseMove(short x,short y){inputs.add("relative");}
                public void sendMouseButtonDown(byte b){inputs.add("down:"+b);}public void sendMouseButtonUp(byte b){inputs.add("up:"+b);}
                public void sendMouseScroll(byte n){}public void sendMouseHighResScroll(short n){inputs.add("scroll");}public void sendMouseHighResHScroll(short n){}
                public void sendKeyboardInput(short k,byte d,byte m,byte f){inputs.add("key");}
                public boolean offerKeyboardInput(short k,byte d){inputs.add("key");return true;}public boolean offerText(String value){sendUtf8Text(value);return true;}public void sendUtf8Text(String t){inputs.add("text");}
            }
            """);
        sources.put("com/limelight/control/OfficeStatus.java","package com.limelight.control;public class OfficeStatus {public String codec=\"png\",strategy=\"office\",reason=\"video_encode_failed\",displayReason=\"nearest_mode\",role=\"display\";public int rateKbps=1024,width=800,height=400,fps=1,encodeMs=2,sendMs=3,peers=2;public long mediaBytes=4096;public boolean remoteCursor=true;}");
        sources.put("android/hardware/Sensor.java","package android.hardware;public class Sensor {public static final int TYPE_GAME_ROTATION_VECTOR=15,TYPE_ROTATION_VECTOR=11,TYPE_GRAVITY=9;private final int type;public Sensor(int t){type=t;}public int getType(){return type;}}");
        sources.put("android/hardware/SensorEvent.java","package android.hardware;public class SensorEvent {public Sensor sensor;public float[] values;public long timestamp;}");
        sources.put("android/hardware/SensorEventListener.java","package android.hardware;public interface SensorEventListener {void onSensorChanged(SensorEvent e);void onAccuracyChanged(Sensor s,int a);}");
        sources.put("android/hardware/SensorManager.java","package android.hardware;public class SensorManager {public static SensorManager instance=new SensorManager();public static final int SENSOR_DELAY_GAME=1;public int available=15,registered,unregistered;public Sensor selected;public SensorEventListener listener;public Sensor getDefaultSensor(int t){return t==available?new Sensor(t):null;}public boolean registerListener(SensorEventListener l,Sensor s,int rate){listener=l;selected=s;registered++;return true;}public void unregisterListener(SensorEventListener l){listener=null;unregistered++;}public static void getRotationMatrixFromVector(float[] r,float[] v){r[6]=v[0];r[7]=v[1];r[8]=v[2];}}");
        sources.put("com/limelight/control/OfficeFrame.java","""
            package com.limelight.control;
            public class OfficeFrame {
                public long sequence;public int width=800,height=400,cursorX=10,cursorY=20;public boolean cursorVisible=true,reset,last=true,jpeg,regional,first=true;
                public final java.util.List<Object> patches=new java.util.ArrayList<>(),copies=new java.util.ArrayList<>();boolean fromVideo;
                public OfficeFrame(long s,boolean reset,boolean pixels){sequence=s;this.reset=reset;if(pixels)patches.add(new Object());}
            }
            """);
        sources.put("com/limelight/control/OfficeVideoFrame.java","package com.limelight.control;public class OfficeVideoFrame {public long sequence;public int width=800,height=400,streamWidth=800,streamHeight=400,regionX,regionY,regionWidth,regionHeight,cursorX=10,cursorY=20;public byte[] data={0,0,1,65,1};public boolean cursorVisible=true,reset=true;public OfficeVideoFrame(long s){sequence=s;}}");
        sources.put("android/os/Build.java","package android.os;public class Build {public static class VERSION {public static int SDK_INT=33;}}");
        sources.put("android/annotation/TargetApi.java","package android.annotation;public @interface TargetApi {int value();}");
        sources.put("android/graphics/RuntimeShader.java","""
            package android.graphics;
            public class RuntimeShader {
                public static boolean failModel,missingShader;
                public static int models;
                public RuntimeShader(String src) {
                    if(missingShader)throw new NoSuchMethodError("RuntimeShader driver missing");
                    if(src.contains("half4x4")) {
                        models++;
                        if(failModel) throw new IllegalArgumentException("model rejected by driver");
                    }
                }
                public void setFloatUniform(String name,float x,float y){}
            }
            """);
        sources.put("android/graphics/RenderEffect.java","package android.graphics;public class RenderEffect {public static RenderEffect createRuntimeShaderEffect(RuntimeShader src,String name){return new RenderEffect();} }");
        sources.put("com/limelight/control/OfficeDesktopView.java","""
            package com.limelight.control;
            public class OfficeDesktopView extends android.view.View {
                public boolean content=true;public final java.util.List<Runnable> completions=new java.util.ArrayList<>();
                public OfficeDesktopView(android.content.Context c){super(c);}public void fitToScreen(){}boolean direct;void setHighRefresh(boolean v){direct=v;}
                float zoom=1; int revealX,revealY,rx,ry,rw,rh;
                public void videoWindow(int x,int y,int w,int h){rx=x;ry=y;rw=w;rh=h;}
                int pinchStarts;
                void beginPinch(){pinchStarts++;}
                void pinch(float x,float y,float u,float v,float factor){zoom*=factor;}
                void revealCursor(int x,int y){revealX=x;revealY=y;}
                public void setContentVisible(boolean v){content=v;}boolean bitmap;boolean hasBitmap(){return bitmap;}
                int applied;
                boolean stableBitmap(int w,int h){return bitmap&&content&&visibility==VISIBLE&&completions.isEmpty();}
                void apply(Batch b)throws java.io.IOException{applied++;if(!b.frame.patches.isEmpty())bitmap=true;}
                void afterDraw(Runnable r){completions.add(r);}void cancelDraw(){completions.clear();}public void paint(){if(content&&visibility==VISIBLE){var ready=new java.util.ArrayList<>(completions);completions.clear();for(Runnable r:ready)r.run();}}
                public void close(){cancelDraw();}
                void retireSource(){cancelDraw();bitmap=false;}
                static class Decoder {
                    int resets;
                    void resetForResume(){resets++;}
                    boolean mixed,macVideo,pcPatches;
                    void enablePcVisuals(){mixed=true;}
                    void enablePcVideoPatches(boolean mac){pcPatches=true;macVideo=mac;}
                    Batch decode(OfficeFrame f,boolean progressive)throws java.io.IOException{return new Batch(f);}boolean region;void acceptVideo(long s,int w,int h,boolean r)throws java.io.IOException{}void acceptVideo(long s,int w,int h,boolean r,boolean v)throws java.io.IOException{region=v;}void close(){}}
                static class Batch {boolean needsVideoBase;Object videoBase;final OfficeFrame frame;final boolean first,exact;Batch(OfficeFrame f){frame=f;first=f.first;exact=!f.jpeg;needsVideoBase=f.fromVideo;}void close(){}}
            }
            """);
        sources.put("com/limelight/control/OfficeVideoSurface.java","""
            package com.limelight.control;
            public class OfficeVideoSurface extends android.view.View {
                public interface Callback{default boolean cancelledBeforeSubmit(){return false;}default long presentationDelayNs(){return 0;}void onRendered(long s);void onFailure();default void onFailure(String phase){onFailure();}default void onSoftwareRetry(String phase){}default void onCancelled(){}default void onPresentationTime(long ms){}default void onPresentationDelayed(){}default void onSurfaceLost(){onCancelled();}}
                public Callback callback,queued;public long sequence,next,cursorSeq=-1;public boolean closed;
                public String timing="H.264  2 帧";
                String videoDetails(){return timing;}
                void acceptCursor(long s,int w,int h)throws java.io.IOException{
                    if(callback!=null||queued!=null||closed)throw new java.io.IOException("cursor out of order");
                    cursorSeq=s;
                }
                public OfficeVideoSurface(android.content.Context c){super(c);}public void fit(int w,int h,int sw,int sh){}
                public synchronized void submit(OfficeVideoFrame f,Callback c){
                    if(callback==null){callback=c;sequence=f.sequence;}
                    else if(queued==null){queued=c;next=f.sequence;}
                    else throw new AssertionError("More than two video frames in flight");
                }
                public void render(){render(16);}
                public synchronized void render(long ms){Callback c=callback;long id=sequence;callback=queued;sequence=next;queued=null;if(c!=null){c.onPresentationTime(ms);c.onRendered(id);}}
                public synchronized void pause(){Callback c=callback,q=queued;callback=queued=null;if(c!=null)c.onCancelled();if(q!=null)q.onCancelled();}
                public void close(){closed=true;pause();}
            }
            """);
        sources.put("com/limelight/control/OfficeCursorOverlay.java","package com.limelight.control;public class OfficeCursorOverlay extends android.view.View {public int x,y;public boolean shown=true,active,video,edgeMarker;public OfficeCursorOverlay(android.content.Context c,OfficeDesktopView d){super(c);}public void setPosition(int x,int y){this.x=x;this.y=y;}public void setDesktop(int w,int h){}public void setShown(boolean v){shown=v;}public boolean isShownLocally(){return shown;}public void setActive(boolean v){active=v;}public void setVideo(boolean v){video=v;}public void setEdgeMarker(boolean v){edgeMarker=v;}void reading(android.view.View layer,boolean enabled){}public void close(){active=false;}}");
        sources.put("com/limelight/control/SessionOverlay.java","package com.limelight.control;public class SessionOverlay {boolean fullMouse(){return true;}android.widget.Button mouseSwitch(){return new android.widget.Button(null);} interface Delivery{String sample();} void setDeliverySource(Delivery source){}public boolean ready,controlOnly,padHidden,gesture,statsVisible=true;public boolean isGestureActive(){return gesture;}public void setTransportInfo(String v){transport=v;}public String transport;public String info;public final RemoteInput input;public SessionOverlay(android.app.Activity a,android.widget.FrameLayout p,RemoteInput i,Runnable r){input=i;}public void setInfo(String s){info=s;}public void setStatsOffset(int p){}public void setStatsVisible(boolean v){statsVisible=v;}public boolean areStatsVisible(){return statsVisible;}public void setEditing(boolean v){}public void beginSession(){}public void setReady(boolean v){ready=v;}public void cancelInput(){}public void setControlOnly(boolean v){controlOnly=v;}public void setPadHidden(boolean v){padHidden=v;}public void refreshLayout(){}public void close(){}}");
        sources.put("com/limelight/control/ControlPanel.java","package com.limelight.control;public class ControlPanel {public static class ResumeState {} public ResumeState leave(){return null;} public void restore(ResumeState state,long time){}public interface EditorListener{void changed(boolean v);default void typing(boolean enabled){}default void reserve(int bottom,int end){}default boolean canMagnify(){return false;}default void magnify(boolean on){}}public android.widget.Button clipboardButton(){return null;}public boolean dismissInput(){return false;}public void onHostBlur(){}public boolean ready;public int textOpens;public void resetTypingContext(){}public ControlPanel(android.app.Activity a,android.widget.FrameLayout p,RemoteInput i,EditorListener l,OfficeConnection connection){}public void setReady(boolean v){ready=v;}public void cancel(){}public void refreshLayout(){}public void showTextInput(){if(ready)textOpens++;}public void close(){}}");
        sources.put("com/limelight/control/ConnectionScreen.java","""
            package com.limelight.control;
            public class ConnectionScreen extends android.widget.FrameLayout {
                public static void sessionTheme(android.app.Activity page){}
                public static final int BACKGROUND=0,ACCENT=1,MUTED=2,SURFACE=3,BORDER=4,TEXT=5;
                public static void styleAction(android.widget.Button button,boolean primary){}
                public static int barDp(android.content.Context c){return c.getResources().getConfiguration().orientation==2?40:48;}
                public static int shortcutDp(android.content.Context c){return c.getResources().getConfiguration().orientation==2?72:86;}
                public String phase,stage; public Integer code; public boolean retryEnabled;
                Object image;
                void clearStill(){image=null;}
                void recovering(Object bitmap,String label){begin();phase=label;image=bitmap;}
                public final Runnable retry,back;
                public ConnectionScreen(android.app.Activity a,String name,String mode,Runnable retry,Runnable back){super(a);this.retry=retry;this.back=back;}
                void setTemporary(boolean temporary){}
                public void begin(){phase="connect";stage=null;code=null;retryEnabled=false;setVisibility(VISIBLE);}
                public void progress(String title,String message){phase=title;}
                public void showNotice(String title,String message){begin();retryEnabled=true;progress(title,message);}
                public void interrupted(){phase="连接中断";image=null;setVisibility(VISIBLE);}
                public void showFailure(String stage,int code,String message,boolean connected,boolean retryable){this.stage=stage;this.code=code;retryEnabled=retryable;setVisibility(VISIBLE);}
                public void hide(){setVisibility(GONE);}
            }
            """);
        return sources;
    }
    public static void main(String[] args) throws Exception {
        Path scratch=Files.createTempDirectory("office-activity-jvm-");
        Path classes=Files.createDirectory(scratch.resolve("classes"));
        Map<String,String> sources=baseSources();
        sources.put("android/widget/TextView.java","package android.widget; public class TextView extends android.view.View {public TextView(android.content.Context c){super(c);}}");
        sources.put("android/widget/Toast.java","""
            package android.widget;
            public class Toast {
                public static final int LENGTH_LONG=1;
                public static Toast makeText(android.content.Context c,String text,int length){return new Toast();}
                public void show(){}
            }
            """);
        sources.put("com/limelight/control/MobileIcons.java","package com.limelight.control;class MobileIcons {static void icon(android.view.View v,String icon,String title,int size){}}");
        sources.put("com/limelight/control/DesktopKeyboard.java","""
            package com.limelight.control;
            final class DesktopKeyboard extends android.view.View {
                final java.util.function.Consumer<int[]> send;
                boolean open;
                DesktopKeyboard(android.app.Activity a,java.util.function.Consumer<int[]> listener){super(a);send=listener;}
                void openForLogin(){open=true;}
                void onLayoutChanged(Runnable listener){}
                int heightIn(int available,int width){return available/2;}
                void cancel(){}
                void close(){open=false;}
            }
            """);
        sources.put("com/limelight/control/ExternalKeys.java","""
            package com.limelight.control;
            final class ExternalKeys {
                interface Target {boolean acceptsExternal();void external(int code,boolean down);void cancel();}
                private final android.widget.TextView key=new android.widget.TextView(null);
                ExternalKeys(android.app.Activity a,android.widget.FrameLayout root,Target panel,Runnable release){}
                android.widget.TextView button(){return key;}
                void render(boolean show){}
                void cancel(){}
                void close(){}
            }
            """);
        sources.put("com/limelight/control/OfficeSessionMenu.java","""
            package com.limelight.control;
            import android.app.Activity;
            final class OfficeSessionMenu {
                static boolean warning;
                static void watch(Activity a){}
                static void show(Activity a,OfficeActivity.Session s){}
                static void missing(Activity a){}
                static void home(Activity a){}
                static void mismatch(Activity a,OfficeActivity.Session s){warning=true;}
                static void confirmLeave(Activity a,Runnable r){warning=true;}
            }
            """);
        sources.put("com/limelight/control/OfficeTitles.java","""
            package com.limelight.control;
            class OfficeTitles {
                static String name(android.content.Context c,java.security.cert.X509Certificate p,String h,String title){
                    return title==null?"设备":title;
                }
            }
            """);
        sources.put("com/limelight/control/FileTransferActivity.java","package com.limelight.control;public class FileTransferActivity extends android.app.Activity{}");
        sources.put("com/limelight/control/OfflineVoice.java","""
            package com.limelight.control;
            final class OfflineVoice {
                interface Listener {void onReady();void onResult(String text);void onError(String message);}
                static OfflineVoice current;
                Listener listener;int stops,cancels;
                static OfflineVoice start(android.content.Context context,Listener callback) {
                    current=new OfflineVoice();current.listener=callback;return current;
                }
                void stop(){stops++;}void cancel(){cancels++;}
            }
            """);
        sources.compute("com/limelight/control/ControlPanel.java",(key,s)->s.replace("public void close()","public boolean requesting,paused;public boolean isRequestingVoicePermission(){return requesting;}public void onHostFocus(){}public boolean onPermissionsResult(int id,String[] names,int[] values){requesting=false;return true;}public void pause(){paused=true;}public void resume(){paused=false;}public void close(){}"));
        sources.compute("com/limelight/control/ControlPanel.java",(key,s)->s.replace("public void close()","public boolean hidden,mac;public void setMacPeer(boolean v){mac=v;}public void setHidden(boolean h){hidden=h;}public void close()"));
        sources.put("com/limelight/ui/HandyUi.java","""
            package com.limelight.ui;
            public class HandyUi {
                public static final int QUIET=0;
                public int red,ink,base;
                private android.app.Activity activity;
                public static HandyUi of(android.app.Activity activity){HandyUi ui=new HandyUi();ui.activity=activity;return ui;}
                public android.app.AlertDialog.Builder dialog(){return new android.app.AlertDialog.Builder(activity);}
                public void styleDialog(android.app.AlertDialog dialog){}
                public android.widget.LinearLayout row(){return new android.widget.LinearLayout(activity);}
                public android.widget.TextView single(String s,int size,int color,boolean bold){return new android.widget.TextView(activity);}
                public android.widget.Button button(String label,int kind,Runnable click){
                    android.widget.Button button=new android.widget.Button(activity);
                    button.setText(label);button.setOnClickListener(v->click.run());return button;
                }
                public Object box(int width,int height){return null;}
                public Object weight(float weight,int height){return null;}
                public static android.content.SharedPreferences preferences(android.content.Context c) {
                    return c.getSharedPreferences("handy_appearance_v2",0);
                }
            }
            """);
        sources.compute("com/limelight/control/SessionOverlay.java",(key,s)->s.replace(
                "public class SessionOverlay {","public class SessionOverlay {int pictures;void receivedFrame(){pictures++;}"));
        sources.compute("com/limelight/control/ControlPanel.java",(key,s)->s.replace(
                "public class ControlPanel {","public class ControlPanel {boolean zoomEditing; boolean isEditing(){return zoomEditing;} boolean canEditClipboard(){return false;} void openClipboard(){throw new AssertionError();}"));
        sources.compute("com/limelight/control/OfficeToolbar.java",(key,s)->s.replace("public void enter()","""
            void afterDialog(android.widget.Button button){}
            boolean rail;
            boolean sessionRailActive(){return rail;}
            boolean showPanel(String title,String[] labels,Runnable[] commands,java.util.function.BooleanSupplier enabled,int selected){return false;}
            boolean showPanel(String title,String[] labels,Runnable[] commands,java.util.function.BooleanSupplier enabled){return false;}
            boolean status(String title,String detail){return false;}
            boolean dismissPanel(){return false;}
            boolean showing;boolean showingPanel(){return showing;}
            void reserve(int bottom){}
            public void enter()"""));
        sources.compute("com/limelight/control/ControlPanel.java",(key,s)->s.replace("public class ControlPanel {","public class ControlPanel {void keyboard104(boolean enabled){} void regionalKeys(boolean enabled){}"));
        sources.put("com/limelight/control/DesktopTiming.java","package com.limelight.control;final class DesktopTiming{static int sample(java.net.Socket peer){return -1;}}");
        sources.compute("com/limelight/control/OfficeConnection.java",(key,s)->s.replace("public class OfficeConnection implements RemoteInput {",
                "public class OfficeConnection implements RemoteInput { boolean supportsKeyboard104(){return true;} boolean supportsRegionalKeys(){return false;} int desktopRtt(java.util.function.ToIntFunction<java.net.Socket> read){return -1;}"));
        sources.compute("android/content/res/Configuration.java",(key,s)->s.replace("public int orientation=2;","public static int direction=2,smallestScreenWidthDp;public int orientation=direction;"));
        sources.compute("android/content/pm/ActivityInfo.java",(key,s)->s.replace("public static final int SCREEN_ORIENTATION_PORTRAIT","public static final int SCREEN_ORIENTATION_USER=2,SCREEN_ORIENTATION_PORTRAIT"));
        sources.compute("com/limelight/control/SessionOverlay.java",(key,s)->s.replace("boolean fullMouse(){return true;}",
                "Boolean fineScroll;void desktopScroll(boolean fine){fineScroll=fine;}TrackpadInput.Direct direct;boolean browse;void desktopMode(Runnable choose,boolean b,TrackpadInput.Direct d){direct=d;browse=b;}void reserveKeyboard(int bottom,int end){}boolean fullMouse(){return !browse;}"));
        sources.compute("com/limelight/control/ControlPanel.java",(key,s)->s.replace("EditorListener l,OfficeConnection connection)","EditorListener l,OfficeConnection connection,OfficeConnection localPaste)"));
        sources.compute("com/limelight/control/ControlPanel.java",(key,s)->s.replace("public int textOpens;","public int textOpens,pastes;void acceptedKey(short code,byte mods){}boolean editShortcut(android.view.KeyEvent event,boolean editor){if(PasteShortcut.firstDown(event))pastes++;return true;}"));
        sources.compute("com/limelight/control/OfficeDesktopView.java",(key,s)->s.replace("public void fitToScreen(){}",
                "final DesktopViewport viewport=new DesktopViewport(); DesktopViewport viewport(){return viewport;}boolean canBrowse(){return true;}public void fitToScreen(){}"));
        // The real dialog is exercised by SessionChromeParityTest. Retain its
        // lifetime here so the activity's actual input and frame gates still run.
        sources.put("com/limelight/control/LocalZoomDialog.java","""
            package com.limelight.control;
            final class LocalZoomDialog extends android.app.AlertDialog {
                int x=-1,y=-1;
                LocalZoomDialog(OfficeActivity owner,OfficeDesktopView desktop,android.view.View chrome){}
                void cursor(int x,int y){this.x=x;this.y=y;}
            }
            """);
        sources.compute("android/content/SharedPreferences.java",(key,s)->s
                .replace("public int getInt(String k,int d){return d;}","public static int cursorSize=-1;public int getInt(String k,int d){return \"desktop_cursor_size\".equals(k)&&cursorSize>=0?cursorSize:d;}")
                .replace("public Editor putInt(String k,int v){return this;}","public Editor putInt(String k,int v){if(\"desktop_cursor_size\".equals(k))cursorSize=v;return this;}")
                .replace("public static String resolution;", "public static String resolution; public static Boolean hover; static java.util.Map<String,Boolean> flags=new java.util.HashMap<>(); public boolean getBoolean(String k,boolean d){return k.equals(\"desktop_hover\")?(hover==null?d:hover):flags.getOrDefault(k,d);}")
                .replace("public void apply()", "public Editor putBoolean(String k,boolean v){if(k.equals(\"desktop_hover\"))hover=v;else flags.put(k,v);return this;}public void apply()"));
        sources.compute("com/limelight/control/OfficeCursorOverlay.java",(key,s)->s
                .replace("void reading(android.view.View layer,boolean enabled)", "int size=-1;int pointerSize(){return size;}void setPointerSize(int value){size=value;}void setVideoLayer(android.view.View layer){}void reading(boolean enabled)"));
        sources.compute("com/limelight/control/SessionOverlay.java",(key,s)->s
                .replace("public void close()", "interface Zoom{void zoom(float x,float y,float u,float v,float k);} Zoom pinch;Runnable beginPinch;void setPinchListener(Runnable begin,Zoom z){beginPinch=begin;pinch=z;}public void pause(){}public void resume(){}public void close()"));
        sources.compute("com/limelight/control/SessionOverlay.java",(key,s)->s.replace("public String info;",
                "void keyboardOpen(boolean open,OfficeDesktopView surface){}public String info;"));
        sources.compute("com/limelight/control/SessionOverlay.java",(key,s)->s.replace("public String info;",
                "public String info,summary=\"\";public void setStreamStatus(String label,String detail){summary=label;info=detail;}public String statusSummary(){return summary;}public String technicalDetails(){return info+transport;}public String details(){return summary+info+transport;}"));
        sources.put("android/content/ComponentCallbacks2.java","package android.content;public interface ComponentCallbacks2{int TRIM_MEMORY_UI_HIDDEN=20;}");
        sources.compute("android/app/Activity.java",(key,s)->s.replace("public void onCreate(",
                "public void setRecentsScreenshotEnabled(boolean on){}public void onTrimMemory(int n){}public void onLowMemory(){}public void onCreate("));
        sources.compute("android/view/WindowManager.java",(key,s)->s.replace("FLAG_KEEP_SCREEN_ON=1","FLAG_SECURE=2,FLAG_KEEP_SCREEN_ON=1"));
        sources.compute("com/limelight/control/OfficeConnection.java",(key,s)->s.replace("public String deviceType;",
                "public String deviceType;boolean network;boolean transportInterrupted(){return network;}boolean hasDesktopSizes(){return resolution;}boolean hostChangedSize(){return false;}int localLimit;void presentationLimit(int hz){localLimit=hz;}"));
        sources.compute("com/limelight/control/OfficeDesktopView.java",(key,s)->s.replace("public void fitToScreen(){}",
                "int restored;void restoreCrop(DesktopViewport saved){restored++;}public void fitToScreen(){}"));
        sources.compute("com/limelight/control/ConnectionScreen.java",(key,s)->s.replace("void hide(){setVisibility(GONE);}","void hide(){clearStill();setVisibility(GONE);}"));
        sources.put("com/limelight/control/PictureSettings.java","""
            package com.limelight.control;
            import android.content.Context;
            import java.security.cert.X509Certificate;
            final class PictureSettings {
                static OfficePicture initial;
                static OfficePicture load(Context c,X509Certificate pin,boolean pc){return initial!=null?initial:OfficePicture.decode(null,pc);}
                static void viewport(Context c,X509Certificate pin,boolean supported){}
                static void resolution(Context c,X509Certificate pin,boolean pc,int previous,int next){}
                static void policy(Context c,X509Certificate pin,boolean pc,String strategy,int rate,int scale){}
            }
            """);
        sources.put("com/limelight/control/OfficeStill.java","""
            package com.limelight.control;
            import java.security.cert.X509Certificate;
            final class OfficeStill {
                X509Certificate pin;String client;boolean view;
                final DesktopViewport crop=new DesktopViewport();
                Object image;
                static OfficeStill dropPixels(OfficeStill previous) {
                    if(previous!=null)previous.image=null;
                    return previous;
                }
                static OfficeStill viewportOnly(X509Certificate pin,String client,boolean view,OfficeDesktopView desktop) {
                    if(pin==null)return null;
                    OfficeStill frame=new OfficeStill();frame.pin=pin;frame.client=client;frame.view=view;return frame;
                }
                static OfficeStill capture(X509Certificate pin,String client,boolean view,OfficeDesktopView desktop,OfficeVideoSurface video,boolean playing,boolean regional) {
                    if(pin==null)return null;
                    OfficeStill frame=viewportOnly(pin,client,view,desktop);frame.image=new Object();return frame;
                }
                boolean matches(X509Certificate other,String id,boolean displayOnly){
                    return pin.equals(other)&&java.util.Objects.equals(client,id)&&view==displayOnly;
                }
            }
            """);
        sources.compute("com/limelight/control/ControlPanel.java",(key,s)->s.replace("public class ControlPanel {",
                "public class ControlPanel {boolean localSheet;int dockMode,restores;boolean hasLocalSheet(){return localSheet;}int keyboardMode(){return dockMode;}void restoreKeyboard(int value){dockMode=value;restores++;}"));
        sources.put("com/limelight/control/EarlyReturnAssertions.java","""
            package com.limelight.control;
            import android.os.Bundle;
            import android.os.Handler;
            import android.view.View;
            import java.security.cert.X509Certificate;
            import static com.limelight.control.ActivityAssertions.*;
            final class EarlyReturnAssertions {
                static OfficeActivity page(X509Certificate pin,Bundle saved,boolean guest)throws Exception {
                    OfficeActivity app=new OfficeActivity();
                    if(guest)app.intent.putExtra(PcIdentity.EXTRA_TEMPORARY,"ticket");
                    else app.intent.putExtra(OfficeActivity.EXTRA_HOST,"fixture.invalid")
                            .putExtra(OfficeActivity.EXTRA_SERVER_CERT,pin.getEncoded())
                            .putExtra(PcIdentity.EXTRA_CLIENT,"a".repeat(64));
                    app.onCreate(saved);
                    // The test certificate is a token, not a DER-encoded identity.
                    if(!guest){set(app,"pin",pin);set(app,"initialError",null);}
                    app.onResume();app.onWindowFocusChanged(true);
                    return app;
                }
                static void prepare(OfficeActivity.Session s)throws Exception {
                    s.onCapabilities(true);s.onReady(800,400);s.onState(800,400,true,false,"disabled");
                    s.onInputReady();Handler.drain();
                    reader(()->s.onFrame(new OfficeFrame(1,true,true)));Handler.drain();
                }
                static void blocked(OfficeActivity app,DesktopNotice reason,String label)throws Exception {
                    ConnectionScreen error=(ConnectionScreen)get(app,"connectionScreen");
                    error.retry.run();Handler.advance(21000);
                    check(get(app,"session")==null&&get(app,"interruption")==reason&&
                            android.app.AlertDialog.positive==null&&DesktopAlerts.detail.contains(
                            reason==DesktopNotice.IDENTITY?"身份":"权限")&&!DesktopAlerts.detail.contains("private fixture"),label);
                }
                static void run(X509Certificate pin)throws Exception {
                    boolean timers=Handler.timers;
                    Handler.timers=true;
                    try {
                        for(boolean ready:new boolean[]{false,true})
                        for(String path:new String[]{"overlay","home","cancel","guest","identity","unauthorized","revoked",
                                "input","queued identity","queued revocation"}) {
                            String label=(ready?"before first draw: ":"before ready: ")+path;
                            PcIdentity.Temporary visit=path.equals("guest")?new PcIdentity.Temporary(pin):null;
                            OfficeActivity app=page(pin,null,visit!=null);
                            OfficeActivity.Session s=(OfficeActivity.Session)get(app,"session");
                            OfficeConnection link=s.connection;link.pauseCapable=true;
                            ConnectionScreen screen=(ConnectionScreen)get(app,"connectionScreen");
                            s.onSecuring();Handler.drain();
                            if(ready)prepare(s);
                            OfficeDesktopView canvas=(OfficeDesktopView)get(app,"desktop");
                            Runnable late=ready?canvas.completions.get(0):s::onSecuring;
                            check(!s.firstRendered&&!s.controlsEnabled&&link.acks.isEmpty()&&screen.getVisibility()==View.VISIBLE
                                    &&screen.phase.equals(ready?"正在等待首帧":"正在验证电脑身份"),label);
                            app.onWindowFocusChanged(false);Handler.advance(800);
                            if(path.equals("overlay")) {
                                app.onWindowFocusChanged(true);
                                check(get(app,"session")==s&&!link.closed&&link.pauseRequests.isEmpty()&&
                                        !s.controlsEnabled&&link.inputs.isEmpty()&&link.acks.isEmpty(),label);
                                if(!ready)prepare(s);
                                canvas.paint();Handler.drain();
                                check(s.controlsEnabled&&link.presented==1&&screen.getVisibility()==View.GONE,label);
                            } else {
                                int code=switch(path) {
                                    case "identity","queued identity" -> -1;
                                    case "unauthorized" -> -2;
                                    case "revoked","queued revocation" -> -4;
                                    case "input" -> -6;
                                    default -> 0;
                                };
                                Bundle saved=new Bundle();
                                if(path.equals("cancel"))app.onBackPressed();
                                if(code!=0) {
                                    s.onError(code==-1?"identity":code==-6?"input":"auth",code,"private fixture text");
                                    if(!path.startsWith("queued"))Handler.drain();
                                    app.onSaveInstanceState(saved);
                                }
                                app.onPause();app.onStop();Handler.advance(120001);
                                check(get(app,"session")==null&&s.closed&&link.closed&&link.pauseRequests.isEmpty()&&
                                        s.still==null&&screen.image==null&&link.inputs.isEmpty(),label);
                                app.onResume();app.onWindowFocusChanged(true);late.run();Handler.drain();
                                check(link.acks.isEmpty()&&link.inputs.isEmpty()&&!s.firstRendered,label+" late callback");
                                if(path.equals("home")) {
                                    OfficeActivity.Session next=(OfficeActivity.Session)get(app,"session");
                                    check(next!=null&&next!=s&&next.pin.equals(pin)&&s.pcClient.equals(next.pcClient)&&
                                            !next.connection.manualDesktop&&!next.controlsEnabled&&!next.firstRendered,label);
                                    prepare(next);check(!next.controlsEnabled&&next.connection.acks.isEmpty(),label);
                                    ((OfficeDesktopView)get(app,"desktop")).paint();Handler.drain();
                                    check(next.controlsEnabled&&next.connection.presented==1,label);
                                } else {
                                    check(get(app,"session")==null&&(visit==null||visit.closed),label+" automatic retry");
                                    if(code!=0) {
                                        DesktopNotice reason=code==-1?DesktopNotice.IDENTITY:DesktopNotice.PERMISSION;
                                        blocked(app,reason,label);
                                        OfficeActivity restored=page(pin,saved,false);
                                        blocked(restored,reason,label+" after recreation");
                                        restored.onDestroy();
                                    }
                                }
                            }
                            app.onDestroy();Handler.drain();
                        }
                    } finally {Handler.timers=timers;}
                    System.out.println("EarlyReturnAssertions passed: 2 desktop opening stages x 10 focus, return and cancellation paths");
                }
            }
            """);
        sources.put("com/limelight/control/PurposeAssertions.java","""
            package com.limelight.control;
            import android.app.AlertDialog;
            import android.os.Handler;
            import android.view.View;
            import android.widget.Button;
            import java.lang.reflect.*;
            import static com.limelight.control.ActivityAssertions.*;
            final class PurposeAssertions {
                static void run(Constructor<?> ctor,Method build)throws Exception{
                    OfficeActivity app=new OfficeActivity();set(app,"root",new android.widget.FrameLayout(app));
                    set(app,"resumed",true);set(app,"host","fixture.invalid");
                    Object active=ctor.newInstance(app,"fixture.invalid",null);set(app,"session",active);build.invoke(app,active);
                    OfficeConnection connection=(OfficeConnection)get(active,"connection");
                    OfficeConnection.Listener events=(OfficeConnection.Listener)active;
                    events.onCapabilities(true);events.onReady(800,400);events.onState(800,400,true,false,"disabled");Handler.drain();
                    Button mode=(Button)get(app,"modeButton");
                    ControlPanel panel=(ControlPanel)get(app,"panel");
                    purpose(app,"MOUSE");
                    check(!mode.enabled&&connection.configs.size()==1,"Initial state alone cannot enable mode changes");
                    reader(()->events.onFrame(new OfficeFrame(1,true,true)));Handler.drain();((OfficeDesktopView)get(app,"desktop")).paint();
                    check(mode.enabled&&panel.ready,"Painted desktop must allow a switch");
                    call(app,"showPurpose");android.content.DialogInterface.OnClickListener old=AlertDialog.selection;
                    AlertDialog.choose(1);
                    AlertDialog.selection=null;call(app,"showPurpose");
                    old.onClick(new AlertDialog(),0);
                    check(AlertDialog.selection==null&&connection.configs.size()==2&&!mode.enabled&&!panel.ready,
                            "Neither the toolbar nor a delayed selection may reverse the pending request");
                    events.onError("frame",-1,"timeout");Handler.drain();
                    ConnectionScreen error=(ConnectionScreen)get(app,"connectionScreen");
                    check(connection.closed&&!panel.ready&&error.getVisibility()==View.VISIBLE&&error.retryEnabled&&"frame".equals(error.stage),
                            "Loss of the transition reply must lead to the retry page on disconnect");
                    error.retry.run();Object retry=get(app,"session");
                    OfficeConnection next=(OfficeConnection)get(retry,"connection");
                    OfficeConnection.Listener fresh=(OfficeConnection.Listener)retry;
                    fresh.onCapabilities(true);fresh.onReady(800,400);fresh.onState(800,400,true,false,"disabled");Handler.drain();
                    reader(()->fresh.onFrame(new OfficeFrame(1,true,true)));Handler.drain();((OfficeDesktopView)get(app,"desktop")).paint();
                    events.onState(800,400,false,false,"disabled");Handler.drain();
                    old.onClick(new AlertDialog(),2);
                    check(next.configs.size()==1&&((Button)get(app,"modeButton")).enabled&&"DISPLAY".equals(get(app,"purpose").toString()),
                            "A stale dialog and state from a disconnected session cannot change a new desktop");
                    call(app,"showPurpose");AlertDialog.choose(2);fresh.onState(800,400,false,false,"disabled");Handler.drain();
                    ControlPanel retryPanel=(ControlPanel)get(app,"panel");
                    check(next.configs.size()==2&&retryPanel.ready&&retryPanel.textOpens==1,"New session may enter text mode normally");
                    app.onPause();
                }
            }
            """);
        sources.put("com/limelight/control/VideoQueueAssertions.java","""
            package com.limelight.control;
            import android.os.Handler;
            import java.lang.reflect.*;
            import java.util.List;
            import java.util.concurrent.Semaphore;
            import static com.limelight.control.ActivityAssertions.*;
            final class VideoQueueAssertions {
                final OfficeActivity activity=new OfficeActivity();
                final Object session;
                final OfficeConnection.Listener events;
                final OfficeConnection connection;
                final OfficeVideoSurface video;
                final OfficeDesktopView desktop;
                final Semaphore slots;
                VideoQueueAssertions(Constructor<?> ctor,Method build)throws Exception{
                    set(activity,"root",new android.widget.FrameLayout(activity));set(activity,"resumed",true);
                    session=ctor.newInstance(activity,"synthetic.invalid",null);set(activity,"session",session);build.invoke(activity,session);
                    events=(OfficeConnection.Listener)session;connection=(OfficeConnection)get(session,"connection");
                    video=(OfficeVideoSurface)get(activity,"video");desktop=(OfficeDesktopView)get(activity,"desktop");
                    slots=(Semaphore)get(session,"slots");
                    events.onCapabilities(true);
                    events.onReady(800,400);events.onState(800,400,true,false,"disabled");Handler.drain();
                    reader(()->events.onVideo(new OfficeVideoFrame(1)));Handler.drain();
                    check(slots.availablePermits()==0&&connection.acks.isEmpty(),"Reset needs both slots until the first latch");
                    video.render();
                    check(connection.acks.equals(List.of(1L))&&slots.availablePermits()==2,"Reset ACK or ticket lost");
                    activity.showOfficeExplanation();
                    android.app.AlertDialog status=(android.app.AlertDialog)get(activity,"statusDialog");
                    android.widget.Button more=status.getButton(-3);
                    check(!status.message.contains("H.264"),"simple status stays compact");
                    more.click.onClick(more);
                    check(status.message.contains("H.264  2 帧"),"expanded local timing");
                    video.timing="H.264  3 帧";activity.refreshVideoDiagnostics();
                    check(status.message.contains("H.264  3 帧")&&!status.message.contains("H.264  2 帧"),"existing refresh tick");
                    video.timing="";activity.refreshVideoDiagnostics();
                    check(!status.message.contains("H.264  3 帧"),"no stale timing");
                    more.click.onClick(more);
                    check(!status.message.contains("暂无 H.264"),"collapse");
                    status.dismiss();
                    check(get(activity,"statusDialog")==null&&connection.acks.equals(List.of(1L)),"diagnostics leave ACK and input alone");
                }
                static OfficeVideoFrame delta(long s){OfficeVideoFrame f=new OfficeVideoFrame(s);f.reset=false;return f;}
                void offer(long s)throws Exception{reader(()->events.onVideo(delta(s)));Handler.drain();}
                Thread blocked(Runnable work)throws Exception{
                    Thread t=new Thread(work,"waiting-media-reader");t.setDaemon(true);t.start();
                    long end=System.nanoTime()+1_000_000_000L;
                    while(t.isAlive()&&!slots.hasQueuedThreads()&&System.nanoTime()<end)Thread.sleep(1);
                    check(slots.hasQueuedThreads(),"Media boundary bypassed a pending frame");
                    return t;
                }
                void resume(Thread t)throws Exception{t.join(1000);check(!t.isAlive(),"Reader failed to resume");Handler.drain();}
                void finish()throws Exception{call(session,"close");Handler.drain();check(slots.availablePermits()==2,"Video ticket leak or double release");}
                static void run(Constructor<?> ctor,Method build)throws Exception{
                    VideoQueueAssertions q=new VideoQueueAssertions(ctor,build);
                    q.offer(2);
                    check(q.slots.availablePermits()==1,"A small consecutive H delta must leave room for one more");
                    q.offer(3);
                    check(q.video.queued!=null&&q.slots.availablePermits()==0&&q.connection.acks.equals(List.of(1L)),"Early submission cannot ACK either delta");
                    Thread fourth=q.blocked(()->q.events.onVideo(delta(4)));
                    SessionOverlay overlay=(SessionOverlay)get(q.activity,"overlay");
                    check(overlay.ready,"A full decoder queue cannot disable controls");
                    overlay.input.sendKeyboardInput((short)65,(byte)3,(byte)0,(byte)0);
                    check(q.connection.inputs.contains("key"),"The UI must still forward keys while the reader waits");
                    q.video.render();q.resume(fourth);
                    check(q.connection.acks.equals(List.of(1L,2L))&&q.video.sequence==3&&q.video.next==4,"Queue must remain FIFO after one latch");
                    q.video.render();q.video.render();
                    check(q.connection.acks.equals(List.of(1L,2L,3L,4L)),"ACK exactly the shown frames in order");
                    reader(()->q.events.onVideo(new OfficeVideoFrame(0xffffffffL)));Handler.drain();q.video.render();q.offer(0);
                    check(q.slots.availablePermits()==1,"The uint32 sequence wrap must allow the next delta");
                    q.video.render();
                    q.finish();
                    for(boolean jpeg:new boolean[]{false,true}){
                        VideoQueueAssertions b=new VideoQueueAssertions(ctor,build);b.offer(2);
                        OfficeFrame pixels=new OfficeFrame(3,true,true);pixels.jpeg=jpeg;
                        Thread image=b.blocked(()->b.events.onFrame(pixels));b.video.render();b.resume(image);
                        check(b.slots.availablePermits()==0&&b.connection.acks.equals(List.of(1L,2L)),"An F or V after H must wait for draw exclusively");
                        Thread back=b.blocked(()->b.events.onVideo(delta(4)));b.desktop.paint();b.resume(back);
                        check(b.slots.availablePermits()==0&&b.connection.acks.equals(List.of(1L,2L,3L)),"First H after image media must remain exclusive");
                        b.video.render();b.finish();
                    }
                    OfficeVideoFrame limit=delta(2);limit.width=1920;limit.height=1080;limit.data=new byte[256*1024];
                    check(OfficeActivity.videoRenderWeight(limit,128L*1024*1024)==1,"1080p at 256 KiB qualifies on an adequate heap");
                    check(OfficeActivity.videoRenderWeight(limit,127L*1024*1024)==2,"Small heaps must keep H serial");
                    limit.width=2560;limit.height=1440;
                    check(OfficeActivity.videoRenderWeight(limit,256L*1024*1024)==2,"Large canvases stay serial even with compact video");
                    for(String kind:new String[]{"large","tiny","reset","stream","canvas","gap","unsupported"}){
                        VideoQueueAssertions b=new VideoQueueAssertions(ctor,build);b.offer(2);
                        OfficeVideoFrame next=delta(3);
                        switch(kind) {
                            case "large":next.data=new byte[256*1024+1];break;
                            case "tiny":next.data=new byte[4];break;
                            case "reset":next.reset=true;break;
                            case "stream":next.streamWidth=600;break;
                            case "canvas":next.width=1024;break;
                            case "gap":next.sequence=9;break;
                        }
                        // The fake decoder admits bad envelopes so the test can check admission independently.
                        Thread guard=b.blocked(()->{
                            if(kind.equals("unsupported"))b.events.onUnsupportedVideo(3,800,400,false);
                            else b.events.onVideo(next);
                        });
                        check(b.video.queued==null&&b.connection.videoErrors==0,"Unexpected speculative submission: "+kind);
                        b.video.render();b.resume(guard);
                        if(kind.equals("unsupported"))check(b.connection.videoErrors==1&&b.slots.availablePermits()==2,"Unsupported H must drain and recover");
                        else check(b.slots.availablePermits()==0,"An exceptional H must occupy both tickets: "+kind);
                        b.finish();
                    }
                    for(String end:new String[]{"cancel","pause","close","disconnect","decoder","lost","reverse","wrong-id"}){
                        VideoQueueAssertions b=new VideoQueueAssertions(ctor,build);b.offer(2);b.offer(3);
                        OfficeVideoSurface.Callback first=b.video.callback,second=b.video.queued;
                        Thread waiting=end.equals("decoder")||end.equals("close")||end.equals("disconnect")?
                                b.blocked(()->b.events.onVideo(delta(4))):null;
                        boolean recovery=false;
                        switch(end) {
                            case "cancel":call(b.session,"cancelRender");break;
                            case "pause":purpose(b.activity,"MOUSE");b.events.onState(800,400,false,false,"disabled");Handler.drain();break;
                            case "close":call(b.session,"close");break;
                            case "disconnect":b.events.onError("fake",-1,"interrupted");break;
                            case "decoder":first.onFailure();recovery=true;break;
                            case "lost":second.onSurfaceLost();recovery=true;break;
                            case "reverse":second.onRendered(3);recovery=true;break;
                            case "wrong-id":first.onRendered(7);recovery=true;break;
                        }
                        if(waiting!=null)b.resume(waiting);
                        first.onRendered(2);second.onRendered(3);first.onFailure();second.onCancelled();Handler.drain();
                        check(b.slots.availablePermits()==2&&b.connection.acks.equals(List.of(1L)),"No stale ACK or stranded slot: "+end);
                        check(b.connection.videoErrors==(recovery?1:0),"Unexpected number of recovery requests: "+end);
                        if(recovery){
                            if(waiting==null)b.offer(4);
                            check(b.video.callback==null&&b.slots.availablePermits()==2,"H must drain without redisplay after failure");
                            OfficeFrame preview=new OfficeFrame(5,true,true);preview.jpeg=true;
                            reader(()->b.events.onFrame(preview));Handler.drain();
                            check(b.connection.acks.equals(List.of(1L)),"No ACK before replacement paint");
                            b.desktop.paint();
                            check(b.connection.acks.equals(List.of(1L,5L))&&!(Boolean)get(b.session,"videoShowing"),
                                    "One compatible image must restore display and ACK after "+end);
                        }
                        b.finish();
                    }
                }
            }
            """);
        sources.put("com/limelight/control/ActivityAssertions.java",String.join("", """
            package com.limelight.control;
            import java.lang.reflect.*;
            import android.os.Handler;
            import android.view.View;
            public class ActivityAssertions {
                static void check(boolean v,String m){if(!v)throw new AssertionError(m);}
                static Object get(Object o,String n)throws Exception{Field f=o.getClass().getDeclaredField(n);f.setAccessible(true);return f.get(o);}
                static void set(Object o,String n,Object v)throws Exception{Field f=o.getClass().getDeclaredField(n);f.setAccessible(true);f.set(o,v);}
                static void call(Object o,String n)throws Exception{Method m=o.getClass().getDeclaredMethod(n);m.setAccessible(true);m.invoke(o);}
                static void localRotation(OfficeActivity a,OfficeConnection connection)throws Exception {
                    int inputs=connection.inputs.size(),configs=connection.configs.size(),resizes=connection.resolutionCalls;
                    Object desktop=get(a,"session");
                    try {
                        android.content.res.Configuration.direction=2;
                        a.rotate();
                        check(a.requested==1,"landscape desktop rotates to portrait");
                        android.content.res.Configuration.direction=1;
                        a.onConfigurationChanged(new android.content.res.Configuration());
                        a.rotate();
                        check(a.requested==6,"portrait desktop rotates to either landscape orientation");
                        android.content.res.Configuration.direction=2;
                        a.onConfigurationChanged(new android.content.res.Configuration());
                        a.showTabletSettings();
                        int auto=java.util.Arrays.asList(android.app.AlertDialog.options).indexOf("跟随设备旋转");
                        check(auto>=0,"settings must still let the user follow device rotation");
                        android.app.AlertDialog.choose(auto);
                        check(a.requested==2,"re-enable user orientation after a manual turn");
                        check(get(a,"session")==desktop&&get(desktop,"connection")==connection&&!connection.closed
                                &&connection.inputs.size()==inputs&&connection.configs.size()==configs&&
                                connection.resolutionCalls==resizes,"local rotation must not affect PC input, geometry or transport");
                    } finally {android.content.res.Configuration.direction=2;}
                }
                static void purpose(OfficeActivity a,String name)throws Exception{
                    Class<?> p=Class.forName("com.limelight.control.OfficeActivity$Purpose");
                    Method m=OfficeActivity.class.getDeclaredMethod("changePurpose",p);m.setAccessible(true);
                    m.invoke(a,java.lang.Enum.valueOf((Class)p,name));
                }
                static void reader(Runnable r)throws Exception{Thread t=new Thread(r,"fake-reader");t.setDaemon(true);t.start();t.join(1000);check(!t.isAlive(),"media reader stuck on rendering permit");}
                public static void run(java.security.cert.X509Certificate pin)throws Exception{
                    android.content.res.Resources.metrics.widthPixels=1080;android.content.res.Resources.metrics.heightPixels=2400;
                    OfficeActivity landscape=new OfficeActivity();landscape.onCreate(null);
                    check(landscape.requested==6,"new desktop must allow either landscape orientation");
                    call(landscape,"rotate");check(landscape.requested==1,"manual portrait must remain available");
                    android.os.Bundle saved=new android.os.Bundle();landscape.onSaveInstanceState(saved);
                    OfficeActivity recreated=new OfficeActivity();recreated.onCreate(saved);
                    check(recreated.requested==1,"restore portrait only in this session");
                    OfficeActivity viewOnly=new OfficeActivity();
                    viewOnly.intent.putExtra(OfficeActivity.EXTRA_DISPLAY_ONLY,true);viewOnly.onCreate(null);
                    check(viewOnly.requested==6,"viewer must default to landscape");
                    OfficeActivity inputOnly=new OfficeActivity();
                    inputOnly.intent.putExtra(OfficeActivity.EXTRA_CONTROLLER,true);inputOnly.onCreate(null);
                    check(inputOnly.requested==-1,"input-only activity must keep natural orientation");
                    OfficeActivity a=new OfficeActivity();set(a,"root",new android.widget.FrameLayout(a));
                    SpatialVideoLayer layer=new SpatialVideoLayer(a);
                    OfficeVideoFrame compact=new OfficeVideoFrame(1);
                    compact.width=1920;compact.height=1080;compact.streamWidth=1280;compact.streamHeight=720;
                    layer.geometry(compact);layer.setMode(1);
                    check(layer.effect==null,"ordinary scaling must never allocate the shader");
                    layer.setMode(2);
                    check(layer.effect!=null && layer.detail().contains("1280"),"compact raster and GPU enabled");
                    check(layer.currentMode().contains("增强") && layer.currentMode().contains("GPU"),"active spatial model must be visible to the user");
                    for(int i=0;i<10;i++)layer.presented(65);
                    check(layer.effect==null && layer.detail().contains("流畅"),"slow presentation must fall back");
                    check(layer.currentMode().contains("兼容"),"pacing fallback must be visible to the user");
                    android.os.Build.VERSION.SDK_INT=32;layer.setMode(2);
                    check(layer.effect==null && layer.detail().contains("不可用"),"old OS fallback");
                    android.os.Build.VERSION.SDK_INT=33;layer.setMode(2);layer.clearFrame();
                    check(layer.effect==null && layer.detail().isEmpty(),"discard the effect after native repair");
                    layer.setMode(3);layer.geometry(compact);
                    check(layer.effect!=null && layer.detail().contains("神经网络"),"strong mode on compact H.264");
                    check(layer.currentMode().contains("神经网络"),"badge must match the active model");
                    for(int i=0;i<10;i++)layer.presented(43);
                    check(layer.effect!=null && layer.detail().contains("空间超分"),"slow model falls back to spatial");
                    layer.clearFrame();layer.geometry(compact);
                    check(layer.detail().contains("空间超分"),"frame repair does not defeat throttling");
                    for(int i=0;i<10;i++)layer.presented(63);
                    check(layer.effect==null && layer.detail().contains("流畅"),"second downgrade");
                    layer.setMode(3);
                    check(layer.effect!=null && android.graphics.RuntimeShader.models==1,"explicit retry reuses model");
                    layer.presented(160);layer.presented(24);layer.presented(24);
                    check(layer.currentMode().contains("神经网络"),"one cold shader sample is not congestion");
                    layer.presented(118);layer.presented(113);
                    check(layer.currentMode().contains("GPU"),"repeated long stalls should reduce only one filter level");
                    layer.presented(24);layer.presented(105);layer.presented(114);
                    check(layer.currentMode().contains("兼容"),"stalled fallback should not build a long queue");
                    layer.setMode(3);
                    layer.geometry(new OfficeVideoFrame(2));
                    check(layer.effect==null && layer.detail().contains("原尺寸"),"native video is never filtered");
                    android.graphics.RuntimeShader.failModel=true;
                    SpatialVideoLayer incompatible=new SpatialVideoLayer(a);
                    incompatible.setMode(3);incompatible.geometry(compact);
                    check(incompatible.effect!=null && incompatible.detail().contains("模型不可用"),"compile failure fallback");
                    android.graphics.RuntimeShader.failModel=false;
                    incompatible.setMode(3);
                    check(incompatible.effect!=null && incompatible.detail().contains("神经网络"),"explicit retry must retry a formerly unavailable model");
                    android.graphics.RuntimeShader.missingShader=true;
                    SpatialVideoLayer missingShader=new SpatialVideoLayer(a);
                    missingShader.setMode(3);missingShader.geometry(compact);
                    check(missingShader.effect==null && missingShader.detail().contains("普通缩放"),"missing driver method must keep ordinary video");
                    android.graphics.RuntimeShader.missingShader=false;
                    SpatialVideoLayer staged=new SpatialVideoLayer(a);
                    staged.setPlaybackMode(3);
                    int models=android.graphics.RuntimeShader.models;
                    for(int i=0;i<20;i++)staged.geometry(compact);
                    check(staged.effect==null&&staged.currentMode().contains("准备"),"submissions alone cannot warm the GPU");
                    staged.presented(16);
                    check(staged.effect==null,"do not compile effects while revealing the first ordinary picture");
                    staged.geometry(compact);
                    check(staged.effect!=null&&staged.currentMode().contains("GPU")&&staged.detail().contains("准备"),"first successful ordinary latch unlocks only spatial");
                    for(int i=0;i<5;i++){staged.presented(20);staged.geometry(compact);}
                    check(android.graphics.RuntimeShader.models==models,"five spatial samples cannot compile the model");
                    staged.presented(26);staged.geometry(compact);
                    check(staged.currentMode().contains("神经网络")&&android.graphics.RuntimeShader.models==models+1,"six smooth spatial latches should enable the model");
                    staged.presented(20);staged.presented(86);staged.presented(84);
                    for(int i=0;i<25;i++){staged.geometry(compact);staged.presented(16);}
                    check(staged.currentMode().contains("GPU")&&staged.detail().contains("流畅"),"neural stall must stick to spatial without auto retry");
                    staged.presented(84);staged.presented(84);staged.clearFrame();staged.geometry(compact);
                    check(staged.effect==null&&staged.currentMode().contains("兼容"),"two GPU stalls survive a JPEG repair");
                    staged.setPlaybackMode(3);staged.geometry(compact);
                    check(staged.effect==null&&staged.detail().contains("准备"),"explicit retry starts with a clean ordinary frame");
                    staged.presented(15);staged.geometry(compact);staged.presented(20);staged.presented(61);
                    for(int i=0;i<25;i++){staged.geometry(compact);staged.presented(15);}
                    check(staged.currentMode().contains("GPU")&&staged.detail().contains("流畅"),"slow spatial cannot escalate to neural");
                    staged.setPlaybackMode(3);staged.presented(14);staged.geometry(compact);
                    for(int i=0;i<12;i++){staged.presented(40);staged.geometry(compact);}
                    check(!staged.detail().contains("准备")&&staged.currentMode().contains("GPU"),"marginal performance must end observation");
                    staged.setPlaybackMode(2);staged.geometry(compact);
                    check(staged.effect==null,"spatial mode also lets ordinary video latch first");
                    staged.presented(20);staged.geometry(compact);
                    for(int i=0;i<18;i++){staged.presented(18);staged.geometry(compact);}
                    check(staged.currentMode().contains("GPU")&&!staged.detail().contains("准备"),"spatial choice cannot escalate");
                    staged.setPlaybackMode(3);staged.geometry(new OfficeVideoFrame(4));
                    for(int i=0;i<20;i++)staged.presented(18);
                    staged.geometry(compact);check(staged.effect==null,"native latches cannot warm compact video");
                    android.os.Build.VERSION.SDK_INT=32;staged.setPlaybackMode(3);
                    check(!staged.detail().contains("准备")&&staged.detail().contains("不可用"),"older systems do not offer an unusable warmup");
                    android.os.Build.VERSION.SDK_INT=33;
                    SpatialVideoLayer badDriver=new SpatialVideoLayer(a);
                    badDriver.setPlaybackMode(3);badDriver.geometry(compact);
                    android.graphics.RuntimeShader.missingShader=true;
                    badDriver.presented(24);badDriver.geometry(compact);
                    android.graphics.RuntimeShader.missingShader=false;
                    check(badDriver.effect==null&&badDriver.detail().contains("不可用"),"failed GPU warmup must stay on ordinary scaling");
                    badDriver.clearFrame();badDriver.geometry(compact);
                    check(badDriver.effect==null,"a repaired stream cannot jump over failed GPU warmup into neural");
                    badDriver.setPlaybackMode(3);badDriver.presented(19);badDriver.geometry(compact);
                    android.graphics.RuntimeShader.failModel=true;
                    for(int i=0;i<6;i++){badDriver.presented(23);badDriver.geometry(compact);}
                    check(badDriver.currentMode().contains("GPU")&&badDriver.detail().contains("模型不可用"),"shader compilation failure keeps the running GPU pass");
                    android.graphics.RuntimeShader.failModel=false;
                    badDriver.clearFrame();badDriver.geometry(compact);
                    check(badDriver.currentMode().contains("GPU")&&!badDriver.detail().contains("准备"),"a failed model stays retired until manual selection");
                    Class<?> type=Class.forName("com.limelight.control.OfficeActivity$Session");
                    Constructor<?> ctor=type.getDeclaredConstructors()[0];ctor.setAccessible(true);
                    Object s=ctor.newInstance(a,"fake",null);set(a,"session",s);
                    Method build=OfficeActivity.class.getDeclaredMethod("buildSessionUi",type);build.setAccessible(true);build.invoke(a,s);
                    {
                        OfficeActivity app=new OfficeActivity();set(app,"root",new android.widget.FrameLayout(app));set(app,"resumed",true);
                        Object stream=ctor.newInstance(app,"synthetic",null);set(app,"session",stream);build.invoke(app,stream);
                        OfficeConnection.Listener listener=(OfficeConnection.Listener)stream;
                        OfficeDesktopView base=(OfficeDesktopView)get(app,"desktop");
                        OfficeVideoSurface movie=(OfficeVideoSurface)get(app,"video");
                        listener.onReady(800,400);listener.onState(800,400,true,false,"disabled");Handler.drain();
                        reader(()->listener.onFrame(new OfficeFrame(1,true,true)));Handler.drain();base.paint();
                        OfficeVideoFrame window=new OfficeVideoFrame(2);
                        window.regionX=64;window.regionY=128;window.regionWidth=192;window.regionHeight=128;
                        reader(()->listener.onVideo(window));Handler.drain();
                        check(base.visibility==View.VISIBLE && base.rw==0,"Keep every exact pixel until the movie is presented");
                        movie.render();
                        check(base.visibility==View.VISIBLE && base.content && base.rx==64 && base.ry==128 && base.rw==192 && base.rh==128,
                              "A moving window may not hide the still desktop");
                        check(((OfficeDesktopView.Decoder)get(stream,"decoder")).region,"Renderer and sequence decoder must agree about local video");
                        SessionOverlay status=(SessionOverlay)get(app,"overlay");
                        check(status.summary.contains("局部视频"),"Status must distinguish a movie window from full AVC");
                        OfficeVideoFrame whole=new OfficeVideoFrame(3);whole.reset=false;
                        reader(()->listener.onVideo(whole));Handler.drain();
                        check(base.rw==192,"Expansion cannot precede a rendered frame");
                        movie.render();
                        check(base.visibility==View.INVISIBLE && base.rw==0 && base.rh==0,"Expansion removes the window with no stale mask");
                        check(status.summary.contains("H.264") && !status.summary.contains("局部"),"Expanded picture must have full-video status");
                        reader(()->listener.onFrame(new OfficeFrame(4,true,true)));Handler.drain();base.paint();
                        OfficeFrame local=new OfficeFrame(5,true,true);local.jpeg=local.regional=true;
                        reader(()->listener.onFrame(local));Handler.drain();
                        check(status.summary.contains("PNG"),"Preview may not be announced before draw");
                        base.paint();
                        check(status.summary.contains("局部补清"),"Localized preview shows repair status");
                        reader(()->listener.onFrame(new OfficeFrame(6,false,true)));Handler.drain();base.paint();
                        check(status.summary.contains("PNG")&&!status.summary.contains("局部"),"Exact frame clears local repair status");
                        call(stream,"close");Handler.drain();
                    }
                    {
                        OfficeActivity app=new OfficeActivity();set(app,"root",new android.widget.FrameLayout(app));set(app,"resumed",true);
                        Object stream=ctor.newInstance(app,"synthetic",null);set(app,"session",stream);build.invoke(app,stream);
                        OfficeConnection.Listener listener=(OfficeConnection.Listener)stream;
                        OfficeDesktopView empty=(OfficeDesktopView)get(app,"desktop");
                        OfficeConnection link=(OfficeConnection)get(stream,"connection");
                        listener.onReady(800,400);listener.onState(800,400,true,false,"disabled");Handler.drain();
                        reader(()->listener.onUnsupportedVideo(1,800,400,true));Handler.drain();
                        reader(()->listener.onFrame(new OfficeFrame(2,false,false)));Handler.drain();
                        check(link.videoErrors==1 && link.acks.equals(java.util.List.of(2L)) && empty.completions.isEmpty()
                              && !(boolean)get(stream,"firstRendered"),"A cursor before the first bitmap cannot wait for a paint or enable controls");
                        reader(()->listener.onFrame(new OfficeFrame(3,true,true)));Handler.drain();empty.paint();
                        check(link.acks.equals(java.util.List.of(2L,3L)) && (boolean)get(stream,"firstRendered"),
                              "Decoder recovery must paint the first real image");
                        call(stream,"close");Handler.drain();
                    }
                    OfficeActivity slow=new OfficeActivity();set(slow,"root",new android.widget.FrameLayout(slow));set(slow,"scaleMode",3);
                    set(slow,"resumed",true);slow.onWindowFocusChanged(true);
                    Object slowSession=ctor.newInstance(slow,"fake",null);set(slow,"session",slowSession);build.invoke(slow,slowSession);
                    OfficeVideoSurface slowTarget=(OfficeVideoSurface)get(slow,"video");
                    SpatialVideoLayer slowLayer=(SpatialVideoLayer)get(slow,"videoLayer");
                    OfficeConnection slowConnection=(OfficeConnection)get(slowSession,"connection");
                    OfficeConnection.Listener slowListener=(OfficeConnection.Listener)slowSession;
                    reader(()->slowListener.onVideo(compact));Handler.drain();
                    check(slowLayer.effect==null&&slowLayer.detail().contains("准备"),"office must opt in to staging");
                    slowTarget.callback.onPresentationTime(16);slowTarget.pause();
                    reader(()->slowListener.onVideo(compact));Handler.drain();
                    check(slowLayer.effect==null&&slowConnection.acks.isEmpty(),"cancelled timing callbacks cannot promote or ACK");
                    slow.onWindowFocusChanged(false);slowTarget.render(12);slow.onWindowFocusChanged(true);
                    reader(()->slowListener.onVideo(compact));Handler.drain();
                    check(slowLayer.effect==null,"a hidden frame may ACK but cannot advance the filter");
                    slowLayer.setPlaybackMode(3);slowTarget.render();
                    reader(()->slowListener.onVideo(compact));Handler.drain();
                    check(slowLayer.effect==null,"old choice cannot warm a reselected mode");
                    slowTarget.render();
                    long savedTime=android.os.SystemClock.now;
                    for(int n=0;n<3;n++) {
                        reader(()->slowListener.onVideo(compact));Handler.drain();
                        android.os.SystemClock.now+=110;
                        slowTarget.render(11);
                    }
                    check(slowLayer.effect==null&&slowLayer.currentMode().contains("兼容"),"the local decode/UI queue is part of filter cost");
                    android.os.SystemClock.now=savedTime;
                    slowLayer.setPlaybackMode(3);
                    reader(()->slowListener.onVideo(compact));Handler.drain();slowTarget.render();
                    check(slowLayer.effect==null&&slowConnection.acks.contains(1L),"first ordinary latch should be ACKed before the first shader");
                    for(int n=0;n<6;n++) {
                        reader(()->slowListener.onVideo(compact));Handler.drain();
                        check(slowLayer.currentMode().contains("GPU")&&!slowLayer.currentMode().contains("神经网络"),"real callback path must warm spatial first");
                        slowTarget.render(20);
                    }
                    reader(()->slowListener.onVideo(compact));Handler.drain();
                    check(slowLayer.currentMode().contains("神经网络")&&!slowTarget.closed,"neural upgrade cannot restart the decoder");
                    slowConnection.acks.clear();
                    slowTarget.callback.onPresentationDelayed();Handler.drain();
                    check(slowLayer.detail().contains("GPU")&&slowConnection.videoErrors==0,"slow model should keep spatial GPU and hardware video");
                    slowTarget.callback.onPresentationDelayed();Handler.drain();
                    check(slowLayer.detail().contains("普通缩放")&&slowConnection.videoErrors==0&&(Integer)get(slow,"scaleMode")==3,"ordinary fallback must retain saved settings");
                    OfficeVideoSurface.Callback lost=slowTarget.callback;
                    lost.onSurfaceLost();lost.onRendered(1);Handler.drain();
                    check(slowConnection.videoErrors==1&&slowConnection.acks.isEmpty(),"lost surface cannot strand the current H or acknowledge it");
                    reader(()->slowListener.onFrame(new OfficeFrame(2,true,true)));Handler.drain();
                    ((OfficeDesktopView)get(slow,"desktop")).paint();
                    check(slowConnection.acks.contains(2L),"next complete preview after a lost surface must remain renderable");
                    slow.onDestroy();ClientDiagnostics.records.clear();
                    OfficeConnection.Listener events=(OfficeConnection.Listener)s;
                    OfficeConnection c=(OfficeConnection)get(s,"connection");
                    check(c.configs.get(0).equals("1920,1080,true,false,true"),"first config must preserve the PC desktop, independent of phone orientation");
                    OfficeDesktopView png=(OfficeDesktopView)get(a,"desktop");OfficeVideoSurface h=(OfficeVideoSurface)get(a,"video");
                    View viewport=(View)get(a,"mediaViewport");
                    check(png.getParent()==viewport && ((View)get(a,"cursor")).getParent()==viewport &&
                            ((View)get(a,"videoLayer")).getParent()==viewport && viewport.getParent()==get(a,"root"),
                            "the transformed video must stay inside the same unscaled viewport as PNG and cursor");
                    SessionOverlay overlay=(SessionOverlay)get(a,"overlay");
                    ConnectionScreen loading=(ConnectionScreen)get(a,"connectionScreen");
                    View chrome=(View)get(a,"chrome");
                    check(loading.getVisibility()==View.VISIBLE&&chrome.getVisibility()!=View.VISIBLE,"connection page is the only active screen at startup");
                    check(c.strategy.equals("auto")&&c.rateKbps==1024,"auto strategy with conservative fallback while network is unknown");
                    android.net.ConnectivityManager network=new android.net.ConnectivityManager();
                    android.net.ConnectivityManager.instance=network;
                    check(a.suggestedRate()==4096,"unmetered Wi-Fi may use the full 4 Mbps budget");
                    network.metered=true;
                    check(a.suggestedRate()==1024,"metered networks protect the mobile allowance");
                    android.net.ConnectivityManager.instance=null;
                    int beforeNames=DeviceNames.started;
                    events.onCapabilities(true);android.os.SystemClock.now=1010;events.onReady(800,400);Handler.drain();
                    ControlPanel panel=(ControlPanel)get(a,"panel");
                    check(overlay.info.contains("准备")&&!overlay.info.contains("接收"),"ready must say the host is preparing display mode before state");
                    android.os.SystemClock.now=1030;events.onState(800,400,true,false,"disabled");Handler.drain();
                    check(overlay.info.contains("保持电脑当前分辨率"),"default stream must explain unchanged desktop");
                    check(overlay.info.contains("正在接收首屏预览"),"state must describe receiving first preview while pixels are absent");
                    check(!panel.ready,"state display=true must still wait for painted pixels");
                    android.os.SystemClock.now=1060;reader(()->events.onFrame(new OfficeFrame(1,true,true)));Handler.drain();
                    check(c.acks.isEmpty()&&!panel.ready,"PNG ACK and inputs must wait for onDraw");
                    check(DeviceNames.started==beforeNames,"names must wait for the displayed frame");
                    check(chrome.getVisibility()!=View.VISIBLE,"decoding the first frame must not show the control screen yet");
                    android.os.SystemClock.now=1120;png.paint();check(c.acks.equals(java.util.List.of(1L))&&panel.ready,"painted PNG must ACK and enable controls");
                    check(overlay.summary.contains("画面 PNG")&&overlay.summary.contains("键鼠 独立")&&overlay.summary.contains("原生"),
                            "compact card must identify the actual picture, input path and native output");
                    check(DeviceNames.started==beforeNames+1,"first paint starts a single name exchange");
                    check(loading.getVisibility()==View.GONE&&chrome.getVisibility()==View.VISIBLE,"painted first frame opens the desktop controls");
                    Object[] started=ClientDiagnostics.records.stream().filter(r->"started".equals(r[3])).findFirst().orElseThrow();
                    check(started[6].toString().contains("ready_ms=10; state_ms=30; first_packet_ms=60; first_draw_ms=120"),"started message must retain deterministic monotonic startup timings outside truncated profile");
                    check(((LocalPointer)get(a,"pointer")).isHover(),"desktop must default to real pointer movement");
                    check(Boolean.FALSE.equals(overlay.fineScroll),"Windows mobile route must resolve automatic detents");
                    overlay.beginPinch.run();overlay.pinch.zoom(110,60,120,70,2);
                    check(png.pinchStarts==1 && png.zoom==2 && c.inputs.isEmpty() && c.configs.size()==1,"pinch and first frame must not send input or reconfigure host");
                    overlay.input.sendMouseButtonDown((byte)1);overlay.input.sendMouseButtonUp((byte)1);
                    check(c.actionX==10 && c.actionY==20 && c.inputs.equals(java.util.List.of("down:1","up:1")),"first click must target host cursor without extra moves");
                    c.inputs.clear();
                    overlay.input.sendMouseMove((short)8,(short)2);
                    check(c.inputs.equals(java.util.List.of("absolute:18,22")) && png.revealX==18 && png.revealY==22,"zoomed movement must mirror actual desktop pixels exactly once");
                    overlay.input.sendMouseButtonDown((byte)1);overlay.input.sendMouseButtonUp((byte)1);
                    check(c.inputs.equals(java.util.List.of("absolute:18,22","down:1","up:1")) && c.actionX==18 && c.actionY==22,"click must use latest position with no extra motion");
                    reader(()->events.onVideo(new OfficeVideoFrame(2)));Handler.drain();
                    check(png.visibility==View.VISIBLE&&c.acks.size()==1,"first H must keep PNG until actual render");
                    h.render();check(png.visibility==View.INVISIBLE&&c.acks.get(1)==2L,"rendered H must reveal video and ACK");
                    check(((LocalPointer)get(a,"pointer")).getX()==18,"late video must not rewind a new gesture");
                    overlay.beginPinch.run();overlay.pinch.zoom(100,100,100,100,1.5f);
                    check(png.pinchStarts==2 && png.zoom==3 && c.inputs.size()==3,"video pinch must reach the same crop and avoid remote input");
                    android.os.SystemClock.now+=300;
                    reader(()->events.onFrame(new OfficeFrame(3,false,false)));Handler.drain();
                    LocalPointer controlled=(LocalPointer)get(a,"pointer");
                    check(controlled.getX()==18 && controlled.getY()==22 && c.inputs.size()==3,
                            "a stale frame at 300ms must not return the local cursor to the start");
                    // The input socket has advanced twice. A delayed stream may still
                    // be reporting both the last displayed pixel and the first move.
                    Method report=a.getClass().getDeclaredMethod("pointerDesktop",s.getClass(),int.class,int.class,
                            int.class,int.class,boolean.class,boolean.class);report.setAccessible(true);
                    overlay.input.sendMouseMove((short)13,(short)10);
                    overlay.input.sendMouseMove((short)26,(short)4);
                    android.os.SystemClock.now+=1800;
                    report.invoke(a,s,800,400,18,22,true,true);
                    set(s,"remoteCursor",true);
                    report.invoke(a,s,800,400,31,32,true,true);
                    set(s,"remoteCursor",false);
                    check(controlled.getX()==57 && controlled.getY()==36 && c.inputs.size()==5,
                            "lagging video must not rewind the pointer between swipes");
                    overlay.input.sendMouseButtonDown((byte)3);overlay.input.sendMouseButtonUp((byte)3);
                    check(c.actionX==57 && c.actionY==36 && c.inputs.size()==7,"tap must use the displayed endpoint");
                    report.invoke(a,s,800,400,57,36,true,true);
                    report.invoke(a,s,800,400,10,20,true,true);
                    check(controlled.getX()==10 && c.inputs.size()==7,"after the echo a physical mouse may return to an old point");
                    overlay.input.sendMouseMove((short)10,(short)1);
                    android.os.SystemClock.now+=310;
                    report.invoke(a,s,800,400,61,29,true,true);
                    check(controlled.getX()==61 && controlled.getY()==29 && c.inputs.size()==8,
                            "unrelated physical motion need not wait for a lost echo");
                    overlay.input.sendMouseMove((short)10,(short)1);
                    android.os.SystemClock.now+=6000;
                    report.invoke(a,s,800,400,61,29,true,true);
                    check(controlled.getX()==61 && c.inputs.size()==9,"an unconfirmed point cannot suppress a host forever");
                    report.invoke(a,s,800,400,10,20,true,true);
                    check(controlled.getX()==10 && controlled.getY()==20 && c.inputs.size()==9,"physical host motion follows without echo");
                    OfficeCursorOverlay localCursor=(OfficeCursorOverlay)get(a,"cursor");
                    check(localCursor.size==1,"desktop opens at the standard compact size");
                    call(a,"showPointerSettings");
                    check(java.util.Arrays.stream(android.app.AlertDialog.options).noneMatch(label->label.startsWith("显示鼠标")),
                            "mouse menu has a hover switch, direct pointer visibility belongs in touch mode");
                    android.app.AlertDialog.chooseByName("光标大小");
                    check(android.app.AlertDialog.selected==1,"size choice should reflect current preference");
                    android.app.AlertDialog.choose(0);
                    check(localCursor.size==0&&android.content.SharedPreferences.cursorSize==0,"small size applied and saved");
                    check(controlled.getX()==10&&controlled.getY()==20&&c.inputs.size()==9,"appearance cannot change remote input");
                    call(a,"showPointerSettings");android.app.AlertDialog.choose(2);
                    check(!((LocalPointer)get(a,"pointer")).isHover() && !android.content.SharedPreferences.hover,"user may select and save local-only motion");
                    c.inputs.clear();overlay.input.sendMouseMove((short)8,(short)2);
                    check(c.inputs.isEmpty(),"explicit local motion must not send OS motion");
                    overlay.input.sendMouseHighResScroll((short)120);
                    check(c.actionX==18 && c.actionY==22 && c.inputs.equals(java.util.List.of("scroll")),"local mode must position a wheel action exactly once");
                    check(png.visibility==View.INVISIBLE&&c.acks.get(2)==3L,"cursor-only F must preserve H display");
                    OfficeFrame start=new OfficeFrame(4,true,true);start.last=false;
                    reader(()->events.onFrame(start));Handler.drain();check(png.visibility==View.INVISIBLE,"partial PNG reset must preserve H");
                    OfficeFrame end=new OfficeFrame(4,false,false);end.first=false;
                    reader(()->events.onFrame(end));Handler.drain();png.paint();
                    check(png.visibility==View.VISIBLE&&c.acks.get(3)==4L,"full PNG reset must take over only at completion");
                    reader(()->events.onVideo(new OfficeVideoFrame(5)));Handler.drain();
                    OfficeVideoSurface.Callback cancelled=h.callback;h.pause();cancelled.onRendered(5);cancelled.onFailure();
                    check(c.videoErrors==0,"Surface cancellation must release permit without disabling H");
                    check(!c.acks.contains(5L),"stale render callback after cancellation must not ACK or change the picture");
                    reader(()->events.onFrame(new OfficeFrame(6,true,true)));Handler.drain();png.paint();
                    check(c.acks.get(4)==6L,"next F after Surface cancellation must remain receivable");
                    reader(()->events.onVideo(new OfficeVideoFrame(7)));Handler.drain();
                    purpose(a,"MOUSE");check(h.callback!=null,"mode request must finish the active H before pausing");
                    int pendingSwitch=c.configs.size();
                    android.widget.Button mode=(android.widget.Button)get(a,"modeButton");
                    purpose(a,"DISPLAY");purpose(a,"TEXT");
                    check(c.configs.size()==pendingSwitch&&"MOUSE".equals(get(a,"purpose").toString())&&overlay.controlOnly,
                            "Do not send the reverse display config or switch locally before the host replies");
                    check(!mode.enabled&&!panel.ready&&overlay.info.contains("停止"),"Show that the accepted role change is still pending");
                    events.onState(800,400,true,false,"disabled");Handler.drain();
                    purpose(a,"DISPLAY");
                    check((Boolean)get(s,"awaitingState")&&!mode.enabled&&!panel.ready&&c.configs.size()==pendingSwitch,
                            "A late display=true must not complete a mouse request");
                    h.render();events.onState(800,400,false,false,"disabled");Handler.drain();
                    check(mode.enabled&&!(Boolean)get(s,"awaitingState"),"Matching state re-enables the mode selector");
                    check(panel.ready&&overlay.controlOnly&&((LocalPointer)get(a,"pointer")).isHover(),"pure mouse state must enable large pad and physical hover without frames");
                    check(overlay.summary.contains("画面 已停")&&overlay.summary.contains("键鼠 独立"),"mouse-only card must not claim to receive pixels");
                    int configs=c.configs.size();purpose(a,"TEXT");
                    check(c.configs.size()==configs&&panel.ready&&panel.textOpens==1&&overlay.padHidden,"same-config pure text must open locally without awaiting duplicate state");
                    purpose(a,"DISPLAY");check(!panel.ready&&!((LocalPointer)get(a,"pointer")).isHover(),"return to display restores prior hover and gates input");
                    int displayRequest=c.configs.size();events.onState(800,400,false,false,"disabled");Handler.drain();
                    purpose(a,"MOUSE");purpose(a,"TEXT");
                    check(!mode.enabled&&!panel.ready&&c.configs.size()==displayRequest&&(Boolean)get(s,"awaitingState"),
                            "Old control state cannot undo the display request");
                    events.onState(800,400,true,true,"adapted");Handler.drain();
                    check(!panel.ready&&!((Boolean)get(s,"awaitingState")),"Display confirmation must still wait for pixels before input");
                    reader(()->events.onFrame(new OfficeFrame(8,true,true)));Handler.drain();png.paint();
                    check(mode.enabled&&panel.ready,"Restored frame must make future switches usable");
                    int rotationConfigs=c.configs.size();
                    android.content.res.Resources.metrics.widthPixels=2400;android.content.res.Resources.metrics.heightPixels=1080;
                    a.onConfigurationChanged(new android.content.res.Configuration());
                    check(c.configs.size()==rotationConfigs&&panel.ready&&!((Boolean)get(s,"awaitingState")),"phone rotation changes local layout only, preserving the desktop and ready input");
                    android.content.res.Resources.metrics.widthPixels=1080;android.content.res.Resources.metrics.heightPixels=2400;
                    a.onConfigurationChanged(new android.content.res.Configuration());
                    check(c.configs.size()==rotationConfigs&&panel.ready,"rotating back must not resize/rotate PC or reset the stream");
                    reader(()->events.onVideo(new OfficeVideoFrame(9)));Handler.drain();
                    OfficeVideoSurface.Callback failed=h.callback;h.callback=null;failed.onFailure();failed.onFailure();Handler.drain();
                    check(c.videoErrors==1&&!c.acks.contains(9L),"decoder failure reports once and never ACKs unrendered H");
                    events.onState(800,400,true,true,"adapted");Handler.drain();
                    reader(()->events.onFrame(new OfficeFrame(10,true,true)));Handler.drain();png.paint();
                    check(panel.ready&&c.acks.contains(10L),"video failure must recover on the same connection");
                    check(overlay.summary.contains("兼容"),"a recovery must show actual fallback rather than the selected effect");
                    LocalPointer lp=(LocalPointer)get(a,"pointer");
                    OfficeFrame remote=new OfficeFrame(11,false,false);remote.cursorX=75;remote.cursorY=85;
                    final OfficeFrame firstRemote=remote;reader(()->events.onFrame(firstRemote));Handler.drain();png.paint();
                    check(lp.getX()!=75,"cursor frame preceding ownership status must preserve local intent");
                    events.onStatus(new OfficeStatus());Handler.drain();
                    check(lp.getX()==75&&lp.getY()==85,"status after an isolated cursor frame must adopt cached remote cursor");
                    check(overlay.transport.contains("PNG 无损图块")&&!overlay.transport.contains("[png]")&&!overlay.transport.contains("video_encode_failed")&&!overlay.transport.contains("nearest_mode")&&overlay.transport.contains("1024")&&overlay.transport.contains("2 台")&&overlay.transport.contains("电脑当前分辨率 800 × 400")&&!overlay.transport.contains("1920"),"traffic card must not present unused protocol dimensions as a request");
                    check(overlay.transport.contains("视频编码失败")&&overlay.transport.contains("平均")&&overlay.transport.contains("兼容显示模式"),"card must explain fallback and display outcome in Chinese and label average FPS");
                    check(overlay.transport.contains("独立操作"),"connection card must identify an authenticated input channel");
                    overlay.gesture=true;remote=new OfficeFrame(12,false,false);remote.cursorX=95;final OfficeFrame heldRemote=remote;
                    reader(()->events.onFrame(heldRemote));Handler.drain();png.paint();
                    OfficeStatus localStatus=new OfficeStatus();localStatus.remoteCursor=false;events.onStatus(localStatus);events.onStatus(new OfficeStatus());Handler.drain();
                    check(lp.getX()==75,"late ownership status must not overwrite an active local gesture");overlay.gesture=false;
                    call(a,"showPointerSettings");android.app.AlertDialog.choose(2);
                    check(lp.isHover() && android.content.SharedPreferences.hover,"restore real-time motion and save the setting");
                    c.version2=false;int inputCount=c.inputs.size();overlay.input.sendMouseMove((short)2,(short)3);
                    check(c.inputs.size()==inputCount+1&&c.inputs.get(inputCount).equals("relative"),"v1 fallback must retain relative input without move_abs");
                    set(a,"resumed",true);set(a,"host","fake");
                    events.onError("frame",-5,"timeout");Handler.drain();
                    check(get(a,"session")==null&&c.closed&&loading.getVisibility()==View.VISIBLE&&loading.retryEnabled&&loading.code==-5,"session failure returns to a retryable connection page");
                    loading.retry.run();Object retried=get(a,"session");
                    check(retried!=null&&retried!=s&&!loading.retryEnabled,"retry creates a fresh session and returns to loading");
                    events.onState(1,1,true,false,"disabled");Handler.drain();
                    check(get(a,"session")==retried&&loading.getVisibility()==View.VISIBLE,"retired callbacks cannot reveal controls for the new attempt");
                    a.onPause();
                    OfficeActivity settings=new OfficeActivity();set(settings,"root",new android.widget.FrameLayout(settings));
                    Object settingSession=ctor.newInstance(settings,"fake",null);set(settings,"session",settingSession);build.invoke(settings,settingSession);
                    OfficeConnection configConnection=(OfficeConnection)get(settingSession,"connection");
                    OfficeConnection.Listener configEvents=(OfficeConnection.Listener)settingSession;
                    android.app.AlertDialog.selection=null;
                    call(settings,"showResolution");
                    check(android.app.AlertDialog.selection==null,"no remote display changes before a fresh authorized picture");
                    configEvents.onCapabilities(true);configEvents.onReady(800,400);configEvents.onState(800,400,true,false,"disabled");Handler.drain();
                    reader(()->configEvents.onFrame(new OfficeFrame(1,true,true)));Handler.drain();
                    ((OfficeDesktopView)get(settings,"desktop")).paint();
                    call(settings,"showResolution");
                    check(android.app.AlertDialog.selected==0,"default resolution choice follows PC");
                    android.app.AlertDialog.choose(0);
                    check(configConnection.configs.size()==1,"same selection must not reset the stream");
                    call(settings,"showResolution");android.app.AlertDialog.choose(1);
                    check(configConnection.configs.get(1).equals("1920,1080,true,true,true"),"explicit 1080p enables adaptation");
                    check("1080p".equals(android.content.SharedPreferences.resolution),"resolution shared with main settings");
                    configEvents.onState(1920,1080,true,true,"exact_mode");Handler.drain();
                    reader(()->configEvents.onFrame(new OfficeFrame(2,true,true)));Handler.drain();
                    ((OfficeDesktopView)get(settings,"desktop")).paint();
                    call(settings,"showResolution");android.app.AlertDialog.choose(0);
                    check(configConnection.configs.get(2).equals("1920,1080,true,false,true"),"switching back must release host mode");
                    configEvents.onState(2560,1080,true,false,"disabled");Handler.drain();
                    check(((SessionOverlay)get(settings,"overlay")).info.contains("2560 × 1080"),"display actual ultrawide dimensions");
                    check("current".equals(android.content.SharedPreferences.resolution),"restore must persist");
                    call(settings,"releaseSession");
                    android.content.SharedPreferences.resolution="1080p";
                    OfficeActivity viewer=new OfficeActivity();set(viewer,"root",new android.widget.FrameLayout(viewer));set(viewer,"displayOnly",true);
                    Object viewing=ctor.newInstance(viewer,"fake",null);set(viewer,"session",viewing);build.invoke(viewer,viewing);
                    OfficeConnection.Listener viewEvents=(OfficeConnection.Listener)viewing;
                    OfficeConnection viewConnection=(OfficeConnection)get(viewing,"connection");
                    check(viewConnection.screenHz>59 && viewConnection.screenHz<=60,"viewer should advertise actual screen cadence");
                    OfficeDesktopView viewPng=(OfficeDesktopView)get(viewer,"desktop");
                    OfficeCursorOverlay viewCursor=(OfficeCursorOverlay)get(viewer,"cursor");
                    check(viewCursor.size==0,"a new session should restore local cursor size");
                    SessionOverlay viewOverlay=(SessionOverlay)get(viewer,"overlay");
                    check(viewConnection.configs.equals(java.util.List.of("1920,1080,true,false,true"))&&!viewConnection.controllerOnly,"view-only starts with display role and no host mode change");
                    check(viewConnection.displayOnly,"transport must know view-only before it can request a secondary input connection");
                    check(get(viewer,"panel")==null&&viewOverlay.padHidden,"view-only has no mouse or keyboard UI");
                    android.os.Build.VERSION.SDK_INT=35;
                    viewEvents.onCapabilities(true);viewEvents.onReady(800,400);viewEvents.onState(800,400,true,false,"disabled");Handler.drain();
                    check(viewPng.requestedHz==60&&((OfficeVideoSurface)get(viewer,"video")).requestedHz==60,"vote 60 for both drawing views when active");
                    check(viewCursor.requestedHz==0,"the pointer must follow local display cadence");
                    android.os.Build.VERSION.SDK_INT=33;
                    OfficeFrame upper=new OfficeFrame(70,true,true);upper.cursorX=0;upper.cursorY=0;
                    reader(()->viewEvents.onFrame(upper));Handler.drain();viewPng.paint();
                    localRotation(viewer,viewConnection);
                    check(viewOverlay.summary.contains("键鼠 关闭"),"view-only card must not imply input permission");
                    check(viewCursor.active&&viewCursor.edgeMarker&&viewCursor.shown&&viewCursor.x==0&&viewCursor.y==0,"viewer shows the top-left cursor on the first frame");
                    check(viewConnection.acks.equals(java.util.List.of(70L))&&!viewOverlay.ready&&!viewOverlay.statsVisible,"first painted frame is acknowledged and leaves the calibration corners clear");
                    OfficeFrame lower=new OfficeFrame(71,false,false);lower.cursorX=799;lower.cursorY=399;
                    int stableComposites=viewPng.applied,stableSamples=viewConnection.presented;
                    reader(()->viewEvents.onFrame(lower));Handler.drain();
                    check(viewPng.completions.isEmpty()&&viewPng.applied==stableComposites,
                            "a cursor-only packet on a settled desktop must not run the bitmap compositor");
                    check(viewConnection.acks.equals(java.util.List.of(70L,71L))&&viewConnection.presented==stableSamples,
                            "acknowledge pointer movement without claiming an extra desktop frame");
                    check(viewCursor.x==799&&viewCursor.y==399,"viewer follows cursor frames with no prior driver status");
                    viewer.showDisplaySettings();
                    check(!java.util.Arrays.asList(android.app.AlertDialog.options).contains("浏览与缩放"),
                            "background viewers must not open a local review window");
                    set(viewer,"resumed",true);
                    viewer.showDisplaySettings();
                    int browse=java.util.Arrays.asList(android.app.AlertDialog.options).indexOf("浏览与缩放");
                    check(browse>=0,"view-only can review a local crop without input permission");
                    android.app.AlertDialog.choose(browse);
                    LocalZoomDialog magnifier=(LocalZoomDialog)get(viewer,"localZoom");
                    check(magnifier!=null&&magnifier.x==799&&magnifier.y==399,"viewer uses the last visible cursor");
                    OfficeFrame hidden=new OfficeFrame(72,false,false);hidden.cursorVisible=false;
                    reader(()->viewEvents.onFrame(hidden));Handler.drain();viewPng.paint();
                    check(!viewCursor.shown,"viewer respects the host cursor visibility");
                    check(magnifier.x==-1&&magnifier.y==-1,"hidden cursor also hides the locate action");
                    for(int move=0;move<120;move++) {
                        OfficeFrame f=new OfficeFrame(73+move,false,false);
                        f.cursorX=30+move;f.cursorY=40+move;
                        reader(()->viewEvents.onFrame(f));Handler.drain();
                        check(viewCursor.x==f.cursorX&&viewCursor.y==f.cursorY&&viewCursor.shown,
                                "pointer movement must not wait for a desktop draw");
                        check(viewPng.applied==stableComposites&&viewPng.completions.isEmpty()&&
                                viewConnection.acks.get(3+move)==f.sequence&&viewConnection.presented==stableSamples,
                                "idle pointer stream releases slots without replaying the old bitmap");
                    }
                    OfficeFrame pixels=new OfficeFrame(193,false,true);
                    reader(()->viewEvents.onFrame(pixels));Handler.drain();
                    check(viewPng.applied==stableComposites+1&&viewConnection.acks.size()==123,
                            "a real delta must still wait for paint");
                    reader(()->viewEvents.onFrame(new OfficeFrame(194,false,false)));Handler.drain();
                    check(viewConnection.acks.size()==123,"a pointer must never acknowledge an unpainted delta");
                    viewPng.paint();
                    check(viewConnection.acks.subList(123,125).equals(java.util.List.of(193L,194L))&&
                            viewConnection.presented==stableSamples+1,"one actual draw, ordered ACKs");
                    OfficeFrame part=new OfficeFrame(195,false,true);part.last=false;
                    OfficeFrame tail=new OfficeFrame(195,false,false);tail.first=false;
                    reader(()->viewEvents.onFrame(part));Handler.drain();
                    reader(()->viewEvents.onFrame(tail));Handler.drain();
                    check(viewConnection.acks.size()==125,"an empty final slice is not a cursor-only frame");
                    viewPng.paint();
                    check(viewConnection.acks.get(125)==195L&&viewConnection.presented==stableSamples+2,
                            "a split bitmap counts only on presentation");
                    viewConnection.version2=false;
                    viewOverlay.input.sendMouseMove((short)4,(short)5);viewOverlay.input.sendMouseButtonDown((byte)1);
                    viewOverlay.input.sendMouseHighResScroll((short)120);viewOverlay.input.sendKeyboardInput((short)8,(byte)0,(byte)0,(byte)0);viewOverlay.input.sendUtf8Text("test");
                    check(viewConnection.inputs.isEmpty(),"view-only cannot emit input even via legacy fallback");
                    viewer.onConfigurationChanged(new android.content.res.Configuration());
                    check(viewConnection.configs.size()==1,"rotating viewer must preserve host dimensions");
                    check(get(viewer,"localZoom")==null,"rotation retires the old viewer window");
                    android.content.SharedPreferences.resolution=null;
                    viewer.onPause();
                    OfficeActivity waiting=new OfficeActivity();set(waiting,"root",new android.widget.FrameLayout(waiting));
                    Object pending=ctor.newInstance(waiting,"fake",null);set(waiting,"session",pending);build.invoke(waiting,pending);
                    OfficeConnection delayed=(OfficeConnection)get(pending,"connection");delayed.inputBound=false;
                    OfficeConnection.Listener delayedEvents=(OfficeConnection.Listener)pending;
                    delayedEvents.onCapabilities(true);
                    delayedEvents.onReady(800,400);delayedEvents.onState(800,400,true,false,"disabled");Handler.drain();
                    ControlPanel delayedPanel=(ControlPanel)get(waiting,"panel");
                    reader(()->delayedEvents.onFrame(new OfficeFrame(1,true,true)));Handler.drain();((OfficeDesktopView)get(waiting,"desktop")).paint();
                    check(delayed.acks.equals(java.util.List.of(1L))&&!delayedPanel.ready,"painting and ACK continue without allowing early input");
                    View pendingToolbar=(View)get(waiting,"chrome"),pendingPage=(View)get(waiting,"connectionScreen");
                    check(pendingToolbar.getVisibility()==View.VISIBLE&&pendingPage.getVisibility()==View.GONE
                            && !waiting.tabletControl() && !delayedPanel.ready && delayed.inputs.isEmpty(),
                            "first frame is viewable but input remains gated until the second channel authenticates");
                    check(waiting.desktopReceivedBytes()==91&&waiting.desktopSentBytes()==63,
                            "traffic comes from the selected desktop connection only");
                    delayed.inputBound=true;delayedEvents.onInputReady();Handler.drain();
                    check(delayedPanel.ready,"late input authentication enables the painted desktop without waiting for another frame");
                    OfficeDesktopView liveBase=(OfficeDesktopView)get(waiting,"desktop");
                    reader(()->delayedEvents.onFrame(new OfficeFrame(2,false,false)));Handler.drain();
                    check(liveBase.completions.isEmpty()&&delayed.acks.equals(java.util.List.of(1L,2L))&&delayed.presented==1,
                            "an authorized controller also moves the pointer independently");
                    delayed.inputBound=false;
                    reader(()->delayedEvents.onFrame(new OfficeFrame(3,false,false)));Handler.drain();
                    check(delayed.acks.size()==2&&!liveBase.completions.isEmpty(),
                            "while input is gated keep the presentation barrier");
                    liveBase.paint();
                    delayed.inputBound=true;delayedEvents.onInputReady();Handler.drain();
                    check(delayed.acks.size()==3&&delayedPanel.ready,"presentation still completes before input returns");
                    check(pendingToolbar.getVisibility()==View.VISIBLE&&pendingPage.getVisibility()==View.GONE,
                            "late binding must finish the transition without a second frame");
                    delayedPanel.requesting=true;waiting.onPause();
                    check(!delayed.closed&&delayedPanel.paused,"a microphone permission prompt must suspend inputs without losing the desktop");
                    waiting.onRequestPermissionsResult(101,new String[]{"microphone"},new int[]{-1});waiting.onResume();
                    check(get(waiting,"session")==pending&&!delayedPanel.paused&&!delayedPanel.requesting,"permission response returns to the original desktop");
                    delayedPanel.requesting=true;waiting.onPause();call(waiting,"onStop");
                    check(delayed.closed,"leaving the app during a permission prompt must close the desktop");
                    delayedEvents.onInputReady();Handler.drain();
                    check(!delayedPanel.ready,"late side-channel events after pause cannot re-enable controls");
            """, """
                    // Saved resolution requests may start right after frame one was acknowledged.
                    {
                        OfficeActivity first=new OfficeActivity();set(first,"root",new android.widget.FrameLayout(first));
                        set(first,"resumed",true);set(first,"pcClient","a".repeat(64));
                        set(first,"picture",OfficePicture.decode("auto|1|0|4096|-1",true));
                        Object stream=ctor.newInstance(first,"pc.invalid",pin);set(first,"session",stream);build.invoke(first,stream);
                        OfficeConnection link=(OfficeConnection)get(stream,"connection");link.pcWindows=link.resolution=true;
                        OfficeConnection.Listener listener=(OfficeConnection.Listener)stream;
                        listener.onCapabilities(true);listener.onReady(800,400);listener.onState(800,400,true,false,"disabled");Handler.drain();
                        OfficeDesktopView screen=(OfficeDesktopView)get(first,"desktop");
                        View bar=(View)get(first,"chrome"),page=(View)get(first,"connectionScreen");
                        reader(()->listener.onFrame(new OfficeFrame(1,true,true)));Handler.drain();screen.paint();
                        check(link.resolutionCalls==1 && link.acks.equals(java.util.List.of(1L)),"first ACK starts one remembered mode request");
                        check(bar.getVisibility()!=View.VISIBLE&&page.getVisibility()==View.VISIBLE,
                                "never flash the toolbar for the pre-resize frame");
                        listener.onInputReady();listener.onState(800,400,true,false,"no_matching_mode");Handler.drain();
                        check(bar.getVisibility()!=View.VISIBLE,"size state alone cannot reveal stale controls");
                        reader(()->listener.onFrame(new OfficeFrame(2,true,true)));Handler.drain();screen.paint();
                        check(bar.getVisibility()==View.VISIBLE&&page.getVisibility()==View.GONE&&link.resolutionCalls==1,
                                "reveal only after current replacement is painted, including mode refusal");
                        first.onPause();
                    }
                    // PC desktop display requests are explicit and scoped to one authorized connection.
                    {
                        OfficeActivity tablet=new OfficeActivity();set(tablet,"root",new android.widget.FrameLayout(tablet));set(tablet,"resumed",true);
                        set(tablet,"pcClient","d".repeat(64));
                        android.content.res.Configuration.smallestScreenWidthDp=768;
                        Object active=ctor.newInstance(tablet,"pc.invalid",pin);set(tablet,"session",active);build.invoke(tablet,active);
                        OfficeConnection link=(OfficeConnection)get(active,"connection");link.pcWindows=true;
                        OfficeConnection.Listener target=(OfficeConnection.Listener)active;
                        target.onCapabilities(true);
                        target.onReady(800,400);target.onState(800,400,true,false,"disabled");Handler.drain();
                        ControlPanel local=(ControlPanel)get(tablet,"panel");
                        android.view.KeyEvent paste=new android.view.KeyEvent();
                        paste.mods=android.view.KeyEvent.META_CTRL_ON;
                        tablet.onWindowFocusChanged(true);
                        check(!tablet.dispatchKeyEvent(paste),"a waiting desktop must not read the clipboard");
                        OfficeDesktopView view=(OfficeDesktopView)get(tablet,"desktop");
                        reader(()->target.onFrame(new OfficeFrame(1,true,true)));Handler.drain();view.paint();
                        check(tablet.dispatchKeyEvent(paste)&&local.pastes==1,"physical paste works without opening the IME");
                        paste.repeat=1;check(tablet.dispatchKeyEvent(paste),"consume a held paste");
                        paste.repeat=0;paste.action=1;check(tablet.dispatchKeyEvent(paste),"consume key-up");
                        paste.action=0;paste.cancelled=true;check(tablet.dispatchKeyEvent(paste),"consume cancelled paste");
                        paste.cancelled=false;paste.mods|=1;
                        check(!tablet.dispatchKeyEvent(paste)&&local.pastes==1,"modified shortcuts stay ordinary keys");
                        paste.mods=android.view.KeyEvent.META_META_ON;tablet.focusedViewHandled=true;
                        check(tablet.dispatchKeyEvent(paste)&&local.pastes==1,"no duplicate after a focused keyboard");
                        tablet.focusedViewHandled=false;
                        tablet.focus=new android.view.View(tablet){public boolean onCheckIsTextEditor(){return true;}};
                        check(!tablet.dispatchKeyEvent(paste),"local editor must never paste into the desktop");
                        tablet.focus=null;tablet.onWindowFocusChanged(false);
                        check(!tablet.dispatchKeyEvent(paste),"no paste on blur");
                        tablet.onWindowFocusChanged(true);
                        OfficeToolbar tools=(OfficeToolbar)get(tablet,"toolbarScroll");tools.showing=true;
                        check(!tablet.dispatchKeyEvent(paste),"a same-window settings menu owns the desktop");
                        tools.showing=false;
                        check(!tablet.ownsLocalPaste(delayedPanel,link)&&!tablet.ownsLocalPaste(local,delayed),
                                "neither an old panel nor an old connection may direct a paste");
                        for(String field:new String[]{"backgroundPaused","temporaryRoute","controllerOnly","displayOnly","openingFiles","permissionPause"}) {
                            set(tablet,field,true);check(!tablet.dispatchKeyEvent(paste),"paste blocked during "+field);set(tablet,field,false);
                        }
                        set(tablet,"switchTarget","other");check(!tablet.dispatchKeyEvent(paste),"no paste during a switch");
                        set(tablet,"switchTarget",null);
                        check(tablet.dispatchKeyEvent(paste)&&local.pastes==2,"Command+V pastes exactly once");
                        paste.mods=0;paste.code=android.view.KeyEvent.KEYCODE_PASTE;
                        check(tablet.dispatchKeyEvent(paste)&&local.pastes==3,"system paste key on a live desktop");
                        SessionOverlay pad=(SessionOverlay)get(tablet,"overlay");
                        localRotation(tablet,link);
                        check(link.resolutionCalls==0&&tablet.tabletControl(),"tablet starts with the actual computer size");
                        for(int guard=0;guard<5;guard++){
                            link.resolution=guard!=0;link.pcWindows=guard!=1;link.pcInput=guard!=2;
                            set(tablet,"temporaryRoute",guard==3);set(tablet,"displayOnly",guard==4);
                            android.app.AlertDialog.selection=null;call(tablet,"showResolution");
                            check(android.app.AlertDialog.selection==null,"unsupported display request "+guard);
                        }
                        set(tablet,"displayOnly",false);
                        int[][] modes={{1280,720},{1600,900},{1440,1080},{1920,1080},{0,0}};
                        for(int n=0;n<modes.length;n++){
                            call(tablet,"showResolution");
                            check(android.app.AlertDialog.selected==n,"selected size should track active request");
                            android.app.AlertDialog.choose((n+1)%5);
                            check(link.requestW==modes[n][0]&&link.requestH==modes[n][1]&&link.resolutionCalls==n+1&&
                                  !tablet.tabletControl(),"wait for actual dimensions after each explicit request");
                            tablet.onConfigurationChanged(new android.content.res.Configuration());
                            check(link.resolutionCalls==n+1,"rotation must never request another resolution");
                            target.onState(800,400,true,n==0,n==0?"nearest_mode":n==1?"exact_rejected":n==4?"user_changed":"disabled");
                            Handler.drain();
                            check(!tablet.tabletControl()&&pad.info.contains("800 × 400"),"state is actual, input still waits for paint");
                            if(n==0)check(pad.info.contains("就近匹配"),"near match must be visible");
                            if(n==1)check(pad.info.contains("未接受"),"refusal must be visible");
                            if(n==4)check(pad.info.contains("本地调整"),"respect local changes");
                            final int seq=n+2;
                            reader(()->target.onFrame(new OfficeFrame(seq,true,true)));Handler.drain();view.paint();
                            check(tablet.tabletControl(),"new image restores the keyboard and mouse");
                        }
                        android.app.AlertDialog.selection=null;call(tablet,"showResolution");
                        check(android.app.AlertDialog.selection==null&&link.resolutionCalls==5,
                                "local display override retires the picker for this authenticated desktop");
                        view.viewport.resize(800,400,800,400);
                        LocalPointer point=(LocalPointer)get(tablet,"pointer");
                        boolean startHover=point.isHover();
                        OfficeToolbar floating=(OfficeToolbar)get(tablet,"toolbarScroll");
                        floating.rail=true;
                        tablet.showPointerSettings();
                        String[] primary=android.app.AlertDialog.options;
                        check(primary.length==4&&primary[2].startsWith("悬停")&&primary[3].startsWith("光标大小"),
                                "mouse panel matches the single-switch mobile layout");
                        tablet.showTabletSettings();
                        java.util.List<String> advanced=java.util.Arrays.asList(android.app.AlertDialog.options);
                        check(advanced.stream().anyMatch(t->t.startsWith("双指滚动"))&&
                                advanced.stream().anyMatch(t->t.startsWith("鼠标模式指针")),
                                "Android pointer extras remain reachable from settings");
                        int zoomIndex=advanced.indexOf("浏览与缩放");
                        check(zoomIndex>=0,"the ordinary picture settings offer local zoom");
                        local.zoomEditing=true;
                        android.app.AlertDialog.choose(zoomIndex);
                        check(get(tablet,"localZoom")==null,"stale zoom command cannot obscure a new editor");
                        tablet.showTabletSettings();
                        check(!java.util.Arrays.asList(android.app.AlertDialog.options).contains("浏览与缩放"),
                                "editing and action panels must not offer local zoom");
                        local.zoomEditing=false;
                        tablet.showTabletSettings();
                        zoomIndex=java.util.Arrays.asList(android.app.AlertDialog.options).indexOf("浏览与缩放");
                        check(zoomIndex>=0,"return to the desktop restores local zoom");
                        int beforeBrowse=link.inputs.size();
                        android.app.AlertDialog.choose(zoomIndex);
                        LocalZoomDialog crop=(LocalZoomDialog)get(tablet,"localZoom");
                        check(crop!=null,"the admitted session opens the zoom panel");
                        pad.input.sendMouseMove((short)5,(short)8);
                        pad.input.sendMouseButtonDown((byte)1);
                        pad.input.sendMouseHighResScroll((short)120);
                        check(link.inputs.size()==beforeBrowse,"local review cannot forward pointer gestures");
                        crop.dismiss();
                        check(get(tablet,"localZoom")==null,"return ownership after local review");
                        floating.rail=false;
                        if(startHover){tablet.showPointerSettings();android.app.AlertDialog.choose(2);}
                        int actualX=(Integer)get(tablet,"remotePointerX");
                        int actualY=(Integer)get(tablet,"remotePointerY");
                        int countBefore=link.inputs.size();
                        pad.input.sendMouseMove((short)15,(short)9);
                        check(point.getX()==actualX+15&&link.inputs.size()==countBefore,
                                "relative mouse movement stays local when hover is disabled");
                        tablet.showPointerSettings();android.app.AlertDialog.choose(1);
                        check(point.getX()==actualX&&point.getY()==actualY&&link.inputs.size()==countBefore,
                                "switching to contact mode forgets the unsent relative point without moving the host");
                        check(pad.direct!=null&&!pad.browse&&pad.direct.target(411,190),"direct mode targets visible desktop");
                        check(((LocalPointer)get(tablet,"pointer")).getX()==411,"touch x must be the indicated pixel");
                        tablet.showPointerSettings();android.app.AlertDialog.choose(2);
                        check(!((OfficeCursorOverlay)get(tablet,"cursor")).shown,"hide direct cursor");
                        tablet.showPointerSettings();android.app.AlertDialog.choose(0);
                        check(pad.direct==null&&((OfficeCursorOverlay)get(tablet,"cursor")).shown,"independent mouse visibility");
                        tablet.showPointerSettings();android.app.AlertDialog.choose(1);
                        check(!((OfficeCursorOverlay)get(tablet,"cursor")).shown,"touch visibility remains independent");
                        tablet.showPointerSettings();android.app.AlertDialog.choose(2);
                        tablet.showPointerSettings();android.app.AlertDialog.choose(0);
                        if(startHover){tablet.showPointerSettings();android.app.AlertDialog.choose(2);}
                        tablet.onPause();
                        android.content.res.Configuration.smallestScreenWidthDp=0;
                    }
                    for(boolean videoPolicy:new boolean[]{true,false}) {
                        OfficeActivity win=new OfficeActivity();set(win,"root",new android.widget.FrameLayout(win));set(win,"resumed",true);
                        set(win,"pcClient","d".repeat(64));
                        Object connected=ctor.newInstance(win,"pc.invalid",pin);set(win,"session",connected);build.invoke(win,connected);
                        OfficeConnection pcDisplay=(OfficeConnection)get(connected,"connection");pcDisplay.pcWindows=true;pcDisplay.split=videoPolicy;
                        // setPcPeer in the fixture models a Mac until platform
                        // negotiation. Like OfficeConnection, announce the
                        // resolved platform before publishing the first frame.
                        ((OfficeConnection.Listener)connected).onCapabilities(true);
                        ((OfficeConnection.Listener)connected).onReady(1920,1080);Handler.drain();
                        check(Boolean.FALSE.equals(((SessionOverlay)get(win,"overlay")).fineScroll),"automatic Windows wheel uses full detents");
                        OfficeDesktopView.Decoder decoder=(OfficeDesktopView.Decoder)get(connected,"decoder");
                        check(decoder.mixed!=videoPolicy&&!decoder.macVideo&&decoder.pcPatches==videoPolicy,
                                "Windows v4 tiles must track exact repair coverage instead of staying in JPEG");
                        if(videoPolicy) {
                            OfficeConnection.Listener eventsPc=(OfficeConnection.Listener)connected;
                            OfficeVideoSurface videoPc=(OfficeVideoSurface)get(win,"video");
                            OfficeDesktopView desktopPc=(OfficeDesktopView)get(win,"desktop");
                            reader(()->eventsPc.onVideo(new OfficeVideoFrame(1)));Handler.drain();videoPc.render();
                            reader(()->eventsPc.onFrame(new OfficeFrame(2,false,false)));Handler.drain();
                            reader(()->eventsPc.onFrame(new OfficeFrame(3,false,false)));Handler.drain();
                            check(videoPc.cursorSeq==3,"Windows cursor-only F must advance the surface lifecycle");
                            OfficeVideoFrame pcDelta=new OfficeVideoFrame(4);pcDelta.reset=false;
                            reader(()->eventsPc.onVideo(pcDelta));Handler.drain();videoPc.render();
                            check(pcDisplay.acks.equals(java.util.List.of(1L,2L,3L,4L))&&pcDisplay.videoErrors==0,
                                    "Windows cursor-only frame must preserve AVC prediction");
                            OfficeFrame lostSource=new OfficeFrame(5,false,true);lostSource.fromVideo=true;OfficePcVideo.reject=true;
                            try { reader(()->eventsPc.onFrame(lostSource));Handler.drain(); }
                            finally { OfficePcVideo.reject=false; }
                            check(pcDisplay.videoErrors==1&&!pcDisplay.closed&&pcDisplay.suspended&&pcDisplay.acks.size()==4,
                                    "A missing surface must recover without displaying an obsolete base");
                            reader(()->eventsPc.onFrame(new OfficeFrame(6,false,true)));Handler.drain();
                            OfficeFrame firstPart=new OfficeFrame(7,true,true);firstPart.last=false;
                            reader(()->eventsPc.onFrame(firstPart));Handler.drain();desktopPc.paint();
                            check(pcDisplay.acks.size()==4&&pcDisplay.suspended,"partial F reset cannot clear recovery");
                            OfficeFrame finalPart=new OfficeFrame(7,false,true);finalPart.first=false;
                            reader(()->eventsPc.onFrame(finalPart));Handler.drain();
                            check(pcDisplay.suspended&&pcDisplay.acks.size()==4,"drawing, not arrival, releases controls");
                            desktopPc.paint();
                            check(pcDisplay.acks.equals(java.util.List.of(1L,2L,3L,4L,7L))&&!pcDisplay.closed,
                                    "F reset restores the desktop after an unavailable surface");
                        }
                        win.onPause();
                    }
                    for(String exit:new String[]{"pause","failure","destroy"}) {
                        int before=DeviceNames.started,records=ClientDiagnostics.records.size();
                        PcIdentity.Temporary handle=new PcIdentity.Temporary(pin);
                        if(exit.equals("pause"))handle.purpose=PcIdentity.Purpose.VIEW;
                        OfficeActivity once=new OfficeActivity();
                        once.intent.putExtra(PcIdentity.EXTRA_TEMPORARY,"ticket");once.onCreate(null);once.onResume();
                        Object attached=get(once,"session");
                        OfficeConnection peer=(OfficeConnection)get(attached,"connection");
                        OfficeConnection.Listener eventsOnce=(OfficeConnection.Listener)attached;
                        check(peer.pc&&peer.deviceType==null&&peer.boundProof.auth(null,null,null,null).equals("one-time"),
                                "temporary desktop must only bind its single-use proof");
                        check(peer.displayOnly==exit.equals("pause"),"temporary purpose must set the viewing policy");
                        HandyDevices.remembered=null;
                        eventsOnce.onDeviceKind("pc");
                        eventsOnce.onCapabilities(true);eventsOnce.onReady(800,400);eventsOnce.onState(800,400,true,false,"disabled");Handler.drain();
                        reader(()->eventsOnce.onFrame(new OfficeFrame(1,true,true)));Handler.drain();
                        ((OfficeDesktopView)get(once,"desktop")).paint();
                        check(HandyDevices.remembered==null&&DeviceNames.started==before,"temporary desktop cannot join discovery");
                        call(once,"openFiles");
                        check(once.launched==null&&get(once,"filesButton")==null,"no temporary file activity, even if host offers it");
                        if(exit.equals("failure")) {
                            eventsOnce.onError("input",-1,"lost");Handler.drain();
                            ConnectionScreen error=(ConnectionScreen)get(once,"connectionScreen");
                            check(!error.retryEnabled,"temporary desktop retry must be hidden");
                            error.retry.run();
                        } else if(exit.equals("pause")) {once.onPause();once.onResume();}
                        else once.onDestroy();
                        check(handle.closed&&peer.closed&&get(once,"temporary")==null,"temporary proof must be revoked at exit");
                        if(!exit.equals("destroy"))check(get(once,"session")==null,"no implicit desktop restart");
                        OfficeActivity replay=new OfficeActivity();replay.intent=once.intent;
                        replay.onCreate(null);replay.onResume();
                        check(get(replay,"session")==null&&ClientDiagnostics.records.size()==records,"replayed launch cannot reconnect or persist");
                    }
                    for(boolean restored:new boolean[]{true,false}) {
                        new PcIdentity.Temporary(pin);
                        OfficeActivity invalid=new OfficeActivity();
                        invalid.intent.putExtra(PcIdentity.EXTRA_TEMPORARY,"ticket");
                        if(!restored)invalid.intent.putExtra(PcIdentity.EXTRA_CLIENT,"b".repeat(64));
                        invalid.onCreate(restored?new android.os.Bundle():null);invalid.onResume();
                        check(get(invalid,"session")==null&&PcIdentity.Temporary.pending==null,"no restoration or mixed launch credentials");
                    }
                    for(boolean inputAllowed:new boolean[]{true,false}) {
                        OfficeActivity mac=new OfficeActivity();set(mac,"root",new android.widget.FrameLayout(mac));set(mac,"resumed",true);
                        String client="b".repeat(64);set(mac,"pcClient",client);
                        Object attached=ctor.newInstance(mac,"mac.invalid",pin);set(mac,"session",attached);build.invoke(mac,attached);
                        OfficeConnection peer=(OfficeConnection)get(attached,"connection");OfficeConnection.Listener macEvents=(OfficeConnection.Listener)attached;
                        check(macEvents.canDecodePcVideo()&&peer.configs.get(0).endsWith(",false,true"),
                                "Capable PC display must start at original size with video available");
                        peer.pcInput=inputAllowed;peer.split=inputAllowed;peer.inputBound=false;
                        int records=ClientDiagnostics.records.size();
                        macEvents.onCapabilities(true);macEvents.onReady(800,400);macEvents.onState(800,400,true,false,"disabled");Handler.drain();
                        ControlPanel controls=(ControlPanel)get(mac,"panel");OfficeDesktopView screen=(OfficeDesktopView)get(mac,"desktop");
                        OfficeDesktopView.Decoder macDecoder=(OfficeDesktopView.Decoder)get(attached,"decoder");
                        check(macDecoder.mixed&&macDecoder.macVideo==peer.pcVideoNegotiated(),"Mac canvas selected after ready");
                        reader(()->macEvents.onFrame(new OfficeFrame(1,true,true)));Handler.drain();screen.paint();
                        SessionOverlay card=(SessionOverlay)get(mac,"overlay");
                        card.pinch.zoom(100,100,120,120,2);
                        check(screen.zoom==2 && peer.inputs.isEmpty(),"PC crop is local regardless of input permission");
                        if(inputAllowed) {
                            check(!controls.ready&&card.summary.contains("验证中")&&card.info.contains("Mac v4"),"PC side authentication must gate input");
                            check(((View)get(mac,"chrome")).getVisibility()==View.VISIBLE
                                    && !mac.tabletControl() && peer.inputs.isEmpty(),
                                    "Mac first frame reveals only display tools while waiting for input");
                            peer.inputBound=true;macEvents.onInputReady();Handler.drain();
                            check(card.fineScroll,"authenticated Mac peers use fine scroll");
                            mac.showPointerSettings();android.app.AlertDialog.chooseByName("双指滚动");android.app.AlertDialog.choose(2);
                            check(!card.fineScroll,"manual detents override automatic Mac scrolling");
                            mac.showPointerSettings();android.app.AlertDialog.chooseByName("双指滚动");android.app.AlertDialog.choose(0);
                            check(card.fineScroll,"automatic mode re-evaluates the current host");
                            card.input.sendMouseMove((short)5,(short)7);
                            check(peer.inputs.equals(java.util.List.of("absolute:15,27")),"ready PC input moves the host once from its first cursor");
                            check(card.summary.contains("键鼠 独立")&&card.info.contains("独立连接"),"PC v4 must show the actual channel");
                        } else check(card.summary.contains("未授权")&&card.info.contains("Mac v3"),"Legacy Mac viewer must report missing input permission");
                        check(((View)get(mac,"chrome")).getVisibility()==View.VISIBLE,
                                "read-only peers cannot wait for an input channel they do not have");
                        localRotation(mac,peer);
                        check(peer.pc&&controls.mac&&controls.ready==inputAllowed&&controls.hidden!=inputAllowed,"PC capabilities must drive visible and usable inputs");
                        if(inputAllowed) {
                            OfficeVideoSurface macSurface=(OfficeVideoSurface)get(mac,"video");
                            reader(()->macEvents.onVideo(new OfficeVideoFrame(2)));Handler.drain();
                            check(peer.acks.equals(java.util.List.of(1L)),"PC H must wait for actual rendering");
                            macSurface.render();
                            check(card.summary.contains("H.264")&&peer.acks.equals(java.util.List.of(1L,2L)),
                                    "PC video and status update together");
                            reader(()->macEvents.onUnsupportedVideo(3,800,400,true));Handler.drain();
                            check(!controls.ready&&peer.suspended,"Lost PC image must stop input without waiting for state");
                            reader(()->macEvents.onVideo(new OfficeVideoFrame(4)));Handler.drain();
                            reader(()->macEvents.onFrame(new OfficeFrame(5,false,false)));Handler.drain();
                            OfficeFrame stale=new OfficeFrame(6,false,true);stale.last=false;stale.fromVideo=true;
                            reader(()->macEvents.onFrame(stale));Handler.drain();
                            OfficeFrame staleEnd=new OfficeFrame(6,false,true);staleEnd.first=false;
                            reader(()->macEvents.onFrame(staleEnd));Handler.drain();screen.paint();
                            macEvents.onInputReady();Handler.drain();
                            check(!controls.ready&&peer.suspended&&!peer.closed&&peer.videoErrors==1&&peer.acks.size()==2,
                                    "One fallback, no ACK or input while draining already-sent H, F and continuation");
                            OfficeFrame jpeg=new OfficeFrame(7,true,true);jpeg.jpeg=true;
                            reader(()->macEvents.onFrame(jpeg));Handler.drain();
                            check(peer.suspended&&!controls.ready&&peer.acks.size()==2,"wait for real PC recovery draw");
                            screen.paint();
                            check(peer.acks.equals(java.util.List.of(1L,2L,7L))&&controls.ready&&!peer.suspended&&!peer.closed&&!card.summary.contains("H.264"),
                                    "Resume only at the independent painted image");
                        }
                        check(records==ClientDiagnostics.records.size(),"must not send Windows client diagnostics to a PC-protocol peer");
                        int beforeOpen=peer.configs.size();
                        call(mac,"openFiles");
                        check(mac.launched==null&&!peer.closed&&peer.configs.size()==beforeOpen,"Mac desktop cannot pause display, require explicit confirmation");
                        android.app.AlertDialog.positive.onClick(new android.app.AlertDialog(),1);
                        check(mac.launched!=null&&client.equals(mac.launched.getStringExtra(PcIdentity.EXTRA_CLIENT))&&
                                "mac.invalid".equals(mac.launched.getStringExtra("Host")),"Mac file launch lost pinned identity");
                        mac.onPause();
                        check(peer.closed&&!controls.ready,"Mac desktop must release keys and close on background");
                    }
                    {
                        OfficeActivity a1=new OfficeActivity();
                        set(a1,"root",new android.widget.FrameLayout(a1));set(a1,"resumed",true);
                        set(a1,"host","alpha.invalid");set(a1,"pcName","书房");
                        OfficeActivity.Session session=new OfficeActivity.Session(a1,"alpha.invalid",pin);
                        set(a1,"session",session);build.invoke(a1,session);
                        OfficeConnection wire=session.connection;wire.pauseCapable=true;
                        session.onCapabilities(true);session.onReady(800,400);session.onState(800,400,true,false,"disabled");
                        Handler.drain();
                        OfficeDesktopView old=(OfficeDesktopView)get(a1,"desktop");
                        reader(()->session.onFrame(new OfficeFrame(1,true,true)));Handler.drain();old.paint();
                        reader(()->session.onFrame(new OfficeFrame(2,false,true)));Handler.drain();
                        LocalPointer held=(LocalPointer)get(a1,"pointer");held.button(1,true);
                        a1.switchSession("");
                        check(!held.isHeld()&&wire.suspended&&wire.pauseRequests.equals(java.util.List.of(true)),
                            "release before request and do not detach prematurely");
                        check(OfficeSessions.count()==0,"no tab before pause receipt");
                        session.onDisplayPaused(true,wire.epoch);Handler.drain();
                        check(OfficeSessions.count()==1&&session.owner.get()==null&&session.video==null&&!wire.closed,
                            "confirmed pause parks only the transport without its surface");
                        a1.onPause();a1.onDestroy();old.paint();
                        check(wire.acks.equals(java.util.List.of(1L)),"a late previous draw must not be acknowledged");
                        check(OfficeSessions.held(pin,null)&&!OfficeSessions.held(pin,"xyz"),"route by pin and family");
                        check(OfficeSessions.reopen(a1,pin,null,true)&&OfficeSessionMenu.warning&&a1.launched==null,
                            "never reopen a controller as read-only or the inverse");
                        check(OfficeSessions.reopen(a1,pin,null,false)&&a1.launched!=null,"reopen specific session");
                        check(!a1.launched.hasExtra("ServerCert")&&!a1.launched.hasExtra("Host"),"switch intent has no credentials");
                        OfficeActivity a2=new OfficeActivity();a2.intent=a1.launched;a2.onCreate(null);a2.onResume();Handler.drain();
                        check(OfficeSessions.count()==0&&get(a2,"session")==session&&!wire.closed&&wire.configs.size()==1,
                            "resume original connection, never dial or renegotiate");
                        check(wire.pauseRequests.equals(java.util.List.of(true,false)),"resume once");
                        session.onDisplayPaused(false,wire.epoch);Handler.drain();
                        ControlPanel restored=(ControlPanel)get(a2,"panel");
                        check(!restored.ready&&session.decoder.resets>0,"resume receipt resets decoder without input");
                        reader(()->session.onFrame(new OfficeFrame(3,true,true)));Handler.drain();
                        check(!restored.ready,"fresh delivery must be painted before input");
                        ((OfficeDesktopView)get(a2,"desktop")).paint();Handler.drain();
                        check(restored.ready&&!wire.suspended&&wire.acks.equals(java.util.List.of(1L,3L)),"new owner displays fresh picture");
                        OfficeActivity stale=new OfficeActivity();stale.intent=a1.launched;stale.onCreate(null);stale.onResume();
                        check(get(stale,"session")==null,"spent continuation must never initiate a dial");
                        call(a2,"openFiles");
                        check(a2.launched==null&&wire.paused&&wire.configs.size()==1,"use display pause instead of changing resolution");
                        session.onDisplayPaused(true,wire.epoch);Handler.drain();
                        check(a2.launched!=null&&a2.launched.target==FileTransferActivity.class,"open files after pause");
                        a2.onPause();a2.onResume();session.onDisplayPaused(false,wire.epoch);Handler.drain();
                        check(!restored.ready&&wire.suspended,"file return waits for an independent frame");
                        reader(()->session.onFrame(new OfficeFrame(4,true,true)));Handler.drain();
                        ((OfficeDesktopView)get(a2,"desktop")).paint();Handler.drain();
                        check(restored.ready&&wire.configs.size()==1,"no stream reconfiguration on file navigation");
                        a2.switchSession("");session.onDisplayPaused(true,wire.epoch);Handler.drain();
                        OfficeSessions.invalidate(pin,null);
                        check(OfficeSessions.count()==0&&wire.closed,"forget must close a matching paused transport");
                    }
                    for(String exit:new String[]{"back","home","failure"}) {
                        OfficeActivity app=new OfficeActivity();set(app,"root",new android.widget.FrameLayout(app));set(app,"resumed",true);
                        set(app,"host","unrelated");app.intent.putExtra("ServerCert",new byte[]{9,9,9});
                        Object owned=ctor.newInstance(app,"active.invalid",pin);set(app,"session",owned);build.invoke(app,owned);
                        OfficeConnection peer=(OfficeConnection)get(owned,"connection");OfficeConnection.Listener remoteEvents=(OfficeConnection.Listener)owned;
                        remoteEvents.onCapabilities(true);
                        remoteEvents.onReady(800,400);remoteEvents.onState(800,400,true,false,"disabled");Handler.drain();
                        ControlPanel controls=(ControlPanel)get(app,"panel");OfficeDesktopView screen=(OfficeDesktopView)get(app,"desktop");
                        reader(()->remoteEvents.onFrame(new OfficeFrame(1,true,true)));Handler.drain();screen.paint();
                        LocalPointer pointer=(LocalPointer)get(app,"pointer");pointer.button(1,true);check(pointer.isHeld(),"fixture needs a drag");
                        check(java.util.Arrays.stream(OfficeActivity.class.getDeclaredMethods()).anyMatch(m->m.getName().equals("openFiles")),"desktop needs a file-browser entry");
                        call(app,"openFiles");
                        check(!controls.ready&&!pointer.isHeld()&&app.launched==null,"release controls and wait for host to stop media before switching");
                        check(peer.configs.get(1).startsWith("1920,1080,false,false,"),"file browser must pause display traffic and display adaptation");
                        reader(()->remoteEvents.onFrame(new OfficeFrame(2,false,true)));Handler.drain();screen.paint();
                        check(peer.acks.contains(2L)&&!controls.ready,"in-flight frame must ACK without reopening input");
                        remoteEvents.onState(800,400,false,false,"disabled");Handler.drain();
                        check(app.launched!=null&&app.launched.target==FileTransferActivity.class,"explicit file page only");
                        check("active.invalid".equals(app.launched.getStringExtra("Host"))&&java.util.Arrays.equals(pin.getEncoded(),app.launched.getByteArrayExtra("ServerCert")),"must hand off active host and pin, never stale intent data");
                        app.onPause();check(!peer.closed&&get(app,"session")==owned,"opening files must not disconnect desktop");
                        FileTransferActivity page=new FileTransferActivity();page.intent=app.launched;
                        Method stopped=OfficeActivity.class.getDeclaredMethod("onFilesStopped",android.app.Activity.class,boolean.class);
                        stopped.invoke(null,new FileTransferActivity(),false);check(!peer.closed,"another file page cannot end this desktop");
                        stopped.invoke(null,page,true);check(!peer.closed,"an explicit document picker keeps the paused desktop");
                        if(exit.equals("home")){stopped.invoke(null,page,false);check(peer.closed&&get(app,"session")==null,"Home while in files releases the paused desktop");continue;}
                        if(exit.equals("failure")){remoteEvents.onError("input",-4,"revoked");Handler.drain();app.onResume();
                            check(peer.closed&&get(app,"session")==null&&!controls.ready,"a revoked session cannot silently resume");continue;}
                        app.onResume();
                        check(!peer.closed&&get(app,"session")==owned&&!controls.ready&&peer.configs.get(2).startsWith("1920,1080,true,false,"),"resume the same desktop but wait for a new frame");
                        purpose(app,"MOUSE");
                        check(peer.configs.size()==3&&!((android.widget.Button)get(app,"modeButton")).enabled,"Returning from files cannot race a new role request");
                        remoteEvents.onState(800,400,true,false,"disabled");Handler.drain();reader(()->remoteEvents.onFrame(new OfficeFrame(3,true,true)));Handler.drain();screen.paint();
                        check(controls.ready&&((android.widget.Button)get(app,"modeButton")).enabled,"paint restores input after files");app.onPause();check(peer.closed,"ordinary pause must still disconnect");
                    }
                    Method weight=OfficeActivity.class.getDeclaredMethod("renderWeight",boolean.class,int.class,int.class,long.class);weight.setAccessible(true);
                    check((Integer)weight.invoke(null,false,1920,1080,128L*1024*1024)==1,"1080p PNG on sufficient heap uses one permit");
                    check((Integer)weight.invoke(null,false,1920,1080,127L*1024*1024)==2,"small heap keeps PNG exclusive");
                    check((Integer)weight.invoke(null,false,2560,1440,256L*1024*1024)==2,"large PNG stays exclusive");
                    check((Integer)weight.invoke(null,true,800,400,256L*1024*1024)==2,"JPEG stays exclusive");
                    PurposeAssertions.run(ctor,build);
                    VideoQueueAssertions.run(ctor,build);
                    for(String ending:new String[]{"paint","close","cancel","fail","pause"}) {
                        OfficeActivity piped=new OfficeActivity();set(piped,"root",new android.widget.FrameLayout(piped));
                        Object ps=ctor.newInstance(piped,"fake",null);set(piped,"session",ps);build.invoke(piped,ps);
                        OfficeConnection.Listener pe=(OfficeConnection.Listener)ps;OfficeConnection pc=(OfficeConnection)get(ps,"connection");
                        OfficeDesktopView pd=(OfficeDesktopView)get(piped,"desktop");
                        reader(()->pe.onFrame(new OfficeFrame(101,true,true)));reader(()->pe.onFrame(new OfficeFrame(102,false,true)));
                        check(((java.util.Map<?,?>)get(ps,"pending")).size()==2,"two small PNG batches must queue before UI apply");
                        Handler.drain();check(pc.acks.isEmpty(),"both PNG ACKs wait for actual drawing");
                        if(ending.equals("paint")) {
                            Thread third=new Thread(()->pe.onFrame(new OfficeFrame(103,false,true)),"third-fake-reader");third.setDaemon(true);third.start();
                            long deadline=System.nanoTime()+1000000000L;while(third.getState()!=Thread.State.WAITING&&System.nanoTime()<deadline)Thread.yield();
                            check(third.getState()==Thread.State.WAITING,"third PNG must block until draw releases a permit");
                            pd.paint();third.join(1000);check(!third.isAlive(),"paint must unblock third PNG");
                            check(pc.acks.equals(java.util.List.of(101L,102L)),"one paint must ACK both PNG callbacks without overwrite");
                            check(pc.presented==1,"one paint counts only once in the live display meter");
                            Handler.drain();pd.paint();check(pc.acks.equals(java.util.List.of(101L,102L,103L)),"third PNG needs its own actual paint");
                            check(pc.presented==2,"a distinct later paint contributes one new presentation");
                        } else if(ending.equals("cancel")) {
                            call(ps,"cancelRender");pd.paint();check(pc.acks.isEmpty(),"cancelled PNG callbacks must never ACK later");
                        } else if(ending.equals("fail")) pe.onError("fake",-1,"fake failure");
                        else if(ending.equals("pause")) piped.onPause();
                        call(ps,"close");pd.paint();
                        check(((java.util.concurrent.Semaphore)get(ps,"slots")).availablePermits()==2,"paint/cancel/close/failure/pause release both active permits exactly once");
                    }
                    for(String exclusive:new String[]{"jpeg","h264","large"}) {
                        OfficeActivity piped=new OfficeActivity();set(piped,"root",new android.widget.FrameLayout(piped));
                        Object ps=ctor.newInstance(piped,"fake",null);set(piped,"session",ps);build.invoke(piped,ps);
                        OfficeConnection.Listener pe=(OfficeConnection.Listener)ps;OfficeConnection pc=(OfficeConnection)get(ps,"connection");
                        OfficeDesktopView pd=(OfficeDesktopView)get(piped,"desktop");
                        reader(()->pe.onFrame(new OfficeFrame(201,true,true)));Handler.drain();
                        OfficeFrame full=new OfficeFrame(202,true,true);full.jpeg=exclusive.equals("jpeg");if(exclusive.equals("large")){full.width=2560;full.height=1440;}
                        Thread next=new Thread(()->{if(exclusive.equals("h264"))pe.onVideo(new OfficeVideoFrame(202));else pe.onFrame(full);},"exclusive-fake-reader");next.setDaemon(true);next.start();
                        long deadline=System.nanoTime()+1000000000L;while(next.getState()!=Thread.State.WAITING&&System.nanoTime()<deadline)Thread.yield();
                        check(next.getState()==Thread.State.WAITING,"JPEG/H264/large PNG must wait behind one pending PNG");
                        pd.paint();next.join(1000);check(!next.isAlive(),"PNG paint unblocks exclusive media");Handler.drain();
                        check(((java.util.concurrent.Semaphore)get(ps,"slots")).availablePermits()==0,"exclusive media owns both permits until rendering");
                        call(ps,"close");pd.paint();
                        check(((java.util.concurrent.Semaphore)get(ps,"slots")).availablePermits()==2&&!pc.acks.contains(202L),"close releases exclusive media without false ACK");
                    }
                    for(String ending:new String[]{"close","cancel","fail"}) {
                        OfficeActivity queued=new OfficeActivity();set(queued,"root",new android.widget.FrameLayout(queued));
                        Object qs=ctor.newInstance(queued,"fake",null);set(queued,"session",qs);build.invoke(queued,qs);
                        OfficeConnection.Listener qe=(OfficeConnection.Listener)qs;
                        reader(()->qe.onFrame(new OfficeFrame(301,true,true)));reader(()->qe.onFrame(new OfficeFrame(302,false,true)));
                        if(ending.equals("cancel"))call(qs,"cancelRender");else if(ending.equals("fail"))qe.onError("fake",-1,"fake failure");else call(qs,"close");
                        check(((java.util.concurrent.Semaphore)get(qs,"slots")).availablePermits()==2,"close/cancel/failure return both queued PNG batch weights");
                        Handler.drain();call(qs,"close");
                        check(((java.util.concurrent.Semaphore)get(qs,"slots")).availablePermits()==2,"stale queued UI callbacks must not release twice");
                    }
                    OfficeActivity controller=new OfficeActivity();set(controller,"controllerOnly",true);set(controller,"root",new android.widget.FrameLayout(controller));
                    Object cs=ctor.newInstance(controller,"fake",null);set(controller,"session",cs);build.invoke(controller,cs);
                    OfficeConnection cc=(OfficeConnection)get(cs,"connection");SessionOverlay co=(SessionOverlay)get(controller,"overlay");
                    check(cc.controllerOnly&&cc.configs.get(0).contains("false,false"),"controller config must disable display and adaptation before auth");
                    check(co.controlOnly&&((LocalPointer)get(controller,"pointer")).isHover(),"controller defaults to mouse and physical hover");
                    OfficeConnection.Listener ce=(OfficeConnection.Listener)cs;ce.onCapabilities(true);ce.onReady(800,400);ce.onState(800,400,false,false,"disabled");Handler.drain();
                    purpose(controller,"DISPLAY");check(co.controlOnly,"controller cannot upgrade to display");
                    android.hardware.SensorManager sm=android.hardware.SensorManager.instance;
                    set(controller,"resumed",true);controller.onWindowFocusChanged(true);
                    int registered=sm.registered;call(controller,"toggleTilt");
                    check(sm.registered==registered+1,"ready focused pure mouse registers one sensor");
                    LocalPointer cp=(LocalPointer)get(controller,"pointer");cp.button(1,true);controller.onWindowFocusChanged(false);
                    check(sm.listener==null&&!cp.isHeld(),"focus loss unregisters tilt and releases held input");
                    controller.onWindowFocusChanged(true);check(sm.listener!=null,"focus return restarts with fresh calibration");
                    purpose(controller,"TEXT");check(sm.listener==null,"text mode unregisters tilt immediately");
                    purpose(controller,"MOUSE");check(sm.listener!=null,"mouse mode can resume selected tilt after ready");
                    controller.onPause();check(sm.listener==null,"pause unregisters and tears down the session");
                    for(int kind:new int[]{15,11,9,0}) {
                        sm.available=kind;TiltSensor adapter=new TiltSensor(new android.content.Context(),(x,y)->{},()->0);
                        check(adapter.start()==(kind!=0),"rotation/gravity fallback availability must be explicit");
                        adapter.stop();check(sm.listener==null,"sensor wrapper always unregisters on stop");
                    }
                    sm.available=9;java.util.ArrayList<int[]> sensorMoves=new java.util.ArrayList<>();
                    TiltSensor adapter=new TiltSensor(new android.content.Context(),(x,y)->sensorMoves.add(new int[]{x,y}),()->1);
                    adapter.start();android.hardware.SensorEvent sample=new android.hardware.SensorEvent();sample.sensor=sm.selected;sample.values=new float[]{0,0,10};sample.timestamp=100000000L;
                    adapter.onSensorChanged(sample);sample.values=new float[]{-5,0,10};sample.timestamp=164000000L;adapter.onSensorChanged(sample);
                    check(sensorMoves.size()==1&&sensorMoves.get(0)[0]==0&&sensorMoves.get(0)[1]<0,"landscape rotation remaps gravity tilt into screen axes");
                    adapter.stop();
                    java.util.ArrayList<int[]> uprightMoves=new java.util.ArrayList<>();int[] rotation={0};
                    TiltSensor upright=new TiltSensor(new android.content.Context(),(x,y)->uprightMoves.add(new int[]{x,y}),()->rotation[0]);
                    upright.start();sample.sensor=sm.selected;sample.values=new float[]{.001f,9.8f,.001f};sample.timestamp=300000000L;upright.onSensorChanged(sample);
                    sample.values=new float[]{-.001f,9.8f,-.001f};sample.timestamp=364000000L;upright.onSensorChanged(sample);
                    check(uprightMoves.isEmpty(),"upright gravity near zero screen normal must not jump horizontally");
                    sample.values=new float[]{-5,8,0};sample.timestamp=428000000L;upright.onSensorChanged(sample);
                    check(uprightMoves.size()==1&&uprightMoves.get(0)[0]>0,"upright intentional tilt produces bounded horizontal motion");
                    rotation[0]=1;upright.calibrate();sample.values=new float[]{9.8f,.001f,.001f};sample.timestamp=500000000L;upright.onSensorChanged(sample);
                    int uprightCount=uprightMoves.size();sample.values=new float[]{9.8f,-.001f,-.001f};sample.timestamp=564000000L;upright.onSensorChanged(sample);
                    check(uprightMoves.size()==uprightCount,"landscape upright jitter remains in deadzone after gravity remapping");
                    upright.stop();sample.timestamp=628000000L;adapter.onSensorChanged(sample);check(sensorMoves.size()==1,"stale sensor event after stop cannot move");
                    call(cs,"close");
                    check(get(s,"video")==null,"closed weak listener must not retain an Activity through its video view");
                    check(((java.util.concurrent.Semaphore)get(s,"slots")).availablePermits()==2,"every media permit must be released exactly once");
                    EarlyReturnAssertions.run(pin);
                }
            }
            """));
        ArrayList<String> arguments=new ArrayList<>();
        arguments.addAll(java.util.List.of("-encoding","UTF-8","-d",classes.toString()));
        Path source=Path.of("android/app/src/main/java/com/limelight/control");
        for(String name:new String[]{"OfficeActivity.java","OfficeSessions.java","SpatialVideoLayer.java","LearnedVideoShader.java","LocalPointer.java","RemoteInput.java","TiltPointer.java","TiltSensor.java",
                "VoiceInput.java","PanelInput.java","Macro.java","PasteShortcut.java","TrackpadInput.java","DesktopViewport.java"}) arguments.add(source.resolve(name).toString());
        arguments.add("tests/java/OfficeVoiceTest.java");
        arguments.add(source.resolve("../nvstream/input/KeyboardPacket.java").toString());
        for(String name:new String[]{"OfficePicture.java","OfficeRecovery.java","OfficePresentation.java"})
            arguments.add(source.resolve(name).toString());
        arguments.add(source.resolve("DesktopReleaseDialog.java").toString());
        arguments.add(source.resolve("DesktopNotice.java").toString());
        arguments.add(source.resolve("WindowsLoginControls.java").toString());
        arguments.add("tests/java/OfficeReleaseUiTest.java");
        arguments.add("tests/java/OfficeRecoveryUiTest.java");
        arguments.add("tests/java/OfficeUnattendedUiTest.java");
        for(Map.Entry<String,String> entry:sources.entrySet()) {
            Path file=scratch.resolve(entry.getKey());Files.createDirectories(file.getParent());Files.writeString(file,entry.getValue());arguments.add(file.toString());
        }
        try {
            if(ToolProvider.getSystemJavaCompiler().run(null,System.out,System.err,arguments.toArray(String[]::new))!=0)
                throw new AssertionError("real Activity/fake Android compilation failed");
            try(URLClassLoader loader=new URLClassLoader(new java.net.URL[]{classes.toUri().toURL()},ClassLoader.getPlatformClassLoader())) {
                try {
                    loader.loadClass("com.limelight.control.ActivityAssertions").getMethod("run",java.security.cert.X509Certificate.class).invoke(null,OfficePacketReaderTest.fixtureCertificate());
                    loader.loadClass("com.limelight.control.OfficeVoiceTest").getMethod("run").invoke(null);
                    loader.loadClass("com.limelight.control.OfficeReleaseUiTest").getMethod("run",java.security.cert.X509Certificate.class).invoke(null,OfficePacketReaderTest.fixtureCertificate());
                    loader.loadClass("com.limelight.control.OfficeRecoveryUiTest").getMethod("run",java.security.cert.X509Certificate.class).invoke(null,OfficePacketReaderTest.fixtureCertificate());
                    loader.loadClass("com.limelight.control.OfficeUnattendedUiTest").getMethod("run",java.security.cert.X509Certificate.class).invoke(null,OfficePacketReaderTest.fixtureCertificate());
                }
                catch(java.lang.reflect.InvocationTargetException e){if(e.getCause() instanceof Error)throw (Error)e.getCause();throw new RuntimeException(e.getCause());}
            }
        } finally {
            try(var paths=Files.walk(scratch)) {
                for(Path path:paths.sorted(java.util.Comparator.reverseOrder()).toList()) {
                    if(!path.toAbsolutePath().normalize().startsWith(scratch.toAbsolutePath().normalize()))throw new AssertionError("scratch cleanup escaped root");
                    Files.deleteIfExists(path);
                }
            }
        }
        System.out.println("OfficeActivityLifecycleTest passed: actual-render ACKs, H cancellation, PNG recovery, modes, hover, input gating and cleanup");
    }
}
