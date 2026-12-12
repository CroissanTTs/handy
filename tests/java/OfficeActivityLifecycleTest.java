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
        sources.put("android/content/Context.java","package android.content;public class Context {public static final int MODE_PRIVATE=0;public static final String SENSOR_SERVICE=\"sensor\";public Object getSystemService(String n){return android.hardware.SensorManager.instance;}public SharedPreferences getSharedPreferences(String n,int m){return new SharedPreferences();}public android.content.res.Resources getResources(){return new android.content.res.Resources();}public Context getApplicationContext(){return this;}}");
        sources.put("android/content/SharedPreferences.java","package android.content;public class SharedPreferences {public String getString(String k,String d){return d;}public int getInt(String k,int d){return d;}public Editor edit(){return new Editor();}public static class Editor {public Editor putString(String k,String v){return this;}public Editor putInt(String k,int v){return this;}public void apply(){}}}");
        sources.put("android/content/Intent.java","package android.content;public class Intent {public boolean getBooleanExtra(String k,boolean d){return d;}public String getStringExtra(String s){return null;}public byte[] getByteArrayExtra(String s){return null;}}");
        sources.put("android/content/DialogInterface.java","package android.content;public interface DialogInterface {void dismiss();interface OnClickListener{void onClick(DialogInterface d,int n);}interface OnCancelListener{void onCancel(DialogInterface d);}}");
        sources.put("android/content/res/Resources.java","package android.content.res;public class Resources {public static android.util.DisplayMetrics metrics=new android.util.DisplayMetrics();public android.util.DisplayMetrics getDisplayMetrics(){return metrics;}public Configuration getConfiguration(){return new Configuration();}}");
        sources.put("android/content/res/Configuration.java","package android.content.res;public class Configuration {public static final int ORIENTATION_LANDSCAPE=2;public int orientation=2;}");
        sources.put("android/content/pm/ActivityInfo.java","package android.content.pm;public class ActivityInfo {public static final int SCREEN_ORIENTATION_PORTRAIT=1,SCREEN_ORIENTATION_LANDSCAPE=0;}");
        sources.put("android/util/DisplayMetrics.java","package android.util;public class DisplayMetrics {public float density=1;public int widthPixels=800,heightPixels=400;}");
        sources.put("android/graphics/Color.java","package android.graphics;public class Color {public static final int BLACK=0xff000000;}");
        sources.put("android/os/Bundle.java","package android.os;public class Bundle {}");
        sources.put("android/os/Looper.java","package android.os;public class Looper {public static Looper getMainLooper(){return new Looper();}}");
        sources.put("android/os/SystemClock.java","package android.os;public class SystemClock {public static long now=1000;public static long uptimeMillis(){return now;}}");
        sources.put("android/os/Handler.java","""
            package android.os;
            public class Handler {
                static final java.util.ArrayList<Entry> queue=new java.util.ArrayList<>();
                record Entry(Runnable run,Object token){}
                public Handler(Looper l){}
                public boolean postAtTime(Runnable r,Object token,long time){synchronized(queue){queue.add(new Entry(r,token));}return true;}
                public void removeCallbacksAndMessages(Object token){synchronized(queue){queue.removeIf(e->token==null||e.token==token);}}
                public static void drain(){while(true){Entry e;synchronized(queue){if(queue.isEmpty())return;e=queue.remove(0);}e.run.run();}}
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
                public void setVisibility(int v){visibility=v;}public int getVisibility(){return visibility;}
                public void setBackgroundColor(int c){}public void setPadding(int a,int b,int c,int d){}
                public void setOnClickListener(OnClickListener c){click=c;}public void setEnabled(boolean v){enabled=v;}
                public void setOnTouchListener(OnTouchListener t){}
                public Object getLayoutParams(){return layout;}public void setLayoutParams(Object l){layout=l;}public View getParent(){return parent;}
            }
            """);
        sources.put("android/view/ViewGroup.java","package android.view;public class ViewGroup extends View {public ViewGroup(android.content.Context c){super(c);}public void addView(View v){v.parent=this;}public void addView(View v,Object p){v.parent=this;v.layout=p;}public void removeAllViews(){}public static class LayoutParams {public int width,height;public LayoutParams(int w,int h){width=w;height=h;}}}");
        sources.put("android/view/Gravity.java","package android.view;public class Gravity {public static final int TOP=1,START=2;}");
        sources.put("android/view/WindowManager.java","package android.view;public class WindowManager {public Display getDefaultDisplay(){return new Display();}public static class Display{public int getRotation(){return 0;}}public static class LayoutParams {public static final int FLAG_KEEP_SCREEN_ON=1;}}");
        sources.put("android/view/Window.java","package android.view;public class Window {public void addFlags(int f){}public void clearFlags(int f){}}");
        sources.put("android/widget/FrameLayout.java","package android.widget;public class FrameLayout extends android.view.ViewGroup {public FrameLayout(android.content.Context c){super(c);}public static class LayoutParams extends android.view.ViewGroup.LayoutParams {public int topMargin;public LayoutParams(int w,int h){super(w,h);}public LayoutParams(int w,int h,int g){super(w,h);}}}");
        sources.put("android/widget/LinearLayout.java","package android.widget;public class LinearLayout extends android.view.ViewGroup {public LinearLayout(android.content.Context c){super(c);}}");
        sources.put("android/widget/HorizontalScrollView.java","package android.widget;public class HorizontalScrollView extends FrameLayout {public HorizontalScrollView(android.content.Context c){super(c);}public void setHorizontalScrollBarEnabled(boolean v){}}");
        sources.put("android/widget/Button.java","package android.widget;public class Button extends android.view.View {public String text;public Button(android.content.Context c){super(c);}public void setText(String s){text=s;}public void setTextSize(int s){}public void setMinWidth(int w){}public void setMinimumWidth(int w){}public void setAllCaps(boolean b){}}");
        sources.put("android/app/Activity.java","""
            package android.app;
            public class Activity extends android.content.Context {
                public void onCreate(android.os.Bundle b){}protected void onResume(){}protected void onPause(){}protected void onDestroy(){}
                public void onWindowFocusChanged(boolean b){}public void onConfigurationChanged(android.content.res.Configuration c){}
                public android.view.WindowManager getWindowManager(){return new android.view.WindowManager();}public android.view.Window getWindow(){return new android.view.Window();}public android.content.Intent getIntent(){return new android.content.Intent();}
                public void setContentView(android.view.View v){}public void finish(){}public boolean isFinishing(){return false;}public boolean isDestroyed(){return false;}public void setRequestedOrientation(int n){}
            }
            """);
        sources.put("android/app/AlertDialog.java","""
            package android.app;
            public class AlertDialog implements android.content.DialogInterface {
                public void show(){}public void dismiss(){}
                public static class Builder {
                    public Builder(Activity a){}public Builder setTitle(String t){return this;}public Builder setMessage(String t){return this;}
                    public Builder setPositiveButton(String t,android.content.DialogInterface.OnClickListener l){return this;}
                    public Builder setNegativeButton(String t,android.content.DialogInterface.OnClickListener l){return this;}
                    public Builder setSingleChoiceItems(String[] t,int n,android.content.DialogInterface.OnClickListener l){return this;}
                    public Builder setOnCancelListener(android.content.DialogInterface.OnCancelListener l){return this;}
                    public AlertDialog create(){return new AlertDialog();}public AlertDialog show(){return create();}
                }
            }
            """);
        sources.put("com/limelight/control/ClientDiagnostics.java","package com.limelight.control;public class ClientDiagnostics {public static final java.util.List<Object[]> records=new java.util.ArrayList<>();public static ClientDiagnostics get(android.content.Context c){return new ClientDiagnostics();}public void record(Object...a){records.add(a);}public void flush(Object...a){}}");
        sources.put("com/limelight/utils/UiHelper.java","package com.limelight.utils;public class UiHelper {public static void applyControlInsets(android.view.View v){}}");
        sources.put("com/limelight/control/OfficeConnection.java","""
            package com.limelight.control;
            public class OfficeConnection implements RemoteInput {
                public interface Listener {
                    void onReady(int w,int h);void onFrame(OfficeFrame f);void onVideo(OfficeVideoFrame f);
                    default void onSecuring(){}
                    void onState(int w,int h,boolean d,boolean a,String r);void onCapabilities(boolean v);
                    void onError(String s,int c,String m);void onClosed();default void onStatus(OfficeStatus s){}
                }
                public boolean version2=true,closed,controllerOnly;public String strategy;public int rateKbps;public int videoErrors;
                public final java.util.List<Long> acks=new java.util.ArrayList<>();
                public final java.util.List<String> configs=new java.util.ArrayList<>(),inputs=new java.util.ArrayList<>();
                public OfficeConnection(android.content.Context c,String h,java.security.cert.X509Certificate p,Listener l){}
                public void setControllerOnly(boolean v){controllerOnly=v;}public void configurePolicy(String s,int r){strategy=s;rateKbps=r;}public boolean isVersion3(){return true;}public void start(){}public void close(){closed=true;}public boolean isVersion2(){return version2;}
                public void configureDesktop(int w,int h,boolean d,boolean a,boolean v){configs.add(w+","+h+","+d+","+a+","+v);}
                public void acknowledgeFrame(long s){acks.add(s);}public void reportVideoError(){videoErrors++;}
                public void sendMouseAbsolute(int x,int y){inputs.add("absolute:"+x+","+y);}public void sendMouseMove(short x,short y){inputs.add("relative");}
                public void sendMouseButtonDown(byte b){inputs.add("down:"+b);}public void sendMouseButtonUp(byte b){inputs.add("up:"+b);}
                public void sendMouseScroll(byte n){}public void sendMouseHighResScroll(short n){inputs.add("scroll");}public void sendMouseHighResHScroll(short n){}
                public void sendKeyboardInput(short k,byte d,byte m,byte f){inputs.add("key");}public void sendUtf8Text(String t){inputs.add("text");}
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
                public long sequence;public int width=800,height=400,cursorX=10,cursorY=20;public boolean cursorVisible=true,reset,last=true,jpeg,first=true;
                public final java.util.List<Object> patches=new java.util.ArrayList<>();
                public OfficeFrame(long s,boolean reset,boolean pixels){sequence=s;this.reset=reset;if(pixels)patches.add(new Object());}
            }
            """);
        sources.put("com/limelight/control/OfficeVideoFrame.java","package com.limelight.control;public class OfficeVideoFrame {public long sequence;public int width=800,height=400,cursorX=10,cursorY=20;public boolean cursorVisible=true,reset=true;public OfficeVideoFrame(long s){sequence=s;}}");
        sources.put("com/limelight/control/OfficeDesktopView.java","""
            package com.limelight.control;
            public class OfficeDesktopView extends android.view.View {
                public boolean content=true;public final java.util.List<Runnable> completions=new java.util.ArrayList<>();
                public OfficeDesktopView(android.content.Context c){super(c);}public void fitToScreen(){}
                public void setContentVisible(boolean v){content=v;}void apply(Batch b)throws java.io.IOException{}
                void afterDraw(Runnable r){completions.add(r);}void cancelDraw(){completions.clear();}public void paint(){if(content&&visibility==VISIBLE){var ready=new java.util.ArrayList<>(completions);completions.clear();for(Runnable r:ready)r.run();}}
                public void close(){cancelDraw();}
                static class Decoder {Batch decode(OfficeFrame f)throws java.io.IOException{return new Batch(f);}void acceptVideo(long s,int w,int h,boolean r)throws java.io.IOException{}void close(){}}
                static class Batch {final OfficeFrame frame;final boolean first;Batch(OfficeFrame f){frame=f;first=f.first;}void close(){}}
            }
            """);
        sources.put("com/limelight/control/OfficeVideoSurface.java","""
            package com.limelight.control;
            public class OfficeVideoSurface extends android.view.View {
                public interface Callback{void onRendered(long s);void onFailure();default void onCancelled(){}}
                public Callback callback;public long sequence;public boolean closed;
                public OfficeVideoSurface(android.content.Context c){super(c);}public void fit(int w,int h){}
                public void submit(OfficeVideoFrame f,Callback c){callback=c;sequence=f.sequence;}
                public void render(){Callback c=callback;callback=null;if(c!=null)c.onRendered(sequence);}
                public void pause(){Callback c=callback;callback=null;if(c!=null)c.onCancelled();}
                public void close(){closed=true;pause();}
            }
            """);
        sources.put("com/limelight/control/OfficeCursorOverlay.java","package com.limelight.control;public class OfficeCursorOverlay extends android.view.View {public int x,y;public boolean shown=true,active,video,edgeMarker;public OfficeCursorOverlay(android.content.Context c,OfficeDesktopView d){super(c);}public void setPosition(int x,int y){this.x=x;this.y=y;}public void setDesktop(int w,int h){}public void setShown(boolean v){shown=v;}public boolean isShownLocally(){return shown;}public void setActive(boolean v){active=v;}public void setVideo(boolean v){video=v;}public void setEdgeMarker(boolean v){edgeMarker=v;}public void close(){active=false;}}");
        sources.put("com/limelight/control/SessionOverlay.java","package com.limelight.control;public class SessionOverlay {public boolean ready,controlOnly,padHidden,gesture,statsVisible=true;public boolean isGestureActive(){return gesture;}public void setTransportInfo(String v){transport=v;}public String transport;public String info;public final RemoteInput input;public SessionOverlay(android.app.Activity a,android.widget.FrameLayout p,RemoteInput i,Runnable r){input=i;}public void setInfo(String s){info=s;}public void setStatsOffset(int p){}public void setStatsVisible(boolean v){statsVisible=v;}public boolean areStatsVisible(){return statsVisible;}public void setEditing(boolean v){}public void beginSession(){}public void setReady(boolean v){ready=v;}public void cancelInput(){}public void setControlOnly(boolean v){controlOnly=v;}public void setPadHidden(boolean v){padHidden=v;}public void refreshLayout(){}public void close(){}}");
        sources.put("com/limelight/control/ControlPanel.java","package com.limelight.control;public class ControlPanel {public interface EditorListener{void changed(boolean v);}public boolean ready;public int textOpens;public ControlPanel(android.app.Activity a,android.widget.FrameLayout p,RemoteInput i,EditorListener l){}public void setReady(boolean v){ready=v;}public void cancel(){}public void refreshLayout(){}public void showTextInput(){if(ready)textOpens++;}public void close(){}}");
        sources.put("com/limelight/control/ConnectionScreen.java","""
            package com.limelight.control;
            public class ConnectionScreen extends android.widget.FrameLayout {
                public static final int BACKGROUND=0,ACCENT=1,MUTED=2,SURFACE=3,BORDER=4,TEXT=5;
                public static void styleAction(android.widget.Button button,boolean primary){}
                public String phase,stage; public Integer code; public boolean retryEnabled;
                public final Runnable retry,back;
                public ConnectionScreen(android.app.Activity a,String name,String mode,Runnable retry,Runnable back){super(a);this.retry=retry;this.back=back;}
                public void begin(){phase="connect";stage=null;code=null;retryEnabled=false;setVisibility(VISIBLE);}
                public void progress(String title,String message){phase=title;}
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
        sources.put("com/limelight/control/ActivityAssertions.java","""
            package com.limelight.control;
            import java.lang.reflect.*;
            import android.os.Handler;
            import android.view.View;
            public class ActivityAssertions {
                static void check(boolean v,String m){if(!v)throw new AssertionError(m);}
                static Object get(Object o,String n)throws Exception{Field f=o.getClass().getDeclaredField(n);f.setAccessible(true);return f.get(o);}
                static void set(Object o,String n,Object v)throws Exception{Field f=o.getClass().getDeclaredField(n);f.setAccessible(true);f.set(o,v);}
                static void call(Object o,String n)throws Exception{Method m=o.getClass().getDeclaredMethod(n);m.setAccessible(true);m.invoke(o);}
                static void purpose(OfficeActivity a,String name)throws Exception{
                    Class<?> p=Class.forName("com.limelight.control.OfficeActivity$Purpose");
                    Method m=OfficeActivity.class.getDeclaredMethod("changePurpose",p);m.setAccessible(true);
                    m.invoke(a,java.lang.Enum.valueOf((Class)p,name));
                }
                static void reader(Runnable r)throws Exception{Thread t=new Thread(r,"fake-reader");t.setDaemon(true);t.start();t.join(1000);check(!t.isAlive(),"media reader stuck on rendering permit");}
                public static void run()throws Exception{
                    android.content.res.Resources.metrics.widthPixels=1080;android.content.res.Resources.metrics.heightPixels=2400;
                    OfficeActivity a=new OfficeActivity();set(a,"root",new android.widget.FrameLayout(a));
                    Class<?> type=Class.forName("com.limelight.control.OfficeActivity$Session");
                    Constructor<?> ctor=type.getDeclaredConstructors()[0];ctor.setAccessible(true);
                    Object s=ctor.newInstance(a,"fake",null);set(a,"session",s);
                    Method build=OfficeActivity.class.getDeclaredMethod("buildSessionUi",type);build.setAccessible(true);build.invoke(a,s);
                    OfficeConnection.Listener events=(OfficeConnection.Listener)s;
                    OfficeConnection c=(OfficeConnection)get(s,"connection");
                    check(c.configs.get(0).startsWith("1920,1080,true,true,"),"portrait phone must request landscape 1920x1080 instead of viewport pixels");
                    OfficeDesktopView png=(OfficeDesktopView)get(a,"desktop");OfficeVideoSurface h=(OfficeVideoSurface)get(a,"video");
                    SessionOverlay overlay=(SessionOverlay)get(a,"overlay");ControlPanel panel=(ControlPanel)get(a,"panel");
                    ConnectionScreen loading=(ConnectionScreen)get(a,"connectionScreen");
                    View chrome=(View)get(a,"chrome");
                    check(loading.getVisibility()==View.VISIBLE&&chrome.getVisibility()!=View.VISIBLE,"connection page is the only active screen at startup");
                    check(c.strategy.equals("office")&&c.rateKbps==1024,"explicit office policy and 1024kbps default stored before connect");
                    events.onCapabilities(true);android.os.SystemClock.now=1010;events.onReady(800,400);Handler.drain();
                    check(overlay.info.contains("准备")&&!overlay.info.contains("接收"),"ready must say the host is preparing display mode before state");
                    android.os.SystemClock.now=1030;events.onState(800,400,true,true,"adapted");Handler.drain();
                    check(overlay.info.contains("正在接收首屏预览"),"state must describe receiving first preview while pixels are absent");
                    check(!panel.ready,"state display=true must still wait for painted pixels");
                    android.os.SystemClock.now=1060;reader(()->events.onFrame(new OfficeFrame(1,true,true)));Handler.drain();
                    check(c.acks.isEmpty()&&!panel.ready,"PNG ACK and inputs must wait for onDraw");
                    check(chrome.getVisibility()!=View.VISIBLE,"decoding the first frame must not show the control screen yet");
                    android.os.SystemClock.now=1120;png.paint();check(c.acks.equals(java.util.List.of(1L))&&panel.ready,"painted PNG must ACK and enable controls");
                    check(loading.getVisibility()==View.GONE&&chrome.getVisibility()==View.VISIBLE,"painted first frame opens the desktop controls");
                    Object[] started=ClientDiagnostics.records.stream().filter(r->"started".equals(r[3])).findFirst().orElseThrow();
                    check(started[6].toString().contains("ready_ms=10; state_ms=30; first_packet_ms=60; first_draw_ms=120"),"started message must retain deterministic monotonic startup timings outside truncated profile");
                    overlay.input.sendMouseMove((short)8,(short)2);check(c.inputs.isEmpty(),"local motion must not send OS motion before click");
                    overlay.input.sendMouseButtonDown((byte)1);overlay.input.sendMouseButtonUp((byte)1);
                    check(c.inputs.get(0).startsWith("absolute:")&&c.inputs.get(1).equals("down:1"),"click must be positioned before down");
                    reader(()->events.onVideo(new OfficeVideoFrame(2)));Handler.drain();
                    check(png.visibility==View.VISIBLE&&c.acks.size()==1,"first H must keep PNG until actual render");
                    h.render();check(png.visibility==View.INVISIBLE&&c.acks.get(1)==2L,"rendered H must reveal video and ACK");
                    reader(()->events.onFrame(new OfficeFrame(3,false,false)));Handler.drain();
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
                    h.render();events.onState(800,400,false,false,"disabled");Handler.drain();
                    check(panel.ready&&overlay.controlOnly&&((LocalPointer)get(a,"pointer")).isHover(),"pure mouse state must enable large pad and physical hover without frames");
                    int configs=c.configs.size();purpose(a,"TEXT");
                    check(c.configs.size()==configs&&panel.ready&&panel.textOpens==1&&overlay.padHidden,"same-config pure text must open locally without awaiting duplicate state");
                    purpose(a,"DISPLAY");check(!panel.ready&&!((LocalPointer)get(a,"pointer")).isHover(),"return to display restores prior hover and gates input");
                    events.onState(800,400,true,true,"adapted");Handler.drain();
                    reader(()->events.onFrame(new OfficeFrame(8,true,true)));Handler.drain();png.paint();
                    int rotationConfigs=c.configs.size();
                    android.content.res.Resources.metrics.widthPixels=2400;android.content.res.Resources.metrics.heightPixels=1080;
                    a.onConfigurationChanged(new android.content.res.Configuration());
                    check(c.configs.size()==rotationConfigs&&panel.ready&&!((Boolean)get(s,"awaitingState")),"phone rotation changes local layout only, keeping 1920x1080 and ready input");
                    android.content.res.Resources.metrics.widthPixels=1080;android.content.res.Resources.metrics.heightPixels=2400;
                    a.onConfigurationChanged(new android.content.res.Configuration());
                    check(c.configs.size()==rotationConfigs&&panel.ready,"rotating back must not resize/rotate PC or reset the stream");
                    reader(()->events.onVideo(new OfficeVideoFrame(9)));Handler.drain();
                    OfficeVideoSurface.Callback failed=h.callback;h.callback=null;failed.onFailure();failed.onFailure();Handler.drain();
                    check(c.videoErrors==1&&!c.acks.contains(9L),"decoder failure reports once and never ACKs unrendered H");
                    events.onState(800,400,true,true,"adapted");Handler.drain();
                    reader(()->events.onFrame(new OfficeFrame(10,true,true)));Handler.drain();png.paint();
                    check(panel.ready&&c.acks.contains(10L),"video failure must recover on the same connection");
                    LocalPointer lp=(LocalPointer)get(a,"pointer");
                    OfficeFrame remote=new OfficeFrame(11,false,false);remote.cursorX=75;remote.cursorY=85;
                    final OfficeFrame firstRemote=remote;reader(()->events.onFrame(firstRemote));Handler.drain();png.paint();
                    check(lp.getX()!=75,"cursor frame preceding ownership status must preserve local intent");
                    events.onStatus(new OfficeStatus());Handler.drain();
                    check(lp.getX()==75&&lp.getY()==85,"status after an isolated cursor frame must adopt cached remote cursor");
                    check(overlay.transport.contains("png")&&overlay.transport.contains("1024")&&overlay.transport.contains("2 台")&&overlay.transport.contains("请求"),"traffic card must expose actual transport, peers and requested dimensions");
                    check(overlay.transport.contains("视频编码失败")&&overlay.transport.contains("平均")&&overlay.transport.contains("兼容显示模式"),"card must explain fallback and display outcome in Chinese and label average FPS");
                    overlay.gesture=true;remote=new OfficeFrame(12,false,false);remote.cursorX=95;final OfficeFrame heldRemote=remote;
                    reader(()->events.onFrame(heldRemote));Handler.drain();png.paint();
                    OfficeStatus localStatus=new OfficeStatus();localStatus.remoteCursor=false;events.onStatus(localStatus);events.onStatus(new OfficeStatus());Handler.drain();
                    check(lp.getX()==75,"late ownership status must not overwrite an active local gesture");overlay.gesture=false;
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
                    OfficeActivity viewer=new OfficeActivity();set(viewer,"root",new android.widget.FrameLayout(viewer));set(viewer,"displayOnly",true);
                    Object viewing=ctor.newInstance(viewer,"fake",null);set(viewer,"session",viewing);build.invoke(viewer,viewing);
                    OfficeConnection.Listener viewEvents=(OfficeConnection.Listener)viewing;
                    OfficeConnection viewConnection=(OfficeConnection)get(viewing,"connection");
                    OfficeDesktopView viewPng=(OfficeDesktopView)get(viewer,"desktop");
                    OfficeCursorOverlay viewCursor=(OfficeCursorOverlay)get(viewer,"cursor");
                    SessionOverlay viewOverlay=(SessionOverlay)get(viewer,"overlay");
                    check(viewConnection.configs.equals(java.util.List.of("1920,1080,true,false,true"))&&!viewConnection.controllerOnly,"view-only starts with display role and no host mode change");
                    check(get(viewer,"panel")==null&&viewOverlay.padHidden,"view-only has no mouse or keyboard UI");
                    viewEvents.onCapabilities(true);viewEvents.onReady(800,400);viewEvents.onState(800,400,true,false,"disabled");Handler.drain();
                    OfficeFrame upper=new OfficeFrame(70,true,true);upper.cursorX=0;upper.cursorY=0;
                    reader(()->viewEvents.onFrame(upper));Handler.drain();viewPng.paint();
                    check(viewCursor.active&&viewCursor.edgeMarker&&viewCursor.shown&&viewCursor.x==0&&viewCursor.y==0,"viewer shows the top-left cursor on the first frame");
                    check(viewConnection.acks.equals(java.util.List.of(70L))&&!viewOverlay.ready&&!viewOverlay.statsVisible,"first painted frame is acknowledged and leaves the calibration corners clear");
                    OfficeFrame lower=new OfficeFrame(71,false,false);lower.cursorX=799;lower.cursorY=399;
                    reader(()->viewEvents.onFrame(lower));Handler.drain();viewPng.paint();
                    check(viewCursor.x==799&&viewCursor.y==399,"viewer follows cursor frames with no prior driver status");
                    OfficeFrame hidden=new OfficeFrame(72,false,false);hidden.cursorVisible=false;
                    reader(()->viewEvents.onFrame(hidden));Handler.drain();viewPng.paint();
                    check(!viewCursor.shown,"viewer respects the host cursor visibility");
                    viewConnection.version2=false;
                    viewOverlay.input.sendMouseMove((short)4,(short)5);viewOverlay.input.sendMouseButtonDown((byte)1);
                    viewOverlay.input.sendMouseHighResScroll((short)120);viewOverlay.input.sendKeyboardInput((short)8,(byte)0,(byte)0,(byte)0);viewOverlay.input.sendUtf8Text("test");
                    check(viewConnection.inputs.isEmpty(),"view-only cannot emit input even via legacy fallback");
                    viewer.onConfigurationChanged(new android.content.res.Configuration());
                    check(viewConnection.configs.size()==1,"rotating viewer must preserve host dimensions");
                    viewer.onPause();
                    Method weight=OfficeActivity.class.getDeclaredMethod("renderWeight",boolean.class,int.class,int.class,long.class);weight.setAccessible(true);
                    check((Integer)weight.invoke(null,false,1920,1080,128L*1024*1024)==1,"1080p PNG on sufficient heap uses one permit");
                    check((Integer)weight.invoke(null,false,1920,1080,127L*1024*1024)==2,"small heap keeps PNG exclusive");
                    check((Integer)weight.invoke(null,false,2560,1440,256L*1024*1024)==2,"large PNG stays exclusive");
                    check((Integer)weight.invoke(null,true,800,400,256L*1024*1024)==2,"JPEG stays exclusive");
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
                            Handler.drain();pd.paint();check(pc.acks.equals(java.util.List.of(101L,102L,103L)),"third PNG needs its own actual paint");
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
                    OfficeConnection.Listener ce=(OfficeConnection.Listener)cs;ce.onReady(800,400);ce.onState(800,400,false,false,"disabled");Handler.drain();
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
                }
            }
            """);
        ArrayList<String> arguments=new ArrayList<>();
        arguments.addAll(java.util.List.of("-encoding","UTF-8","-d",classes.toString()));
        Path source=Path.of("android/app/src/main/java/com/limelight/control");
        for(String name:new String[]{"OfficeActivity.java","LocalPointer.java","RemoteInput.java","TiltPointer.java","TiltSensor.java"}) arguments.add(source.resolve(name).toString());
        for(Map.Entry<String,String> entry:sources.entrySet()) {
            Path file=scratch.resolve(entry.getKey());Files.createDirectories(file.getParent());Files.writeString(file,entry.getValue());arguments.add(file.toString());
        }
        try {
            if(ToolProvider.getSystemJavaCompiler().run(null,System.out,System.err,arguments.toArray(String[]::new))!=0)
                throw new AssertionError("real Activity/fake Android compilation failed");
            try(URLClassLoader loader=new URLClassLoader(new java.net.URL[]{classes.toUri().toURL()},ClassLoader.getPlatformClassLoader())) {
                try {loader.loadClass("com.limelight.control.ActivityAssertions").getMethod("run").invoke(null);}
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
