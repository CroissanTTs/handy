import com.limelight.control.TiltPointer;
import java.util.ArrayList;

/** Deterministic angles and clocks only; no real sensors or input. */
public final class TiltPointerTest {
    static void check(boolean ok,String message) { if(!ok) throw new AssertionError(message); }
    public static void main(String[] args) {
        ArrayList<int[]> moves=new ArrayList<>();
        TiltPointer p=new TiltPointer((x,y)->moves.add(new int[]{x,y}));
        p.sample(0,0,0);p.sample(25,25,64);
        check(moves.isEmpty(),"disabled tilt must never emit");
        p.setActive(true);p.sample(10,20,100);p.sample(12.9,22.9,164);
        check(moves.isEmpty(),"first sample calibrates and 3 degree deadzone suppresses drift");
        p.sample(35,20,228);
        check(moves.size()==1&&moves.get(0)[0]==57&&moves.get(0)[1]==0,"full tilt is bounded to 900 px/s");
        p.sample(35,20,10000);
        check(moves.get(1)[0]==58,"long gap must cap dt at 64ms and carry fractional pixels");
        p.calibrate();p.sample(-175,20,10064);p.sample(179,20,10128);
        check(moves.get(2)[0]<0&&moves.get(2)[0]>-5,"angles wrap through +/-180 with nonlinear small motion");
        p.calibrate();p.sample(0,0,10140);p.sample(25,25,10204);
        int[] diagonal=moves.get(moves.size()-1);
        check(Math.hypot(diagonal[0],diagonal[1])<=58,"diagonal speed must remain within 900px/s total");
        p.setActive(false);int count=moves.size();p.sample(0,0,10200);
        check(moves.size()==count,"inactive state stops output");
        p.setActive(true);p.sample(0,0,10300);p.sample(25,0,10300);
        check(moves.size()==count,"reenabling recalibrates and duplicate timestamp cannot move");
        p.sample(Double.NaN,0,10320);p.sample(25,0,10364);
        check(moves.size()==count+1,"invalid angle does not poison calibration");
        p.calibrate();p.sample(0,0,10400);int base=moves.size();
        for(int i=1;i<=60;i++) p.sample(4,0,10400+i*16);
        check(moves.size()>base,"subpixel motion must accumulate");
        System.out.println("TiltPointerTest passed: calibration, deadzone, nonlinear speed, dt cap, carry, lifecycle and invalid data");
    }
}
