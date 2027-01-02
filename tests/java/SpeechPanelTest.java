package com.limelight.control;

import android.app.Activity;
import android.os.Bundle;
import android.os.Handler;
import android.speech.SpeechRecognizer;
import android.widget.*;
import android.view.View;
import java.util.ArrayList;

/** Isolated controls for the real SpeechPanel, SpeechSystem and SpeechSession. */
public final class SpeechPanelTest implements SpeechPanel.Host {
    int requested, confirmations;
    boolean active = true;
    String value;
    View remoteMic;

    public boolean active() { return active; }
    public View microphoneAction() { return remoteMic; }
    public void requestMicrophone() { requested++; }
    public void confirm(String text) { confirmations++; value = text; }
    public void dismiss() {}

    private static void tap(String label) {
        for (Button b : SpeechUi.buttons) {
            if (b.value.equals(label) && b.enabled && b.visibility == 0) {
                b.onClick.run();
                return;
            }
        }
        throw new AssertionError("Button unavailable");
    }

    public static void main(String[] args) {
        SpeechPanel.Session secrets = new SpeechPanel.Session();
        String u = "https://test.invalid/upload", v = "https://test.invalid/rewrite";
        String asrKey = java.util.UUID.randomUUID().toString();
        String editKey = java.util.UUID.randomUUID().toString();
        String liveKey = java.util.UUID.randomUUID().toString();
        secrets.remember(false, new SpeechService(u, "test", asrKey));
        secrets.remember(true, new SpeechService(v, "test", editKey));
        SpeechService wss = SpeechService.live("wss://test.invalid/realtime", "live", liveKey);
        secrets.rememberLive(wss);
        assert liveKey.equals(secrets.liveKey(wss.url)) && secrets.liveKey(wss.url + "/other").isEmpty();
        assert secrets.key(false, wss.url).isEmpty() && secrets.key(true, wss.url).isEmpty() && secrets.liveKey(u).isEmpty();
        assert asrKey.equals(secrets.key(false, u)) && secrets.key(true, u).isEmpty();
        assert editKey.equals(secrets.key(true, v)) && secrets.key(false, v).isEmpty();
        String instruction = java.util.UUID.randomUUID().toString();
        secrets.prompt(v, instruction);
        assert instruction.equals(secrets.prompt(v)) && secrets.prompt(u) == null;

        Activity owner = new Activity();
        SpeechPanelTest host = new SpeechPanelTest();
        host.remoteMic = new View();
        android.os.Build.VERSION.SDK_INT = 29;
        SpeechPanel panel = new SpeechPanel(owner, "目标", "起稿", "确认", host, secrets);
        assert host.remoteMic.layoutParams.width == -1 && host.remoteMic.layoutParams.height == -2;
        assert host.remoteMic.visibility == View.VISIBLE;
        owner.permission = -1;
        tap("开始录音");
        assert host.requested == 1 && SpeechRecognizer.last == null;
        owner.permission = 0;
        tap("开始录音");
        assert SpeechRecognizer.last == null && SpeechRecognizer.online == 0;
        android.os.Build.VERSION.SDK_INT = 35;
        SpeechRecognizer.local = true;
        tap("开始录音");
        SpeechRecognizer rec = SpeechRecognizer.last;
        assert host.remoteMic.visibility == View.GONE;
        assert !SpeechPanel.reserveRemoteMic();
        assert Boolean.TRUE.equals(rec.requested.extras.get("partial"));
        assert Boolean.TRUE.equals(rec.requested.extras.get("offline"));
        rec.callback.onPartialResults(new Bundle("你"));
        rec.callback.onPartialResults(new Bundle("你好"));
        assert "你好".equals(SpeechUi.preview.value) && "起稿".equals(SpeechUi.draft.value);
        SpeechUi.draft.setText("手工编辑");
        tap("结束录音");
        assert rec.stopped && !rec.destroyed;
        rec.callback.onResults(new Bundle("你好。"));
        assert rec.destroyed && host.confirmations == 0;
        assert host.remoteMic.visibility == View.VISIBLE;
        assert SpeechPanel.reserveRemoteMic();
        SpeechPanel.freeRemoteMic();
        assert "手工编辑\n你好。".equals(SpeechUi.draft.value);
        String original = SpeechUi.draft.value;
        tap("开始录音");
        rec = SpeechRecognizer.last;
        Runnable oldTimeout = Handler.timer;
        panel.view().onWindowFocusChanged(false);
        assert rec.destroyed && Handler.timer == null;
        panel.view().onWindowFocusChanged(true);
        tap("开始录音");
        oldTimeout.run();
        rec.callback.onResults(new Bundle("迟到"));
        assert !SpeechRecognizer.last.stopped && SpeechUi.draft.value.equals(original);
        Handler.timer.run();
        assert SpeechRecognizer.last.stopped;
        Handler.timer.run();
        assert SpeechRecognizer.last.destroyed;

        SpeechSettings.mode = SpeechSession.Mode.SYSTEM;
        tap("开始录音");
        assert SpeechRecognizer.online == 1;
        tap("取消本次");
        assert SpeechRecognizer.last.destroyed && host.confirmations == 0;
        SpeechSettings.mode = SpeechSession.Mode.ONLINE;
        tap("开始录音");
        Button stop = SpeechUi.buttons.stream().filter(b -> b.value.equals("结束录音")).findFirst().orElseThrow();
        tap("结束录音");
        stop.onClick.run();
        assert SpeechHttp.last == null;
        tap("上传转写");
        SpeechHttp previous = SpeechHttp.last;
        previous.callback.partial("流式");
        assert "流式".equals(SpeechUi.preview.value);
        panel.view().onWindowFocusChanged(false);
        assert previous.cancelled;
        panel.view().onWindowFocusChanged(true);
        previous.callback.complete("过期", null);
        assert original.equals(SpeechUi.draft.value);
        tap("改写草稿");
        SpeechHttp.last.callback.complete("新建议", null);
        assert original.equals(SpeechUi.draft.value);
        tap("采用改写");
        assert "新建议".equals(SpeechUi.draft.value);
        tap("恢复原稿");
        SpeechSettings.mode = SpeechSession.Mode.LIVE;
        panel.cancel();
        panel.view().onWindowFocusChanged(false);
        panel.view().onWindowFocusChanged(true);
        // A new panel picks up an explicit settings selection at open time.
        panel.close();
        SpeechUi.buttons.clear();
        host.remoteMic = null;
        panel = new SpeechPanel(owner, "目标", original, "确认", host, secrets);
        int captureStarts = SpeechCapture.starts;
        tap("准备实时语音");
        assert SpeechRealtime.last == null && SpeechCapture.starts == captureStarts;
        panel.view().onWindowFocusChanged(false);
        panel.view().onWindowFocusChanged(true);
        tap("准备实时语音");
        tap("确认连接并实时上传");
        SpeechRealtime old = SpeechRealtime.last;
        assert old != null && SpeechCapture.starts == captureStarts;
        panel.view().onWindowFocusChanged(false);
        old.callback.configured();
        assert old.cancelled && SpeechCapture.starts == captureStarts;
        panel.view().onWindowFocusChanged(true);
        tap("准备实时语音");
        tap("确认连接并实时上传");
        SpeechRealtime dropped = SpeechRealtime.last;
        dropped.cancelled = true;
        dropped.callback.configured();
        assert SpeechCapture.starts == captureStarts;
        tap("准备实时语音");
        tap("确认连接并实时上传");
        SpeechRealtime first = SpeechRealtime.last;
        first.callback.configured();
        assert SpeechCapture.starts == captureStarts + 1;
        first.callback.partial("临时");
        assert "临时".equals(SpeechUi.preview.value) && original.equals(SpeechUi.draft.value);
        panel.view().onWindowFocusChanged(false);
        assert first.cancelled && SpeechCapture.last.cancelled && !first.committed;
        panel.view().onWindowFocusChanged(true);
        tap("准备实时语音");
        tap("确认连接并实时上传");
        SpeechRealtime waiting = SpeechRealtime.last;
        Handler.timer.run();
        assert waiting.cancelled && !waiting.committed;
        tap("准备实时语音");
        tap("确认连接并实时上传");
        SpeechRealtime current = SpeechRealtime.last;
        current.callback.configured();
        first.callback.complete("过期", null);
        assert original.equals(SpeechUi.draft.value);
        tap("结束录音");
        assert current.committed && host.confirmations == 0;
        current.callback.complete("实时结果", null);
        original += "\n实时结果";
        assert original.equals(SpeechUi.draft.value) && host.confirmations == 0;
        host.active = false;
        tap("确认");
        assert host.confirmations == 0;
        host.active = true;
        tap("确认");
        tap("确认");
        assert host.confirmations == 1 && host.value.equals(original);
        assert asrKey.equals(secrets.key(false, u));
        secrets.clear();
        assert secrets.key(false, u).isEmpty() && secrets.key(true, v).isEmpty() && secrets.prompt(v) == null;
        assert secrets.liveKey(wss.url).isEmpty();
    }
}

