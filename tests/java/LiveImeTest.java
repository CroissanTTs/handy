package com.limelight.control;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/** No Android framework or real input. Each entry is a single PanelInput operation. */
public final class LiveImeTest {
    private static void check(boolean ok) {
        if (!ok) throw new AssertionError();
    }
    private static void eq(Object expected, Object actual) {
        if (!expected.equals(actual)) throw new AssertionError("expected " + expected + " got " + actual);
    }
    private static final class Fake implements LiveIme.Sink {
        final List<String> events = new ArrayList<>();
        final LiveIme editor = new LiveIme(this);
        boolean ready = true, pauseAfterKey;
        public boolean active() { return ready; }
        public void key(String key) { events.add(key); if (pauseAfterKey) ready = false; }
        public void text(String text) { Macro.textLength(text); events.add(":" + text); }
        void expect(String... entries) {
            eq(Arrays.asList(entries), events);
            events.clear();
        }
    }
    private static void chinese() {
        Fake f = new Fake(); LiveIme e = f.editor;
        check(e.setComposingText("n",1));
        check(e.setComposingText("niha",1));
        check(e.setComposingText("nihao",1));
        eq("nihao",e.preedit());
        f.expect();
        check(e.commitText("你好",1));
        f.expect(":你好");
        check(e.finishComposingText());
        check(e.finishComposingText());
        eq("", e.preedit());
        f.expect();
        check(e.setComposingText("ma",1));
        check(e.deleteSurroundingText(1,0,false));
        eq("m",e.preedit());
        check(e.key("BACKSPACE"));
        check(e.finishComposingText());
        eq("你好",e.text());
        f.expect();
        check(e.setComposingText("a",1));
        check(e.commitText("",1));
        f.expect();
        check(e.commitText("好",1));
        check(e.commitText("好",1));
        f.expect(":好",":好");
        check(e.setComposingText("nihao",1));
        check(e.key("LEFT"));
        check(e.key("DELETE"));
        eq("niha",e.preedit());
        check(e.key("ESC"));
        eq("你好好好",e.text());
        f.expect();
        check(e.setComposingText("pin",1));
        check(e.key("CTRL+V"));
        f.expect("CTRL+V");
    }
    private static void correctionAndSelection() {
        Fake f = new Fake(); LiveIme e = f.editor;
        check(e.setComposingText("teh",1));
        check(e.finishComposingText());
        f.expect(":teh");
        check(e.setComposingRegion(0,3));
        check(e.setComposingText("the",1));
        f.expect();
        check(e.commitText("the",1));
        f.expect("BACKSPACE","BACKSPACE","BACKSPACE",":the");
        check(e.setComposingRegion(0,3));
        check(e.finishComposingText());
        check(e.commitCorrection(0,"teh","the")); // already applied; metadata only
        f.expect();
        check(e.commitCorrection(0,"the","this"));
        f.expect("BACKSPACE","BACKSPACE","BACKSPACE",":this");
        check(e.setSelection(3,1));
        check(e.commitText("oo",1));
        eq("toos",e.text());
        f.expect("LEFT","BACKSPACE","BACKSPACE",":oo");
        check(e.replaceText(1,3,"e",1));
        eq("tes",e.text());
        f.expect("BACKSPACE","BACKSPACE",":e");
        check(e.deleteSurroundingText(0,1,false)); f.expect("DELETE");
        check(e.commitText("字",0)); f.expect(":字","LEFT");
        check(e.replaceText(2,3,"",1)); f.expect("DELETE");
        Fake trailing = new Fake();
        check(trailing.editor.commitText("thee ",1)); trailing.expect(":thee ");
        check(trailing.editor.commitCorrection(0,"thee","the"));
        eq("the ",trailing.editor.text());
        eq(4,trailing.editor.end());
        trailing.expect("LEFT","BACKSPACE","BACKSPACE","BACKSPACE","BACKSPACE",":the","RIGHT");
        check(trailing.editor.commitCorrection(0,"thee","the"));
        trailing.expect();
    }
    private static void emoji() {
        for (String emoji : new String[]{"😄","👍🏾","👨‍👩‍👧","🏳️‍🌈","e\u0301","🇨🇳","2️⃣"}) {
            Fake f = new Fake(); LiveIme e = f.editor;
            check(e.commitText("中" + emoji,1));
            f.expect(":中" + emoji);
            check(e.deleteSurroundingText(1,0,false));
            eq("中",e.text()); f.expect("BACKSPACE");
            check(e.setComposingText(emoji,1));
            check(e.deleteSurroundingText(1,0,true));
            check(e.finishComposingText());
            eq("中",e.text()); f.expect();
        }
        Fake f = new Fake(); LiveIme e = f.editor;
        check(e.commitText("1😀中",1));
        check(e.deleteSurroundingText(2,0,true));
        eq("1",e.text()); f.expect(":1😀中","BACKSPACE","BACKSPACE");
        check(e.commitText("😀",1));
        check(e.setSelection(2,3));
        check(e.commitText("新",1));
        f.expect(":😀","BACKSPACE",":新");
        Fake joined = new Fake();
        check(joined.editor.commitText("👍",1));
        check(joined.editor.commitText("🏽",1));
        check(joined.editor.key("BACKSPACE"));
        joined.expect(":👍",":🏽","BACKSPACE");
        eq("",joined.editor.text());
    }
    private static void keysAndBatch() {
        Fake f = new Fake(); LiveIme e = f.editor;
        check(e.key("BACKSPACE")); check(e.key("DELETE"));
        f.expect("BACKSPACE","DELETE");
        check(e.beginBatchEdit()); check(e.beginBatchEdit());
        check(e.setComposingText("he",1)); check(e.commitText("hello",1));
        f.expect(":hello"); // notification batching must not delay a real commit
        check(e.endBatchEdit()); check(!e.endBatchEdit());
        check(!e.endBatchEdit());
        check(e.commitText("\r\n",1)); check(e.commitText("\n",1));
        check(e.commitText("\t",1));
        f.expect("ENTER","ENTER","TAB");
        check(e.setComposingText("ok",1));
        check(e.key("ENTER"));
        f.expect(":ok","ENTER");
        check(e.paste("a\nb\t中😀")); f.expect(":a\nb\t中😀");
        check(!e.paste("")); check(!e.paste(null)); f.expect();
        check(e.paste("\n")); check(e.paste("\t")); f.expect(":\n",":\t");
        check(e.key("CTRL+V")); f.expect("CTRL+V");
        check(e.deleteSurroundingText(1,0,false)); f.expect("BACKSPACE");
    }

