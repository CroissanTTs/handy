import com.limelight.control.TrackpadInput;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

public final class TrackpadInputTest {
    private static int passed;
    private static int failed;

    private static final class Pad implements TrackpadInput.Sink {
        final List<String> events = new ArrayList<>();
        final TrackpadInput input = new TrackpadInput(this);
        Pad() { input.setReady(true); }
        public void move(int x, int y) { events.add("move " + x + " " + y); }
        public void button(int button, boolean down) { events.add("button " + button + " " + down); }
        public void scroll(int vertical, int horizontal) { events.add("scroll " + vertical + " " + horizontal); }
        void expect(String... expected) {
            if (!events.equals(Arrays.asList(expected))) {
                throw new AssertionError("expected " + Arrays.toString(expected) + ", got " + events);
            }
            events.clear();
        }
        void one(float x, float y, long time) { input.move(new int[]{7}, new float[]{x}, new float[]{y}, time); }
        void two(float x1, float y1, float x2, float y2, long time) {
            input.move(new int[]{7, 8}, new float[]{x1, x2}, new float[]{y1, y2}, time);
        }
        void addSecond(float x1, float y1, float x2, float y2, long time) {
            input.changePointers(new int[]{7, 8}, new float[]{x1, x2}, new float[]{y1, y2}, time);
        }
    }

    private static void check(boolean value, String message) { if (!value) throw new AssertionError(message); }
    private static void test(String name, Runnable body) {
        try { body.run(); passed++; System.out.println("PASS " + name); }
        catch (AssertionError error) { failed++; System.out.println("FAIL " + name + ": " + error.getMessage()); }
    }

