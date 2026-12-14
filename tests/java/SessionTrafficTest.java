import com.limelight.control.SessionTraffic;

public class SessionTrafficTest {
    static void check(boolean condition, String message) { if (!condition) throw new AssertionError(message); }
    static void near(double a, double b, String message) { check(Math.abs(a-b)<0.00001,message+": "+a); }
    public static void main(String[] args) {
        SessionTraffic meter=new SessionTraffic();
        meter.start(1000,10000,20000);
        SessionTraffic.Snapshot value=meter.sample(1500,10500,20200);
        near(value.downBytesPerSecond,1000,"Actual elapsed down rate"); near(value.upBytesPerSecond,400,"Actual elapsed up rate");
        check(value.downBytes==500 && value.upBytes==200,"Only this session's deltas");
        value=meter.sample(3500,12500,20600);
        near(value.downBytesPerSecond,1000,"Long sampling interval");
        check(value.downBytes==2500 && value.upBytes==600,"Cumulative counts");
        value=meter.stop(4000,13000,20700);
        check(!value.running && value.downBytes==3000,"Final counter captured"); near(value.downBytesPerSecond,0,"Stopped rate");
        check(meter.sample(9000,99000,99000).downBytes==3000,"Ended session frozen");
        meter.start(10000,99000,99000);
        check(meter.sample(11000,100000,99010).downBytes==1000,"Reconnect resets totals");
        value=meter.sample(11000,200000,200000);
        check(value.downBytes==1000,"Equal timestamps do not consume sample");
        value=meter.sample(12000,101000,99020);
        near(value.downBytesPerSecond,1000,"No spike after skipped timestamp");
        value=meter.sample(13000,-1,99030);
        check(value.downBytes==-1 && value.downBytesPerSecond==-1,"Unsupported isn't zero");
        value=meter.sample(14000,102000,99040);
        check(value.downBytes==-1 && value.downBytesPerSecond==-1,"Unsupported gap has unknown rate, total stays unknown");
        value=meter.sample(15000,102500,99050);
        near(value.downBytesPerSecond,500,"Rates recover after unsupported gap");
        check(value.upBytes==50,"One bad direction doesn't corrupt the other");
        meter.start(0,1000,1000); meter.sample(1000,2000,2000);
        value=meter.sample(2000,1500,2100);
        check(value.downBytes==-1 && value.downBytesPerSecond==-1,"Counter rollback rate is unknown");
        meter.start(0,0,0); value=meter.rebaseRates(100000,50000000L,1000);
        check(value.downBytes==50000000L && value.downBytesPerSecond==-1,"UI resume keeps total, rate waits for new interval");
        value=meter.sample(101000,51000000L,1200); near(value.downBytesPerSecond,1000000,"Fresh sample after resume");
        meter.start(0,2000,1000);
        value=meter.sample(1000,202000,1000+256+128);
        check(value.upBytes==384 && value.upBytesPerSecond==384,"UID total includes media feedback and independent keyboard traffic");
        value=meter.rebaseRates(13000,202800,139384);
        check(value.downBytes==200800 && value.upBytes==138384 && value.upBytesPerSecond==-1,
                "file upload during an overlay pause must stay in the application total without a bogus rate");
        meter.start(0,Long.MAX_VALUE-10000,Long.MAX_VALUE-10000);
        check(meter.sample(1000,Long.MAX_VALUE-9000,Long.MAX_VALUE-9500).downBytes==1000,"Long counters do not overflow");
        check(SessionTraffic.formatBytes(1000000).equals("1.0 MB"),"Decimal data units");
        check(SessionTraffic.formatBytes(-1).equals("--"),"Unsupported units");
        System.out.println("SessionTrafficTest passed");
    }
}
