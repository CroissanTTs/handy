package com.limelight.control;

import java.io.IOException;
import java.lang.reflect.Proxy;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import okhttp3.*;
import okio.Buffer;

/** Real request construction and synthetic response bytes. Only inert test calls can execute. */
public final class SpeechCloudTest {
    static final String ASR = "https://asr.example/v1/audio/transcriptions";
    static final String EDIT = "https://edit.example/v1/chat/completions";
    static void check(boolean value) { if (!value) throw new AssertionError(); }

    static Response reply(Request request, int code, String type, byte[] body) {
        return new Response.Builder().request(request).protocol(Protocol.HTTP_1_1).code(code)
                .message("synthetic private server message").header("Location", "https://other.example/")
                .body(ResponseBody.create(body, MediaType.get(type))).build();
    }
    static void invalid(Request request, boolean edit, int status, String type, byte[] body) throws Exception {
        try (Response response = reply(request, status, type, body)) {
            try {
                SpeechHttp.read(response, edit);
                throw new AssertionError("Untrusted response accepted");
            } catch (IOException expected) { /* fail closed */ }
        }
    }
    static byte[] bytes(String json) { return json.getBytes(StandardCharsets.UTF_8); }
    static void cancelInFlight(SpeechService source) throws Exception {
        CountDownLatch blocked = new CountDownLatch(1), wake = new CountDownLatch(1);
        AtomicInteger callbacks = new AtomicInteger();
        AtomicReference<Thread> reader = new AtomicReference<>();
        Call.Factory inert = request -> (Call) Proxy.newProxyInstance(Call.class.getClassLoader(),
                new Class<?>[] {Call.class}, (proxy, method, arguments) -> {
                    switch (method.getName()) {
                        case "execute":
                            reader.set(Thread.currentThread());
                            blocked.countDown();
                            check(wake.await(3, TimeUnit.SECONDS));
                            // Simulate a racing valid reply after cancellation.
                            return reply(request, 200, "application/json", bytes("{\"text\":\"late\"}"));
                        case "cancel":
                            wake.countDown();
                            return null;
                        default: throw new AssertionError("Unexpected transport method");
                    }
                });
        SpeechHttp job = new SpeechHttp(new SpeechHttp.Listener() {
            public void partial(String value) { callbacks.incrementAndGet(); }
            public void complete(String text, String error) { callbacks.incrementAndGet(); }
        }, inert);
        byte[] data = bytes("fake-audio");
        job.start(source, data, null, null);
        check(blocked.await(2, TimeUnit.SECONDS));
        job.cancel();
        job.cancel();
        reader.get().join(2000);
        check(!reader.get().isAlive() && callbacks.get() == 0 && Arrays.equals(data, new byte[data.length]));
    }

