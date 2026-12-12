import com.limelight.control.MouseModeState;
public class MouseModeStateTest {
 static void check(boolean b){if(!b)throw new AssertionError("foreground connection gate");}
 public static void main(String[] args){MouseModeState s=new MouseModeState();check(!s.inputAllowed());s.resumed=true;s.focused=true;s.ready=true;check(s.inputAllowed());s.mode=MouseModeState.REMOTE;check(!s.sensorsAllowed());s.sensorEnabled=true;check(s.sensorsAllowed());s.focused=false;check(!s.inputAllowed()&&!s.sensorsAllowed());s.focused=true;s.paused=true;check(!s.sensorsAllowed());s.paused=false;s.ready=false;check(!s.sensorsAllowed());s.ready=true;s.mode=MouseModeState.JOYSTICK;check(s.sensorsAllowed());s.focused=false;check(!s.sensorsAllowed());s.focused=true;s.sensorEnabled=false;check(!s.sensorsAllowed());s.sensorEnabled=true;s.mode=MouseModeState.TOUCH;check(!s.sensorsAllowed());System.out.println("MouseModeStateTest passed");}
}
