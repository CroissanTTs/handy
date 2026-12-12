import com.limelight.control.DeskMotionPointer;
public class DeskMotionPointerTest {
 static int total,n;static void check(boolean b,String s){if(!b)throw new AssertionError(s);}
 static long calibrate(DeskMotionPointer p,long t){p.beginCalibration();for(int i=0;i<45;i++){t+=20;p.sample(.06,-.04,0,0,0,9.81,t);}check(p.isCalibrated(),"stationary bias calibration");return t;}
 static void fastResumeAndShortPush() {
  int[] pixels={0};
  DeskMotionPointer p=new DeskMotionPointer((x,y)->pixels[0]+=x);
  p.setActive(true);
  p.setHeld(true);
  for(int t=20;t<=200;t+=20)p.sampleRaw(.06,-.04,9.81,t);
  check(p.isCalibrated(),"initial flat detection finishes within 200 ms");
  p.setActive(false);
  p.setActive(true);
  p.setHeld(true);
  p.sampleRaw(.06,-.04,9.81,1000);
  p.sampleRaw(.07,-.04,9.81,1020);
  check(p.isCalibrated()&&pixels[0]==0,"same surface is ready in two quiet samples after resuming");
  for(int i=0;i<30;i++) {
   p.sampleRaw(.06+.60*Math.sin(i*2*Math.PI/30),-.04,9.81,1040+i*20);
  }
  check(pixels[0]>75,"a short push with acceleration and braking moves the pointer a useful distance");
 }
 static int shortPush(int gainSteps) {
  int[] displacement={0};
  DeskMotionPointer p=new DeskMotionPointer((x,y)->displacement[0]+=x);
  p.setActive(true);p.setHeld(true);
  for(int t=20;t<=240;t+=20)p.sampleRaw(0,0,9.81,t);
  if(gainSteps!=0)p.setGainSteps(gainSteps);
  for(int i=0;i<16;i++)p.sampleRaw(i<8?.8:-.8,0,9.81,260+i*20);
  return displacement[0];
 }
 public static void main(String[] args){DeskMotionPointer p=new DeskMotionPointer((x,y)->{total+=Math.abs(x)+Math.abs(y);n++;});p.setGainSteps(2);p.setActive(true);long t=calibrate(p,1);
  p.setHeld(true);for(int i=0;i<12;i++){t+=20;p.sample(.06,-.04,0,0,0,9.81,t);}check(total==0,"static bias never drifts");
  for(int i=0;i<12;i++){t+=20;p.sample(1.5,0,0,0,0,9.81,t);}check(total>0&&total<600,"short translation is bounded");
  p.setHeld(false);int before=total;for(int i=0;i<10;i++){t+=20;p.sample(4,0,0,0,0,9.81,t);}check(before==total,"release stops immediately");
  p.setHeld(true);for(int i=0;i<8;i++){t+=20;p.sample(1,0,0,0,0,9.81,t);}for(int i=0;i<12;i++){t+=20;p.sample(.06,-.04,0,0,0,9.81,t);}before=total;for(int i=0;i<10;i++){t+=20;p.sample(.06,-.04,0,0,0,9.81,t);}check(before==total,"quiet stops integrated velocity");
  t+=20;p.sample(0,0,2,0,0,9.81,t);check(!p.isCalibrated(),"lift resets calibration");
  t=calibrate(p,t);p.setHeld(true);p.sample(1,0,0,0,0,9.81,t+1000);check(!p.isCalibrated(),"long dt stops");
  t=calibrate(p,t+1100);p.setHeld(true);p.sample(0,0,0,5,0,8,t+20);check(!p.isCalibrated(),"tilt guard");
  t=calibrate(p,t+40);p.setHeld(true);before=total;for(int i=0;i<150;i++){t+=20;p.sample(12,0,0,0,0,9.81,t);}check(total-before<=600,"bounded entire burst");int after=total;for(int i=0;i<20;i++){t+=20;p.sample(12,0,0,0,0,9.81,t);}check(after==total,"hold cannot extend burst until released");
  p.beginCalibration();for(int i=0;i<50;i++){t+=20;p.sample(i%2==0?.25:-.25,0,0,0,0,9.81,t);}check(!p.isCalibrated(),"moving calibration rejected");
  p.setActive(false);before=n;p.sample(10,0,0,0,0,9.81,t+40);check(n==before,"inactive no output");
  p.setActive(true);p.beginCalibration();p.setHeld(true);before=total;
  for(int i=0;i<45;i++){t+=20;p.sample(.04,-.03,.16,.11,.16,9.78,t);}
  check(p.isCalibrated()&&total==before,"arming during calibration stays quiet");
  for(int i=0;i<14;i++){t+=20;p.sample(.25,-.03,.16,.11,.16,9.78,t);}
  for(int i=0;i<14;i++){t+=20;p.sample(-.17,-.03,.16,.11,.16,9.78,t);}
  check(total-before>=7,"gentle movement works immediately after calibration, without a second press");
  for(int i=0;i<20;i++){t+=20;p.sample(.04,-.03,.16,.11,.16,9.78,t);}
  before=total;
  for(int i=0;i<20;i++){t+=20;p.sample(.04,-.03,.16,.11,.16,9.78,t);}
  check(before==total,"calibrated desk stays still on a flat stationary surface");
  fastResumeAndShortPush();
  int original=shortPush(2);
  check(original>0&&Math.abs(shortPush(0)-original*3)<=3,"new default triples the original displacement");
  check(shortPush(1)<original&&shortPush(16)>original*7,"gain affects an already armed pointer");
  check(shortPush(-1)==shortPush(1)&&shortPush(999)==shortPush(16),"gain is clamped to the supported range");
  System.out.println("DeskMotionPointerTest passed");}
}