    public static void main(String[] args) throws Exception {
        SpeechService asr = new SpeechService(ASR, "whisper-1", "synthetic-asr-key");
        SpeechService editor = new SpeechService(EDIT, "writer", "synthetic-rewrite-key");
        cancelInFlight(asr);
        Request upload = SpeechHttp.uploadRequest(asr, bytes("WAVE-synthetic"));
        Request rewrite = SpeechHttp.rewriteRequest(editor, "请润色", "不要覆盖\n\"草稿\"");
        check(upload.url().toString().equals(ASR) && rewrite.url().toString().equals(EDIT));
        check(upload.header("Authorization").equals("Bearer synthetic-asr-key"));
        check(rewrite.header("Authorization").equals("Bearer synthetic-rewrite-key"));
        check(upload.body().isOneShot() && rewrite.body().isOneShot());
        Buffer form = new Buffer(), json = new Buffer();
        upload.body().writeTo(form);
        rewrite.body().writeTo(json);
        String wav = form.readUtf8(), draft = json.readUtf8();
        check(wav.contains("name=\"file\"") && wav.contains("speech.wav") && wav.contains("audio/wav")
                && wav.contains("whisper-1") && wav.contains("WAVE-synthetic") && !wav.contains("请润色"));
        check(draft.contains("\"role\":\"user\"") && draft.contains("不要覆盖\\u000a\\\"草稿\\\"")
                && draft.contains("请润色") && !draft.contains("WAVE-") && !draft.contains("synthetic-asr-key"));
        Request open = SpeechHttp.uploadRequest(new SpeechService(ASR, "local", ""), bytes("WAV"));
        check(open.header("Authorization") == null);
        OkHttpClient transport = SpeechHttp.client();
        check(!transport.followRedirects() && !transport.followSslRedirects() && !transport.retryOnConnectionFailure());
        check(transport.callTimeoutMillis() > 0 && transport.callTimeoutMillis() <= TimeUnit.SECONDS.toMillis(45));
        String type = "application/json";
        byte[] transcript = bytes("{\"text\":\"实时文本\",\"extra\":[1,2]}");
        String answer = "{\"choices\":[{\"message\":{\"content\":\"编辑稿\"},\"finish_reason\":\"stop\"}]}";
        try (Response response = reply(upload, 200, type, transcript)) {
            check("实时文本".equals(SpeechHttp.read(response, false)));
        }
        try (Response response = reply(rewrite, 200, type, bytes(answer))) {
            check("编辑稿".equals(SpeechHttp.read(response, true)));
        }
        for (int status : new int[]{301, 307, 308, 400, 401, 429, 503}) {
            invalid(upload, false, status, type, transcript);
        }
        invalid(upload, false, 200, "text/html", transcript);
        invalid(upload, false, 200, type, new byte[1024 * 100]);
        invalid(upload, false, 200, type, new byte[] {123,34,-1,34,58,48,125});
        invalid(upload, false, 200, type, bytes("{\"text\":\"one\",\"text\":\"two\"}"));
        invalid(upload, false, 200, type, bytes("{\"text\":\"one\"}{}"));
        invalid(upload, false, 200, type, bytes("{\"text\":32}"));
        invalid(upload, false, 200, type, bytes("{\"text\":\"one\",\"error\":{\"message\":\"test\"}}"));
        invalid(rewrite, true, 200, type, transcript);
        invalid(rewrite, true, 200, type, bytes(answer.replace("stop","length")));
        invalid(rewrite, true, 200, type, bytes("{\"choices\":[{\"message\":{\"content\":null}}]}"));
        SpeechService streamingAsr = new SpeechService(ASR,"gpt-4o-transcribe","",true);
        SpeechService streamingEdit = new SpeechService(EDIT,"editor","",true);
        Request asrStream = SpeechHttp.uploadRequest(streamingAsr, bytes("fake"));
        Request editStream = SpeechHttp.rewriteRequest(streamingEdit,"改写","原文");
        Buffer streamingBody = new Buffer();
        editStream.body().writeTo(streamingBody);
        check(streamingBody.readUtf8().contains("\"stream\":true"));
        asrStream.body().writeTo(streamingBody);
        check(streamingBody.readUtf8().contains("name=\"stream\""));
        String sse = "text/event-stream";
        String delta = "data: {\"type\":\"transcript.text.delta\",\"delta\":\"你好\"}\r\n\r\n";
        String done = "data: {\"type\":\"transcript.text.done\",\"text\":\"你好，世界！\"}\n\n";
        ArrayList<String> partials = new ArrayList<>();
        try (Response response = reply(asrStream,200,sse,bytes(":ignored\n\n" + delta
                + delta.replace("你好","，世界") + done))) {
            check(SpeechHttp.read(response,false,partials::add).equals("你好，世界！"));
            check(partials.size() == 2 && "你好，世界".equals(partials.get(1)));
        }
        String editDelta = "data: {\"choices\":[{\"delta\":{\"content\":\"建议\"},\"finish_reason\":null}]}\n\n";
        String end = "data: {\"choices\":[{\"delta\":{},\"finish_reason\":\"stop\"}]}\n\ndata: [DONE]\n\n";
        partials.clear();
        try (Response response = reply(editStream,200,sse,bytes(editDelta + editDelta.replace("建议","稿") + end))) {
            check(SpeechHttp.read(response,true,partials::add).equals("建议稿"));
            check(partials.size() == 2 && "建议".equals(partials.get(0)));
        }
        try (Response response = reply(asrStream,200,type,transcript)) {
            check(SpeechHttp.read(response,false,partials::add).equals("实时文本"));
        }
        invalid(upload,false,200,sse,bytes(delta + done));
        for (String malformed : new String[]{delta, delta + "data: [DONE]\n\n", "data: {\"error\":{}}\n\n",
                "data: {\"type\":\"transcript.text.delta\",\"delta\":\"short\",\"delta\":\"changed\"}\n\n" + done}) {
            try (Response response = reply(asrStream,200,sse,bytes(malformed))) {
                try { SpeechHttp.read(response,false,partials::add); throw new AssertionError(); }
                catch (IOException expected) { /* no terminal result */ }
            }
        }
        for (String malformed : new String[]{editDelta, editDelta + end.replace("stop","length"),
                editDelta + "data: [DONE]\n\n", ": ".repeat(300000) + editDelta + end}) {
            try (Response response = reply(editStream,200,sse,bytes(malformed))) {
                try { SpeechHttp.read(response,true,partials::add); throw new AssertionError(); }
                catch (IOException expected) { /* no terminal result */ }
            }
        }
    }
}
