import com.limelight.control.MouseJoystick;
public class MouseJoystickTest {
 static int x,y,n;static void check(boolean b,String m){if(!b)throw new AssertionError(m);}
 public static void main(String[] args){MouseJoystick j=new MouseJoystick((a,b)->{x+=a;y+=b;n++;});j.begin(1,0,1);j.tick(21);check(x>0&&y==0,"visible stick sets velocity");j.move(0,0);int old=n;j.tick(41);check(n==old,"spring center stops");j.move(1,1);j.tick(10001);check(x<200&&y<200,"bounded dt");j.cancel();old=n;j.tick(10021);check(n==old,"cancel stops timer input");System.out.println("MouseJoystickTest passed");}
}
