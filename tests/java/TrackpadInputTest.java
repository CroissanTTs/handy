import com.limelight.control.TrackpadInput;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

public final class TrackpadInputTest {
    private static int passed;
    private static int failed;

    private static final class Pad implements TrackpadInput.Sink {
        final List<String> events = new ArrayList<>();
        final List<float[]> zooms = new ArrayList<>();
        final TrackpadInput input = new TrackpadInput(this,
                (x,y,u,v,k) -> zooms.add(new float[]{x,y,u,v,k}));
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

    // Same paths as Apple's handy-78-scroll.json. Exercise the actual touch
    // resolver (including density-independent movement), not a timing model.
    private static void trace(int hz,int speed,boolean fine,boolean lateral,boolean direct) {
        Pad p=new Pad(); p.input.setFullScreen(true);
        p.input.setDesktopScroll(fine);
        int[] targets={0};
        if(direct)p.input.setDirect((x,y)->{targets[0]++;return x==90&&y==200;});
        p.input.begin(7,40,200,0); p.addSecond(40,200,140,200,0);
        int turn=112*hz/speed,first=0,reverse=0,packets=0,units=0,early=0,total=0;
        for(int tick=1;tick<=2*turn;tick++){
            float d=(float)Math.min(tick,2*turn-tick)*speed/hz;
            float dx=lateral?d:0,dy=lateral?0:d;
            long time=Math.round(1000.0*tick/hz);
            p.two(40+dx,200+dy,140+dx,200+dy,time);
            if(tick==2*turn)p.input.end(time);
            for(String event:p.events){
                String[] words=event.split(" ");
                check(words[0].equals("scroll")&&"0".equals(words[lateral?1:2]),"unexpected "+event);
                int delta=lateral?-Integer.parseInt(words[2]):Integer.parseInt(words[1]);
                check(delta!=0 && (delta>0)==(tick<=turn) && Math.abs(delta)<=480,"wrong direction "+event);
                if(!fine)check(delta%120==0,"fractional detent");
                if(first==0)first=tick;
                if(delta>0){
                    if(tick*4<=hz)early++;
                    packets++; units+=delta;
                }else if(reverse==0)reverse=tick-turn;
                total+=delta;
            }
            p.events.clear();
        }
        check(p.zooms.isEmpty()&&targets[0]==(direct?1:0),"pinch or target moved");
        int expectedFirst=((fine?8:24)*hz+speed-1)/speed;
        check(first==expectedFirst&&reverse>0&&total==0,"missing start, reversal or return");
        int index=Integer.numberOfTrailingZeros(speed/60);
        if(fine) {
            check(packets==new int[]{105,53,27,14,7}[index],"fine packet count "+packets);
            check(early==new int[]{8,12,14,14,7}[index],"first quarter "+early);
            check(units==(hz>60&&speed==960?520:560),"wrong fine distance");
            check(reverse==(hz==240&&speed==960?3:hz/60),"wrong fine reversal");
        }else{
            check(units==480&&packets==4&&reverse==(40*hz+speed-1)/speed,"wrong notches");
        }
        if(!lateral&&!direct)System.out.printf(java.util.Locale.ROOT,
            "A052 %s %d %d %.1f %.1f %d %d %d%n",fine?"fine":"notched",hz,speed,
            first*1000.0/hz,reverse*1000.0/hz,early,packets,units);
    }

