import com.limelight.control.MouseCoordinates;
public class MouseCoordinatesTest {
 static void check(boolean b,String message){if(!b)throw new AssertionError(message);}
 public static void main(String[] args){
  MouseCoordinates c=new MouseCoordinates();check(!c.ready(),"no fabricated desktop before state");
  c.setDesktop(1920,1080);check(c.physicalX(2048)==960&&c.physicalY(2048)==540,"1920 center is physical pixels");
  check(c.physicalX(4095)==1919&&c.physicalY(4095)==1079,"inclusive real screen edge");
  check(c.physicalX(-50)==0&&c.physicalY(5000)==1079,"network positions clamp");
  c.setDesktop(1440,900);check(c.physicalX(2048)==720&&c.physicalY(2048)==450,"original desktop preserved");
  check(c.physicalX(4095)==1439&&c.physicalY(4095)==899,"original edges");
  int x=2048,y=2048;for(int i=0;i<100;i++){int[] d=c.relative(1,1);x+=d[0];y+=d[1];}
  check(Math.abs(c.physicalX(x)-820)<=1&&Math.abs(c.physicalY(y)-550)<=1,"fractional carry keeps equal physical axes over small moves");
  c.setDesktop(900,1600);check(c.physicalX(2048)==450&&c.physicalY(2048)==800,"portrait announced bounds");
  c.setDesktop(1,1);check(c.physicalX(4095)==0&&c.physicalY(4095)==0,"single pixel");
  System.out.println("MouseCoordinatesTest passed");
 }
}
