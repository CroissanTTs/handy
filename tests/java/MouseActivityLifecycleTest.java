import java.nio.file.*;
import java.net.URLClassLoader;
import java.util.*;
import javax.tools.ToolProvider;

/** Actual mouse Activity, inert connection/widgets/sensor producer; no OS or sockets. */
public final class MouseActivityLifecycleTest {
    public static void main(String[] args) throws Exception {
        Path scratch=Files.createTempDirectory("mouse-activity-jvm-");
        Path classes=Files.createDirectory(scratch.resolve("classes"));
        Map<String,String> sources=OfficeActivityLifecycleTest.baseSources();
        sources.put("com/limelight/control/DragBadge.java","""
            package com.limelight.control;
            final class DragBadge {
                static final java.util.List<Boolean> transitions = new java.util.ArrayList<>();
                static Runnable loseFocus;
                DragBadge(android.view.View source,Runnable cancel) { loseFocus = cancel; }
                void setDragging(boolean dragging) { transitions.add(dragging); }
            }
            """);
        sources.put("com/limelight/ui/HandyUi.java","""
            package com.limelight.ui;
            public final class HandyUi {
                public final int base=0,accent=1,muted=2,panel=3,ink=4,border=5,blue=6,tint=7,faint=8,well=9,
                    accentLine=10,control=11,green=12;
                public void dots(android.view.View view,int fill,int radius,int stroke){}
                public void systemBars(android.app.Activity page){}
                public static HandyUi of(android.content.Context c){return new HandyUi();}
            }
            """);
        sources.put("android/os/SystemClock.java","package android.os;public class SystemClock {public static long now=1000;public static long uptimeMillis(){return now;}public static long elapsedRealtime(){return now;}}");
        sources.put("android/content/SharedPreferences.java","""
            package android.content;
            public class SharedPreferences {
              private static final java.util.Map<String,Integer> values=new java.util.HashMap<>();
              public int getInt(String k,int d){return values.getOrDefault(k,d);}
              public Editor edit(){return new Editor();}
              public static class Editor {public Editor putInt(String k,int v){values.put(k,v);return this;}public void apply(){}}
            }
            """);
        sources.put("android/widget/SeekBar.java","""
            package android.widget;
            public class SeekBar extends android.view.View {
              public int max,progress; public OnSeekBarChangeListener listener;
              public SeekBar(android.content.Context c){super(c);}
              public interface OnSeekBarChangeListener {
                void onProgressChanged(SeekBar bar,int value,boolean fromUser);
                void onStartTrackingTouch(SeekBar bar);
                void onStopTrackingTouch(SeekBar bar);
              }
              public void setOnSeekBarChangeListener(OnSeekBarChangeListener l){listener=l;}
              public void setMax(int n){max=n;}public void setProgress(int n){progress=n;}
              public void setProgressTintList(android.content.res.ColorStateList c){}
              public void setThumbTintList(android.content.res.ColorStateList c){}
            }
            """);
        sources.put("android/R.java","package android;public class R{public static class attr{public static final int state_enabled=1;}}");
        sources.put("android/content/res/ColorStateList.java","package android.content.res;public class ColorStateList{public ColorStateList(int[][] states,int[] colors){}}");
        sources.put("android/os/Handler.java",sources.get("android/os/Handler.java").replace("public Handler(Looper l){}","public Handler(Looper l){}public boolean post(Runnable r){return postAtTime(r,null,0);}"));
        sources.put("android/os/Handler.java",sources.get("android/os/Handler.java").replace("public Handler(Looper l){}","public Handler(Looper l){}public void postDelayed(Runnable r,long delay){}public void removeCallbacks(Runnable r){}"));
        sources.put("android/graphics/Color.java","package android.graphics;public class Color {public static final int WHITE=-1,CYAN=-2,BLACK=-3,LTGRAY=-4;public static int rgb(int r,int g,int b){return 0;}}");
        sources.put("android/graphics/Canvas.java","""
            package android.graphics;
            public class Canvas {
                public final java.util.List<String> labels=new java.util.ArrayList<>();
                public int lines,rings,alpha;public float lastX,lastY;
                public void drawRoundRect(float a,float b,float c,float d,float rx,float ry,Paint p){}
                public void drawText(String s,float x,float y,Paint p){labels.add(s);}
                public void drawLine(float x,float y,float a,float b,Paint p){lines++;}
                public void drawCircle(float x,float y,float r,Paint p){
                    if(p.style==Paint.Style.STROKE&&p.width==2){rings++;lastX=x;lastY=y;alpha=p.alpha;}
                }
            }
            """);
        sources.put("android/graphics/Paint.java","""
            package android.graphics;
            public class Paint {
                public enum Style{STROKE,FILL}public enum Align{LEFT,CENTER} public enum Cap{ROUND}
                public Style style;public float width; public int alpha;
                public static final int ANTI_ALIAS_FLAG=1;public Paint(int flags){}
                public void setStyle(Style s){style=s;}public void setStrokeWidth(float w){width=w;}
                public void setColor(int c){}public void setTextSize(float s){}public void setTextAlign(Align a){}public float measureText(String s){return s.length()*13;}
                public void setAlpha(int a){alpha=a;}public void setStrokeCap(Cap c){}
            }
            """);
        sources.put("android/view/MotionEvent.java","""
            package android.view;
            public class MotionEvent {
                public static final int ACTION_DOWN=0,ACTION_UP=1,ACTION_MOVE=2,ACTION_CANCEL=3,ACTION_POINTER_DOWN=5,ACTION_POINTER_UP=6;
                private final int action;private final float[] points;
                public MotionEvent(int action,float... xy){this.action=action;points=xy.length==0?new float[]{200,300}:xy;}
                public int getActionMasked(){return action;}
                public int getPointerId(int index){return index;}
                public int getPointerCount(){return points.length/2;}
                public int getActionIndex(){return getPointerCount()-1;}
                public long getEventTime(){return android.os.SystemClock.uptimeMillis();}
                public float getX(){return getX(0);}public float getY(){return getY(0);}
                public float getX(int index){return points[index*2];}public float getY(int index){return points[index*2+1];}
            }
            """);
        sources.put("android/view/HapticFeedbackConstants.java","package android.view;public class HapticFeedbackConstants {public static final int LONG_PRESS=0;}");
        sources.put("android/view/View.java","""
            package android.view;public class View {
              public android.content.Context getContext(){return new android.content.Context();}
              public static final int VISIBLE=0,INVISIBLE=4,GONE=8;public interface OnClickListener{void onClick(View v);}public interface OnTouchListener{boolean onTouch(View v,MotionEvent e);}
              public View parent;public Object layout;public int visibility;public OnClickListener click;public OnTouchListener touch;
              public View(android.content.Context c){}public void setVisibility(int v){visibility=v;}public int getVisibility(){return visibility;}
              public void setBackgroundColor(int c){}public void setPadding(int a,int b,int c,int d){}public void setOnClickListener(OnClickListener l){click=l;}public void setOnTouchListener(OnTouchListener l){touch=l;}
              public boolean enabled=true,pressed,selected;public void setPressed(boolean b){pressed=b;}public void setEnabled(boolean b){enabled=b;}public void setSelected(boolean b){selected=b;}public Object getLayoutParams(){return layout;}public void setLayoutParams(Object v){layout=v;}public View getParent(){return parent;}
              public boolean performClick(){if(click!=null)click.onClick(this);return true;}
              public Runnable timer; public int frames,haptics;public long delay;
              public boolean performHapticFeedback(int effect) {
                if(effect!=HapticFeedbackConstants.LONG_PRESS)throw new AssertionError("Respect system long press feedback");
                haptics++;return false;
              }
              public void requestUnbufferedDispatch(MotionEvent e){}
              public void postInvalidateOnAnimation(){frames++;}
              public boolean postDelayed(Runnable r,long ms){timer=r;delay=ms;return true;}
              public boolean removeCallbacks(Runnable r){if(timer==r)timer=null;return true;}
              public boolean onTouchEvent(MotionEvent e){return false;}protected void onDraw(android.graphics.Canvas c){}protected void onDetachedFromWindow(){}
              public int getWidth(){return 400;}public int getHeight(){return 600;}public void invalidate(){}public void setContentDescription(String text){}
              public android.content.res.Resources getResources(){return new android.content.res.Resources();}
            }
            """);
        sources.put("android/view/ViewGroup.java","""
            package android.view;
            public class ViewGroup extends View {
                final java.util.ArrayList<View> children=new java.util.ArrayList<>();
                public ViewGroup(android.content.Context c){super(c);}
                public void addView(View child){
                    if(child.parent!=null)throw new AssertionError("view attached to two parents");
                    children.add(child);child.parent=this;
                }
                public void addView(View child,Object params){addView(child);child.layout=params;}
                public void removeAllViews(){for(View child:children)child.parent=null;children.clear();}
                public static class LayoutParams {public int width,height;public LayoutParams(int w,int h){width=w;height=h;}}
            }
            """);
        sources.put("android/widget/ScrollView.java","""
            package android.widget;
            public class ScrollView extends FrameLayout {
                public ScrollView(android.content.Context c){super(c);}
                public void setFillViewport(boolean b){}public void setScrollbarFadingEnabled(boolean b){}public void scrollTo(int x,int y){}
            }
            """);
        sources.put("android/text/TextUtils.java","package android.text;public final class TextUtils {public enum TruncateAt {MIDDLE}}");
        sources.put("android/view/Gravity.java","package android.view;public class Gravity{public static final int TOP=1,START=2,CENTER_VERTICAL=3;}");
        sources.put("android/widget/TextView.java","package android.widget;public class TextView extends android.view.View{public String text=\"\";public TextView(android.content.Context c){super(c);}public void setText(String t){text=t;}public String getText(){return text;}public void setEllipsize(android.text.TextUtils.TruncateAt mode){}public void setIncludeFontPadding(boolean b){}public void setTextSize(int n){}public void setTextColor(int c){}public void setTextColor(android.content.res.ColorStateList c){}public void setSingleLine(boolean b){}public void setMaxLines(int n){}}");
        sources.put("android/widget/Button.java","package android.widget;public class Button extends TextView{public static final java.util.List<Button> all=new java.util.ArrayList<>();public Button(android.content.Context c){super(c);all.add(this);}public void setAllCaps(boolean b){}public void setMinWidth(int n){}public void setMinimumWidth(int n){}public void setBackgroundTintList(android.content.res.ColorStateList c){}}");
        sources.put("android/widget/Toast.java","package android.widget;public class Toast{public static final int LENGTH_LONG=1;public static Toast makeText(android.content.Context c,String s,int d){return new Toast();}public void show(){}}");
        sources.put("android/widget/LinearLayout.java","package android.widget;public class LinearLayout extends android.view.ViewGroup{public static final int VERTICAL=1,HORIZONTAL=0;public int orientation;public LinearLayout(android.content.Context c){super(c);}public void setOrientation(int n){orientation=n;}public void setGravity(int n){}public static class LayoutParams extends android.view.ViewGroup.LayoutParams{public float weight;public LayoutParams(int w,int h){super(w,h);}public LayoutParams(int w,int h,float p){super(w,h);weight=p;}public void setMargins(int a,int b,int c,int d){}}}");
        sources.put("android/content/pm/ActivityInfo.java","package android.content.pm;public class ActivityInfo{public static final int SCREEN_ORIENTATION_PORTRAIT=1,SCREEN_ORIENTATION_LANDSCAPE=0,SCREEN_ORIENTATION_UNSPECIFIED=-1;}");
        String connection=sources.get("com/limelight/control/OfficeConnection.java")
                .replace("void onCapabilities(boolean v);","default void onCapabilities(boolean v){}")
                .replace("public OfficeConnection(android.content.Context c,String h,java.security.cert.X509Certificate p,Listener l){}","public final Listener listener;public int starts;public OfficeConnection(android.content.Context c,String h,java.security.cert.X509Certificate p,Listener l){listener=l;}")
                .replace("public void start(){}","public void start(){starts++;}")
                .replace("public void sendMouseButtonDown(byte b)","public void sendMouseButtonAtCursor(byte b,boolean down){inputs.add((down?\"press:\":\"release:\")+b);}public void sendMouseButtonDown(byte b)")
                .replace("public void sendMouseAbsolute(int x,int y)","public void sendMouseAbsoluteTarget(int x,int y){inputs.add(\"target:\"+x+\",\"+y);}public void sendMouseAbsolute(int x,int y)");
        sources.put("com/limelight/control/OfficeConnection.java",connection);
        sources.put("com/limelight/control/MouseSensors.java","""
            package com.limelight.control;public class MouseSensors {
              public int gainSteps;public boolean doubleTouch;public final java.util.List<String> events=new java.util.ArrayList<>();
              public void setDeskGainSteps(int gain){gainSteps=gain;}
              public void buttonChanged(int button,boolean held,long now){events.add(button+":"+held);}
              public void doubleClickTouch(boolean held,long now){doubleTouch=held;}
              public final AbsoluteRemotePointer.Sink absolute;public final DeskMotionPointer.Sink relative;public final RemoteCalibration remote;public final Runnable changed;public boolean active,deskCalibrated;public int starts,stops,calibrations,mode;
              public MouseSensors(android.content.Context c,AbsoluteRemotePointer.Sink a,DeskMotionPointer.Sink r,java.util.function.IntSupplier rotation,Runnable changed){absolute=a;relative=r;this.changed=changed;remote=new RemoteCalibration(a);}
              public boolean available=true;
              public boolean start(int n){if(!available){mode=n;active=false;return false;}if(active&&mode==n)return true;active=true;mode=n;starts++;if(n==MouseModeState.REMOTE)remote.start();return true;}public void stop(){active=deskCalibrated=false;stops++;remote.stop();}public boolean deskReady(){return active&&deskCalibrated;}public boolean deskMoving(){return false;}public void calibrate(){calibrations++;if(mode==MouseModeState.REMOTE)remote.restart();changed.run();}
              public boolean confirmCalibration(){boolean b=remote.confirm();changed.run();return b;}public boolean blocksInput(){return mode==MouseModeState.REMOTE&&remote.blocksInput();}public String calibrationButton(){return remote.button();}public void setSensitivity(double n){}public String status(){return mode==MouseModeState.REMOTE?remote.status():active?"待校准":"传感器未启用";}public boolean topLeft(){return false;}public boolean bottomRight(){return false;}
            }
            """);
        sources.put("com/limelight/control/MouseAssertions.java","""
            package com.limelight.control;
            import java.lang.reflect.*;import android.os.Handler;import android.view.MotionEvent;
            public class MouseAssertions {
              static void desktopTouch() {
                var events=new java.util.ArrayList<String>();
                var input=new TrackpadInput(new TrackpadInput.Sink(){
                    public void move(int x,int y){events.add("move");}
                    public void button(int button,boolean down){events.add(button+":"+down);}
                    public void scroll(int v,int h){events.add("scroll");}
                },(x,y,u,v,k)->events.add("pinch:"+k));
                input.setFullScreen(true);input.setReady(true);
                var view=new android.view.View(new android.content.Context());
                view.setOnClickListener(v->events.add("click"));
                var touch=new TrackpadTouch(view,input);
                touch.touch(new MotionEvent(MotionEvent.ACTION_DOWN,100,120),1);
                touch.touch(new MotionEvent(MotionEvent.ACTION_POINTER_DOWN,100,120,200,120),1);
                check(view.timer==null,"a second contact must cancel the long-press timer");
                // The last change in span may only arrive with POINTER_UP.
                touch.touch(new MotionEvent(MotionEvent.ACTION_POINTER_UP,50,150,250,150),1);
                touch.touch(new MotionEvent(MotionEvent.ACTION_MOVE,265,290),1);
                touch.touch(new MotionEvent(MotionEvent.ACTION_UP,295,310),1);
                check(events.equals(java.util.List.of("pinch:2.0")),"pinch release must not generate a mouse or View click");
                events.clear();
                touch.touch(new MotionEvent(MotionEvent.ACTION_DOWN,110,170),1);
                touch.touch(new MotionEvent(MotionEvent.ACTION_POINTER_DOWN,110,170,150,170),1);
                touch.touch(new MotionEvent(MotionEvent.ACTION_POINTER_UP,110,170,150,170),1);
                touch.touch(new MotionEvent(MotionEvent.ACTION_UP,110,170),1);
                check(events.equals(java.util.List.of("3:true","3:false","click")),"the following two-finger tap must still work");
                check(view.haptics==0,"no haptic for pinch or right click");
                events.clear();
                touch.touch(new MotionEvent(MotionEvent.ACTION_DOWN,50,50),1);
                check(view.delay==180&&view.timer!=null,"desktop haptic must use the actual drag threshold");
                Runnable old=view.timer;
                android.os.SystemClock.now+=179;
                touch.touch(new MotionEvent(MotionEvent.ACTION_MOVE,51,50),1);
                check(view.haptics==0&&events.isEmpty(),"no early feedback");
                android.os.SystemClock.now++;
                old.run();
                check(view.haptics==0&&events.isEmpty()&&DragBadge.transitions.isEmpty(),
                        "stationary desktop hold arms the ring only");
                touch.touch(new MotionEvent(MotionEvent.ACTION_MOVE,64,50),1);
                old.run();
                touch.touch(new MotionEvent(MotionEvent.ACTION_UP,64,50),1);
                check(DragBadge.transitions.equals(java.util.List.of(true,false)),"exactly one badge per drag");
                check(view.haptics==1&&events.equals(java.util.List.of("1:true","move","1:false")),
                    "feedback once including devices declining vibration, button ordering preserved");
                events.clear();
                touch.touch(new MotionEvent(MotionEvent.ACTION_DOWN,50,50),1);
                android.os.SystemClock.now+=185;
                touch.touch(new MotionEvent(MotionEvent.ACTION_MOVE,75,50),1);
                check(view.haptics==2,"drag must still signal when UI timer is late");
                touch.touch(new MotionEvent(MotionEvent.ACTION_CANCEL),1);
                touch.touch(new MotionEvent(MotionEvent.ACTION_DOWN,50,50),1);
                android.os.SystemClock.now+=60;
                touch.touch(new MotionEvent(MotionEvent.ACTION_MOVE,75,50),1);
                android.os.SystemClock.now+=320;old.run();
                touch.touch(new MotionEvent(MotionEvent.ACTION_UP,75,50),1);
                check(view.haptics==2,"an ordinary swipe must never vibrate");
                for(int event:new int[]{MotionEvent.ACTION_CANCEL,MotionEvent.ACTION_UP,MotionEvent.ACTION_POINTER_DOWN}) {
                    touch.touch(new MotionEvent(MotionEvent.ACTION_DOWN,50,50),1);
                    touch.touch(event==MotionEvent.ACTION_POINTER_DOWN ?
                            new MotionEvent(event,50,50,170,50):new MotionEvent(event,50,50),1);
                    android.os.SystemClock.now+=300;old.run();
                    touch.cancel();
                    check(view.haptics==2,"released, cancelled or second finger");
                }
                touch.touch(new MotionEvent(MotionEvent.ACTION_DOWN,50,50),1);
                input.setReady(false);android.os.SystemClock.now+=600;old.run();
                check(view.haptics==2,"offline cancellation must silence even a stale timer");
                input.setReady(true);input.setFullScreen(false);
                touch.touch(new MotionEvent(MotionEvent.ACTION_DOWN,50,50),3);
                android.os.SystemClock.now+=600;old.run();
                check(view.haptics==2,"right-button corner is not a long press");
                touch.cancel();events.clear();
                touch.touch(new MotionEvent(MotionEvent.ACTION_DOWN,50,50),1);
                check(view.timer!=null&&view.delay==500,"dedicated pad retains its long press delay");
                android.os.SystemClock.now+=500;view.timer.run();
                touch.touch(new MotionEvent(MotionEvent.ACTION_MOVE,90,50),1);
                touch.touch(new MotionEvent(MotionEvent.ACTION_UP,90,50),1);
                check(view.haptics==3&&events.equals(java.util.List.of("1:true","move","1:false")),
                        "dedicated pad drag haptic is also one-shot");
                check(DragBadge.transitions.equals(java.util.List.of(true,false,true,false,true,false)),
                        "ordinary movement or cancellation left an extra bubble");
                DragBadge.transitions.clear();
                input.setFullScreen(true);
                input.setDirect((x,y)->true);
                touch.touch(new MotionEvent(MotionEvent.ACTION_DOWN,50,50),1);
                touch.touch(new MotionEvent(MotionEvent.ACTION_MOVE,72,50),1);
                touch.touch(new MotionEvent(MotionEvent.ACTION_MOVE,84,50),1);
                check(view.haptics==4&&DragBadge.transitions.equals(java.util.List.of(true)),
                        "direct touch drag should signal immediately and once");
                touch.touch(new MotionEvent(MotionEvent.ACTION_POINTER_DOWN,84,50,160,50),1);
                touch.cancel();
                check(!input.isDragging()&&DragBadge.transitions.equals(java.util.List.of(true,false)),
                        "second contact should dismiss the direct drag");
                input.setFullScreen(false);
                input.toggleDrag();
                DragBadge.loseFocus.run();
                input.toggleDrag();
                input.setReady(false);
                check(view.haptics==6&&!input.isDragging()&&
                        DragBadge.transitions.equals(java.util.List.of(true,false,true,false,true,false)),
                        "focus loss or permission withdrawal left drag latched");
              }
              static android.graphics.Canvas frame(MousePadView pad){
                var canvas=new android.graphics.Canvas();pad.onDraw(canvas);return canvas;
              }
              static void touchFeedback(MousePadView pad,OfficeConnection c){
                var resting=frame(pad);
                check(resting.labels.contains("滑动移动指针")&&resting.labels.contains("右键"),
                    "idle touch surface explains movement and the alternate tap");
                pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_DOWN,355,30));
                pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_UP,355,30));
                check(c.inputs.get(c.inputs.size()-3).equals("down:3")&&c.inputs.get(c.inputs.size()-1).equals("up:3"),
                    "the visible upper right corner sends a single paired right click");
                android.os.SystemClock.now+=200;
                int before=c.inputs.size();
                pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_DOWN,70,80));
                check(frame(pad).rings==1&&pad.timer!=null,"contact draws a ring and arms long press");
                android.os.SystemClock.now+=20;
                pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_MOVE,100,120));
                int moved=c.inputs.size();
                var swipe=frame(pad);
                check(swipe.rings==1&&swipe.lines==1&&swipe.lastX==100&&swipe.lastY==120&&pad.frames>0,"trail follows the finger");
                check(moved>before&&c.inputs.size()==moved,"drawing cannot send extra moves");
                pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_UP,100,120));
                android.os.SystemClock.now+=65;
                var fade=frame(pad);
                check(fade.rings==1&&fade.alpha>0&&fade.alpha<swipe.alpha,"released contact fades");
                android.os.SystemClock.now+=110;
                int frames=pad.frames;
                check(frame(pad).rings==0&&pad.frames==frames&&c.inputs.size()==moved,"idle pad stops redrawing and sends no click");
                pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_DOWN,100,180));
                pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_POINTER_DOWN,100,180,160,190));
                check(pad.timer==null&&c.inputs.size()==moved,"second finger cancels long press without a click");
                pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_MOVE,100,158,160,168));
                var wheel=frame(pad);
                check(wheel.rings==2&&wheel.lines==2&&c.inputs.get(c.inputs.size()-1).equals("scroll"),"each finger has its own trail while scrolling");
                int scrolled=c.inputs.size();
                pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_POINTER_UP,100,158,160,168));
                pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_UP,100,162));
                check(c.inputs.size()==scrolled,"lifting the second finger sends no extra movement");
                pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_DOWN));
                pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_CANCEL));
                check(frame(pad).rings==0&&pad.timer==null,"cancelling immediately clears the overlay and long press");
              }
              static float[] matrix(double yaw,double pitch){double a=Math.toRadians(yaw),b=Math.toRadians(pitch);return new float[]{(float)Math.cos(a),(float)(Math.sin(a)*Math.cos(b)),(float)(-Math.sin(a)*Math.sin(b)),(float)-Math.sin(a),(float)(Math.cos(a)*Math.cos(b)),(float)(-Math.cos(a)*Math.sin(b)),0,(float)Math.sin(b),(float)Math.cos(b)};}
              static void check(boolean b,String why){if(!b)throw new AssertionError(why);}
              static Object get(Object o,String n)throws Exception{Field f=o.getClass().getDeclaredField(n);f.setAccessible(true);return f.get(o);}
              static void set(Object o,String n,Object v)throws Exception{Field f=o.getClass().getDeclaredField(n);f.setAccessible(true);f.set(o,v);}
              static void call(Object o,String n)throws Exception{Method m=o.getClass().getDeclaredMethod(n);m.setAccessible(true);m.invoke(o);}
              static void mode(MouseActivity a,int n)throws Exception{Method m=MouseActivity.class.getDeclaredMethod("selectMode",int.class);m.setAccessible(true);m.invoke(a,n);}
              public static void run()throws Exception{
                desktopTouch();
                MouseActivity a=new MouseActivity();a.onCreate(new android.os.Bundle());set(a,"host","fake");set(a,"certificateError",null);a.onResume();a.onWindowFocusChanged(true);
                OfficeConnection c=(OfficeConnection)get(a,"connection");MouseModeState state=(MouseModeState)get(a,"state");LocalPointer pointer=(LocalPointer)get(a,"pointer");TrackpadInput t=(TrackpadInput)get(a,"trackpad");MouseSensors sensors=(MouseSensors)get(a,"sensors");
                ConnectionScreen loading=(ConnectionScreen)get(a,"connectionScreen");
                android.view.View controls=(android.view.View)get(a,"controls");
                check(controls.getVisibility()!=android.view.View.VISIBLE&&loading.getVisibility()==android.view.View.VISIBLE,"mouse starts on the connection page");
                var modes=(android.widget.Button[])get(a,"modes");
                for(var tab:modes){
                    var size=(android.widget.LinearLayout.LayoutParams)tab.getLayoutParams();
                    check(size.width==0&&size.height==48&&size.weight==1&&tab.getParent()==modes[0].getParent(),"four equal visible mode buttons");
                }
                MousePadView pad=(MousePadView)get(a,"pad");
                var layout=new android.content.res.Configuration();
                layout.orientation=1;a.onConfigurationChanged(layout);
                check(((android.widget.LinearLayout.LayoutParams)pad.getLayoutParams()).height==0,"portrait reserves the remaining height for the pad");
                layout.orientation=2;a.onConfigurationChanged(layout);
                var left=(android.widget.LinearLayout)get(a,"actions");
                var right=(android.widget.LinearLayout)get(a,"controlArea");
                var pane=(android.widget.LinearLayout.LayoutParams)right.getLayoutParams();
                check(left.getParent()==controls&&right.getParent()==controls&&pad.getParent()==right&&modes[0].getParent().getParent()==right,
                    "the landscape mode switch and surface share their own column");
                check(pane.width==0&&pane.weight>((android.widget.LinearLayout.LayoutParams)left.getLayoutParams()).weight
                    &&((android.widget.LinearLayout.LayoutParams)pad.getLayoutParams()).weight==1,
                    "the pad uses the wider column and all free height");
                check(((android.view.View)get(a,"header")).getParent()==left&&((android.view.View)get(a,"sensorRow")).getParent()==left
                    &&((android.view.View)get(a,"deskGainRow")).getParent()==right&&((android.view.View)get(a,"cornerRow")).getParent()==right,
                    "split the two sensor rows across columns, leaving room for the pad");
                check(c.controllerOnly&&c.starts==1&&c.configs.equals(java.util.List.of("1920,1080,false,false,false")),"direct mouse must request controller without display/adaptation/video before start");
                check("droidpad".equals(c.deviceType),"mouse passes coarse device appearance");
                c.listener.onDeviceKind("server");
                check("server".equals(HandyDevices.remembered),"mouse receives authenticated host appearance");
                t.click(1);sensors.relative.move(10,10);sensors.absolute.absolute(4095,4095);check(c.inputs.isEmpty()&&!sensors.active,"no input or sensors before authenticated state");
                int beforeNames=DeviceNames.started;
                c.listener.onReady(1440,900);Handler.drain();t.click(1);
                check(DeviceNames.started==beforeNames,"mouse waits for the confirmed display state");check(c.inputs.isEmpty()&&!state.ready,"ready alone must not enable input");
                check(controls.getVisibility()!=android.view.View.VISIBLE,"authenticated alone does not expose mouse controls");
                c.listener.onState(1440,900,false,false,"disabled");Handler.drain();check(state.ready&&pointer.isHover(),"controller state enables real-time mouse without any media");
                check(controls.getVisibility()==android.view.View.VISIBLE&&loading.getVisibility()==android.view.View.GONE,"validated controller state opens mouse controls");
                check(DeviceNames.started==beforeNames+1,"mouse starts a single exchange once ready");
                touchFeedback(pad,c);
                DragBadge.transitions.clear();
                int beforeManual=pad.haptics;
                t.setManualButton(1,true);
                pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_DOWN,48,50));
                check(DragBadge.transitions.isEmpty()&&pad.haptics==beforeManual,
                        "holding the left key without cursor movement is not a drag");
                pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_MOVE,73,50));
                pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_MOVE,85,55));
                pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_UP,85,55));
                check(pointer.isHeld()&&pad.haptics==beforeManual+1&&
                        DragBadge.transitions.equals(java.util.List.of(true)),
                        "manual left + motion must show a single badge until left is released");
                t.toggleDrag();t.toggleDrag();
                t.setManualButton(1,false);
                check(!pointer.isHeld()&&pad.haptics==beforeManual+1&&
                        DragBadge.transitions.equals(java.util.List.of(true,false)),
                        "transfer between latch and manual cannot retrigger or hide before final release");
                t.setManualButton(3,true);sensors.relative.move(32,0);t.setManualButton(3,false);
                check(pad.haptics==beforeManual+1&&DragBadge.transitions.size()==2,"right-button move is not a left drag");
                t.setManualButton(1,true);sensors.relative.move(32,0);DragBadge.loseFocus.run();
                check(!pointer.isHeld()&&pad.haptics==beforeManual+2&&
                        DragBadge.transitions.equals(java.util.List.of(true,false,true,false)),
                        "focus loss must end a manually held drag and release its button");
                sensors.absolute.absolute(3000,1000);t.click(1);check(pointer.getX()==3000&&pointer.getY()==1000,"remote point and common clicks share one position");
                check(c.inputs.get(c.inputs.size()-4).equals("absolute:1054,220")&&c.inputs.get(c.inputs.size()-2).equals("absolute:1054,220"),"clicks map virtual point to announced 1440x900 physical pixels");
                check(DeviceNames.started==beforeNames+1,"mouse movement does not trigger another exchange");
                t.setManualButton(1,true);int resize=c.inputs.size();c.listener.onState(1920,1080,false,false,"disabled");Handler.drain();
                check(!pointer.isHeld()&&c.inputs.get(resize).equals("absolute:1054,220")&&c.inputs.get(resize+1).equals("up:1"),"bounds change releases at old physical position first");
                sensors.absolute.absolute(4095,4095);t.click(1);check(c.inputs.get(c.inputs.size()-4).equals("absolute:1919,1079"),"new bounds apply to click atomically");
                c.listener.onState(1440,900,false,false,"disabled");Handler.drain();
                t.setManualButton(1,true);mode(a,MouseModeState.JOYSTICK);check(!pointer.isHeld()&&!sensors.active,"joystick defaults to screen stick with optional sensors off");
                var sensor=(android.widget.Button)get(a,"sensorButton");
                var calibrate=(android.widget.Button)get(a,"recalibrate");
                check(!calibrate.enabled,"cannot start calibration on an inactive sensor");
                sensor.performClick();check(sensors.active&&calibrate.enabled,"joystick can explicitly enable tilt assistance");
                pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_DOWN,300,320));
                check((boolean)get(pad,"ticking"),"joystick is active before rotating");
                layout.orientation=1;a.onConfigurationChanged(layout);
                check(!(boolean)get(pad,"ticking")&&modes[1].selected&&state.sensorEnabled&&sensors.active,
                    "rotation stops the old stick and retains the tilt choice and mode");
                check(pad.getParent()==controls&&"桌面平移".equals(modes[2].text),"portrait uses the full mode label");
                layout.orientation=2;a.onConfigurationChanged(layout);
                t.setManualButton(1,true);a.onWindowFocusChanged(false);check(!sensors.active&&!pointer.isHeld(),"joystick focus loss stops tilt and releases drag");
                a.onWindowFocusChanged(true);check(sensors.active,"joystick focus return registers fresh calibrated assistance");
                t.setManualButton(1,true);mode(a,MouseModeState.DESK);check(!pointer.isHeld()&&sensors.active,"desk mode releases previous input and starts calibration automatically");
                var gain=(android.widget.SeekBar)get(a,"deskGain");
                check(gain.max==15&&gain.progress==5&&sensors.gainSteps==6,"gain starts at 3x and spans 0.5x through 8x");
                gain.listener.onProgressChanged(gain,9,true);
                check(sensors.gainSteps==10,"changing the control immediately updates the active pointer");
                var next=new MouseActivity();next.onCreate(new android.os.Bundle());
                check(((MouseSensors)get(next,"sensors")).gainSteps==10,"new controller restores the saved gain");
                int deskStart=c.inputs.size();
                sensors.relative.move(-30,-15);check(c.inputs.size()==deskStart,"calibrating desk ignores pre-calibration motion");
                sensors.deskCalibrated=true;sensors.changed.run();sensors.relative.move(-30,-15);
                check(c.inputs.size()==deskStart+1,"calibrated desk sends physical motion without a touch event");
                pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_DOWN));pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_UP));
                check(!pointer.isHeld()&&c.inputs.size()==deskStart+1,"touching desk placement guide cannot cause an accidental click");
                var leftButton=(android.widget.Button)get(a,"leftButton");
                leftButton.touch.onTouch(leftButton,new MotionEvent(MotionEvent.ACTION_DOWN));
                check(pointer.isHeld()&&leftButton.pressed,"held buttons give feedback");
                int beforeRotation=c.inputs.size();
                layout.orientation=1;a.onConfigurationChanged(layout);
                leftButton.touch.onTouch(leftButton,new MotionEvent(MotionEvent.ACTION_UP));
                layout.orientation=2;a.onConfigurationChanged(layout);
                check(!pointer.isHeld()&&!leftButton.pressed&&c.inputs.subList(beforeRotation,c.inputs.size()).equals(java.util.List.of("release:1")),
                    "rotation releases once even if finger-up arrives late");
                check(modes[2].selected&&state.mode==MouseModeState.DESK&&sensors.active&&sensors.gainSteps==10&&gain==get(a,"deskGain")
                    &&c.configs.size()==1&&c.starts==1&&get(a,"connection")==c,"rotation retains gain and the same controller-only session");
                var pause=(android.widget.Button)get(a,"pause");
                pause.performClick();
                check(state.paused&&!calibrate.enabled&&frame(pad).labels.contains("已暂停"),"paused pad must not claim to be tracking");
                pause.performClick();
                sensor.performClick();
                check(!state.sensorEnabled&&!calibrate.enabled&&frame(pad).labels.contains("平移已暂停"),"disabled desk motion has a clear recovery hint");
                sensor.performClick();
                t.setManualButton(1,true);a.onWindowFocusChanged(false);check(!pointer.isHeld()&&!sensors.active,"focus loss stops sensors and releases input");
                int quiet=c.inputs.size();sensors.relative.move(100,100);check(c.inputs.size()==quiet,"stale sensor sample while unfocused cannot send input");
                a.onWindowFocusChanged(true);check(sensors.active,"focus return requires fresh sensor registration");
                sensors.available=false;
                modes[3].performClick();
                check(!calibrate.enabled&&((android.view.View)get(a,"calibrationConfirm")).getVisibility()==android.view.View.GONE
                    &&frame(pad).labels.contains("传感器不可用"),"absent sensors cannot offer a bogus calibration step");
                check(sensor.text.equals("重试传感器"),"sensor registration failure offers a direct retry");
                sensors.available=true;sensor.performClick();
                check(a.requested==1&&sensors.active,"remote enters portrait and starts the wizard");
                var clicks=(android.view.View)get(a,"clicks");
                var scrolling=(android.view.View)get(a,"scrolling");
                check(clicks.getVisibility()==android.view.View.GONE&&scrolling.getVisibility()==android.view.View.GONE,
                    "the wizard leaves room for instructions instead of disabled controls");
                check(((android.view.View)get(a,"leftButton")).getVisibility()==android.view.View.GONE,"lower surface replaces the narrow left button");
                check(c.inputs.get(c.inputs.size()-1).equals("target:720,450"),"remote enable emits reliable actual center marker");
                int frozen=c.inputs.size();t.click(1);sensors.relative.move(10,10);sensors.remote.sample(new float[]{1,0,0,0,1,0,0,0,1},1);
                pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_DOWN));pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_UP));
                check(c.inputs.size()==frozen&&sensors.blocksInput(),"wizard suppresses gestures, relative movement and orientation movement");
                android.widget.Button confirm=android.widget.Button.all.stream().filter(b->"确认中心姿态".equals(b.text)).findFirst().orElseThrow();confirm.performClick();
                check(c.inputs.get(c.inputs.size()-1).equals("target:0,0")&&confirm.text.equals("确认左上姿态"),"single step advances to reliable top left marker");
                confirm.performClick();check(sensors.blocksInput()&&confirm.text.equals("确认左上姿态"),"invalid posture does not advance");
                sensors.remote.sample(matrix(-18,12),2);confirm.performClick();
                check(c.inputs.get(c.inputs.size()-1).equals("target:1439,899")&&confirm.text.equals("确认右下姿态"),"valid top left advances only to reliable bottom right marker");
                sensors.remote.sample(matrix(24,-16),3);confirm.performClick();check(!sensors.blocksInput(),"full valid wizard enables input");
                check(clicks.getVisibility()==android.view.View.VISIBLE&&scrolling.getVisibility()==android.view.View.VISIBLE
                    &&confirm.getVisibility()==android.view.View.GONE,"calibrated controls return and the confirmation step disappears");
                sensors.events.clear();
                int atAim=c.inputs.size();
                pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_DOWN));check(pointer.isHeld(),"pressing anywhere on calibrated lower surface holds left mouse");
                pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_UP));check(!pointer.isHeld()&&c.inputs.get(c.inputs.size()-1).equals("release:1"),"lifting from the surface releases left mouse");
                var buttons=(android.widget.Button[])get(a,"mouseButtons");
                buttons[2].touch.onTouch(buttons[2],new MotionEvent(MotionEvent.ACTION_DOWN));
                buttons[2].touch.onTouch(buttons[2],new MotionEvent(MotionEvent.ACTION_UP));
                buttons[1].touch.onTouch(buttons[1],new MotionEvent(MotionEvent.ACTION_DOWN));
                check(sensors.doubleTouch,"double click locks at finger contact before Android dispatches click");
                buttons[1].touch.onTouch(buttons[1],new MotionEvent(MotionEvent.ACTION_UP));
                buttons[1].performClick();
                check(c.inputs.subList(atAim,c.inputs.size()).equals(java.util.List.of("press:1","release:1","press:3","release:3","press:1","release:1","press:1","release:1")),"remote buttons never replay the phone coordinates over the visible cursor");
                check(!sensors.doubleTouch&&sensors.events.equals(java.util.List.of("1:true","1:false","3:true","3:false","1:true","1:false","1:true","1:false")),"left, right, and both double-click presses are guarded");
                pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_DOWN,355,30));
                check(pointer.isHeld(),"remote mode retains its upper right left-button surface");
                pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_UP,355,30));
                check(c.inputs.get(c.inputs.size()-1).equals("release:1"),"remote button must stay left through release");
                buttons[1].touch.onTouch(buttons[1],new MotionEvent(MotionEvent.ACTION_DOWN));
                buttons[1].touch.onTouch(buttons[1],new MotionEvent(MotionEvent.ACTION_CANCEL));
                check(!sensors.doubleTouch,"cancelling double click releases the guard");
                pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_DOWN));pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_CANCEL));check(!pointer.isHeld(),"cancel cannot leave the surface dragging");
                pad.onTouchEvent(new MotionEvent(MotionEvent.ACTION_DOWN));int invalid=c.inputs.size();
                sensors.remote.sample(new float[]{Float.NaN,0,0,0,1,0,0,0,1},4);
                check(pointer.isHeld()&&c.inputs.size()==invalid,"a single bad sample does not interrupt a held drag");
                sensors.remote.sample(new float[]{Float.NaN,0,0,0,1,0,0,0,1},244);
                check(!pointer.isHeld()&&c.inputs.get(invalid).equals("release:1")&&c.inputs.get(invalid+1).equals("target:720,450"),"sustained invalid orientation releases active drag before restarting center marker");
                a.onWindowFocusChanged(false);int beforeFocus=c.inputs.size();sensors.absolute.absolute(4095,4095);check(c.inputs.size()==beforeFocus,"unfocused remote callbacks cannot move");
                a.onWindowFocusChanged(true);check(c.inputs.get(c.inputs.size()-1).equals("target:720,450")&&confirm.text.equals("确认中心姿态"),"focus return requires full center-first wizard again");
                t.setManualButton(1,true);
                android.widget.Button center=android.widget.Button.all.stream().filter(b->"重新校准".equals(b.text)).findFirst().orElseThrow();center.performClick();
                check(!pointer.isHeld()&&sensors.calibrations==1&&c.inputs.get(c.inputs.size()-1).equals("target:720,450"),"calibration must release drag before moving cursor to center");
                state.sensorEnabled=true;call(a,"updateGate");state.paused=true;call(a,"updateGate");check(!sensors.active&&!pointer.isHeld(),"explicit pause stops input");
                state.paused=false;call(a,"updateGate");t.setManualButton(1,true);a.onPause();check(c.closed&&!sensors.active&&!pointer.isHeld()&&!state.ready,"pause closes controller and releases all input");
                int after=c.inputs.size();c.listener.onState(1440,900,false,false,"disabled");sensors.absolute.absolute(0,0);Handler.drain();check(!state.ready&&c.inputs.size()==after,"stale callbacks after pause cannot reactivate control");
                a.onResume();a.onWindowFocusChanged(true);OfficeConnection fresh=(OfficeConnection)get(a,"connection");check(fresh!=c&&fresh.controllerOnly&&fresh.configs.size()==1,"resume owns a new controller-only session");
                fresh.listener.onReady(1440,900);fresh.listener.onState(1440,900,false,false,"disabled");Handler.drain();
                check(fresh.inputs.equals(java.util.List.of("target:720,450"))&&confirm.text.equals("确认中心姿态"),"reconnected remote starts fresh ordered calibration at original desktop center");
                confirm.performClick();
                var target=(android.widget.Button)get(a,"displayTarget");
                target.performClick();
                check(target.text.equals("参照：另一台设备")&&((android.widget.TextView)get(a,"status")).text.contains("显示画面中的光标"),"display reference updates the calibration instructions");
                check(fresh.inputs.get(fresh.inputs.size()-1).equals("target:720,450")&&confirm.text.equals("确认中心姿态"),"switching calibration display restarts from center");
                layout.orientation=1;a.onConfigurationChanged(layout);
                check(modes[3].selected&&target.text.equals("参照：另一台设备")&&fresh.configs.size()==1&&confirm.enabled
                    &&confirm.text.equals("确认中心姿态"),"rotation retains the calibration reference and rechecks orientation from the center");
                fresh.listener.onFrame(new OfficeFrame(1,true,true));Handler.drain();check(fresh.closed&&!state.ready,"unexpected media fails closed instead of turning mouse into a display");
                check(controls.getVisibility()!=android.view.View.VISIBLE&&loading.retryEnabled,"mouse failure hides controls and offers retry");
                loading.retry.run();check(get(a,"connection")!=null&&get(a,"connection")!=fresh&&!loading.retryEnabled,"mouse retry owns a fresh attempt");
                a.onPause();a.onDestroy();check(a.requested==-1,"leaving restores free phone orientation");
              }
            }
            """);
        ArrayList<String> compile=new ArrayList<>(List.of("-encoding","UTF-8","-d",classes.toString()));
        Path source=Path.of("android/app/src/main/java/com/limelight/control");
        for(String file:new String[]{"MouseActivity.java","MousePadView.java","LocalPointer.java","RemoteInput.java","TrackpadInput.java","TrackpadTouch.java","MouseJoystick.java","MouseModeState.java","AbsoluteRemotePointer.java","DeskMotionPointer.java","MouseCoordinates.java","RemoteCalibration.java"})compile.add(source.resolve(file).toString());
        for(var entry:sources.entrySet()){Path p=scratch.resolve(entry.getKey());Files.createDirectories(p.getParent());Files.writeString(p,entry.getValue());compile.add(p.toString());}
        try {
            if(ToolProvider.getSystemJavaCompiler().run(null,System.out,System.err,compile.toArray(String[]::new))!=0)throw new AssertionError("Mouse Activity fake platform compilation failed");
            try(URLClassLoader loader=new URLClassLoader(new java.net.URL[]{classes.toUri().toURL()},ClassLoader.getPlatformClassLoader())){
                try{loader.loadClass("com.limelight.control.MouseAssertions").getMethod("run").invoke(null);}
                catch(java.lang.reflect.InvocationTargetException e){if(e.getCause() instanceof Error)throw (Error)e.getCause();throw new RuntimeException(e.getCause());}
            }
        }finally{
            try(var paths=Files.walk(scratch)){for(Path p:paths.sorted(Comparator.reverseOrder()).toList()){if(!p.toAbsolutePath().normalize().startsWith(scratch.toAbsolutePath().normalize()))throw new AssertionError("Scratch escaped");Files.deleteIfExists(p);}}
        }
        System.out.println("MouseActivityLifecycleTest passed: direct no-media controller, gates, mode/point ownership, release and stale callbacks");
    }
}
