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
        int errors, dismissals;
        final List<String> sent = new ArrayList<>();
        public boolean active() { return active; }
        public void key(String key) { sent.add(key); }
        public void text(String value) { sent.add(":"+value); }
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
        check(c.setComposingText("ni",1));
        check(!view.requestPaste()); // rejected paste must preserve the live draft
        context.clipboard.data = new ClipData("q".repeat(16381)+"🙂");
        check(!c.performContextMenuAction(android.R.id.paste));
        context.clipboard.data = new ClipData("\n".repeat(16384));
        check(!c.performContextMenuAction(android.R.id.pasteAsPlainText));
        r.expect();
        check(c.getEditable().toString().equals("ni"));
        context.clipboard.data = new ClipData("甲");
        check(view.requestPaste());
        check(c.getEditable().length() == 0);
        check(!c.commitText("你",1) && !c.finishComposingText());
        r.expect(":甲");
        c = attach(view);
        check(c.commitText("ab",1) && c.setComposingRegion(0,2));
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
        view.onApplyWindowInsets(new WindowInsets(true));
        check(current.setComposingText("hidden",1));
        view.onApplyWindowInsets(new WindowInsets(false));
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
        edits(); pasteConnection(); keys(); stale();
        System.out.println("Live IME connection and focus checks passed");
    }
}
