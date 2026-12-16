package com.limelight.control;

import android.content.Context;
import android.os.Build;
import android.os.Handler;
import android.view.View;
import android.widget.*;
import java.util.*;

/** Exercise the actual settings page and its I/O controller using inert, in-memory controls. */
public final class SpeechSettingsTest {
    static int returns;
    static final Context context = new Context();
    static SpeechUi ui;

    static SpeechSettings page() throws Exception {
        ui = new SpeechUi(context);
        SpeechSettings settings = new SpeechSettings(ui, new SpeechPanel.Session());
        settings.attach(() -> {});
        if (settings.busy()) Handler.pump();
        settings.page(() -> true, () -> returns++);
        return settings;
    }

    public static void main(String[] args) throws Exception {
        final String remember = "在本机记住令牌与改写提示", confirm = "我了解风险，同意在此设备加密保存";
        final String save = "保存设置", clear = "清除服务设置和密钥";
        final String url = "https://service.invalid/api";
        String asr = SpeechRememberTest.fake(), writer = SpeechRememberTest.fake(), prompt = SpeechRememberTest.fake();
        Build.VERSION.SDK_INT = 21;
        SpeechSettings old = page();
        assert !ui.choices.get(remember).enabled && !ui.choices.get(remember).isChecked();
        old.close();
        Build.VERSION.SDK_INT = 35;
        SpeechSettings settings = page();
        assert !ui.choices.get(remember).isChecked();
        ui.choices.get("自定义转写 · 确认后上传").click.run();
        ui.choices.get("启用独立改写服务").setChecked(true);
        ui.fields.get(0).setText(url);
        ui.fields.get(2).setText(asr);
        ui.fields.get(3).setText(url);
        ui.fields.get(4).setText("custom");
        ui.fields.get(5).setText(writer);
        ui.fields.get(9).setText(prompt);
        ui.choices.get(remember).setChecked(true);
        ui.buttons.get(save).run();
        assert returns == 0 && SpeechVault.called == 0 && context.prefs.data.isEmpty();
        ui.choices.get(confirm).setChecked(true);
        ui.choices.get(remember).setChecked(false);
        assert !ui.choices.get(confirm).isChecked();
        ui.choices.get(remember).setChecked(true);
        ui.choices.get(confirm).setChecked(true);
        ui.buttons.get(save).run();
        assert returns == 1;
        Handler.pump();
        assert settings.service(false).key.equals(asr) && settings.service(true).key.equals(writer);
        assert settings.prompt().equals(prompt);
        for (String item : List.of(asr, writer, prompt)) assert !context.prefs.data.containsValue(item);
        settings.close();
        SpeechSettings restored = page();
        assert ui.choices.get(remember).isChecked();
        assert ui.fields.get(2).value.isEmpty() && ui.fields.get(5).value.isEmpty();
        assert ui.fields.get(9).value.equals(prompt);
        assert restored.service(false).key.equals(asr) && restored.service(true).key.equals(writer);
        ui.fields.get(3).setText(url + "/changed");
        assert !ui.fields.get(9).value.equals(prompt);
        ui.buttons.get(save).run();
        Handler.pump();
        assert restored.service(true).key.isEmpty() && restored.service(false).key.equals(asr);
        assert !restored.prompt().equals(prompt);
        restored.close();
        SpeechSettings disable = page();
        ui.choices.get(remember).setChecked(false);
        ui.buttons.get(save).run();
        Handler.pump();
        assert SpeechVault.stored == null && disable.service(false).key.equals(asr);
        disable.close();
        SpeechSettings next = page();
        assert next.service(false).key.isEmpty() && !ui.choices.get(remember).isChecked();
        ui.buttons.get(clear).run();
        Handler.pump();
        assert next.mode() == SpeechSession.Mode.LOCAL && !next.editing() && SpeechVault.stored == null;
        next.close();
    }
}

final class SpeechUi {
    final com.limelight.ui.HandyUi theme = new com.limelight.ui.HandyUi();
    final Context activity;
    final Map<String,CheckBox> choices = new HashMap<>();
    final Map<String,Runnable> buttons = new HashMap<>();
    final List<EditText> fields = new ArrayList<>();
    SpeechUi(Context context) { activity = context; }
    void choice(CheckBox box, String label) { choices.put(label, box); }
    View button(String label, boolean primary, Runnable callback) { buttons.put(label, callback); return new View(); }
    void row(LinearLayout page, View left, View right) {}
    LinearLayout column() { return new LinearLayout(); }
    TextView text(LinearLayout page, String label, boolean title) { return new TextView(); }
    EditText field(LinearLayout page, String hint, String value, int max, int lines, boolean secret) {
        EditText result = new EditText();
        result.setText(value);
        fields.add(result);
        return result;
    }
}

final class SpeechPanel {
    static final class Session {
        long version;
        final Map<String,String> local = new HashMap<>();
        void remember(boolean edit, SpeechService service) { local.put(edit + service.url, service.key); }
        String key(boolean edit, String url) { return local.getOrDefault(edit + url, ""); }
        void rememberLive(SpeechService service) { local.put("live" + service.url, service.key); }
        String liveKey(String url) { return local.getOrDefault("live" + url, ""); }
        void prompt(String url, String text) { local.put("prompt" + url, text); }
        String prompt(String url) { return local.get("prompt" + url); }
        void clear() { local.clear(); }
    }
}

final class SpeechSession { enum Mode { LOCAL, SYSTEM, WHISPER, ONLINE, LIVE } }
final class SpeechHttp { static String validatePrompt(String text) { return text; } }
