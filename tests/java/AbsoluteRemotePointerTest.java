import com.limelight.control.AbsoluteRemotePointer;
public class AbsoluteRemotePointerTest {
 static int x,y,n; static void check(boolean b,String s){if(!b)throw new AssertionError(s);}
 static float[] multiply(float[] a,float[] b){float[] c=new float[9];for(int r=0;r<3;r++)for(int col=0;col<3;col++)for(int k=0;k<3;k++)c[r*3+col]+=a[r*3+k]*b[k*3+col];return c;}
 static float[] matrix(double yaw,double pitch,double roll){
  // Columns form device right, top ray, face normal after yaw/pitch in calibrated space.
  double a=Math.toRadians(yaw),b=Math.toRadians(pitch),c=Math.toRadians(roll);
  double[] r={Math.cos(a),-Math.sin(a),0}, f={Math.sin(a)*Math.cos(b),Math.cos(a)*Math.cos(b),Math.sin(b)},u={-Math.sin(a)*Math.sin(b),-Math.cos(a)*Math.sin(b),Math.cos(b)};
  float[] m=new float[9];for(int i=0;i<3;i++){m[i*3]=(float)(r[i]*Math.cos(c)+u[i]*Math.sin(c));m[i*3+1]=(float)f[i];m[i*3+2]=(float)(u[i]*Math.cos(c)-r[i]*Math.sin(c));}return m;
 }
 static void handheldJitterAndDeliberateMotion(){
  AbsoluteRemotePointer p=new AbsoluteRemotePointer((a,b)->{x=a;y=b;n++;});p.setActive(true);
  p.sample(matrix(0,0,0),16);check(p.calibrate(),"center available for shake test");
  p.sample(matrix(-18,12,0),32);check(p.captureTopLeft(),"upper corner for shake test");
  p.sample(matrix(24,-16,0),48);check(p.captureBottomRight(),"lower corner for shake test");
  for(int i=0;i<40;i++)p.sample(matrix(8,4,0),64+i*16);
  int held=n;
  for(int i=0;i<125;i++){
   double phase=i*.016*2*Math.PI;
   p.sample(matrix(8+.36*Math.sin(4.8*phase),4+.29*Math.sin(6.1*phase),0),704+i*16);
  }
  check(n==held,"hand tremor off center must not produce cursor movement");
  int before=x;
  for(int i=0;i<8;i++)p.sample(matrix(18,4,0),2704+i*16);
  check(x>=before+650,"an intentional sweep gets through the shake filter quickly");
  for(int i=0;i<40;i++)p.sample(matrix(18,4,0),2832+i*16);
  int settled=x;
  for(int i=0;i<75;i++)p.sample(matrix(18+i*.04,4,0),3472+i*16);
  check(x>settled+150,"small consecutive movements add up instead of sticking");
 }
 static void fineAimAndLatency(){
  AbsoluteRemotePointer p=new AbsoluteRemotePointer((a,b)->{x=a;y=b;n++;});p.setActive(true);
  p.sample(matrix(0,0,0),10);p.calibrate();
  p.sample(matrix(-18,12,0),20);p.captureTopLeft();
  p.sample(matrix(24,-16,0),30);p.captureBottomRight();
  for(int i=0;i<60;i++)p.sample(matrix(0,0,0),40+i*10);
  check(Math.abs(x-2048)<=3&&Math.abs(y-2048)<=3,"settles on calibrated center");
  int center=x;
  for(int i=0;i<16;i++)p.sample(matrix(.20,0,0),640+i*10);
  check(x-center>=12&&x-center<=19,"a fine adjustment near center cannot stick or skip across the center");
  for(int i=0;i<4;i++)p.sample(matrix(14,0,0),800+i*10);
  check(x>3110,"quick sweep covers over 90 percent of distance within 40ms");
  for(int i=0;i<45;i++)p.sample(matrix(14,0,0),840+i*10);
  int before=x;
  for(int i=0;i<16;i++)p.sample(matrix(13.8,0,0),1290+i*10);
  check(before-x>=12&&before-x<=21,"fine adjustments also work away from center");
  for(int i=0;i<40;i++)p.sample(matrix(13.8,0,0),1450+i*10);
  int held=n;
  for(int i=0;i<200;i++){
   double phase=i*.010*2*Math.PI;
   p.sample(matrix(13.8+.36*Math.sin(4.8*phase),.29*Math.sin(6.1*phase),0),1850+i*10);
  }
  check(n==held,"100 Hz sampling should not react to hand tremor after a fine correction");
 }
 static AbsoluteRemotePointer aimed(boolean narrow, double yaw){
  AbsoluteRemotePointer p=new AbsoluteRemotePointer((a,b)->{x=a;y=b;n++;});p.setActive(true);
  p.sample(matrix(0,0,0),10);check(p.calibrate(),"center");
  p.sample(matrix(narrow?-8:-18,narrow?5:12,0),20);check(p.captureTopLeft(),"top left");
  p.sample(matrix(narrow?9:24,narrow?-6:-16,0),30);check(p.captureBottomRight(),"bottom right");
  for(int t=40;t<750;t+=10)p.sample(matrix(yaw,0,0),t);
  return p;
 }
 static void steadyAim(boolean narrow,int dt,double phase){
  AbsoluteRemotePointer p=aimed(narrow,1);
  int originX=x,originY=y;
  for(int t=0;t<2000;t+=dt){
   double s=t*.001*2*Math.PI;
   p.sample(matrix(1+.32*Math.sin(3.4*s),.27*Math.sin(4.7*s),0),760+t);
   check(Math.abs(x-originX)<=3&&Math.abs(y-originY)<=3,"stationary hand shake at both calibration spans");
  }
  p=aimed(narrow,-5);
  int minX=4096,minY=4096,maxX=0,maxY=0;
  for(int t=0;t<2000;t+=dt){
   double s=t*.001*2*Math.PI;
   p.sample(matrix(1+.38*Math.sin(4.8*s+phase),.32*Math.sin(6.1*s-phase),0),760+t);
   if(t>=300){
    minX=Math.min(minX,x);maxX=Math.max(maxX,x);minY=Math.min(minY,y);maxY=Math.max(maxY,y);
   }
  }
  check(maxX-minX<=10&&maxY-minY<=10,"hand shake should settle after a sweep, got "+(maxX-minX)+","+(maxY-minY));
  check(Math.abs(x-originX)<(narrow?55:22)&&Math.abs(y-originY)<8,"sweep settles close to the intended point");
 }
 static void smoothTravel(){
  AbsoluteRemotePointer p=aimed(false,1);
  int start=x,level=y,peak=0,back=0;
  for(int i=0;i<200;i++){
   double phase=i*.01*2*Math.PI;
   int old=x;
   p.sample(matrix(1+3*i*.01+.22*Math.sin(5*phase),.18*Math.sin(6.3*phase),0),760+i*10);
   check(Math.abs(y-level)<=3,"horizontal movement must not amplify vertical tremor");
   peak=Math.max(peak,x-old);back+=Math.max(0,old-x);
  }
  check(x-start>=410&&peak<=8&&back<=5,"continuous small moves without steps or reversals: "+(x-start)+","+peak+","+back);
  int old=x;
  p.sample(matrix(17,-6,0),2760);
  p.sample(matrix(7,0,0),2770);
  check(Math.abs(x-old)<=12&&Math.abs(y-level)<=3,"one bad reading cannot jerk the pointer");
  p=aimed(false,1);start=x;
  for(int i=1;i<=30;i++)p.sample(matrix(1+i*.005,0,0),750+i*10);
  check(x>=start+8,"slow steady micro-adjustments should not stick");
  p=aimed(false,1);start=x;
  for(int i=1;i<=60;i++)p.sample(matrix(1.16+.06*Math.sin(i*.39),0,0),750+i*10);
  check(x-start>=8&&x-start<=16,"a small persistent adjustment survives light tremor");
 }
 static void continuousSweep(int dt){
  AbsoluteRemotePointer p=aimed(true,-6);
  int origin=x,peak=0,frames=0;
  for(int t=0;t<=380;t+=dt){
   int prevX=x,prevY=y;
   p.sample(matrix(7,-4,0),760+t);
   int stride=(int)Math.ceil(Math.hypot(x-prevX,y-prevY));
   peak=Math.max(peak,stride);
   if(stride>0)frames++;
   check(x>=prevX&&y>=prevY,"fast sweep must not rebound");
  }
  check(x-origin>3000&&y>3300&&frames>=9&&peak<=402,"diagonal sweep needs bounded intermediate positions: "+peak);
  int oldX=x,oldY=y;
  p.sample(matrix(-7,4,0),1250,true);
  check(x==oldX&&y==oldY,"button lock interrupts the path");
  p.sample(matrix(-7,4,0),1480);
  check(Math.hypot(x-oldX,y-oldY)<=402,"resuming after a sensor gap may not teleport");
  int resumeX=x,resumeY=y;
  p.sample(matrix(7,-4,0),1490,true);
  p.sample(matrix(7,-4,0),1500);
  check(x>=resumeX&&y>=resumeY,"a new direction must not replay the interrupted target");
 }
 public static void main(String[] args){
  AbsoluteRemotePointer p=new AbsoluteRemotePointer((a,b)->{x=a;y=b;n++;});p.setActive(true);
  p.sample(matrix(0,0,0),1);check(n==0,"must require explicit center calibration");check(p.calibrate(),"valid full matrix calibrates");check(x==2048&&y==2048,"center");
  for(int i=0;i<30;i++)p.sample(matrix(15,10,0),2+i);check(x>2900&&x<3200&&y>900&&y<1200,"yaw and pitch mapping");
  for(int i=0;i<30;i++)p.sample(matrix(50,-40,0),40+i);check(x==4095&&y==4095,"clamps");
  p.setActive(false);int before=n;p.sample(matrix(-30,0,0),100);check(n==before&&!p.isCalibrated(),"stop disables and invalidates calibration");
  p.setActive(true);p.sample(matrix(22,12,55),101);check(p.calibrate(),"rolled reference");p.sample(matrix(22,12,55),102);check(Math.abs(x-2048)<=1&&Math.abs(y-2048)<=1,"full basis handles roll");
  int recent=n;p.sample(new float[]{Float.NaN,0,0,0,1,0,0,0,1},103);
  check(p.isCalibrated()&&n==recent,"one invalid sample freezes output and preserves calibration");
  p.sample(matrix(0,0,0),110);p.calibrate();
  p.sample(matrix(-18,12,0),111);check(p.captureTopLeft(),"top left ray captured");
  p.sample(matrix(24,-16,0),112);check(p.captureBottomRight()&&p.hasCorners(),"screen corners calibrated");
  for(int i=0;i<30;i++)p.sample(matrix(24,-16,0),120+i);check(x==4095&&y==4095,"corner maps to edge");
  int oldX=x,oldY=y;p.sample(matrix(170,0,0),151);check(x==oldX&&y==oldY,"backward ray is ignored");
  p.sample(matrix(24,-16,0),151);check(p.isCalibrated()&&p.hasCorners(),"duplicate timestamps do not force calibration or recenter");
  p.sample(matrix(0,0,0),152);p.calibrate();p.sample(matrix(15,-10,0),153);check(!p.captureTopLeft(),"reversed corner rejected");
  p.sample(matrix(-.1,.1,0),154);check(!p.captureTopLeft(),"tiny span rejected");
  float[] rolled=matrix(22,12,55);p.sample(rolled,155);p.calibrate();for(int i=0;i<30;i++)p.sample(multiply(rolled,matrix(15,10,0)),160+i);check(x>2900&&x<3200&&y>900&&y<1200,"relative movement projected in complete rolled basis");
  for(int i=0;i<55;i++)p.sample(multiply(rolled,matrix(15,10,0)),200+i*16);
  int settled=n;
  for(int i=0;i<15;i++)p.sample(multiply(rolled,matrix(15+(i%2==0?.012:-.012),10,0)),1100+i*16);
  check(n==settled,"small stationary jitter away from the center stays below the output threshold");
  p.sample(new float[]{Float.NaN,0,0,0,1,0,0,0,1},1400);
  p.sample(new float[]{Float.NaN,0,0,0,1,0,0,0,1},1640);
  check(!p.isCalibrated()&&n==settled,"sustained invalid orientation stops and requests new calibration");
  handheldJitterAndDeliberateMotion();
  fineAimAndLatency();
  for(int dt:new int[]{10,16,20})for(int i=0;i<24;i++){
   double phase=i*2*Math.PI/24;
   steadyAim(true,dt,phase);
   steadyAim(false,dt,phase);
  }
  smoothTravel();
  for(int dt:new int[]{10,16,20,25})continuousSweep(dt);
  System.out.println("AbsoluteRemotePointerTest passed");
 }
}
