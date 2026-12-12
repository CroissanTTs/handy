import com.limelight.control.RemoteCalibration;
import java.util.*;
public class RemoteCalibrationTest {
 static void check(boolean b,String message){if(!b)throw new AssertionError(message);}
 public static void main(String[] args){
  List<String> moves=new ArrayList<>();RemoteCalibration w=new RemoteCalibration((x,y)->moves.add(x+","+y));
  w.start();check(moves.equals(List.of("2048,2048"))&&w.blocksInput(),"enable shows center and freezes");
  check(!w.confirm()&&w.stage()==RemoteCalibration.CENTER,"no orientation cannot advance");
  w.sample(AbsoluteRemotePointerTest.matrix(0,0,0),1);check(moves.size()==1,"sample frozen at center");
  check(w.confirm()&&w.stage()==RemoteCalibration.TOP_LEFT&&moves.get(1).equals("0,0"),"confirm center shows actual top left marker");
  check(!w.confirm(),"same center is not top left");
  w.sample(AbsoluteRemotePointerTest.matrix(-18,12,0),2);check(moves.size()==2,"samples frozen at top left");
  check(w.confirm()&&w.stage()==RemoteCalibration.BOTTOM_RIGHT&&moves.get(2).equals("4095,4095"),"confirm top left shows bottom right");
  check(!w.confirm(),"cannot reuse top left as bottom right");
  w.sample(AbsoluteRemotePointerTest.matrix(24,-16,0),3);check(moves.size()==3,"samples frozen through final marker");
  check(w.confirm()&&!w.blocksInput(),"all valid geometry enables free pointing");
  w.sample(AbsoluteRemotePointerTest.matrix(24,-16,0),4);check(moves.size()==4&&moves.get(3).equals("4095,4095"),"activation retains last marker while pointing at final corner");
  w.restart();check(w.blocksInput()&&w.stage()==RemoteCalibration.CENTER&&moves.get(4).equals("2048,2048"),"recalibration centers and freezes again");
  check(!w.confirm(),"restart requires fresh sample");
  w.sample(new float[]{Float.NaN,0,0,0,1,0,0,0,1},5);check(!w.confirm(),"invalid matrix cannot advance");
  w.stop();int count=moves.size();w.sample(AbsoluteRemotePointerTest.matrix(0,0,0),6);check(moves.size()==count,"stopped stale sample ignored");
  w.start();check(w.stage()==RemoteCalibration.CENTER&&w.blocksInput(),"focus/reconnect start fresh wizard");
  System.out.println("RemoteCalibrationTest passed");
 }
}
