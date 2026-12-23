package com.limelight.control;

import android.app.Activity;
import android.content.ClipData;
import android.content.ClipDescription;
import android.content.ClipboardManager;
import android.os.Build;
import android.os.Looper;
import android.os.PersistableBundle;
import android.text.Spanned;
import android.text.style.CharacterStyle;
import android.text.style.ImageSpan;
import java.util.ArrayList;
import java.util.List;

/** Synthetic clipboard only. The fake OS invokes listeners immediately and again later. */
public final class MobileClipboardTest implements MobileClipboard.Listener {
    final Activity phone = new Activity();
    final ClipboardManager os = phone.os;
    final MobileClipboard bridge = new MobileClipboard(phone,this);
    boolean allowed = true;
    final List<String> messages = new ArrayList<>(), texts = new ArrayList<>(), styles = new ArrayList<>();
    public boolean active() { return allowed; }
    public void changed(String text,String html) {
        check(allowed && Looper.main); texts.add(text); styles.add(html);
    }
    public void issue(String message) {
        check(message != null && !message.contains("synthetic-secret")); messages.add(message);
    }
    private static void check(boolean value) { if (!value) throw new AssertionError(); }
    private static ClipData plain(CharSequence s) { return ClipData.newPlainText("lab",s); }
    private static ClipData rich(String s,String html) { return ClipData.newHtmlText("lab",s,html); }
    private static ClipData marked(String key,boolean flag) {
        ClipData d = plain("synthetic-secret"); PersistableBundle flags = new PersistableBundle();
        flags.putBoolean(key,flag); d.description.setExtras(flags); return d;
    }

    private void changes() {
        os.copy(plain("previous"));
        check(bridge.start()); check(bridge.start());
        os.notifyChange();
        check(os.reads == 0 && texts.isEmpty()); // registration or classification of old contents
        os.copy(plain("新😀")); os.notifyChange();
        check(os.reads == 1 && texts.equals(List.of("新😀")) && styles.get(0) == null);
        os.copy(plain("新😀"));
        check(texts.size() == 1);
        os.copy(rich("新😀","<b>新😀</b>"));
        check(texts.size() == 2 && styles.get(1).equals("<b>新😀</b>"));
        os.copy(null);
        os.copy(plain("新😀"));
        check(texts.size() == 3);
        ClipboardManager.OnPrimaryClipChangedListener old = os.hook;
        bridge.stop(); bridge.stop();
        check(os.hook == null && !bridge.receive("late",null));
        os.copy(plain("while stopped"));
        int before = os.reads;
        check(bridge.start()); old.onPrimaryClipChanged(); os.notifyChange();
        check(os.reads == before && texts.size() == 3);
        os.copy(plain("fresh"));
        check(texts.size() == 4);
        bridge.allowRetry();
        before = os.reads;
        os.notifyChange();
        check(os.reads == before && texts.size() == 4);
        os.copy(plain("fresh"));
        check(texts.size() == 5);
        Looper.main = false;
        os.copy(plain("queued")); Looper.main = true;
        check(phone.queued != null);
        bridge.stop(); check(bridge.start()); phone.queued.run();
        check(texts.size() == 5);
        bridge.stop();
    }