    public static void main(String[] args) {
        test("full screen tap ignores small finger movement, another tap makes a double click", () -> {
            Pad p=new Pad(); p.input.setFullScreen(true);
            p.input.begin(7,50,60,0); p.one(51,59,70); p.input.end(80);
            p.input.begin(7,50,60,130); p.input.end(200);
            p.expect("button 1 true","button 1 false","button 1 true","button 1 false");
        });
        test("full screen two finger tap is one right click after both fingers lift", () -> {
            Pad p=new Pad(); p.input.setFullScreen(true);
            p.input.begin(7,20,50,0); p.addSecond(20,50,60,70,42);
            p.two(21,49,62,69,81); p.one(21,49,125); p.expect(); p.input.end(148);
            p.expect("button 3 true","button 3 false");
            p.input.begin(7,5,50,200);p.addSecond(5,50,20,60,232);
            p.two(15,50,30,60,266);p.one(15,50,270);p.input.end(280);p.expect();
        });
        test("full screen two finger wheel suppresses clicks and trailing finger motion", () -> {
            Pad p=new Pad(); p.input.setFullScreen(true);
            p.input.begin(7,20,50,0);p.addSecond(20,50,60,70,32);
            p.two(20,74,60,94,50);p.two(20,54,60,74,62);p.one(20,54,95);p.one(150,150,100);p.input.end(125);
            p.expect("scroll 120 0","scroll -120 0");
        });
        test("full screen hold arms drag, movement presses before first delta, cancel releases", () -> {
            Pad p=new Pad(); p.input.setFullScreen(true);p.input.begin(7,0,0,100);
            p.input.advanceTime(280);p.one(.5f,1,285);p.expect();
            p.one(10,0,290);p.one(12,3,330);p.input.cancelAll();p.input.end(360);
            p.expect("button 1 true","move 20 0","move 4 6","button 1 false");
            p.input.begin(7,0,0,500);p.one(9,0,680);p.input.end(990);
            p.expect("button 1 true","move 18 0","button 1 false");
            p.input.begin(7,5,5,1200);p.input.advanceTime(2100);p.input.end(2400);p.expect();
        });
        test("full screen movement before the hold threshold never latches later", () -> {
            Pad p=new Pad();p.input.setFullScreen(true);p.input.begin(7,0,0,0);
            p.one(5,0,179);p.one(15,3,500);p.input.end(700);
            p.expect("move 10 0","move 20 6");
        });
        test("full screen invalid extra fingers and revocation release without tap", () -> {
            Pad p=new Pad();p.input.setFullScreen(true);
            p.input.begin(7,0,0,0);p.addSecond(0,0,4,0,32);
            p.input.changePointers(new int[]{7,8,9},new float[]{0,4,8},new float[]{0,0,0},41);
            p.two(1,20,5,20,52);p.one(1,20,80);p.input.end(110);p.expect();
            p.input.begin(7,0,0,200);p.one(5,0,390);p.input.setReady(false);p.input.end(440);
            p.expect("button 1 true","move 10 0","button 1 false");
        });
        test("right corner tap and double tap use right button without long press drag", () -> {
            Pad p=new Pad(); p.input.begin(7,0,0,0,TrackpadInput.RIGHT); p.input.end(10);
            p.input.begin(7,0,0,20,TrackpadInput.RIGHT); p.input.end(30);
            p.expect("button 3 true","button 3 false","button 3 true","button 3 false");
            p.input.begin(7,0,0,40,TrackpadInput.RIGHT); p.input.advanceTime(600); p.input.end(610); p.expect();
        });
        test("relative movement", () -> {
            Pad p = new Pad(); p.input.begin(7, 10, 10, 0); p.one(14, 7, 10);
            p.expect("move 8 -6");
        });
        test("fractional movement carry", () -> {
            Pad p = new Pad(); p.input.begin(7, 0, 0, 0);
            p.one(.2f, -.2f, 10); p.one(.4f, -.4f, 20); p.one(.6f, -.6f, 30);
            p.expect("move 1 -1");
        });
        test("tap boundaries", () -> {
            Pad p = new Pad(); p.input.begin(7, 0, 0, 0); p.one(6, 0, 100); p.input.end(250);
            p.expect("move 12 0", "button 1 true", "button 1 false");
            p.input.begin(7, 0, 0, 300); p.input.end(551); p.expect();
            p.input.begin(7, 0, 0, 600); p.one(6.1f, 0, 610); p.one(0, 0, 620); p.input.end(630);
            p.expect("move 12 0", "move -12 0");
        });
        test("explicit clicks and double click", () -> {
            Pad p = new Pad(); p.input.click(TrackpadInput.RIGHT); p.input.doubleClick();
            p.expect("button 3 true", "button 3 false", "button 1 true", "button 1 false", "button 1 true", "button 1 false");
        });
        test("long press starts and ends drag", () -> {
            Pad p = new Pad(); p.input.begin(7, 0, 0, 0); p.input.advanceTime(499);
            p.expect(); p.input.advanceTime(500); check(p.input.isDragging(), "long press should drag");
            p.one(4, 2, 510); p.input.end(520);
            check(!p.input.isDragging(), "gesture drag must end");
            p.expect("button 1 true", "move 8 4", "button 1 false");
        });
        test("movement cancels long press", () -> {
            Pad p = new Pad(); p.input.begin(7, 0, 0, 0); p.one(7, 0, 100); p.input.advanceTime(600); p.input.end(700);
            p.expect("move 14 0"); check(!p.input.isDragging(), "motion must cancel long press");
        });
        test("drag latch ownership survives gesture end", () -> {
            Pad p = new Pad(); p.input.toggleDrag(); check(p.input.isDragging(), "latch must drag");
            p.input.begin(7, 0, 0, 0); p.input.end(100); p.input.click(3); p.input.doubleClick();
            p.expect("button 1 true"); p.input.toggleDrag(); p.expect("button 1 false");
        });
        test("manual hold survives gesture and latch release", () -> {
            Pad p = new Pad(); p.input.setManualButton(1, true); p.input.toggleDrag(); p.input.toggleDrag();
            p.input.begin(7, 0, 0, 0); p.one(2, 0, 50); p.input.end(100);
            p.input.click(3); p.input.doubleClick(); p.input.setManualButton(1, false);
            p.expect("button 1 true", "move 4 0", "button 1 false");
        });
        test("gesture ownership survives manual release", () -> {
            Pad p = new Pad(); p.input.begin(7, 0, 0, 0); p.input.advanceTime(500);
            p.input.setManualButton(1, true); p.input.setManualButton(1, false); p.input.end(600);
            p.expect("button 1 true", "button 1 false");
        });
        test("manual right suppresses taps", () -> {
            Pad p = new Pad(); p.input.setManualButton(3, true); p.input.begin(7, 0, 0, 0); p.input.end(20);
            p.input.click(1); p.input.setManualButton(3, false); p.expect("button 3 true", "button 3 false");
        });
        test("natural scroll follows both fingers across reordered IDs, never drags", () -> {
            Pad p = new Pad(); p.input.begin(7, 0, 0, 0); p.addSecond(0, 0, 10, 10, 10);
            p.two(2, -22, 12, -12, 20);
            p.input.move(new int[]{8, 7}, new float[]{13, 3}, new float[]{8, -2}, 30); p.input.end(40);
            p.expect("scroll -120 0", "scroll 120 0");
        });
        test("two finger scroll filters jitter and retains fractional steps", () -> {
            Pad p = new Pad(); p.input.begin(7, 0, 0, 0); p.addSecond(0, 0, 0, 0, 10);
            p.two(20,1,20,1,15); p.two(60,-1,60,-1,18); p.expect();
            p.two(60,2.1f,60,2.1f,20); p.two(60,2.2f,60,2.2f,30); p.input.end(40);
            p.expect("scroll 1 0");
        });
        test("lifting fingers separately never nudges cursor or clicks; next gesture works", () -> {
            Pad p = new Pad(); p.input.begin(7, 0, 0, 0); p.addSecond(0, 0, 100, 100, 10);
            p.two(0,12,100,112,15);
            p.input.changePointers(new int[]{8}, new float[]{100}, new float[]{100}, 20);
            p.input.move(new int[]{8}, new float[]{102}, new float[]{99}, 30); p.input.end(40);
            p.input.begin(7,0,0,50); p.one(9,3,60); p.input.end(70);
            p.expect("scroll 60 0", "move 18 6");
        });
        test("two finger tap, horizontal swipe and pinch send no buttons or movement", () -> {
            Pad p = new Pad(); p.input.begin(7,10,10,0,TrackpadInput.RIGHT);
            p.addSecond(10,10,20,20,5); p.input.end(20);
            p.input.begin(7,10,10,50); p.addSecond(10,10,20,20,55);
            p.two(60,10,70,20,60); p.two(30,0,100,30,75);
            p.input.advanceTime(600); p.input.end(700); p.expect();
        });
        test("ID replacement rebases and suppresses tap", () -> {
            Pad p = new Pad(); p.input.begin(7, 0, 0, 0);
            p.input.move(new int[]{9}, new float[]{500}, new float[]{500}, 10);
            p.input.move(new int[]{9}, new float[]{501}, new float[]{500}, 15); p.input.end(20); p.expect("move 2 0");
        });
        test("four fingers suppress remainder", () -> {
            Pad p = new Pad(); p.input.begin(7, 0, 0, 0);
            p.input.changePointers(new int[]{7, 8, 9, 10}, new float[]{0, 0, 0, 0}, new float[]{0, 0, 0, 0}, 10);
            p.input.changePointers(new int[]{7}, new float[]{0}, new float[]{0}, 20); p.one(10, 10, 30);
            p.input.advanceTime(600); p.input.end(610); p.expect();
            p.input.begin(7, 0, 0, 700); p.input.end(710); p.expect("button 1 true", "button 1 false");
        });
        test("two finger scroll does not own or release a manual button", () -> {
            Pad p=new Pad(); p.input.setManualButton(1,true); p.input.begin(7,0,0,0);
            p.addSecond(0,0,10,10,10); check(!p.input.isDragging(),"no drag on second finger");
            p.input.changePointers(new int[]{7},new float[]{0},new float[]{0},20);
            p.expect("button 1 true"); p.input.setManualButton(1,false); p.expect("button 1 false");
        });
        test("centroid controls wheel when new pointer is array first", () -> {
            Pad p=new Pad(); p.input.begin(7,10,20,0);
            p.input.changePointers(new int[]{8,7},new float[]{100,10},new float[]{100,20},10);
            p.input.move(new int[]{8,7},new float[]{120,11},new float[]{130,22},20); p.input.end(30);
            p.expect("scroll 84 0");
        });
        test("third finger rebases without a jump and preserves vertical scrolling", () -> {
            Pad p=new Pad(); p.input.begin(7,0,0,0); p.addSecond(0,0,0,0,10);
            p.input.changePointers(new int[]{7,8,9},new float[]{0,0,0},new float[]{0,0,90},20);
            p.input.move(new int[]{7,8,9},new float[]{50,50,50},new float[]{4,4,94},30); p.input.end(40);
            p.expect("scroll 12 0");
        });
        test("pointer replacement rebases scroll without a jump", () -> {
            Pad p=new Pad(); p.input.begin(7,0,0,0); p.addSecond(0,0,10,10,10);
            p.input.changePointers(new int[]{9,8},new float[]{500,10},new float[]{500,10},20);
            p.input.move(new int[]{8,9},new float[]{12,501},new float[]{11,500},30); p.input.end(40);
            p.expect();
        });
        test("adding a finger during long press releases drag before scrolling", () -> {
            Pad p=new Pad(); p.input.begin(7,0,0,0); p.input.advanceTime(500);
            p.addSecond(0,0,10,10,600); p.two(0,12,10,22,610);
            p.input.cancelAll(); p.input.end(620);
            p.expect("button 1 true","button 1 false","scroll 60 0");
        });
        test("cancel releases each owned button exactly once", () -> {
            Pad p = new Pad(); p.input.setManualButton(1, true); p.input.setManualButton(3, true);
            p.input.toggleDrag(); p.input.begin(7, 0, 0, 0); p.input.cancelAll(); p.input.cancelAll(); p.input.end(100);
            p.expect("button 1 true", "button 3 true", "button 1 false", "button 3 false");
            check(!p.input.isDragging(), "cancel clears drag");
        });
        test("disconnect releases and reconnect starts clean", () -> {
            Pad p = new Pad(); p.input.toggleDrag(); p.input.setReady(false); p.input.setReady(false);
            p.input.click(1); p.input.setManualButton(1, true); p.input.toggleDrag(); p.input.begin(7, 0, 0, 0);
            p.one(10, 10, 10); p.input.advanceTime(600); p.input.end(610);
            p.expect("button 1 true", "button 1 false"); check(!p.input.isDragging(), "offline controls stay cleared");
            p.input.setReady(true); p.input.click(3); p.expect("button 3 true", "button 3 false");
        });
        test("initial not-ready suppresses all input", () -> {
            Pad p = new Pad(); p.input.setReady(false); p.input.click(1); p.input.doubleClick();
            p.input.setManualButton(3, true); p.input.toggleDrag(); p.input.begin(7, 0, 0, 0); p.one(10, 10, 10);
            p.input.advanceTime(500); p.input.end(600); p.expect();
            p.input.setReady(true); p.input.click(1); p.expect("button 1 true", "button 1 false");
        });
        System.out.println("TrackpadInputTest: " + passed + " passed, " + failed + " failed");
        if (failed != 0) throw new AssertionError(failed + " trackpad tests failed");
    }
}