    public static void main(String[] args) {
        test("PC gestures follow the 15 Apple 78 reference paths on either axis",()->{
            for(int hz:new int[]{60,120,240}) for(int speed:new int[]{60,120,240,480,960})
                for(boolean fine:new boolean[]{false,true}) for(boolean x:new boolean[]{false,true})
                    for(boolean direct:new boolean[]{false,true})trace(hz,speed,fine,x,direct);
        });
        test("fine scroll retains a short stroke, flushes on lift but drops cancellation and mode changes",()->{
            for(int which=0;which<5;which++){
                Pad p=new Pad(); p.input.setFullScreen(true);p.input.setDesktopScroll(true);
                p.input.begin(7,40,200,0);p.addSecond(40,200,140,200,0);
                p.two(40,208,140,208,33);p.expect("scroll 40 0");
                p.two(40,212,140,212,36);p.expect();
                if(which==0){p.input.end(38);p.expect("scroll 20 0");}
                if(which==1){
                    p.input.changePointers(new int[]{7},new float[]{40},new float[]{212},38);
                    p.expect("scroll 20 0");p.input.end(40);
                }
                if(which==2)p.input.cancelAll();
                if(which==3)p.input.setDesktopScroll(false);
                if(which==4)p.input.setReady(false);
                p.input.end(80);p.expect();
            }
        });
        test("a 12 dp stroke targets exactly once in fine mode, never before a detent",()->{
            for(boolean fine:new boolean[]{false,true}) {
                Pad p=new Pad(); p.input.setFullScreen(true);p.input.setDesktopScroll(fine);
                p.input.setDirect((x,y)->{p.events.add("target");return true;});
                p.input.begin(7,40,200,0);p.addSecond(40,200,140,200,0);
                p.two(40,212,140,212,16);
                p.input.end(32);
                if(fine)p.expect("target","scroll 60 0");
                else p.expect();
            }
        });
        test("staggered scrolling matches parallel contacts for both axes and input modes",()->{
            for(boolean direct:new boolean[]{false,true}) for(boolean fine:new boolean[]{false,true})
            for(boolean horizontal:new boolean[]{false,true}) for(int sign:new int[]{1,-1}) {
                List<String> reference=null;
                for(boolean drift:new boolean[]{false,true}) {
                    Pad p=new Pad();p.input.setFullScreen(true);p.input.setDesktopScroll(fine);
                    if(direct)p.input.setDirect((x,y)->{
                        check(x==220&&y==220,"first position changed");p.events.add("target");return true;
                    });
                    p.input.begin(7,180,220,0);p.addSecond(180,220,260,220,0);
                    int tick=0;
                    for(int step:new int[]{4,12,24,32,0}) {
                        tick++;
                        int dx=horizontal?step*sign:0,dy=horizontal?0:step*sign;
                        int jitter=drift?(tick==1?3:tick==2?4:5):0;
                        int lead=drift&&!horizontal&&tick==1?4*sign:0;
                        float x=180+dx-jitter,y=220+dy+lead,u=260+dx+jitter,v=220+dy-lead;
                        if(drift&&tick%2!=0)p.input.move(new int[]{8,7},new float[]{u,x},new float[]{v,y},tick*17);
                        else p.two(x,y,u,v,tick*17);
                    }
                    p.input.end(110);
                    check(p.zooms.isEmpty()&&!p.events.isEmpty(),"drift should scroll");
                    if(reference==null)reference=new ArrayList<>(p.events);
                    else check(reference.equals(p.events),"staggered scroll lost its first delta");
                }
            }
        });
        test("ambiguous start waits at the initial focus and later delivers the whole movement",()->{
            Pad p=new Pad();p.input.setFullScreen(true);p.input.setDesktopScroll(true);
            p.input.setDirect((x,y)->{check(x==180&&y==190,"wrong origin");return true;});
            p.input.begin(7,155,160,0);p.addSecond(155,160,205,220,0);
            p.two(155,160,205,234,10);p.expect();check(p.zooms.isEmpty(),"premature zoom");
            p.input.move(new int[]{8,7},new float[]{205,155},new float[]{239,189},30);
            p.expect("scroll 120 0");
            p.two(120,189,240,239,50);p.input.end(60);p.expect();
            check(p.zooms.isEmpty(),"switched intent after scroll lock");
        });
        test("opposing fingers wait through six dp then scale locally from the initial span",()->{
            for(int sign:new int[]{-1,1}){
                Pad p=new Pad();p.input.setFullScreen(true);p.input.setDesktopScroll(true);
                p.input.begin(7,170,220,0);p.addSecond(170,220,250,220,0);
                p.two(170-3*sign,220,250+3*sign,220,10);
                check(p.zooms.isEmpty(),"a six dp change should wait");
                p.two(170-6*sign,220,250+6*sign,220,20);
                check(p.zooms.size()==1&&Math.abs(p.zooms.get(0)[4]-(1+.15*sign))<.0001,"initial scale");
                p.two(170-6*sign,240,250+6*sign,240,40);p.input.end(56);
                p.expect();check(p.zooms.size()==2,"local pan follows pinch");
            }
        });
        test("PC scrolling keeps pinch local, reorders fingers and caps abrupt jumps",()->{
            Pad p=new Pad();p.input.setFullScreen(true);p.input.setDesktopScroll(true);
            p.input.begin(7,40,200,0);p.addSecond(40,200,140,200,0);
            p.two(10,200,170,200,16);p.two(20,220,180,220,32);
            p.input.end(48);p.expect(); check(!p.zooms.isEmpty(),"pinch was sent to host");
            p.input.begin(7,40,200,60);p.addSecond(40,200,140,200,60);
            p.input.move(new int[]{8,7},new float[]{140,40},new float[]{410,410},80);
            p.two(40,410,140,410,110);p.input.end(120);p.expect("scroll 480 0");
        });
        test("a sustained eight-dp per second glide wins over a 180 ms hold and reverses exactly",()->{
            for(int sign:new int[]{1,-1}) for(int hz:new int[]{15,30,60,120}){
                Pad p=new Pad();p.input.setFullScreen(true);
                p.input.begin(7,50,120,0);
                int moved=0;
                for(int tick=1;tick<=2*hz;tick++){
                    long now=tick*1000L/hz;
                    p.one(50,120+sign*8f*Math.min(tick,2*hz-tick)/hz,now);
                    for(String event:p.events) {
                        check(event.startsWith("move 0 "), "drift must not press a button: "+event);
                        int next=Integer.parseInt(event.substring(7));
                        check(Integer.signum(next)==(tick<=hz?sign:-sign),"reversed in the wrong direction");
                        moved+=next;
                    }
                    p.events.clear();
                    if(tick==hz)check(moved==16*sign,"subpixel slow movement lost");
                }
                check(!p.input.end(2010)&&moved==0,"swipe ended at the wrong point");
                p.expect();
            }
        });
        test("touch correction before lift stays a tap and cannot arm a delayed drag",()->{
            Pad p=new Pad();p.input.setFullScreen(true);
            p.input.begin(7,30,30,0);p.one(30,30.5f,50);p.one(30,29,101);p.one(30,29,145);
            p.input.end(160);p.expect("button 1 true","button 1 false");
            p.input.begin(7,50,50,300);p.one(50.5f,50,390);
            p.input.move(new int[]{7},new float[]{52},new float[]{50},465,true);
            p.input.end(465);p.expect("button 1 true","button 1 false");
        });
        test("direct touch places tap, drag, right click and wheel without synthetic relative deltas",()->{
            Pad p=new Pad();p.input.setFullScreen(true);
            p.input.setDirect((x,y)->{
                if(x<0||y<0||x>=100||y>=100)return false;
                p.events.add("at "+(int)x+" "+(int)y);
                return true;
            });
            p.input.begin(7,30,35,0);p.one(31,36,40);p.input.end(120);
            p.expect("at 30 35","button 1 true","button 1 false");
            p.input.begin(7,10,10,500);p.one(17,10,520);p.one(50,21,600);
            p.one(124,20,630);p.input.end(640);
            p.expect("at 10 10","button 1 true","at 17 10","at 50 21","button 1 false");
            p.input.begin(7,20,30,700);p.addSecond(20,30,60,50,730);p.one(21,31,760);p.input.end(780);
            p.expect("at 40 40","button 3 true","button 3 false");
            p.input.begin(7,20,20,800);p.addSecond(20,20,60,40,830);
            p.two(20,44,60,64,870);p.two(20,24,60,44,900);p.input.end(920);
            p.expect("at 40 30","scroll 120 0","scroll -120 0");
            p.input.begin(7,20,35,1000);p.addSecond(20,35,60,35,1040);
            p.two(10,35,70,35,1080);p.input.end(1100);p.expect();
            check(p.zooms.size()==1,"direct pinch must still zoom only the local display");
            p.input.begin(7,102,50,1200);p.input.end(1280);p.expect();
            p.input.begin(7,30,30,1300);p.one(40,30,1380);p.input.setDirect(null);p.input.end(1440);
            p.expect("at 30 30","button 1 true","at 40 30","button 1 false");
        });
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
            check(p.zooms.isEmpty(),"a parallel wheel gesture must not zoom");
        });
        test("full screen scrolling starts after both fingers move eight dp and retains signed units", () -> {
            Pad p=new Pad(); p.input.setFullScreen(true);
            p.input.begin(7,0,0,0); p.addSecond(0,0,100,0,10);
            p.two(0,7,100,7,20); p.expect();
            p.two(0,8,100,8,30); p.expect("scroll 24 0");
            p.two(0,24,100,24,40); p.expect("scroll 96 0");
            p.two(0,4,100,4,50); p.input.end(60); p.expect("scroll -120 0");
        });
        test("A-052: 60 Hz, 120 dp per second, turn at 112 dp without a pause", () -> {
            for (int sign : new int[]{1, -1}) {
                Pad p=new Pad(); p.input.setFullScreen(true);
                p.input.begin(7,40,200,0); p.addSecond(40,200,140,200,0);
                int forward=0, back=0, signed=0;
                for(int i=1;i<=112;i++) {
                    int y=200+2*sign*Math.min(i,112-i);
                    p.two(40,y,140,y,Math.round(i*1000.0/60));
                    if(i<4){p.expect();continue;}
                    int amount=sign*(i==4?24:i<=56?12:-12);
                    p.expect("scroll "+amount+" 0");
                    if(i<=56)forward++;else back++;
                    signed+=amount;
                }
                check(forward==53 && back==56 && signed==-sign*24, "only the initial 4 dp slop is consumed");
                p.one(40,200,1870);p.input.end(1880);p.input.advanceTime(2080);p.expect();
                check(p.zooms.isEmpty(),"parallel directions must not zoom");
            }
        });
        test("asymmetric pinch owns focus, midpoint drift and both lifts without host input", () -> {
            Pad p=new Pad(); p.input.setFullScreen(true);
            p.input.begin(7,20,40,0);p.addSecond(20,40,20,80,20);
            p.two(20,40,20,91,40); // one stationary contact is still ambiguous
            check(p.zooms.isEmpty(),"stationary finger should wait");
            p.input.move(new int[]{8,7},new float[]{25,25},new float[]{123,43},51);
            p.two(45,83,45,163,65); // parallel motion pans once zoom owns the gesture
            p.input.changePointers(new int[]{8},new float[]{45},new float[]{163},85);
            p.input.move(new int[]{8},new float[]{210},new float[]{510},99);
            check(!p.input.end(117),"pinch cannot be a click");p.expect();
            check(p.zooms.size()==2,"expected two local transforms after intent");
            float[] first=p.zooms.get(0),last=p.zooms.get(1);
            check(first[0]==20 && first[1]==60 && first[2]==25 && first[3]==83,"original focus after reorder");
            check(Math.abs(first[4]-2)<.0001f && last[4]==1,"scale composes, pan keeps scale");
            p.input.begin(7,0,0,130);p.input.end(175);
            p.expect("button 1 true","button 1 false");
        });
        test("slow pinch after a stationary hold and late second finger stays local", () -> {
            Pad p=new Pad(); p.input.setFullScreen(true);
            p.input.begin(7,50,20,0); p.addSecond(50,20,50,120,600);
            p.two(50,22,50,118,650);p.two(50,30,50,96,700);p.two(50,36,50,84,720);
            p.one(50,36,736);p.one(250,225,790);p.input.end(830);p.expect();
            check(p.zooms.size()==2 && p.zooms.get(0)[4]<1,"pinch-in after long hold");
        });
        test("a small spread cannot turn into a right click when released early", () -> {
            Pad p=new Pad(); p.input.setFullScreen(true);
            p.input.begin(7,10,30,0);p.addSecond(10,30,80,30,10);
            p.two(7,30,83,30,20);p.one(7,30,35);p.input.end(44);p.expect();
            check(p.zooms.isEmpty(),"wait below the pinch threshold");
        });
        test("pinch cancel, third finger and disconnection swallow stale motion", () -> {
            Pad p=new Pad();p.input.setFullScreen(true);
            for (int i=0;i<3;i++) {
                p.input.begin(7,0,0,0);p.addSecond(0,0,50,50,10);p.two(0,0,80,65,30);
                if (i==0) p.input.cancelAll();
                if (i==1) p.input.changePointers(new int[]{7,8,9},new float[]{0,80,90},new float[]{0,65,80},44);
                if (i==2) { p.input.setReady(false);p.input.setReady(true); }
                p.two(0,20,80,85,75);p.one(0,20,85);p.input.end(112);p.expect();
            }
            check(p.zooms.size()==3,"no stale zoom callbacks after interruptions");
        });
        test("one stationary contact and diagonal drift cannot start the wheel", () -> {
            Pad p=new Pad();p.input.setFullScreen(true);
            p.input.begin(7,0,0,0);p.addSecond(0,0,130,0,10);
            p.two(0,0,130,12,20);p.two(0,0,151,26,37);p.two(0,40,151,66,54);
            p.input.end(60);p.expect();
            check(!p.zooms.isEmpty(),"deferred asymmetric spread must eventually zoom");
        });
        test("a small initial parallel drift does not prematurely commit a pinch to wheel", () -> {
            Pad p=new Pad(); p.input.setFullScreen(true);
            p.input.begin(7,100,100,0);p.addSecond(100,100,200,100,15);
            p.two(100,106,200,107,40);
            p.two(95,109,208,110,60);p.two(85,140,220,140,71);
            p.one(85,140,81);p.input.end(105);p.expect();
            check(p.zooms.size()==1,"ambiguous drift must wait for a clear spread");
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