    private void protection() {
        check(bridge.start());
        os.copy(marked(ClipDescription.EXTRA_IS_SENSITIVE,true));
        os.copy(marked(ClipDescription.EXTRA_IS_REMOTE_DEVICE,true));
        os.copy(marked("android.content.extra.DISALLOW_CROSS_DEVICE",true));
        os.copy(marked("CanUploadToCloudClipboard",false));
        ClipData mixed = plain("label"); mixed.description.types = new String[]{"text/plain","image/png"};
        os.copy(mixed);
        check(os.reads == 0);
        ClipData multi = plain("one"); multi.count = 2; os.copy(multi);
        ClipData link = plain("link"); link.item.uri = new Object(); os.copy(link);
        ClipData intent = plain("action"); intent.item.intent = new Object(); os.copy(intent);
        ClipData sender = plain("callback"); sender.item.sender = new Object(); os.copy(sender);
        os.copy(plain(new Styled(true)));
        os.copy(plain(null));
        for (String s : new String[]{"","\ud800","a\udc00","bad\0text","\u000b","界".repeat(21846)}) {
            os.copy(plain(s)); check(!bridge.receive(s,""));
        }
        for (String html : new String[]{"x".repeat(262145),"\udfff","a\0b"}) {
            os.copy(rich("x",html)); check(!bridge.receive("x",html));
        }
        check(os.writes == 0 && texts.isEmpty());
        os.copy(plain("😀".repeat(16384)));
        check(texts.size() == 1);
        os.copy(plain(new Styled(false)));
        check(texts.size() == 2 && styles.get(1) != null && styles.get(1).contains("<b>Bold</b>"));
        os.copy(rich("one","<b>one</b><span>synthetic-secret</span>"));
        check(styles.get(2) == null && texts.get(2).equals("one"));
        String maximum = "<b>x</b>"+" ".repeat(262136);
        os.copy(rich("x",maximum));
        check(styles.get(3).equals(maximum));
        bridge.stop();
    }

    private static final class Styled implements Spanned {
        final boolean image;
        Styled(boolean image) { this.image = image; }
        public int length() { return 4; }
        public char charAt(int at) { return toString().charAt(at); }
        public CharSequence subSequence(int a,int b) { return toString().subSequence(a,b); }
        public String toString() { return "Bold"; }
        @SuppressWarnings("unchecked") public <T> T[] getSpans(int a,int b,Class<T> kind) {
            boolean found = image ? kind == ImageSpan.class : kind == CharacterStyle.class;
            T[] result = (T[])java.lang.reflect.Array.newInstance(kind,found ? 1 : 0);
            if (found) result[0] = kind.cast(image ? new ImageSpan() : new CharacterStyle());
            return result;
        }
    }

    private void incoming() {
        check(bridge.start());
        String html = "<p><strong>甲</strong> &amp; <i>乙</i></p>";
        check(bridge.receive("甲 & 乙",html)); os.notifyChange();
        check(os.writes == 1 && os.data.item.html.equals(html) && os.data.item.text.equals("甲 & 乙"));
        check(os.data.description.extras.getBoolean(ClipDescription.EXTRA_IS_SENSITIVE));
        check(os.data.description.extras.getBoolean(ClipDescription.EXTRA_IS_REMOTE_DEVICE));
        check(texts.isEmpty() && os.reads == 0);
        check(bridge.receive("甲 & 乙",html)); check(os.writes == 1);
        os.silent = true;
        check(!bridge.receive("not written",null));
        check(os.data.item.text.equals("甲 & 乙"));
        os.silent = false;
        os.strip = true; // Some platforms may discard caller metadata.
        check(bridge.receive("plain",null)); os.notifyChange();
        check(os.data.item.text.equals("plain") && os.data.item.html == null && texts.isEmpty());
        os.copy(plain("plain")); os.notifyChange(); check(texts.isEmpty());
        os.stripHtml = true;
        check(bridge.receive("same","<b>same</b>")); os.notifyChange();
        check(os.data.item.text.equals("same") && os.data.item.html == null && texts.isEmpty());
        os.stripHtml = false;
        os.strip = false;
        for (String broken : new String[]{
                "<img src='https://invalid.example/a'>safe",
                "<script>synthetic-secret</script>safe",
                "<a href=\"javascript:unused\">safe</a>",
                "<span style=\"background:url(x)\">safe</span>","<b>different</b>"}) {
            check(bridge.receive("safe",broken));
            check(os.data.item.html == null && os.data.item.text.equals("safe"));
        }
        String styled = "<span style=\"color:#ff0000;font-weight:bold\">safe</span>";
        check(bridge.receive("safe",styled));
        check(os.data.item.html.equals(styled));
        check(texts.isEmpty());
        os.skipCallback = true;
        os.copy(plain("local-first"));
        check(!bridge.receive("late",null));
        check(os.data.item.text.equals("local-first"));
        os.notifyChange(); check(texts.equals(List.of("local-first")));
        os.skipCallback = false;
        os.afterWrite = () -> os.copy(plain("won second race"));
        check(!bridge.receive("remote",null));
        check(texts.equals(List.of("local-first","won second race")));
        bridge.stop(); check(os.data.item.text.equals("won second race"));
    }

