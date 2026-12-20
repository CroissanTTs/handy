import com.limelight.control.ChineseUi;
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
        check(HostAddress.parseManual("１００。８８．１。２：４７９８９", scan).fingerprint.equals(scan.fingerprint),
                "Chinese IME punctuation retains the pin for the same manual address");
        check(HostAddress.parseManual("１００。８８．１。３", scan).fingerprint == null,
                "an edited full-width address must not reuse a scanned pin");
        reject(() -> HostAddress.parseManual("100。。88。1。2", null));
        reject(() -> HostAddress.parseManual("１００。８８。１", null));
        reject(() -> HostAddress.parseQr("lanremote://add?host=１００。８８。１。２&port=47989"));
        check(HostAddress.parseQr("lanremote://add?host=100.88.1.2&port=47989&fp=" + "ab".repeat(32)).fingerprint.equals("ab".repeat(32)), "QR fingerprint preserved");
        reject(() -> HostAddress.parseQr("lanremote://add?host=100.88.1.2&port=47989&fp=wrong"));
        check(HostAddress.parseQr("lanremote://add?host=%3A%3A1&port=65535").authority().equals("[::1]:65535"), "IPv6");
        for (String bad : Arrays.asList("https://add?host=a&port=1", "lanremote://add?host=a@evil&port=1", "lanremote://add?host=a/b&port=1", "lanremote://add?host=a&port=0", "lanremote://add?host=a&port=65536", "lanremote://add/x?host=a&port=1", "lanremote://add?host=a&host=b&port=1", "lanremote://add?host=a&port=1&password=x")) reject(() -> HostAddress.parseQr(bad));
        Macro m = Macro.parse("key CTRL+S\nwait 200\ntext 你好 👋");
        check(m.steps.size() == 3, "parse three macro steps");
        Macro windows = Macro.parse("text hi\r\nwait 12\r\ntext 你好\r\n");
        check(windows.steps.size()==3&&windows.steps.get(0).value.equals("hi")&&windows.steps.get(2).value.equals("你好"),
                "CRLF must delimit commands without changing text");
        reject(() -> Macro.parse("text hi\runexpected"));
        reject(() -> Macro.parse("text hi\r"));
        reject(() -> Macro.parse("text hi\r\r\nkey A"));
        reject(() -> Macro.parse("key A\n\r"));
        Macro zh = Macro.parse("按键 CTRL+S\n等待 200\n文字 你好 👋");
        check(zh.steps.size() == m.steps.size(), "same number of steps");
        for (int i = 0; i < m.steps.size(); i++) {
            check(m.steps.get(i).command.equals(zh.steps.get(i).command) &&
                    m.steps.get(i).value.equals(zh.steps.get(i).value), "localized commands must keep original wire values");
        }
        reject(() -> Macro.parse("等待 60001"));
        reject(() -> Macro.parse("按键 CTRL+A+B"));
        check(ChineseUi.keyLabel("CTRL+C").equals("复制\nCtrl+C") && ChineseUi.keyLabel("F12").equals("F12"), "key labels");
        check(ChineseUi.stage("RTSP handshake").equals("RTSP 握手"), "connection stage");
        check(ChineseUi.failureDetail("桌面连接超时 [SocketTimeoutException/frame_timeout]").contains("下一帧"), "frame deadline");
        check(ChineseUi.failureDetail("桌面连接超时 [SocketTimeoutException/auth_timeout]").contains("身份"), "authorization deadline");
        check(ChineseUi.failureDetail("未知原因 [new_token]").equals("未知原因 [new_token]"), "keep unknown details for diagnosis");
        check(ChineseUi.stage("Desktop").equals("桌面") && ChineseUi.appName("My App").equals("My App"), "preserve custom titles");
        check(ChineseUi.hostError(401, "Unauthorized").contains("401"), "retain server code");
        check(ChineseUi.hostError(525, "").contains("最小化") && ChineseUi.hostError(599, "").contains("其他设备"), "host error meanings");
        String detail = ChineseUi.rtsp("RTSP SETUP streamid=video request failed: 104\nFailed to read RTSP response: -1");
        check(detail.equals("RTSP SETUP 视频通道 请求失败，错误码 104\n读取 RTSP 响应失败，错误码 -1"), "retain RTSP operation and signed codes");
        reject(() -> Macro.parse("exec calc.exe"));
        reject(() -> Macro.parse("wait 60001"));
        reject(() -> Macro.parse("wait 30001\nwait 30000"));
        reject(() -> Macro.parse("key CTRL+A+B"));
        reject(() -> Macro.parse("key CTRL+CTRL+S"));
        reject(() -> Macro.parse(String.join("\n", Collections.nCopies(101, "key A"))));
        reject(() -> Macro.parse("text " + String.join("", Collections.nCopies(6000, "你"))));
        reject(() -> Macro.parse("key CTRL+BOGUS"));
        reject(() -> Macro.parse("text \ud800"));
        reject(() -> Macro.parse("text "));
        reject(() -> Macro.parse("text abc\u0000xyz"));
        reject(() -> Macro.parse("text abc\u007fxyz"));
        reject(() -> Macro.parse("text "+"\"".repeat(16384)));
        reject(() -> Macro.parse("text "+"\t".repeat(16372)));
        Macro.parse("text "+"\t".repeat(16371));
        Macro.parse("wait 60000\nkey CMD+S");
        reject(() -> Macro.parse("key WIN+META+Q"));
        reject(() -> Macro.parse("key COMMAND+CMD+Q"));
        Macro.Draft draft = new Macro.Draft("key CTRL+S");
        draft.put(-1,"wait","200");draft.put(-1,"text"," 你好 👋");
        draft.put(0,"key","ctrl+c");
        check(draft.source().equals("key CTRL+C\nwait 200\ntext  你好 👋"),"editor normalizes keys and preserves text spaces");
        draft.move(2,-1);draft.remove(2);
        check(draft.source().equals("key CTRL+C\ntext  你好 👋"),"reorder and delete operate on one saved step");
        reject(() -> draft.put(0,"text","first\nkey ENTER"));
        reject(() -> draft.put(0,"key","CTRL+C+S"));
        reject(() -> draft.put(-1,"wait","60001"));
        reject(() -> draft.put(-1,"text","a".repeat(16384)));
        check(draft.steps().size()==2&&draft.steps().get(0).value.equals("CTRL+C"),"invalid edit must keep original steps");
        draft.put(-1,"wait","60000");reject(() -> draft.put(-1,"wait","1"));
        check(Macro.parse(draft.source()).steps.size()==3,"editor outputs compatible macros");
        List<String> events = Collections.synchronizedList(new ArrayList<>());
        PanelInput input = new PanelInput(new PanelInput.Sink() {
            public void key(int code, boolean down, int modifiers) { events.add(code+":"+down+":"+modifiers); }
            public void text(String text) { events.add(text); }
        });
        input.tap("A"); check(events.isEmpty(), "not ready cannot send");
        try {input.toggle("A");throw new AssertionError("a regular key cannot latch");}
        catch(IllegalArgumentException expected){check(expected.getMessage().contains("修饰键"),"modifier guidance must remain localized");}
        input.setReady(true); input.toggle("CTRL"); input.tap("S"); input.cancel();
        check(events.contains("83:true:2") && events.contains("83:false:2"), "latched CTRL participates in S combo");
        check(events.contains("162:false:0"), "cancel releases modifier");
        input.text("你好 👋"); check(events.contains("你好 👋"), "composed Unicode is preserved");
        String multiline="\t 甲　e\u0301🙂  \r\n".repeat(600);
        input.text(multiline);
        check(events.get(events.size()-1).equals(multiline),"multi-line plain text stays one output");
        String boundary="\n".repeat(16371)+" ";
        input.text(boundary);
        check(events.get(events.size()-1).equals(boundary),"32 KiB JSON envelope is accepted");
        reject(()->input.text(boundary+" "));
        reject(()->input.text("a".repeat(16381)+"🙂"));
        reject(() -> input.text("\udc00"));
        input.toggle("WIN"); input.setReady(false);
        check(events.contains("91:false:0"), "disconnect releases Win");
        int disconnectedCount = events.size(); input.run(m); input.tap("A"); input.text("no");
        check(events.size() == disconnectedCount, "disconnected controls cannot send");
        input.setReady(true);
        input.setMacPeer(true);events.clear();
        reject(()->input.run(Macro.parse("text partial\nkey INSERT")));
        reject(()->input.tap("CTRL+INSERT"));
        reject(()->input.text(""));reject(()->input.text("x\u001By"));
        reject(()->input.text("\\".repeat(16384)));
        check(events.isEmpty(),"unsupported macOS macros or invalid JSON must be blocked before any send");
        for(String name:new String[]{"WIN","META","CMD","COMMAND"}) {
            events.clear();input.tap(name+"+S");
            check(events.equals(List.of("91:true:8","83:true:8","83:false:8","91:false:0")),"Mac Command alias "+name);
        }
        for (boolean mac : List.of(false, true)) {
            input.setMacPeer(mac); events.clear();
            input.tap(PanelInput.switchApplication(mac));
            int modifier=mac?91:164, flag=mac?8:4;
            check(events.equals(List.of(modifier+":true:"+flag,"9:true:"+flag,"9:false:"+flag,modifier+":false:0")),
                    "Switch window on the receiver, not on the phone");
            events.clear();input.tap(PanelInput.systemAction(mac));
            int trigger=mac?32:68;
            check(events.equals(List.of("91:true:8",trigger+":true:8",trigger+":false:8","91:false:0")),
                    "Apple search or Windows desktop");
        }
        check(ChineseUi.stage("host_locked").equals("连接电脑"),"Apple locked host");
        input.setMacPeer(false);events.clear();input.tap("INSERT");
        check(events.get(0).equals("45:true:0"),"Windows Insert must be retained");
        events.clear();
        long start=System.nanoTime();
        input.run(Macro.parse(String.join("\n",Collections.nCopies(100,"key CTRL+ALT+SHIFT+WIN+S"))));
        while(events.size()<1000&&System.nanoTime()-start<7_000_000_000L)Thread.sleep(20);
        check(events.size()==1000&&System.nanoTime()-start>=3_000_000_000L,"a 100-step macro must be paced without clipping");
        events.clear();input.run(Macro.parse("key A\ntext NEVER"));
        while(events.isEmpty()&&System.nanoTime()-start<8_000_000_000L)Thread.sleep(1);
        input.cancel();Thread.sleep(50);
        check(!events.contains("NEVER"),"cancellation during pacing must interrupt the next step");
        input.run(Macro.parse("key ALT+F4\nwait 5000\ntext NEVER"));
        Thread.sleep(100); input.cancel(); Thread.sleep(50);
        check(!events.contains("NEVER"), "cancel interrupts wait and next step");
        // Input and a new target supersede delayed shortcuts. Internal macro
        // steps still execute in sequence (the 100-step test above).
        for (Runnable manual : new Runnable[]{input::cancelMacro, () -> input.text("typing"),
                () -> input.tap("TAB"), () -> input.toggle("CTRL")}) {
            events.clear();
            input.run(Macro.parse("text started\nwait 120\ntext NEVER"));
            long deadline=System.nanoTime()+1_000_000_000L;
            while(!events.contains("started")&&System.nanoTime()<deadline)Thread.sleep(1);
            check(events.contains("started"),"macro must begin before manual takeover");
            manual.run();
            Thread.sleep(235);
            check(!events.contains("NEVER"),"manual action must interrupt delayed text");
        }
        input.cancelMacro();
        check(input.isHeld("CTRL"),"pointer click must preserve an explicit Ctrl latch");
        input.cancel();
        input.close();
        int closedCount = events.size(); input.setReady(true); input.tap("A"); input.run(m);
        check(events.size() == closedCount, "closed input cannot resume");
        System.out.println("ControlCoreTest passed");
    }
}
