package com.limelight.control;

import okhttp3.*;
import okio.ByteString;
import java.util.Base64;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

/** Scripted WebSocket only. Never instantiate a networking client or a microphone. */
public final class SpeechRealtimeTest implements WebSocket, SpeechRealtime.Listener {
    static final String URL = "wss://voice.example/v1/realtime?intent=transcription";
    static final String READY = "{\"type\":\"session.updated\",\"session\":{\"type\":\"transcription\","
            + "\"audio\":{\"input\":{\"format\":{\"type\":\"audio/pcm\",\"rate\":24000},"
            + "\"transcription\":{\"model\":\"gpt-live-transcribe\"},\"turn_detection\":null}}}}";
    static final String COMMIT = "{\"type\":\"input_audio_buffer.committed\",\"item_id\":\"item_9\"}";
    static final String DELTA = "{\"type\":\"conversation.item.input_audio_transcription.delta\","
            + "\"item_id\":\"item_9\",\"content_index\":0,\"delta\":\"语音\"}";
    static final String DONE = "{\"type\":\"conversation.item.input_audio_transcription.completed\","
            + "\"item_id\":\"item_9\",\"content_index\":0,\"transcript\":\"语音输入\"}";
    static final short[] PCM = new short[2400];
    static { PCM[0] = 0x0123; }
    final CountDownLatch opened = new CountDownLatch(1);
    SpeechRealtime live = new SpeechRealtime(this, (request, callbacks) -> {
        this.headers = request;
        this.events = callbacks;
        opened.countDown();
        return this;
    });
    Request headers;
    WebSocketListener events;
    String sent, preview, result, problem;
    boolean cancelled, closed;
    int configured, callbacks, packets;
    long backlog;

    public Request request() { return headers; }
    public long queueSize() { return backlog; }
    public boolean send(String payload) { sent = payload; packets++; return true; }
    public boolean send(ByteString data) { throw new AssertionError(); }
    public boolean close(int code, String reason) { closed = true; return true; }
    public void cancel() { cancelled = true; }

    public void configured() { configured++; }
    public void partial(String value) { preview = value; }
    public void complete(String value, String error) { result = value; problem = error; callbacks++; }

    void open(boolean redirect) throws Exception {
        live.start(SpeechService.live(URL,"gpt-live-transcribe","separate-live-key"));
        assert opened.await(2, TimeUnit.SECONDS);
        assert headers.url().isHttps() && headers.header("Authorization").equals("Bearer separate-live-key");
        assert headers.url().query().equals("intent=transcription");
        Request request = redirect ? new Request.Builder().url("https://other.example/redirect").build() : headers;
        Response accepted = new Response.Builder().request(request).protocol(Protocol.HTTP_1_1)
                .code(101).message("switching").build();
        events.onOpen(this, accepted);
    }
    void event(String json) { events.onMessage(this, json); }
    static SpeechRealtimeTest ready() throws Exception {
        SpeechRealtimeTest x = new SpeechRealtimeTest();
        x.open(false);
        assert x.configured == 0 && x.packets == 1;
        assert x.sent.contains("\"type\":\"session.update\"") && x.sent.contains("\"rate\":24000")
                && x.sent.contains("\"turn_detection\":null") && !x.sent.contains("live-key");
        x.event("{\"type\":\"session.created\",\"session\":{\"type\":\"transcription\","
                + "\"audio\":{\"input\":{\"transcription\":{\"model\":null}}}}}");
        x.event(READY);
        assert x.configured == 1 && !x.cancelled;
        return x;
    }
    static SpeechRealtimeTest audio() throws Exception {
        SpeechRealtimeTest x = ready();
        assert x.live.send(PCM, PCM.length);
        assert x.live.send(PCM, PCM.length);
        assert x.sent.contains("input_audio_buffer.append");
        String b64 = x.sent.split("\"audio\":\"")[1].split("\"")[0];
        byte[] raw = Base64.getDecoder().decode(b64);
        assert raw.length == 4800 && raw[0] == 0x23 && raw[1] == 1;
        return x;
    }
    public static void main(String[] args) throws Exception {
        for (boolean earlier : new boolean[]{true, false}) {
            SpeechRealtimeTest x = audio();
            x.event(DELTA);
            x.event(DELTA.replace("语音","输入"));
            assert "语音输入".equals(x.preview) && x.callbacks == 0;
            x.live.commit();
            assert x.sent.contains("input_audio_buffer.commit");
            x.event(earlier ? DONE : COMMIT);
            assert x.callbacks == 0;
            x.event(earlier ? COMMIT : DONE);
            assert x.closed && x.callbacks == 1 && x.problem == null && "语音输入".equals(x.result);
            x.event(DONE);
            assert x.callbacks == 1 && !x.live.send(PCM, PCM.length);
        }
        SpeechRealtimeTest redirect = new SpeechRealtimeTest();
        redirect.open(true);
        assert redirect.cancelled && redirect.configured == 0 && redirect.packets == 0;
        for (String invalid : new String[]{READY.replace("24000","16000"), READY.replace("null","{}"),
                READY.replace("gpt-live-transcribe","other"), READY.replace("transcription\"","realtime\""),
                "[]", "{\"type\":\"error\",\"error\":{\"message\":\"sensitive\"}}", DONE, "z".repeat(65537)}) {
            SpeechRealtimeTest x = new SpeechRealtimeTest();
            x.open(false);
            x.event(invalid);
            assert x.cancelled && x.configured == 0 && x.callbacks == 1 && !x.problem.contains("sensitive");
        }
        SpeechRealtimeTest cancel = audio();
        cancel.live.cancel();
        cancel.event(DELTA);
        cancel.event(COMMIT);
        cancel.event(DONE);
        assert cancel.cancelled && cancel.callbacks == 0 && cancel.preview == null;
        assert !cancel.live.send(PCM, PCM.length);
        SpeechRealtimeTest slow = ready();
        slow.backlog = 65536;
        assert !slow.live.send(PCM, PCM.length) && slow.cancelled;
        SpeechRealtimeTest missing = audio();
        missing.event(DONE);
        assert missing.cancelled && missing.result == null;
        SpeechRealtimeTest wrong = audio();
        wrong.event(DELTA);
        wrong.live.commit();
        wrong.event(COMMIT.replace("item_9","different"));
        assert wrong.result == null && wrong.cancelled;
        SpeechRealtimeTest wrongIndex = audio();
        wrongIndex.event(DELTA.replace("\"content_index\":0","\"content_index\":1"));
        assert wrongIndex.cancelled;
        SpeechRealtimeTest cap = ready();
        for (int i = 0; i < 250; i++) assert cap.live.send(PCM, PCM.length);
        assert !cap.live.send(PCM, 1) && cap.cancelled;
        SpeechRealtimeTest failed = audio();
        failed.events.onFailure(failed, new Exception("never display this"), null);
        assert failed.callbacks == 1 && !failed.problem.contains("never") && failed.result == null;
        SpeechRealtimeTest flood = ready();
        for (int i = 0; i < 1100; i++) flood.event("{\"type\":\"rate_limits.updated\"}");
        assert flood.cancelled && flood.callbacks == 1;
        SpeechRealtimeTest oversized = ready();
        String large = "{\"type\":\"rate_limits.updated\",\"ignored\":\"" + "x".repeat(60000) + "\"}";
        for (int i = 0; i < 9; i++) oversized.event(large);
        assert oversized.cancelled && oversized.callbacks == 1;
        SpeechRealtimeTest binary = ready();
        binary.events.onMessage(binary, ByteString.encodeUtf8("refuse"));
        assert binary.cancelled && binary.callbacks == 1;
    }
}