    private void permissions() {
        allowed = false; check(!bridge.start() && os.hook == null);
        allowed = true; os.failAdd = true; check(!bridge.start() && os.hook == null);
        os.failAdd = false; check(bridge.start());
        allowed = false; os.copy(plain("lost focus"));
        check(os.reads == 0 && os.hook == null && !bridge.receive("background",null));
        allowed = true; check(bridge.start()); os.notifyChange();
        check(os.reads == 0);
        os.reading = () -> allowed = false;
        os.copy(plain("focus race")); check(texts.isEmpty() && os.hook == null);
        os.reading = null; allowed = true; check(bridge.start());
        os.failWrite = true; check(!bridge.receive("synthetic-secret",null));
        os.failWrite = false; check(bridge.start());
        os.denied = true; os.notifyChange(); check(!messages.isEmpty());
        os.denied = false; bridge.stop(); check(bridge.start());
        phone.destroyed = true; check(!bridge.receive("closed",null));
        check(os.hook == null && texts.isEmpty() && os.writes == 0);
        phone.destroyed = false; Build.VERSION.SDK_INT = 25;
        check(!bridge.start() && os.hook == null); Build.VERSION.SDK_INT = 37;
    }

    private void returnWindow() {
        long now = System.currentTimeMillis(), left = now-10000, back = now-1000;
        os.copy(plain("synthetic-secret"));
        os.data.description.stamp = back;
        for (long[] span : new long[][]{
                {0,back},{-1,back},{back,left},{now-61000,back},{left,now+120000},{Long.MAX_VALUE,Long.MAX_VALUE}}) {
            check(!bridge.start(span[0],span[1]));
            check(os.hook == null && os.reads == 0);
        }
        for (long time : new long[]{0,left-1,left,back+1,now+10000}) {
            os.data.description.stamp = time;
            check(bridge.start(left,back)); os.notifyChange();
            check(os.reads == 0 && texts.isEmpty()); bridge.stop();
        }
        os.data.description.stamp = back;
        check(bridge.start(back,back)); check(os.reads == 0); bridge.stop();
        check(bridge.start()); check(bridge.start(left,back));
        check(os.reads == 0 && texts.isEmpty()); bridge.stop();
        os.copy(marked(ClipDescription.EXTRA_IS_SENSITIVE,true)); os.data.description.stamp=left+1;
        check(bridge.start(left,back));check(os.reads == 0 && texts.isEmpty());bridge.stop();
        os.copy(marked(ClipDescription.EXTRA_IS_REMOTE_DEVICE,true)); os.data.description.stamp=back;
        check(bridge.start(left,back));check(os.reads == 0 && texts.isEmpty());bridge.stop();
        ClipData label=plain("uri");label.item.uri=new Object();os.copy(label);
        os.data.description.stamp=left+1;
        check(bridge.start(left,back));check(texts.isEmpty());bridge.stop();
        int before=os.reads;
        os.copy(rich("唯一","<b>唯一</b>"));os.data.description.stamp=back;
        check(bridge.start(left,back));
        check(bridge.start(left,back) && bridge.start());
        os.notifyChange();os.notifyChange();
        check(os.reads == before+1 && texts.equals(List.of("唯一")) && "<b>唯一</b>".equals(styles.get(0)));
        os.copy(plain("new foreground copy"));
        check(texts.equals(List.of("唯一","new foreground copy")));
        bridge.stop();
        os.copy(plain("earliest allowed"));os.data.description.stamp=left+1;
        check(bridge.start(left,back));check(texts.get(2).equals("earliest allowed"));
        bridge.stop();
    }

