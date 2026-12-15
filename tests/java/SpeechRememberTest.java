package com.limelight.control;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;
import android.os.Handler;
import java.io.IOException;
import java.util.UUID;

/** Only fake preferences and a memory-only stand-in for device storage. */
public final class SpeechRememberTest {
    static String fake() { return UUID.randomUUID().toString(); }
    static final Context context = new Context();
    static final SharedPreferences preferences = new SharedPreferences();
    static final String[] urls = {"https://a.invalid/api", "wss://b.invalid/live", "https://c.invalid/edit"};
    static final String[] values = {fake(),fake(),fake(),fake()};
    static int callbacks;

    static SpeechRemember open() {
        SpeechRemember store = new SpeechRemember(context, preferences);
        store.attach(urls.clone(), () -> callbacks++);
        return store;
    }

    static void save(SpeechRemember store, boolean keep) {
        store.update(preferences.edit(), keep, urls.clone(), values.clone(), false);
        for (String value : values) assert !preferences.data.containsValue(value);
    }

    public static void main(String[] args) throws Exception {
        Build.VERSION.SDK_INT = 21;
        SpeechRemember old = open();
        assert !old.supported() && !old.enabled() && !old.busy();
        save(old, false);
        assert SpeechVault.called == 0;
        Build.VERSION.SDK_INT = 35;
        SpeechRemember first = open();
        assert !first.enabled() && first.ready();
        save(first, false);
        assert SpeechVault.called == 0;
        SpeechRemember stale = open();
        save(first, true);
        assert first.busy() && !first.ready();
        Handler.pump();
        assert first.enabled() && first.ready() && SpeechVault.called == 1;
        assert !stale.ready();
        SpeechRemember next = open();
        assert next.busy();
        Handler.pump();
        for (int i = 0; i < values.length; i++) {
            assert values[i].equals(next.value(i, urls[Math.min(i, 2)]));
            assert next.value(i, urls[Math.min(i, 2)] + "/other").isEmpty();
        }
        int before = callbacks;
        SpeechRemember closed = open();
        closed.close();
        Handler.pump();
        assert callbacks == before && closed.value(0, urls[0]).isEmpty();
        save(next, false);
        Handler.pump();
        assert next.ready() && !next.enabled() && SpeechVault.stored == null;
        assert next.value(0, urls[0]).isEmpty() && first.value(0, urls[0]).isEmpty();
        save(next, true);
        Handler.pump();
        SpeechVault.unavailable = true;
        SpeechRemember invalid = open();
        Handler.pump();
        assert !invalid.enabled() && !invalid.ready() && !invalid.notice().isEmpty();
        save(invalid, false);
        Handler.pump();
        assert invalid.ready() && !invalid.enabled() && !invalid.notice().isEmpty();
        SpeechVault.unavailable = false;
        SpeechRemember cleanup = open();
        Handler.pump();
        assert SpeechVault.stored == null && !cleanup.enabled();
        SpeechVault.failSave = true;
        save(cleanup, true);
        Handler.pump();
        assert !cleanup.enabled() && cleanup.ready() && !cleanup.notice().isEmpty();
        SpeechVault.failSave = false;
        save(cleanup, true);
        cleanup.close();
        SpeechRemember reopened = open();
        Handler.pump();
        Handler.pump();
        assert reopened.enabled() && values[3].equals(reopened.value(3,urls[2]));
        reopened.update(preferences.edit().clear(), false, urls, null, true);
        Handler.pump();
        assert SpeechVault.stored == null && !open().enabled();
        for (String value : values) assert !preferences.data.containsValue(value);
    }
}

final class SpeechVault {
    static volatile String[] stored;
    static volatile boolean unavailable, failSave;
    static volatile int called;
    static void save(Context context, String[] urls, String[] values) throws IOException {
        called++;
        if (unavailable || failSave) throw new IOException();
        stored = values.clone();
    }
    static String[] load(Context context, String[] urls) throws IOException {
        called++;
        if (unavailable || stored == null) throw new IOException();
        return stored.clone();
    }
    static void clear(Context context) throws IOException {
        called++;
        if (unavailable) throw new IOException();
        stored = null;
    }
}
