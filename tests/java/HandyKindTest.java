import com.limelight.control.HandyKind;

public final class HandyKindTest {
    private static void expect(String wanted, String actual) {
        if (!wanted.equals(actual)) throw new AssertionError(wanted + " != " + actual);
    }

    public static void main(String[] args) {
        expect("android", HandyKind.detect(false, 411, ""));
        expect("android", HandyKind.detect(false, 0, null));
        expect("droidpad", HandyKind.detect(false, 600, ""));
        expect("fold", HandyKind.detect(true, 411, ""));
        expect("fold", HandyKind.detect(true, 812, ""));
        expect("fold", HandyKind.detect(false, 389, "SM-F9460"));
        expect("fold", HandyKind.detect(false, 683, "Pixel Fold"));
        expect("fold", HandyKind.detect(false, 450, "Galaxy Z Flip 6"));
        expect("android", HandyKind.detect(false, 390, "SM-G998B"));
        expect("android", HandyKind.detect(false, 389, "I named it a Fold"));
        expect("droidpad", HandyKind.detect(false, 800, "tablet"));
        expect("android", HandyKind.local("server", "android"));
        expect("matepad", HandyKind.local("matepad", "droidpad"));
        expect("fold", HandyKind.local("auto", "fold"));
        expect("unknown", HandyKind.merge(null, "ipad"));
        expect("unknown", HandyKind.merge(null, "../server"));
        expect("tower", HandyKind.merge("tower", "pc"));
        expect("tower", HandyKind.merge("tower", null));
        expect("neo", HandyKind.merge("neo", "mac"));
        expect("server", HandyKind.merge("pc", "server"));
        expect("mac", HandyKind.merge("tower", "mac"));
        expect("laptop", HandyKind.merge("mac", "laptop"));
        expect("unknown", HandyKind.merge("harmony", "invalid"));
        expect("unknown", HandyKind.merge(null, null));
        System.out.println("HandyKindTest passed");
    }
}