    private void returnRace() {
        long now=System.currentTimeMillis(), left=now-6000, back=now-1000;
        ClipData outside=plain("synthetic-secret");
        outside.description.stamp=back+1;
        os.copy(plain("in range"));os.data.description.stamp=back;
        os.describing = () -> os.describing = () -> { os.describing = null; os.data=outside; };
        check(bridge.start(left,back));check(os.reads==0 && texts.isEmpty());
        bridge.stop();
        os.copy(plain("in range"));os.data.description.stamp=back;
        os.override=outside;
        check(bridge.start(left,back));check(outside.item.bodyReads==0 && texts.isEmpty());
        bridge.stop();os.override=null;
        ClipData restricted=marked(ClipDescription.EXTRA_IS_SENSITIVE,true);
        restricted.description.stamp=back;
        os.override=restricted;
        check(bridge.start(left,back));check(restricted.item.bodyReads==0 && texts.isEmpty());
        bridge.stop();os.override=null;
        os.copy(plain("earlier"));os.data.description.stamp=back;
        os.reading = () -> {
            os.reading = null;
            os.copy(plain("synthetic-secret"));
            os.data.description.stamp=back+1;
        };
        check(bridge.start(left,back));check(texts.isEmpty());
        bridge.stop();
        os.copy(plain("lost focus"));os.data.description.stamp=back;
        os.reading=()->allowed=false;
        check(!bridge.start(left,back));check(os.hook == null && texts.isEmpty());
        os.reading=null;allowed=true;
        check(bridge.start());os.notifyChange();check(texts.isEmpty());bridge.stop();
    }
    private void desktopFirst() {
        OfficeConnection office=new OfficeConnection();
        int[] resets={0};
        Runnable paste=()->LocalPaste.paste(phone,office,()->allowed,()->resets[0]++);
        office.desktop=true;
        // No local clipboard exists. The desktop may still have copied or cut.
        paste.run();paste.run();
        check(office.reused==2&&os.reads==0&&resets[0]==2);
        os.copy(plain("甲"));
        office.confirmed=os.data.description.getTimestamp();
        paste.run();paste.run();
        check(office.reused==4&&os.reads==0&&office.sent.isEmpty());
        LocalPaste.paste(phone,office,()->allowed,()->resets[0]++,true);
        check(os.reads==1&&office.sent.remove(0).equals("甲")&&office.reused==4);
        os.copy(plain("甲"));
        paste.run();
        check(os.reads==2&&office.sent.remove(0).equals("甲"));
        office.confirmed=office.last;
        paste.run();
        check(os.reads==2&&office.reused==5);
        allowed=false;paste.run();allowed=true;
        office.allowed=false;paste.run();office.allowed=true;
        check(os.reads==2&&office.reused==5);
    }
    private void repeatPaste() {
        OfficeConnection office=new OfficeConnection();
        int[] resets={0};
        Runnable paste=()->LocalPaste.paste(phone,office,()->allowed,()->resets[0]++);
        os.copy(plain("甲"));paste.run();
        check(office.sent.remove(0).equals("甲")&&office.last==os.data.description.getTimestamp());
        check(office.current.getAsBoolean());
        office.confirmed=office.last;
        int reads=os.reads;
        paste.run();paste.run();
        check(os.reads==reads&&office.reused==2&&resets[0]==3&&office.sent.isEmpty());
        os.copy(plain("甲"));
        check(!office.current.getAsBoolean()); // Previous reply is now obsolete.
        paste.run();
        check(os.reads==reads+1&&office.sent.remove(0).equals("甲")&&office.last!=office.confirmed);
        os.denied=true;check(!office.current.getAsBoolean());os.denied=false;
        office.confirmed=office.last;
        LocalPaste.paste(phone,office,()->allowed,()->os.copy(plain("乙")));
        check(office.reused==2&&office.sent.isEmpty());
        // Changing the selection while the composer resets must also cancel a fresh write.
        LocalPaste.paste(phone,office,()->allowed,()->os.copy(plain("丙")));
        check(office.sent.isEmpty()&&office.reused==2);
        os.data.description.stamp=0;
        office.confirmed=0;
        paste.run();paste.run();
        check(office.sent.size()==2&&office.reused==2&&os.hook==null);
    }
    private void explicitPaste() {
        OfficeConnection office=new OfficeConnection();
        int[] resets={0};
        Runnable paste=()->LocalPaste.paste(phone,office,()->allowed,()->resets[0]++);
        os.copy(plain("synthetic-secret"));
        office.allowed=false;paste.run();office.allowed=true;
        allowed=false;paste.run();allowed=true;
        phone.focused=false;paste.run();phone.focused=true;
        phone.destroyed=true;paste.run();phone.destroyed=false;
        os.denied=true;paste.run();os.denied=false;
        os.describing=()->allowed=false;paste.run();os.describing=null;allowed=true;
        os.copy(marked(ClipDescription.EXTRA_IS_SENSITIVE,true));paste.run();
        os.copy(marked(ClipDescription.EXTRA_IS_REMOTE_DEVICE,true));paste.run();
        check(os.reads==0&&office.sent.isEmpty()&&resets[0]==0);
        ClipData first=plain("old");os.copy(first);
        os.reading=()->os.copy(plain("new"));paste.run();
        check(first.item.bodyReads==0);
        os.reading=()->phone.focused=false;paste.run();
        check(os.data.item.bodyReads==0);
        os.reading=null;phone.focused=true;
        for(String bad:new String[]{"","\0","\ud800","界".repeat(5462),"a".repeat(16381)+"🙂","\n".repeat(16372)}) {
            os.copy(plain(bad));paste.run();
        }
        ClipData linked=plain("label");linked.item.uri=new Object();os.copy(linked);paste.run();
        check(office.sent.isEmpty()&&resets[0]==0&&os.hook==null);
        for(String exact:new String[]{"  甲  乙\r\n\n\n\t丙  \r\n丁　e\u0301🙂\n\n","🙂".repeat(4096),"\n".repeat(16371)+" "}) {
            os.copy(rich(exact,"<b>synthetic-secret</b>"));int before=os.reads;paste.run();
            check(os.reads==before+1&&os.data.item.bodyReads==1&&office.sent.remove(0).equals(exact));
            check(office.current.getAsBoolean());phone.focused=false;check(!office.current.getAsBoolean());phone.focused=true;
        }
        Build.VERSION.SDK_INT=23;
        os.copy(plain("old Android"));paste.run();check(office.sent.remove(0).equals("old Android"));
        Build.VERSION.SDK_INT=37;
        LocalPaste.paste(phone,office,()->allowed,()->allowed=false);
        check(resets[0]==4&&office.sent.isEmpty()&&os.hook==null&&os.writes==0);
    }
    public static void main(String[] args) {
        new MobileClipboardTest().explicitPaste();
        new MobileClipboardTest().repeatPaste();
        new MobileClipboardTest().desktopFirst();
        new MobileClipboardTest().changes();
        new MobileClipboardTest().protection();
        new MobileClipboardTest().incoming();
        new MobileClipboardTest().permissions();
        new MobileClipboardTest().returnWindow();
        new MobileClipboardTest().returnRace();
        System.out.println("Mobile clipboard synthetic checks passed");
    }
}

