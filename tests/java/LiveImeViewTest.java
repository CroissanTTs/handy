package com.limelight.control;

import android.content.Context;
import android.content.ClipData;
import android.os.Build;
import android.view.KeyEvent;
import android.view.WindowInsets;
import android.view.inputmethod.BaseInputConnection;
import android.view.inputmethod.EditorInfo;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/** Exercises the actual view through a synthetic Android platform, not an installed keyboard. */
public final class LiveImeViewTest {
    private static void check(boolean ok) { if (!ok) throw new AssertionError(); }
    private static final class Receiver implements LiveImeView.Listener {
        boolean active = true;
        Runnable paste;
        boolean mapped;
        int errors, dismissals;
        final List<String> sent = new ArrayList<>();
        public boolean active() { return active; }
        public void key(String key) { sent.add(key); }
        public void text(String value) { sent.add(":"+value); }
        public Runnable systemPaste() {return paste;}
        public boolean mappedPaste(KeyEvent event) {
            if(!mapped||!event.hasModifiers(KeyEvent.META_CTRL_ON))return false;
            if(PasteShortcut.firstDown(event))sent.add("mapped");
            return true;
        }
        public void onError(String message) { errors++; }
        public void onDismiss() { dismissals++; }
        void expect(String... values) {
            if (!sent.equals(Arrays.asList(values))) throw new AssertionError(sent.toString());
            sent.clear();
        }
    }
    private static BaseInputConnection attach(LiveImeView view) {
        view.open();
        EditorInfo info = new EditorInfo();
        BaseInputConnection c = (BaseInputConnection)view.onCreateInputConnection(info);
        check(c != null && info.initialSelStart == 0 && info.initialSelEnd == 0);
        return c;
    }
    private static void edits() {
        Context context = new Context(); Receiver r = new Receiver();
        LiveImeView view = new LiveImeView(context,r);
        BaseInputConnection c = attach(view);
        int notified = context.ime.updates;
        check(c.beginBatchEdit());
        check(c.setComposingText("ni",1));
        check(c.getEditable().toString().equals("ni"));
        check(c.setComposingText("nihao",1));
        check(context.ime.updates == notified);
        r.expect();
        check(c.commitText("你好",1));
        r.expect(":你好");
        check(!c.endBatchEdit());
        check(context.ime.updates == notified+1);
        check(c.finishComposingText());
        check(c.replaceText(1,2,"呀",1,null));
        r.expect("BACKSPACE",":呀");
        check(c.commitText("😀",1));
        check(c.deleteSurroundingTextInCodePoints(1,0));
        check(c.performEditorAction(EditorInfo.IME_ACTION_NEXT));
        check(c.performEditorAction(EditorInfo.IME_ACTION_DONE));
        check(!c.performEditorAction(49061)); // an unknown IME action must not submit a form
        r.expect(":😀","BACKSPACE","TAB","ENTER");
        check(c.setComposingText("wordx",1));
        check(view.sendKey("BACKSPACE"));
        check(view.sendKey("ENTER"));
        r.expect(":word","ENTER");
        check(!c.commitText("late",1)); // toolbar moved the desktop caret
        c = attach(view);
        check(c.setComposingText("pending",1));
        check(view.sendKey("LEFT"));
        check(c.getEditable().toString().equals("pending"));
        check(view.sendKey("ESC"));
        check(!c.finishComposingText());
        c = attach(view);
        r.expect();
        check(!c.commitText("\ud800",1));
        check(r.errors == 1 && context.clipboard.reads == 0);
        check(!view.requestPaste());
        check(r.errors == 2);
        // One system keyboard insertion, with 134 LF. It must not become
        // a run of Enter/Tab shortcuts or a sequence of separate words.
        String sample="  甲\t  🙂\n\n乙\n\n\n"+"丙\n\n\n\n\n\n\n\n".repeat(16)+"丁\n  ";
        check(c.commitText(sample,1));
        r.expect(":"+sample);
        check(context.clipboard.reads==1);
        String block="  甲  乙\n\n\n\t丙  \r\n\r\n丁　e\u0301🙂\n\n";
        context.clipboard.data = new ClipData(block);
        check(c.performContextMenuAction(android.R.id.paste));
        r.expect(":"+block);
        context.clipboard.data = new ClipData("URI label");
        context.clipboard.data.uri = new Object();
        check(!view.requestPaste());
        context.clipboard.data = new ClipData("first");
        context.clipboard.data.count = 2;
        check(!view.requestPaste());
        context.clipboard.data = new ClipData("intent");
        context.clipboard.data.intent = new Object();
        check(!view.requestPaste());
        context.clipboard.data = new ClipData("image label");
        context.clipboard.data.description.types = new String[]{"text/plain","image/*"};
        check(!view.requestPaste());
        int reads = context.clipboard.reads;
        r.expect();
        view.close();
        check(!view.sendKey("TAB"));
        check(!view.requestPaste() && context.clipboard.reads == reads);
        check(!c.performContextMenuAction(android.R.id.paste));
        check(context.clipboard.reads == reads);
        r.expect();
    }
    private static void pasteConnection() {
        Context context = new Context(); Receiver r = new Receiver();
        LiveImeView view = new LiveImeView(context,r);
        BaseInputConnection c = attach(view);
        context.clipboard.data = new ClipData("q".repeat(16381)+"🙂");
        check(!c.performContextMenuAction(android.R.id.paste));
        context.clipboard.data = new ClipData("\n".repeat(16384));
        check(!c.performContextMenuAction(android.R.id.pasteAsPlainText));
        r.expect();
        context.clipboard.data = new ClipData("甲");
        check(c.setComposingText("ni",1));
        int before=context.clipboard.reads;
        check(!view.requestPaste()&&!c.performContextMenuAction(android.R.id.paste));
        check(context.clipboard.reads==before&&c.getEditable().toString().equals("ni"));
        r.expect();
        check(c.commitText("你",1));r.expect(":你");
        check(view.requestPaste());
        check(c.getEditable().length() == 0);
        check(!c.commitText("你",1) && !c.finishComposingText());
        r.expect(":甲");
        c = attach(view);
        check(c.commitText("ab",1) && c.setComposingRegion(0,2));
        check(!c.performContextMenuAction(android.R.id.pasteAsPlainText));
        check(c.finishComposingText());
        check(c.performContextMenuAction(android.R.id.pasteAsPlainText));
        check(!c.commitText("late",1));
        r.expect(":ab",":甲");
        c = attach(view);
        KeyEvent paste = new KeyEvent(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_PASTE,0,0);
        int reads = context.clipboard.reads;
        check(c.sendKeyEvent(paste));
        check(view.onKeyDown(paste.getKeyCode(),paste)); // same physical key via both routes
        check(context.clipboard.reads == reads+1);
        check(!c.deleteSurroundingText(1,0));
        r.expect(":甲");
        c = attach(view);
        check(c.commitText("乙",1)); r.expect(":乙");
        view.close();
    }
    private static KeyEvent hardware(int code,int mods,int repeat) {
        KeyEvent event=new KeyEvent(KeyEvent.ACTION_DOWN,code,0,repeat);
        event.mods=mods;
        return event;
    }
    private static void confirmedDesktop() {
        Context context=new Context();
        Receiver r=new Receiver();
        LiveImeView view=new LiveImeView(context,r);
        context.clipboard.data=new ClipData("never read through the legacy editor");
        r.paste=()->{r.sent.add("paste");view.resetContext();};
        for(int id:new int[]{android.R.id.paste,android.R.id.pasteAsPlainText}) {
            BaseInputConnection c=attach(view);
            check(c.setComposingText("pending",1));
            check(!c.performContextMenuAction(id));
            check(c.getEditable().toString().equals("pending"));
            r.expect();
            check(c.commitText("已选",1));r.expect(":已选");
            check(c.performContextMenuAction(id));
            check(!c.finishComposingText()&&!c.commitText("late",1)&&!c.performContextMenuAction(id));
            r.expect("paste");
        }
        for(int mod:new int[]{0,KeyEvent.META_CTRL_ON,KeyEvent.META_META_ON}) {
            BaseInputConnection c=attach(view);
            int code=mod==0?KeyEvent.KEYCODE_PASTE:KeyEvent.KEYCODE_V;
            KeyEvent down=hardware(code,mod,0);
            check(c.sendKeyEvent(down));
            check(view.onKeyDown(code,down)); // same physical key via the other route
            check(view.onKeyDown(code,hardware(code,mod,1)));
            KeyEvent cancelled=hardware(code,mod,0);cancelled.canceled=true;
            check(view.onKeyDown(code,cancelled));
            KeyEvent up=new KeyEvent(KeyEvent.ACTION_UP,code,0,0);up.mods=mod;
            check(view.onKeyUp(code,up));
            r.expect("paste");
            check(!c.commitText("late",1));
        }
        BaseInputConnection c=attach(view);
        r.mapped=true;
        check(c.sendKeyEvent(hardware(KeyEvent.KEYCODE_V,KeyEvent.META_CTRL_ON,0)));
        check(c.sendKeyEvent(hardware(KeyEvent.KEYCODE_V,KeyEvent.META_CTRL_ON,1)));
        r.expect("mapped");
        r.mapped=false;
        check(c.sendKeyEvent(hardware(KeyEvent.KEYCODE_V,KeyEvent.META_CTRL_ON|KeyEvent.META_SHIFT_ON,0)));
        check(c.sendKeyEvent(hardware(KeyEvent.KEYCODE_V,KeyEvent.META_META_ON|KeyEvent.META_SHIFT_ON,0)));
        check(c.sendKeyEvent(hardware(KeyEvent.KEYCODE_V,KeyEvent.META_CTRL_ON|KeyEvent.META_ALT_ON,0)));
        check(c.sendKeyEvent(hardware(KeyEvent.KEYCODE_V,KeyEvent.META_CTRL_ON|KeyEvent.META_META_ON,0)));
        r.expect("CTRL+SHIFT+V","META+SHIFT+V","CTRL+ALT+V","CTRL+META+V");
        check(view.sendKey("CTRL+V")); // labelled remote paste
        r.expect("CTRL+V");
        c=attach(view);
        check(c.commitText("  甲 \n\n β\t🙂  ",1));
        r.expect(":  甲 \n\n β\t🙂  ");
        r.paste=()->r.errors++; // denied by the session, never fall through to old paste or key
        check(c.performContextMenuAction(android.R.id.paste));
        check(c.sendKeyEvent(hardware(KeyEvent.KEYCODE_V,KeyEvent.META_META_ON,0)));
        check(context.clipboard.reads==0&&r.errors==2);
        r.expect();
        view.close();
        check(!c.performContextMenuAction(android.R.id.paste)&&r.errors==2);
    }
    private static void pasteChords() {
        for(boolean mac:new boolean[]{true,false}) {
            String target=mac?"CMD+V":"CTRL+V";
            String other=mac?"CTRL+V":"CMD+V";
            for(String mod:mac?new String[]{"CMD","RCMD","META","COMMAND","WIN","RWIN"}:
                    new String[]{"CTRL","CONTROL","RCTRL"}) {
                check(PasteShortcut.saved(mac,Macro.parse("按键 "+mod+"+V")));
                check(PasteShortcut.saved(mac,Macro.parse("key "+mod.toLowerCase(java.util.Locale.ROOT)+"+v")));
                check(!PasteShortcut.saved(mac,Macro.parse("key "+mod+"+SHIFT+V")));
            }
            for(int mod:mac?new int[]{91,92}:new int[]{0x11d,0x19d}) {
                check(PasteShortcut.target(mac,new int[]{mod,0x12f}));
                check(!PasteShortcut.target(!mac,new int[]{mod,0x12f}));
                check(!PasteShortcut.target(mac,new int[]{mod,0x136,0x12f}));
                check(!PasteShortcut.target(mac,new int[]{mod,0x12e}));
            }
            check(!PasteShortcut.saved(mac,Macro.parse("key "+other)));
            check(!PasteShortcut.saved(mac,Macro.parse("key "+target+"\nwait 1")));
            check(!PasteShortcut.saved(mac,Macro.parse("text "+target)));
            check(!PasteShortcut.saved(mac,Macro.parse("key V")));
        }
        for(int mod:new int[]{91,92,0x11d,0x19d}) {
            List<Integer> events=new ArrayList<>();
            PasteShortcut.Forwarding keys=new PasteShortcut.Forwarding((code,down)->events.add(down?code:-code));
            keys.key(mod,true);
            check(keys.paste(hardware(0,0,0),0x12f));
            check(!keys.paste(hardware(0,KeyEvent.META_SHIFT_ON,0),0x12f));
            keys.consume();keys.key(mod,false);
            check(events.isEmpty());
            keys.key(mod,true);keys.key(0x12e,true);keys.key(0x12e,false);keys.consume();
            check(events.equals(List.of(mod,0x12e,-0x12e,-mod)));
            events.clear();
            keys.key(0x12e,true);keys.key(0x12e,false);keys.key(mod,false);
            check(events.equals(List.of(mod,0x12e,-0x12e,-mod)));
            events.clear();
            keys.key(mod,true);keys.key(0x136,true);
            check(!keys.paste(hardware(KeyEvent.KEYCODE_V,
                    PanelInput.modifier(mod)==2?KeyEvent.META_CTRL_ON:KeyEvent.META_META_ON,0),0x12f));
            keys.key(0x12f,true);
            keys.key(0x12f,false);keys.key(0x136,false);keys.key(mod,false);
            check(events.equals(List.of(mod,0x136,0x12f,-0x12f,-0x136,-mod)));
            events.clear();
            keys.key(mod,true);keys.reset();keys.key(mod,false);check(events.isEmpty());
            keys.key(mod,true);keys.key(mod,false);check(events.equals(List.of(mod,-mod)));
            events.clear();
            int second=mod==91||mod==92?0x11d:91;
            keys.key(mod,true);keys.key(second,true);
            check(!keys.paste(hardware(0,0,0),0x12f));
            keys.key(second,false);keys.key(mod,false);
            check(events.equals(List.of(mod,second,-second,-mod)));
        }
    }
    private static void keys() {
        Context context = new Context(); Receiver r = new Receiver();
        LiveImeView view = new LiveImeView(context,r);
        BaseInputConnection c = attach(view);
        KeyEvent down = new KeyEvent(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_A,'a',0);
        KeyEvent repeated = new KeyEvent(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_A,'a',1);
        KeyEvent up = new KeyEvent(KeyEvent.ACTION_UP,KeyEvent.KEYCODE_A,'a',0);
        check(c.sendKeyEvent(down));
        check(view.onKeyDown(down.getKeyCode(),down)); // duplicate route, same event
        check(view.onKeyDown(repeated.getKeyCode(),repeated));
        check(view.onKeyUp(up.getKeyCode(),up));
        check(c.sendKeyEvent(up));
        r.expect(":a",":a");
        KeyEvent later = new KeyEvent(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_A,'a',0);
        check(view.onKeyDown(later.getKeyCode(),later));
        check(view.onKeyUp(up.getKeyCode(),up));
        check(c.sendKeyEvent(later)); // IME forwarding may arrive after the direct key-up
        check(c.sendKeyEvent(up));
        r.expect(":a");
        check(c.sendKeyEvent(new KeyEvent(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_DEL,0,0)));
        check(c.sendKeyEvent(new KeyEvent(KeyEvent.ACTION_UP,KeyEvent.KEYCODE_DEL,0,0)));
        check(c.sendKeyEvent(new KeyEvent(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_ENTER,'\n',0)));
        check(c.sendKeyEvent(new KeyEvent(KeyEvent.ACTION_UP,KeyEvent.KEYCODE_ENTER,'\n',0)));
        r.expect("BACKSPACE","ENTER");
        check(c.sendKeyEvent(new KeyEvent("中文😀")));
        r.expect(":中文😀");
        check(c.setComposingText("word",1));
        check(c.sendKeyEvent(new KeyEvent(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_SPACE,' ',0)));
        check(c.sendKeyEvent(new KeyEvent(KeyEvent.ACTION_UP,KeyEvent.KEYCODE_SPACE,' ',0)));
        r.expect(":word",": ");
        check(c.setComposingText("候选",1));
        check(c.beginBatchEdit()); check(c.finishComposingText());
        check(c.commitText("候选",1)); check(!c.endBatchEdit());
        r.expect(":候选");
        view.close();
    }
    private static void stale() {
        Context context = new Context(); Receiver r = new Receiver();
        LiveImeView view = new LiveImeView(context,r);
        BaseInputConnection first = attach(view);
        check(first.setComposingText("pin",1));
        context.ime.old = first; // Simulate the platform finishing the editor during hide.
        view.close();
        check(first.getEditable().toString().isEmpty());
        BaseInputConnection next = attach(view);
        check(!first.finishComposingText() && !first.commitText("迟",1));
        first.closeConnection();
        check(first.frameworkCloses==1);
        check(next.setComposingText("x",1));
        view.resetContext();
        check(!next.commitText("旧",1));
        BaseInputConnection again = attach(view);
        check(again.setComposingText("pending",1));
        again.closeConnection();
        check(again.frameworkCloses==1 && again.getEditable().toString().isEmpty());
        check(!again.finishComposingText());
        BaseInputConnection current = attach(view);
        check(current.setComposingText("半",1));
        view.onWindowFocusChanged(false);
        check(r.dismissals == 1 && !current.finishComposingText());
        view.onWindowFocusChanged(true);
        current = attach(view);
        check(current.setComposingText("未",1));
        r.active = false;
        check(!current.finishComposingText());
        r.active = true;
        check(!current.commitText("晚到",1));
        current = attach(view);
        // Transient hidden insets during rotation or redisplay keep this editor active.
        view.onApplyWindowInsets(new WindowInsets(true));
        view.onApplyWindowInsets(new WindowInsets(false));
        view.onConfigurationChanged(new android.content.res.Configuration());
        check(!view.flushImeCheck());
        view.onApplyWindowInsets(new WindowInsets(true));
        view.onApplyWindowInsets(new WindowInsets(false));
        view.onApplyWindowInsets(new WindowInsets(true));
        check(!view.flushImeCheck());
        view.onApplyWindowInsets(new WindowInsets(true));
        check(current.setComposingText("hidden",1));
        view.onApplyWindowInsets(new WindowInsets(false));
        view.onApplyWindowInsets(new WindowInsets(false));
        int dismissed=r.dismissals;
        check(view.flushImeCheck() && r.dismissals==dismissed+1 && !view.flushImeCheck());
        check(!current.commitText("隐",1));
        r.expect();
        Build.VERSION.SDK_INT = 21;
        current = attach(view);
        check(current.commitText("新",1)); r.expect(":新");
        check(current.setComposingText("close",1));
        check(view.onKeyPreIme(KeyEvent.KEYCODE_BACK,new KeyEvent(KeyEvent.ACTION_UP,KeyEvent.KEYCODE_BACK,0,0)));
        check(!current.finishComposingText()); r.expect();
        current.closeConnection();check(current.frameworkCloses==0); r.expect();
    }
    public static void main(String[] args) {
        edits(); pasteConnection(); confirmedDesktop(); pasteChords(); keys(); stale();
        System.out.println("Live IME connection and focus checks passed");
    }
}
