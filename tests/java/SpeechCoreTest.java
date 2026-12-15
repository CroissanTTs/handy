package com.limelight.control;

import java.util.Arrays;

/** No Android classes, audio hardware or network. */
public final class SpeechCoreTest {
    private static void check(boolean valid) { if (!valid) throw new AssertionError(); }
    private static void rejected(Runnable operation) {
        try { operation.run(); throw new AssertionError("accepted invalid data"); }
        catch (IllegalArgumentException expected) { /* no secrets in validation messages */ }
    }

    public static void main(String[] args) {
        SpeechSession s = new SpeechSession();
        long first = s.begin(SpeechSession.Mode.LOCAL);
        check(s.listening(first));
        check(s.partial(first, "我"));
        check(s.partial(first, "我的草稿"));
        check("我的草稿".equals(s.preview));
        check(s.ending(first));
        check(!s.listening(first));
        check(s.partial(first, "我的草稿。"));
        check("编辑仍保留\n我的草稿。".equals(s.result(first, "我的草稿。", "编辑仍保留")));
        check(!s.pending(first) && s.preview.isEmpty());
        check(s.result(first, "过期", "") == null);
        check(!s.partial(first, "旧识别器"));

        long second = s.begin(SpeechSession.Mode.SYSTEM);
        s.cancel();
        long third = s.begin(SpeechSession.Mode.ONLINE);
        check(!s.listening(second) && !s.partial(second, "旧词"));
        check(s.listening(third));
        check(s.result(third, "no upload", "") == null);
        byte[] audio = new byte[] {1, 2, 3};
        check(s.captured(third, audio));
        check(!s.pending(third));
        s.cancel();
        check(Arrays.equals(audio, new byte[3]));
        byte[] late = new byte[] {4, 5, 6};
        check(!s.captured(third, late) && Arrays.equals(late, new byte[3]));

        long capture = s.begin(SpeechSession.Mode.ONLINE);
        check(s.listening(capture) && s.ending(capture));
        check(s.captured(capture, audio));
        long upload = s.beginUpload();
        check(s.takeAudio(upload) == audio && s.takeAudio(upload) == null);
        check(s.result(capture, "stale", "draft") == null);
        check("draft\n转写".equals(s.result(upload, "转写", "draft\n")));

        long rewrite = s.rewrite("旧稿");
        check(s.suggest(rewrite, "建议"));
        check(!s.pending(rewrite) && s.result(rewrite, "late", "") == null);
        rejected(() -> s.apply("改过的草稿"));
        check("建议".equals(s.apply("旧稿")));
        long stale = s.rewrite("保留草稿");
        s.cancel();
        check(!s.suggest(stale, "stale"));
        long last = s.begin(SpeechSession.Mode.LOCAL);
        s.close();
        s.cancel();
        check(!s.listening(last) && !s.partial(last, "late") && s.phase == SpeechSession.Phase.CLOSED);

        String base = "https://speech.example:8443/proxy/v1/audio/transcriptions";
        SpeechService service = new SpeechService(base, "team/whisper-1", "synthetic-test-key");
        check(base.equals(service.url) && "speech.example:8443".equals(service.authority));
        check(!service.toString().contains("synthetic-test-key"));
        new SpeechService("https://[::1]:9443/v1/chat/completions", "model:local", "");
        for (String url : new String[] {"http://service/v1", "https://user:pass@example.org/v1",
                "https://example.org/#token", "https://example.org/v1?key=synthetic",
                "https://example.org/v1/../upload", "https://example.org:0/v1",
                "https://example.org:65536/v1", "https://example.org/%2fpath",
                "https://example.org\\@elsewhere/v1", "https://example.org/v1\nx", "file:///x"}) {
            rejected(() -> new SpeechService(url, "m", "k"));
        }
        rejected(() -> new SpeechService(base, "model\r\npart", ""));
        rejected(() -> new SpeechService(base, "model", "k\r\nAuthorization: injected"));
        rejected(() -> new SpeechService(base, "", "k"));
        String live = "wss://voice.example/v1/realtime?intent=transcription";
        SpeechService liveService = SpeechService.live(live, "gpt-live-transcribe", "live-key");
        check(liveService.live && "voice.example".equals(liveService.authority));
        check(SpeechService.live("wss://[::1]:8443/speech", "custom", "").live);
        check(SpeechService.live("wss://speech.example/", "custom", "").live);
        rejected(() -> new SpeechService(live, "model", "k"));
        for (String url : new String[] {base, "ws://api.example/voice", "wss://api.example/voice#part",
                "wss://a:b@host/voice", "wss://host/voice?model=x", live + "&key=synthetic",
                "wss://host/voice?intent=other", "wss://host/voice/%2e%2e"}) {
            rejected(() -> SpeechService.live(url, "custom", "k"));
        }
        for (String model : new String[]{"whisper-1", "gpt-transcribe", "gpt-realtime", "gpt-4o-transcribe-diarize"})
            rejected(() -> SpeechService.live(live, model, "k"));
        SpeechSession real = new SpeechSession();
        try { real.begin(SpeechSession.Mode.LIVE); throw new AssertionError("live must be confirmed"); }
        catch (IllegalStateException expected) {}
        real.prepareLive();
        real.cancel();
        check(real.phase == SpeechSession.Phase.READY);
        real.prepareLive();
        long turn = real.begin(SpeechSession.Mode.LIVE);
        check(real.listening(turn) && real.partial(turn, "实时"));
        check(real.result(turn, "提前完成", "") == null && real.ending(turn));
        check("草稿\n实时".equals(real.result(turn, "实时", "草稿")));
        rejected(() -> SpeechSession.validate("\u0000"));
        rejected(() -> SpeechSession.validate("\ud800"));
        rejected(() -> SpeechSession.validate("我".repeat(6000)));
        rejected(() -> SpeechSession.validate("\"".repeat(16384)));
        SpeechSession.validate("剪辑 🎙\n第二行");
        System.out.println("Speech state, live partials, endpoint and payload boundaries passed");
    }
}
