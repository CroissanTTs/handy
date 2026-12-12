import com.limelight.control.HostAddress;
import com.limelight.control.Macro;
import com.limelight.control.PanelInput;
import java.util.*;

public class ControlCoreTest {
    static void check(boolean value, String message) { if (!value) throw new AssertionError(message); }
    static void reject(Runnable code) { try { code.run(); } catch (IllegalArgumentException expected) { return; } throw new AssertionError("accepted invalid input"); }
    public static void main(String[] args) throws Exception {
        HostAddress a = HostAddress.parseQr("lanremote://add?host=100.88.1.2&port=47989");
        check(a != null && a.authority().equals("100.88.1.2:47989"), "QR host must be parsed");
        HostAddress scan = HostAddress.parseQr("lanremote://add?host=100.88.1.2&port=47989&fp=" + "ab".repeat(32));
        check(HostAddress.parseManual("100.88.1.2", scan).fingerprint.equals(scan.fingerprint), "retry retains the scanned fingerprint for the same endpoint");
        check(HostAddress.parseManual("100.88.1.3:47989", scan).fingerprint == null, "an edited endpoint cannot inherit another machine's fingerprint");
        reject(() -> HostAddress.parseManual("10.0.0.1:70000", null));
        reject(() -> HostAddress.parseManual("host/path", null));
        check(HostAddress.parseQr("lanremote://add?host=100.88.1.2&port=47989&fp=" + "ab".repeat(32)).fingerprint.equals("ab".repeat(32)), "QR fingerprint preserved");
        reject(() -> HostAddress.parseQr("lanremote://add?host=100.88.1.2&port=47989&fp=wrong"));
        check(HostAddress.parseQr("lanremote://add?host=%3A%3A1&port=65535").authority().equals("[::1]:65535"), "IPv6");
        for (String bad : Arrays.asList("https://add?host=a&port=1", "lanremote://add?host=a@evil&port=1", "lanremote://add?host=a/b&port=1", "lanremote://add?host=a&port=0", "lanremote://add?host=a&port=65536", "lanremote://add/x?host=a&port=1", "lanremote://add?host=a&host=b&port=1", "lanremote://add?host=a&port=1&password=x")) reject(() -> HostAddress.parseQr(bad));
        Macro m = Macro.parse("key CTRL+S\nwait 200\ntext 你好 👋");
        check(m.steps.size() == 3, "parse three macro steps");
        reject(() -> Macro.parse("exec calc.exe"));
        reject(() -> Macro.parse("wait 60001"));
        reject(() -> Macro.parse("wait 30001\nwait 30000"));
        reject(() -> Macro.parse("key CTRL+A+B"));
        reject(() -> Macro.parse("key CTRL+CTRL+S"));
        reject(() -> Macro.parse(String.join("\n", Collections.nCopies(101, "key A"))));
        reject(() -> Macro.parse("text " + String.join("", Collections.nCopies(6000, "你"))));
        reject(() -> Macro.parse("key CTRL+BOGUS"));
        List<String> events = Collections.synchronizedList(new ArrayList<>());
        PanelInput input = new PanelInput(new PanelInput.Sink() {
            public void key(int code, boolean down, int modifiers) { events.add(code+":"+down+":"+modifiers); }
            public void text(String text) { events.add(text); }
        });
        input.tap("A"); check(events.isEmpty(), "not ready cannot send");
        input.setReady(true); input.toggle("CTRL"); input.tap("S"); input.cancel();
        check(events.contains("83:true:2") && events.contains("83:false:2"), "latched CTRL participates in S combo");
        check(events.contains("162:false:0"), "cancel releases modifier");
        input.text("你好 👋"); check(events.contains("你好 👋"), "composed Unicode is preserved");
        input.toggle("WIN"); input.setReady(false);
        check(events.contains("91:false:0"), "disconnect releases Win");
        int disconnectedCount = events.size(); input.run(m); input.tap("A"); input.text("no");
        check(events.size() == disconnectedCount, "disconnected controls cannot send");
        input.setReady(true);
        input.run(Macro.parse("key ALT+F4\nwait 5000\ntext NEVER"));
        Thread.sleep(100); input.cancel(); Thread.sleep(50);
        check(!events.contains("NEVER"), "cancel interrupts wait and next step");
        input.close();
        int closedCount = events.size(); input.setReady(true); input.tap("A"); input.run(m);
        check(events.size() == closedCount, "closed input cannot resume");
        System.out.println("ControlCoreTest passed");
    }
}