final class SpeechUi {
    final com.limelight.ui.HandyUi theme = new com.limelight.ui.HandyUi();
    static EditText draft;
    static TextView preview;
    static final ArrayList<Button> buttons = new ArrayList<>();
    private final Activity owner;
    SpeechUi(Activity activity) { owner = activity; }
    class Sheet extends ScrollView {
        final LinearLayout body = column(), editor = column(), details = column(), input = column();
        Sheet() { super(SpeechUi.this.owner); }
        void prepare(Button record) {}
        void update(boolean idle, boolean valid, SpeechSession.Mode mode, boolean installed, boolean busy) {
            assert mode == SpeechSettings.mode && !busy;
        }
        String convertLocalResult(String text){return text;}
        void startTimer(){}
        void stopTimer(){}
        void actions(EditText draft, Button rewrite, Button undo, Button close, Button confirm) {}
    }
    int dp(int n) { return n; }
    LinearLayout column() { return new LinearLayout(); }
    void row(LinearLayout parent, View left, View right) {}
    TextView text(LinearLayout parent, String value, boolean title) { return preview = new TextView(); }
    Button button(String label, boolean primary, Runnable callback) {
        Button b = new Button();
        b.setText(label); b.onClick = callback; buttons.add(b); return b;
    }
    EditText field(LinearLayout parent, String hint, String value, int n, int lines, boolean secret) {
        draft = new EditText(); draft.setText(value); return draft;
    }
}