    private static void explicitPaste() {
        String block="  甲  乙\n\n\n\t丙  \r\n\r\n丁　e\u0301🙂\n\n";
        String dense="\n".repeat(8000)+block;
        String exact=" ".repeat(16384-dense.getBytes(java.nio.charset.StandardCharsets.UTF_8).length)+dense;
        for(String source:new String[]{"\r\n","\n\n","\n".repeat(8),"\t　 ",block,exact}) {
            Fake paste=new Fake();
            check(paste.editor.paste(source));
            paste.expect(":"+source);
        }
        Fake oversized=new Fake();
        check(oversized.editor.paste("old")); oversized.expect(":old");
        check(oversized.editor.setSelection(0,3));
        for(String bad:new String[]{exact+"\n","\n".repeat(16384),"a".repeat(16381)+"🙂"}) {
            try { oversized.editor.paste(bad); throw new AssertionError("oversized paste accepted"); }
            catch(IllegalArgumentException expected) { /* no selection deletion on failure */ }
            oversized.expect();
            eq("old",oversized.editor.text());
        }
        Fake f = new Fake(); LiveIme e = f.editor;
        check(e.commitText("abc",1));
        check(e.setComposingRegion(0,3)); // suggestion, not a selection
        check(e.paste("X"));
        eq("abcX",e.text()); f.expect(":abc",":X");
        check(e.setComposingRegion(0,4));
        check(e.setSelection(4,2));
        check(e.paste("👩‍🔧"));
        eq("ab👩‍🔧",e.text()); f.expect("BACKSPACE","BACKSPACE",":👩‍🔧");
        check(e.setComposingRegion(0,2));
        check(e.setComposingText("ni",1)); // revising a previous word
        check(e.paste("你"));
        eq("ab👩‍🔧你",e.text()); f.expect(":你");
        check(e.setSelection(e.text().length(),2));
        check(e.setComposingText("pin",1)); // an actual selection was replaced
        check(e.setComposingText("pinyin",1));
        check(e.paste("好"));
        eq("ab好",e.text()); f.expect("BACKSPACE","BACKSPACE",":好");
        check(e.beginBatchEdit());
        check(e.setComposingText("字",1));
        check(e.finishComposingText());
        check(e.paste("段"));
        check(!e.endBatchEdit());
        eq("ab好字段",e.text()); f.expect(":字段");
    }

