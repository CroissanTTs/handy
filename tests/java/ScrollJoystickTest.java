import com.limelight.control.ScrollJoystick;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

public final class ScrollJoystickTest {
    private static int passed,failed;
    private static void check(boolean value,String message) { if(!value) throw new AssertionError(message); }
    private static void test(String name,Runnable body) {
        try { body.run(); passed++; System.out.println("PASS "+name); }
        catch(AssertionError error) { failed++; System.out.println("FAIL "+name+": "+error.getMessage()); }
    }
    public static void main(String[] args) {
        test("center deadzone does not scroll",()-> {
            List<Integer> events=new ArrayList<>(); ScrollJoystick stick=new ScrollJoystick(events::add);
            stick.begin(50,100,0); stick.tick(32); stick.move(56); stick.tick(64);
            check(events.isEmpty(),"deadzone ignores small motion");
            check(stick.isActive(),"held center remains active");
        });
        test("held displacement scrolls repeatedly with bounded rate",()-> {
            List<Integer> events=new ArrayList<>(); ScrollJoystick stick=new ScrollJoystick(events::add);
            stick.begin(1000,100,0); stick.tick(50); stick.tick(100);
            check(events.equals(Arrays.asList(-60,-60)),"1200 units/s maximum, repeated without motion: "+events);
            check(stick.getDisplacement()==1f,"visual displacement clipped");
        });
        test("top sends positive Windows wheel units (scroll up) and bounds stalled timer",()-> {
            List<Integer> events=new ArrayList<>(); ScrollJoystick stick=new ScrollJoystick(events::add);
            stick.begin(-100,100,0); stick.tick(5000);
            check(events.equals(Arrays.asList(120)),"stalled UI has at most 100ms scroll budget: "+events);
        });
        test("release and cancellation immediately stop and spring to center",()-> {
            List<Integer> events=new ArrayList<>(); ScrollJoystick stick=new ScrollJoystick(events::add);
            stick.begin(100,100,0); stick.tick(50); stick.cancel(); stick.tick(100); stick.cancel();
            check(events.equals(Arrays.asList(-60)),"cancel stops future ticks");
            check(!stick.isActive()&&stick.getDisplacement()==0,"spring returns to center");
            stick.begin(50,100,200); stick.tick(250); check(events.size()==1,"new hold clears carry");
        });
        test("fractional rates accumulate and backward time is ignored",()-> {
            List<Integer> events=new ArrayList<>(); ScrollJoystick stick=new ScrollJoystick(events::add);
            stick.begin(60,100,100); stick.tick(99); stick.tick(101); stick.tick(120);
            check(events.size()==1&&events.get(0)==-1,"small rates carry across ticks: "+events);
        });
        System.out.println("ScrollJoystickTest: "+passed+" passed, "+failed+" failed");
        if(failed!=0) throw new AssertionError("scroll joystick tests failed");
    }
}