final class SpeechSettings {
    static SpeechSession.Mode mode = SpeechSession.Mode.LOCAL;
    SpeechSettings(SpeechUi ui, SpeechPanel.Session session) {}
    void attach(Runnable changed) {}
    boolean busy() { return false; }
    boolean ready() { return true; }
    String notice() { return ""; }
    void close() {}
    SpeechSession.Mode mode() { return mode; }
    LinearLayout page(java.util.function.BooleanSupplier active, Runnable back) { throw new AssertionError(); }
    boolean editing() { return true; }
    String hint() { return "offline"; }
    String prompt() { return "mock"; }
    SpeechService service(boolean edit) { return new SpeechService("https://test.invalid/api", "test", ""); }
    SpeechService liveService() { return SpeechService.live("wss://test.invalid/realtime", "live", ""); }
    void clearFields() {}
}

final class SpeechCapture {
    interface Listener { void ready(); void complete(byte[] wave, String error); }
    interface Sink { boolean send(short[] pcm, int samples); }
    static int starts;
    static SpeechCapture last;
    boolean cancelled;
    private final Listener callback;
    SpeechCapture(Listener listener) { callback = listener; last = this; }
    SpeechCapture(Listener listener, Sink sink) { this(listener); }
    void start(Activity activity) { starts++; callback.ready(); }
    void stop() { callback.complete(new byte[] {1}, null); }
    void cancel() { cancelled = true; }
}

final class SpeechRealtime {
    static SpeechRealtime last;
    interface Listener { void configured(); void partial(String value); void complete(String text, String error); }
    final Listener callback;
    boolean committed, cancelled;
    SpeechRealtime(Listener listener) { last = this; callback = listener; }
    void start(SpeechService service) { assert service.live; }
    boolean accepting() { return !cancelled && !committed; }
    boolean send(short[] data, int count) { return !cancelled; }
    void commit() { committed = true; }
    void cancel() { cancelled = true; }
}

final class SpeechHttp {
    static SpeechHttp last;
    interface Listener { void partial(String text); void complete(String text, String error); }
    final Listener callback;
    boolean cancelled;
    SpeechHttp(Listener listener) { last = this; callback = listener; }
    void start(SpeechService service, byte[] audio, String prompt, String text) {}
    void cancel() { cancelled = true; }
}

final class OfflineVoice {
    interface Listener { void onReady(); void onResult(String text); void onError(String message); }
    static boolean available(Activity activity) { return false; }
    static OfflineVoice start(Activity activity, Listener listener) { throw new AssertionError(); }
    void stop() {}
    void cancel() {}
}
