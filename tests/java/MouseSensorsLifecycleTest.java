import java.nio.file.*;
import java.net.URLClassLoader;
import java.util.*;
import javax.tools.ToolProvider;
/** Compiles and exercises the real Android sensor adapter against inert sensors. No hardware or network. */
public final class MouseSensorsLifecycleTest {
 public static void main(String[] args)throws Exception{
  Path scratch=Files.createTempDirectory("mouse-sensors-");
  try{
   Map<String,String> sources=new HashMap<>();
   sources.put("android/content/Context.java","package android.content; public class Context { public static final String SENSOR_SERVICE=\"sensor\"; public final android.hardware.SensorManager manager=new android.hardware.SensorManager(); public Object getSystemService(String name){return manager;} }");
   sources.put("android/hardware/Sensor.java","package android.hardware; public class Sensor { public static final int TYPE_GAME_ROTATION_VECTOR=15,TYPE_ROTATION_VECTOR=11,TYPE_GRAVITY=9,TYPE_LINEAR_ACCELERATION=10,TYPE_ACCELEROMETER=1; public final int type; public Sensor(int t){type=t;} public int getType(){return type;} }");
   sources.put("android/hardware/SensorEvent.java","package android.hardware; public class SensorEvent {public Sensor sensor; public float[] values; public long timestamp;}");
   sources.put("android/hardware/SensorEventListener.java","package android.hardware; public interface SensorEventListener {void onSensorChanged(SensorEvent e);void onAccuracyChanged(Sensor s,int accuracy);}");
   sources.put("android/hardware/SensorManager.java","""
    package android.hardware; import java.util.*;
    public class SensorManager {
     public static final int SENSOR_DELAY_GAME=1; public boolean rotations=true,linear=true,accelerometer=true; public int unregisters; public final Set<Integer> registrations=new HashSet<>(),requested=new HashSet<>(); private final Map<Integer,Sensor> sensors=new HashMap<>(); public final Map<Integer,SensorEventListener> listeners=new HashMap<>();
     public Sensor getDefaultSensor(int type){requested.add(type);if((type==15||type==11)&&!rotations)return null;if((type==9||type==10)&&!linear)return null;if(type==1&&!accelerometer)return null;return sensors.computeIfAbsent(type,Sensor::new);}
     public boolean registerListener(SensorEventListener listener,Sensor sensor,int rate){registrations.add(sensor.type);listeners.put(sensor.type,listener);return true;}
     public void unregisterListener(SensorEventListener listener){unregisters++;listeners.values().removeIf(value->value==listener);registrations.retainAll(listeners.keySet());}
     public static void getRotationMatrixFromVector(float[] m,float[] vector){System.arraycopy(vector,0,m,0,9);}
     public void emit(int type,float[] values,long ms){SensorEventListener listener=listeners.get(type);if(listener!=null)listener.onSensorChanged(event(type,values,ms));}
     public SensorEvent event(int type,float[] values,long ms){SensorEvent e=new SensorEvent();e.sensor=sensors.computeIfAbsent(type,Sensor::new);e.values=values;e.timestamp=ms*1000000L;return e;}
    }
    """
   );
   sources.put("SensorRunner.java","""
    import com.limelight.control.*;import android.content.*;import android.hardware.*;
    public class SensorRunner {
     static int count;static void check(boolean b,String message){if(!b)throw new AssertionError(message);}
     static float[] matrix(double yaw,double pitch){double a=Math.toRadians(yaw),b=Math.toRadians(pitch);return new float[]{(float)Math.cos(a),(float)(Math.sin(a)*Math.cos(b)),(float)(-Math.sin(a)*Math.sin(b)),(float)-Math.sin(a),(float)(Math.cos(a)*Math.cos(b)),(float)(-Math.cos(a)*Math.sin(b)),0,(float)Math.sin(b),(float)Math.cos(b)};}
     public static void main(String[] args){
      Context c=new Context();SensorManager m=c.manager;
      MouseSensors s=new MouseSensors(c,(x,y)->count++,(x,y)->count++,()->0,()->{});
      check(s.start(MouseModeState.REMOTE),"rotation sensor available");check(m.registrations.equals(java.util.Set.of(15)),"remote only registers full orientation");
      float[] identity={1,0,0,0,1,0,0,0,1};check(count==1&&s.blocksInput(),"enable centers physical cursor and freezes");
      s.onSensorChanged(m.event(15,identity,1));check(count==1,"orientation sample frozen before confirmation");check(s.confirmCalibration()&&count==2,"center confirmation advances to top left marker");
      check(!s.bottomRight()&&s.blocksInput(),"out of order bottom right cannot advance");
      s.calibrate();check(count==3&&s.blocksInput()&&!s.confirmCalibration(),"recalibration clears samples and restarts center");
      s.onSensorChanged(m.event(15,identity,2));check(s.confirmCalibration()&&count==4,"fresh center confirms after restart");
      s.onSensorChanged(m.event(15,matrix(-18,12),3));check(count==4&&s.topLeft()&&count==5,"real adapter frozen until top left confirmed");
      s.onSensorChanged(m.event(15,matrix(24,-16),4));check(count==5&&s.bottomRight()&&!s.blocksInput(),"real adapter enters active only after final corner");
      s.onSensorChanged(m.event(15,matrix(24,-16),5));check(count==6,"active sensor output allowed after full calibration");
      for(int i=1;i<=35;i++)m.emit(15,matrix(7,3),5+i*16);
      int aimed=count;
      s.buttonChanged(1,true,600);
      m.emit(15,matrix(18,-2),620);
      s.buttonChanged(1,false,645);
      m.emit(15,matrix(18,-2),675);
      m.emit(15,matrix(7,3),820);
      check(count==aimed,"left tap rejects contact and release impulses, without a delayed jump");
      s.buttonChanged(3,true,900);
      m.emit(15,matrix(-12,1),950);
      m.emit(15,matrix(-12,1),1230);
      s.buttonChanged(3,false,1250);
      m.emit(15,matrix(-12,1),1290);
      check(count==aimed,"right click stays at its original position even if held");
      s.doubleClickTouch(true,1500);
      m.emit(15,matrix(-15,7),1570);
      s.doubleClickTouch(false,1600);
      for(int i=0;i<2;i++){s.buttonChanged(1,true,1600);s.buttonChanged(1,false,1600);}
      m.emit(15,matrix(-15,7),1660);
      check(count==aimed,"double-click protects both initial touch and release");
      s.buttonChanged(1,true,1800);
      m.emit(15,matrix(-15,7),1930);
      check(count==aimed,"left press starts locked");
      m.emit(15,matrix(-15,7),2100);
      check(count>aimed,"left long press tracks movement for drag");
      int dropped=count;
      s.buttonChanged(1,false,2110);
      m.emit(15,matrix(6,5),2140);
      check(count==dropped,"release shake cannot move a dropped item");
      m.emit(15,matrix(9,4),2210);
      check(count>dropped,"a deliberate movement can resume 100ms after release");
      s.stop();int before=count;s.onSensorChanged(m.event(15,identity,21));check(count==before&&m.registrations.isEmpty(),"late sample after unregister ignored");
      m.rotations=false;m.requested.clear();check(!s.start(MouseModeState.REMOTE),"gravity cannot replace remote orientation");check(!m.requested.contains(9),"never requests gravity-only remote");
      m.accelerometer=false;
      check(s.start(MouseModeState.DESK),"desk can use the fused sensor pair if necessary");check(m.registrations.equals(java.util.Set.of(9,10)),"fused desk registrations");
      s.onSensorChanged(m.event(9,new float[]{0,0,9.81f},100));
      for(int i=1;i<=20;i++)s.onSensorChanged(m.event(10,new float[]{.24f,-.19f,.12f},100+i*40));
      check(s.deskReady()&&s.status().contains("已校准"),"slow gravity and 25 Hz linear acceleration with bias calibrate automatically");
      before=count;
      for(int i=21;i<=27;i++)s.onSensorChanged(m.event(10,new float[]{.5f,-.19f,.12f},100+i*40));
      check(count>before,"moderate desk movement survives sparse gravity updates without a held gesture");
      s.stop();before=count;s.onSensorChanged(m.event(10,new float[]{5,0,0},1600));check(count==before&&m.registrations.isEmpty(),"desk late event stopped");
      m.accelerometer=true;check(s.start(MouseModeState.DESK)&&m.registrations.equals(java.util.Set.of(1)),"raw acceleration never waits for two virtual streams");
      for(int i=0;i<65;i++)m.emit(1,new float[]{.12f,-.11f,9.74f},2000+i*20);
      check(s.deskReady(),"raw accelerometer calibrates on a desk");
      before=count;
      for(int i=65;i<78;i++)m.emit(1,new float[]{.31f,-.11f,9.74f},2000+i*20);
      check(count>before&&s.deskMoving(),"raw accelerometer detects a gentle slide with no screen contact");
      before=count;
      m.emit(1,new float[]{3.5f,-.11f,8.0f},3600);
      check(!s.deskReady()&&count==before,"lifting or tilting stops tracking");
      for(int i=1;i<41;i++)m.emit(1,new float[]{.12f,-.11f,9.74f},3600+i*20);
      check(s.deskReady()&&count==before,"setting the phone down recalibrates without moving the cursor");s.stop();
      s.start(MouseModeState.DESK);
      m.emit(1,new float[]{.12f,-.11f,9.74f},5000);
      m.emit(1,new float[]{.12f,-.11f,9.74f},5020);
      check(s.deskReady()&&count==before,"same desk resumes without a fresh full calibration");
      s.buttonChanged(1,true,5040);
      for(int i=0;i<5;i++)m.emit(1,new float[]{1.3f,-.11f,9.74f},5060+i*20);
      s.buttonChanged(1,false,5160);
      for(int i=0;i<4;i++)m.emit(1,new float[]{-1.3f,-.11f,9.74f},5180+i*20);
      m.emit(1,new float[]{.12f,-.11f,9.74f},5320);
      check(s.deskReady()&&count==before,"desk taps discard artificial velocity without losing calibration");
      s.calibrate();
      m.emit(1,new float[]{.12f,-.11f,9.74f},5360);
      m.emit(1,new float[]{.12f,-.11f,9.74f},5380);
      check(!s.deskReady(),"manual recalibration explicitly forgets the saved bias");
      s.stop();
      m.rotations=true;m.linear=true;check(s.start(MouseModeState.JOYSTICK),"optional tilt joystick starts");check(m.registrations.equals(java.util.Set.of(15))&&s.status().contains("倾斜"),"tilt delegate owns orientation and truthful status");
      m.emit(15,identity,1500);before=count;float[] tilted={1,0,0,0,.866f,-.5f,0,.5f,.866f};m.emit(15,tilted,1560);check(count>before,"tilt changes velocity");
      s.calibrate();before=count;m.emit(15,tilted,1580);m.emit(15,tilted,1600);check(count==before,"recalibrated tilt center stops");
      SensorEventListener retired=m.listeners.get(15);s.stop();before=count;retired.onSensorChanged(m.event(15,identity,1620));check(count==before&&m.registrations.isEmpty(),"tilt unregister and stale callback stop");
     }
    }
    """
   );
   Path classes=Files.createDirectory(scratch.resolve("classes"));List<String> compile=new ArrayList<>(List.of("-encoding","UTF-8","-d",classes.toString()));
   for(var entry:sources.entrySet()){Path p=scratch.resolve(entry.getKey());Files.createDirectories(p.getParent());Files.writeString(p,entry.getValue());compile.add(p.toString());}
   for(String name:new String[]{"MouseSensors","MouseModeState","RemoteCalibration","AbsoluteRemotePointer","DeskMotionPointer","TiltSensor","TiltPointer","TrackpadInput"})compile.add("android/app/src/main/java/com/limelight/control/"+name+".java");
   if(ToolProvider.getSystemJavaCompiler().run(null,System.out,System.err,compile.toArray(String[]::new))!=0)throw new AssertionError("real sensor adapter compilation");
   try(URLClassLoader loader=new URLClassLoader(new java.net.URL[]{classes.toUri().toURL()},ClassLoader.getPlatformClassLoader())){try{loader.loadClass("SensorRunner").getMethod("main",String[].class).invoke(null,(Object)new String[0]);}catch(java.lang.reflect.InvocationTargetException e){throw new AssertionError(e.getCause());}}
  }finally{try(var files=Files.walk(scratch)){for(Path p:files.sorted(Comparator.reverseOrder()).toList()){if(!p.toAbsolutePath().normalize().startsWith(scratch.toAbsolutePath().normalize()))throw new AssertionError("temp cleanup bounds");Files.deleteIfExists(p);}}}
  System.out.println("MouseSensorsLifecycleTest passed");
 }
}
