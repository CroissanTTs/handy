package com.limelight.control;

import android.content.Context;
import android.media.AudioRecord;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

/** Simulates a driver blocked in read(). No recording or socket devices are available. */
public final class SpeechCaptureTest implements SpeechCapture.Listener {
    final CountDownLatch done = new CountDownLatch(1);
    volatile byte[] wave;
    volatile String error;
    volatile int ready;

    public void ready() { ready++; }
    public void complete(byte[] bytes, String problem) {
        if (AudioRecord.active) throw new AssertionError("capture driver still active");
        error = problem;
        wave = bytes;
        done.countDown();
    }

    public static void main(String[] args) throws Exception {
        SpeechCaptureTest fixture = new SpeechCaptureTest();
        boolean live = args[0].startsWith("live");
        java.util.ArrayList<Integer> sent = new java.util.ArrayList<>();
        SpeechCapture capture = new SpeechCapture(fixture, live ? (samples, size) -> {
            for (int i=0; i<size; i++) assert samples[i] == sent.size()*2400 + i;
            sent.add(size);
            return true;
        } : null);
        if ("denied".equals(args[0])) {
            Context.permission = -1;
            capture.start(new Context());
            assert fixture.done.await(2, TimeUnit.SECONDS);
            assert fixture.error != null && AudioRecord.created == 0;
            return;
        }
        capture.start(new Context());
        assert AudioRecord.blocked.await(2, TimeUnit.SECONDS);
        boolean cancel = args[0].contains("cancel");
        if (cancel) { capture.cancel(); capture.cancel(); }
        else { capture.stop(); capture.stop(); }
        assert AudioRecord.released.await(2, TimeUnit.SECONDS);
        AudioRecord.reader.join(2000);
        assert !AudioRecord.reader.isAlive() && !AudioRecord.active;
        assert AudioRecord.stops == 1 && AudioRecord.releases == 1 && fixture.ready == 1;
        for (short sample : AudioRecord.pcm) assert sample == 0;
        if (live) {
            assert AudioRecord.rate == 24000 && fixture.error == null;
            if (cancel) {
                assert fixture.done.getCount() == 1 && sent.equals(java.util.List.of(2400,2400));
            } else {
                assert sent.equals(java.util.List.of(2400,2400,500)) && fixture.wave.length == 0;
            }
            return;
        }
        if (cancel) {
            assert fixture.done.getCount() == 1 && fixture.wave == null;
        } else {
            assert fixture.error == null && fixture.wave.length == 44 + 2 * 3840;
            ByteBuffer header = ByteBuffer.wrap(fixture.wave).order(ByteOrder.LITTLE_ENDIAN);
            assert header.getInt(0) == 0x46464952 && header.getInt(4) == fixture.wave.length - 8;
            assert header.getInt(8) == 0x45564157 && header.getInt(12) == 0x20746d66;
            assert header.getShort(20) == 1 && header.getShort(22) == 1;
            assert header.getInt(24) == 16000 && header.getInt(28) == 32000;
            assert header.getShort(32) == 2 && header.getShort(34) == 16;
            assert header.getInt(36) == 0x61746164 && header.getInt(40) == 7680;
            assert header.getShort(44) == 1024;
        }
    }
}