    private static void draftDeletesAndMovement() {
        Fake f = new Fake(); LiveIme e = f.editor;
        check(e.commitText("留",1)); f.expect(":留");
        check(e.setComposingText("nihao",1));
        check(e.setSelection(6,3)); check(e.key("BACKSPACE"));
        eq("ni",e.preedit()); eq(3,e.end());
        check(e.setComposingText("a👩‍🔧b",1));
        check(e.setSelection(2,e.end()-1));
        check(e.deleteSurroundingText(1,1,true));
        eq("👩‍🔧",e.preedit());
        check(e.key("DELETE"));
        eq("留",e.text()); f.expect();
        check(e.commitText("abc",1)); f.expect(":abc");
        check(e.setComposingRegion(1,4));
        check(e.key("BACKSPACE")); f.expect("BACKSPACE");
        Fake marked = new Fake();
        check(marked.editor.commitText("teh",1));
        check(marked.editor.setComposingRegion(0,3));
        check(marked.editor.key("BACKSPACE"));
        check(marked.editor.commitText("the",1));
        eq("the",marked.editor.text());
        marked.expect(":teh","BACKSPACE","BACKSPACE","BACKSPACE",":the");
        check(marked.editor.setComposingRegion(0,3));
        check(marked.editor.setSelection(1,3));
        check(marked.editor.key("DELETE"));
        check(marked.editor.commitText("to",1));
        eq("to",marked.editor.text());
        marked.expect("BACKSPACE","BACKSPACE","BACKSPACE",":to");
        eq("留ab",e.text());
        check(e.finishComposingText()); f.expect();
        check(e.setSelection(1,1));
        check(e.key("ENTER")); f.expect("LEFT","LEFT","ENTER");
        check(e.commitText("wxyz",1)); f.expect(":wxyz");
        check(e.setSelection(2,4));
        check(e.commitText("\n",1)); f.expect("BACKSPACE","BACKSPACE","ENTER");
        check(e.deleteSurroundingText(10,0,false)); f.expect();
        check(!e.replaceText(8,13,"stale",1));
        check(!e.setComposingRegion(2,8)); f.expect();
        check(e.key("BACKSPACE")); f.expect("BACKSPACE");
    }

