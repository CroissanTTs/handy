import com.limelight.control.LocalPointer;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

public final class LocalPointerTest {
    private static int passed,failed;
    private static final class Pointer implements LocalPointer.Sink,LocalPointer.Listener {
        final List<String> events=new ArrayList<>(),positions=new ArrayList<>();
        final LocalPointer pointer=new LocalPointer(1920,1080,this,this);
        Pointer() { pointer.setReady(true); events.clear(); positions.clear(); }
        public void moveAbsolute(int x,int y) { events.add("move "+x+" "+y); }
        public void button(int button,boolean down) { events.add("button "+button+" "+down); }
        public void scroll(int vertical,int horizontal) { events.add("scroll "+vertical+" "+horizontal); }
        public void onPosition(int x,int y) { positions.add(x+" "+y); }
        void expect(String... expected) {
            if(!events.equals(Arrays.asList(expected))) throw new AssertionError("expected "+Arrays.toString(expected)+", got "+events);
            events.clear();
        }
    }
    private static void check(boolean value,String message) { if(!value) throw new AssertionError(message); }
    private static void test(String name,Runnable body) {
        try { body.run(); passed++; System.out.println("PASS "+name); }
        catch(AssertionError error) { failed++; System.out.println("FAIL "+name+": "+error.getMessage()); }
    }
    public static void main(String[] args) {
        test("local movement updates listener without network input",()-> {
            Pointer p=new Pointer(); p.pointer.move(10,-5); p.expect();
            check(p.pointer.getX()==970&&p.pointer.getY()==535,"starts at desktop center");
            check(p.positions.equals(Arrays.asList("970 535")),"listener sees local position");
        });
        test("click and wheel synchronize before every action",()-> {
            Pointer p=new Pointer(); p.pointer.move(10,-5); p.pointer.button(1,true); p.pointer.button(1,false); p.pointer.scroll(30,0);
            p.expect("move 970 535","button 1 true","move 970 535","button 1 false","move 970 535","scroll 30 0");
        });
        test("touch uses the indicated pixel for presses, live drags and scrolling",()-> {
            Pointer p=new Pointer();
            check(!p.pointer.target(-1,20)&&!p.pointer.target(0,1080),"reject letterbox and stale targets");
            check(p.pointer.target(405,270),"valid contact");
            p.expect();
            p.pointer.button(1,true);
            p.pointer.target(470,300);p.pointer.target(470,300);
            p.pointer.button(1,false);
            p.expect("move 405 270","button 1 true","move 470 300","move 470 300","button 1 false");
            p.pointer.target(620,330);p.pointer.scroll(120,0);
            p.expect("move 620 330","scroll 120 0");
            p.pointer.setReady(false);
            check(!p.pointer.target(8,10)&&p.pointer.getX()==620,"ignore detached input");
            p.expect();
        });
        test("held drag synchronizes movement and final release",()-> {
            Pointer p=new Pointer(); p.pointer.button(3,true); p.pointer.move(5,7); p.pointer.button(3,false); p.pointer.move(1,1);
            p.expect("move 960 540","button 3 true","move 965 547","move 965 547","button 3 false");
        });
        test("hover transition releases held buttons then synchronizes once",()-> {
            Pointer p=new Pointer(); p.pointer.button(1,true); p.expect("move 960 540","button 1 true");
            p.pointer.setHover(true); check(p.pointer.isHover(),"hover enabled");
            p.expect("move 960 540","button 1 false","move 960 540");
            p.pointer.move(1,2); p.expect("move 961 542"); p.pointer.setHover(false); p.expect("move 961 542");
            p.pointer.move(1,1); p.expect();
        });
        test("desktop bounds and overflow clip to physical coordinate domain",()-> {
            Pointer p=new Pointer(); p.pointer.move(Integer.MAX_VALUE,Integer.MIN_VALUE);
            check(p.pointer.getX()==1919&&p.pointer.getY()==0,"clips desktop edges without overflow");
            p.pointer.setDesktop(4096,4096,4095,4095); p.pointer.move(100,100);
            check(p.pointer.getX()==4095&&p.pointer.getY()==4095,"clips wire coordinate maximum");
            p.pointer.setDesktop(1,1,999,-1); check(p.pointer.getX()==0&&p.pointer.getY()==0,"single pixel desktop");
        });
        test("cancel releases only owned buttons exactly once",()-> {
            Pointer p=new Pointer(); p.pointer.button(1,false); p.pointer.button(2,true); p.pointer.button(1,true); p.pointer.button(1,true); p.pointer.button(3,true);
            p.pointer.cancel(); p.pointer.cancel();
            p.expect("move 960 540","button 1 true","move 960 540","button 3 true","move 960 540","button 1 false","move 960 540","button 3 false");
        });
        test("disconnect releases and blocks input until ready",()-> {
            Pointer p=new Pointer(); p.pointer.button(1,true); p.pointer.setReady(false); p.pointer.setReady(false);
            p.pointer.move(99,99); p.pointer.button(3,true); p.pointer.scroll(99,0);
            p.expect("move 960 540","button 1 true","move 960 540","button 1 false");
            p.pointer.setReady(true); p.pointer.button(3,false); p.expect();
            p.pointer.button(3,true); p.expect("move 960 540","button 3 true");
        });
        test("desktop replacement releases at old position and notifies new cursor",()-> {
            Pointer p=new Pointer(); p.pointer.button(1,true); p.events.clear();
            p.pointer.setDesktop(800,600,77,88); p.expect("move 960 540","button 1 false");
            check(p.pointer.getX()==77&&p.pointer.getY()==88,"initial cursor respected");
            check(p.positions.contains("77 88"),"new desktop position delivered");
        });
        test("remote cursor follows without echo and never interrupts a local hold",()-> {
            Pointer p=new Pointer(); p.pointer.setHover(true);p.events.clear();
            p.pointer.followRemote(20,30);p.expect();
            check(p.pointer.getX()==20&&p.pointer.getY()==30,"remote owner cursor follows locally");
            p.pointer.button(1,true);p.events.clear();p.pointer.followRemote(99,99);
            check(p.pointer.isHeld()&&p.pointer.getX()==20,"remote frame cannot cancel a held drag");p.expect();
            p.pointer.button(1,false);p.events.clear();p.pointer.followRemote(99,99);p.expect();
            check(p.pointer.getX()==99,"follow resumes after release");
        });
        System.out.println("LocalPointerTest: "+passed+" passed, "+failed+" failed");
        if(failed!=0) throw new AssertionError("local pointer tests failed");
    }
}