/** Only the foreground snapshot is exercised here. The authenticated writer
 * and receipts are covered by PcConfirmedPasteTest on its private loopback. */
final class OfficeConnection {
    boolean allowed=true;
    final List<String> sent=new ArrayList<>();
    java.util.function.BooleanSupplier current;
    boolean desktop;
    long confirmed,last;
    int reused;
    boolean canPasteLocal(){return allowed;}
    boolean pasteIfConfirmed(long revision,java.util.function.BooleanSupplier focused,Runnable reset,
                             java.util.function.Consumer<String> error) {
        if((revision<=0&&!desktop)||revision!=confirmed)return false;
        if(focused.getAsBoolean()) {
            reset.run();
            if(focused.getAsBoolean())reused++;
        }
        return true;
    }
    void pasteSelected(String text,long revision,java.util.function.Consumer<Runnable> main,
                       java.util.function.BooleanSupplier focused,java.util.function.Consumer<String> error) {
        pasteLocal(text,revision,main,focused,error);
    }
    void pasteLocal(String text,long revision,java.util.function.Consumer<Runnable> main,
                    java.util.function.BooleanSupplier focused,java.util.function.Consumer<String> error) {
        if(!allowed||!focused.getAsBoolean())throw new AssertionError("inactive paste");
        sent.add(text);current=focused;last=revision;
    }
}