    private static void finishInsideBatch() {
        Fake f = new Fake(); LiveIme e = f.editor;
        check(e.setComposingText("你",1));
        check(e.beginBatchEdit()); check(e.finishComposingText());
        eq("",e.preedit()); f.expect();
        check(e.commitText("你",1)); f.expect(":你");
        check(!e.endBatchEdit()); f.expect();
        check(e.commitText("你",1)); f.expect(":你"); // a genuine second press
        check(e.setComposingText("hao",1));
        check(e.beginBatchEdit()); check(e.finishComposingText());
        check(e.deleteSurroundingText(3,0,false));
        check(e.commitText("好",1)); check(!e.endBatchEdit());
        f.expect(":好"); eq("你你好",e.text());
        check(e.setComposingText("abc",1));
        check(e.beginBatchEdit()); check(e.finishComposingText());
        check(e.commitText(" ",1)); check(!e.endBatchEdit());
        f.expect(":abc "); eq("你你好abc ",e.text());
        check(e.beginBatchEdit()); check(e.beginBatchEdit());
        check(e.setComposingText("word",1)); check(e.finishComposingText());
        check(e.endBatchEdit()); f.expect();
        check(!e.endBatchEdit()); f.expect(":word");
        check(e.finishComposingText()); f.expect();
        check(e.setComposingText("甲",1)); check(e.beginBatchEdit()); check(e.finishComposingText());
        check(e.commitText("乙",1)); check(!e.endBatchEdit());
        f.expect(":甲乙");
        check(e.setComposingText("ok",1)); check(e.beginBatchEdit()); check(e.finishComposingText());
        check(e.commitText("ok!",1)); check(!e.endBatchEdit());
        f.expect(":ok!");
        check(e.beginBatchEdit()); check(e.setComposingText("old",1));
        check(e.finishComposingText()); e.close();
        check(!e.endBatchEdit()); f.expect();
    }
    private static void invalidAndRevoked() {
        Fake f = new Fake(); LiveIme e = f.editor;
        check(e.commitText("x",1)); f.expect(":x");
        check(e.setSelection(0,1));
        for (String bad : new String[]{"\ud800","a\u0000b","x".repeat(16385),"\"".repeat(16384)}) {
            try { e.commitText(bad,1); throw new AssertionError("unsafe input"); }
            catch (IllegalArgumentException expected) { /* before any deletion */ }
        }
        f.expect();
        eq("x",e.text());
        try { e.deleteSurroundingText(Integer.MAX_VALUE,Integer.MAX_VALUE,true); throw new AssertionError("unbounded delete"); }
        catch (IllegalArgumentException expected) { /* bounded, no keys sent */ }
        f.expect();
        check(e.setComposingText("pin",1));
        e.close(); eq("",e.text());
        check(!e.finishComposingText()); check(!e.commitText("旧",1));
        check(!e.key("ENTER")); f.expect();
        Fake focus = new Fake();
        check(focus.editor.setComposingText("abc",1)); focus.ready = false;
        check(!focus.editor.finishComposingText()); focus.ready = true;
        check(!focus.editor.commitText("late",1)); focus.expect();
        Fake cut = new Fake();
        check(cut.editor.commitText("abc",1)); cut.expect(":abc");
        cut.pauseAfterKey = true;
        check(!cut.editor.replaceText(0,3,"z",1)); cut.expect("BACKSPACE");
        cut.ready = true; check(!cut.editor.key("BACKSPACE")); cut.expect();
    }
    /** Verify the observable remote document independently from the editor's own model. */
    private static void mixedEdits() {
        class Document implements LiveIme.Sink {
            String value = ""; int offset;
            public boolean active() { return true; }
            public void text(String part) {
                value = value.substring(0,offset)+part+value.substring(offset);
                offset += part.length();
            }
            public void key(String code) {
                int left = offset == 0 ? 0 : value.offsetByCodePoints(offset,-1);
                int right = offset == value.length() ? offset : value.offsetByCodePoints(offset,1);
                switch (code) {
                    case "LEFT": offset=left; break;
                    case "RIGHT": offset=right; break;
                    case "BACKSPACE": value=value.substring(0,left)+value.substring(offset);offset=left;break;
                    case "DELETE": value=value.substring(0,offset)+value.substring(right);break;
                    default: throw new AssertionError("unexpected key "+code);
                }
            }
        }
        java.util.Random random = new java.util.Random(731);
        String[] words = {"a","海","😁","a1","草地","🦊a",""};
        for (int n = 0; n < 60; n++) {
            Document doc = new Document(); LiveIme e = new LiveIme(doc);
            for (int i = 0; i < 60; i++) {
                int a = random.nextInt(e.text().length()+1), b = random.nextInt(e.text().length()+1);
                String word = words[random.nextInt(words.length)];
                switch (random.nextInt(5)) {
                    case 0:
                        check(e.setSelection(a,b));
                        check(e.commitText(word,random.nextInt(4)-1));
                        break;
                    case 1:
                        check(e.replaceText(a,b,word,1));
                        break;
                    case 2:
                        String original = doc.value;
                        check(e.setComposingText("pin",1));
                        check(e.key("BACKSPACE"));
                        eq(original,doc.value);
                        check(e.commitText(word,1));
                        break;
                    case 3:
                        check(e.deleteSurroundingText(random.nextInt(3),random.nextInt(3),random.nextBoolean()));
                        break;
                    default: check(e.commitText(word,1));
                }
                eq(e.text(),doc.value);
                eq(e.end(),doc.offset);
                if (e.text().length() > 28) break;
            }
        }
    }
    public static void main(String[] args) {
        chinese(); correctionAndSelection(); emoji(); keysAndBatch(); invalidAndRevoked();
        explicitPaste(); draftDeletesAndMovement(); finishInsideBatch(); mixedEdits();
        System.out.println("Live IME core checks passed");
    }
}
