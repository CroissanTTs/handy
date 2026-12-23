package com.limelight.control;

import android.content.Context;
import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import static com.limelight.control.PcIdentityTest.check;

/** A synthetic input sink and private TLS receiver, never an OS clipboard. */
public final class PcConfirmedPasteTest implements OfficeConnection.Listener {
    final CountDownLatch image=new CountDownLatch(1);
    final CountDownLatch input=new CountDownLatch(1);
    final LinkedBlockingQueue<Runnable> main=new LinkedBlockingQueue<>();
    final AtomicInteger failures=new AtomicInteger();
    final OfficeConnection link;
    final Context context;
    final PcIdentity.Entry entry;
    volatile String error, note;
    static final String BLOCK="  甲  乙\n\n\n\t丙  \r\n\r\n丁　e\u0301🙂\n\n";
    static final String DENSE="\n".repeat(7900)+"\t".repeat(100)+BLOCK;
    static final String EXACT=" ".repeat(16384-DENSE.getBytes(StandardCharsets.UTF_8).length)+DENSE;
    boolean focused=true;
    PcConfirmedPasteTest(Context context,PcIdentity.Entry entry,int port) {
        this.context=context;this.entry=entry;
        link=new OfficeConnection(context,entry.host,entry.pin,this,
                (channel,host,pin,notify)->OfficeChannel.connect(channel,host,pin,notify,port));
        link.setSavedPcPeer((host,nonce,codec,session)->
                PcIdentity.open(context,entry.host,entry.pin,entry.client).auth(host,nonce,codec,session),
                true,PcIdentity.clipboardSession(entry.client));
    }
    public void onReady(int w,int h) {}
    public void onFrame(OfficeFrame frame) {link.acknowledgeFrame(frame.sequence);image.countDown();}
    public void onInputReady() {input.countDown();}
    public void onClosed() {}
    public void onError(String stage,int code,String text) {error=stage;}
    void begin(String text) {
        link.pasteLocal(text,main::add,()->focused,msg->{note=msg;failures.incrementAndGet();});
    }
    Runnable waitReceipt() throws Exception {
        Runnable receipt=main.poll(6,TimeUnit.SECONDS);
        if(receipt==null)throw new AssertionError("Missing paste receipt");
        return receipt;
    }
    static void matrix() throws Exception {
        String styled=new String(ConfirmedPaste.payload("甲🙂\n",7),StandardCharsets.UTF_8);
        check(styled.equals("{\"type\":\"styled\",\"text\":\"甲🙂\\n\",\"runs\":[{\"start\":0,\"length\":4,\"style\":7}]}"));
        for(int bad:new int[]{-1,8,9}) {
            try {ConfirmedPaste.payload("x",bad);throw new AssertionError("Invalid style accepted");}
            catch(IOException expected) {}
        }
        for(String plain:Arrays.asList("中文🙂\r\n\"/\\","x".repeat(16384),"\n\n","\n".repeat(8),
                "\t \n\n\n  \t","\r\n".repeat(3000),"\n".repeat(6000),"\n".repeat(16371)+" ",
                BLOCK,BLOCK.repeat(220),DENSE,EXACT.substring(1),EXACT,"🙂".repeat(4096))) {
            byte[] bytes=ConfirmedPaste.payload(plain);
            check(bytes.length<=32768);
            var parsed=OfficeAuth.parseMessage(bytes);
            check(parsed.size()==2&&"text".equals(parsed.get("type"))&&plain.equals(parsed.get("text")));
        }
        for(String bad:Arrays.asList(null,"","\0","\ud800","中".repeat(5462),"x".repeat(16381)+"🙂",
                EXACT+"\n","\n".repeat(16384),"\t".repeat(16372))) {
            try {ConfirmedPaste.payload(bad);throw new AssertionError("Invalid text");}
            catch(IOException expected) {}
        }
        OfficeInputQueue q=new OfficeInputQueue(4);
        byte[] edge={1};
        check(q.offer(edge)&&!q.offerBatch(edge,edge,edge,edge)&&q.size()==1);
        check(q.poll()==edge&&q.offerBatch(edge,edge,edge,edge)&&q.size()==4);
        for(int mod:new int[]{17,91}) {
            for(int sent=0;sent<=4;sent++) {
                q.clear();
                check(q.offer(edge)&&!q.offerChord(mod,86,edge,edge,edge,edge)&&q.size()==1);
                check(q.poll()==edge&&q.offerChord(mod,86,edge,edge,edge,edge));
                for(int n=0;n<sent;n++)check(q.poll()==edge);
                var held=new java.util.ArrayList<Integer>();
                q.retireActions(held);
                check(q.isEmpty());
                check(held.equals(sent==2?Arrays.asList(mod,86):sent==1||sent==3?
                        Arrays.asList(mod):java.util.Collections.emptyList()));
            }
        }
        ConfirmedPaste operation=new ConfirmedPaste();
        ConfirmedPaste.Attempt old=operation.begin();
        check(operation.begin()==null);
        operation.cancel();
        ConfirmedPaste.Attempt fresh=operation.begin();
        ConfirmedPaste.Result written=ConfirmedPaste.Result.WRITTEN;
        long now=System.nanoTime();
        check(operation.finish(old,written,now)==null&&operation.finish(fresh,written,now)==written
                &&operation.finish(fresh,written,now)==null);
        // A UI thread stalled past the deadline must never turn a late reply into a V chord.
        ConfirmedPaste.Attempt expired=operation.begin();
        long late=System.nanoTime()+TimeUnit.MINUTES.toNanos(1);
        check(operation.finish(expired,written,late)==ConfirmedPaste.Result.UNCONFIRMED);
        check(operation.finish(expired,written,late)==null);
    }
    static void inputMatrix() throws Exception {
        java.util.UUID id=java.util.UUID.randomUUID();
        for(String text:Arrays.asList(BLOCK,"🙂".repeat(1024),"x".repeat(4096))) {
            byte[] packet=OfficeAuth.inputClipboard(text,id);
            check(packet!=null&&packet.length<=8192);
            var parsed=OfficeAuth.parseMessage(packet);
            check(parsed.size()==3&&"clipboard_write".equals(parsed.get("type"))&&
                    id.toString().equals(parsed.get("id"))&&text.equals(parsed.get("text")));
        }
        check(OfficeAuth.inputClipboard("🙂".repeat(1024)+"a",id)==null);
        check(OfficeAuth.inputClipboard("\n".repeat(4096),id)==null);
        int base=OfficeAuth.inputClipboard("x",id).length-1;
        String edge="\n".repeat((8192-base)/2)+((8192-base)%2==0?"":"x");
        check(OfficeAuth.inputClipboard(edge,id).length==8192);
        check(OfficeAuth.inputClipboard(edge+"x",id)==null);
        for(String bad:Arrays.asList(null,"","\0","\ud800")) {
            try {OfficeAuth.inputClipboard(bad,id);throw new AssertionError("invalid clipboard");}
            catch(IOException expected){}
        }
        // A stalled writer cannot pick up an old marker after a cancellation.
        ConfirmedPaste visible=new ConfirmedPaste();
        OfficeInputQueue queue=new OfficeInputQueue(3);
        ConfirmedPaste.Attempt old=visible.begin();
        old.prepareInput(BLOCK,queue);
        visible.cancel();
        ConfirmedPaste.Attempt next=visible.begin();
        next.prepareInput(BLOCK,queue);
        check(visible.takeInput(queue.poll(),true)==null);
        byte[] marker=queue.poll(),packet=visible.takeInput(marker,true);
        check(packet!=null&&visible.takeInput(marker,true)==null);
        String token=(String)OfficeAuth.parseMessage(packet).get("id");
        visible.receipt(java.util.Map.of("type","clipboard_result","id",id.toString(),"result","denied"),100);
        visible.receipt(java.util.Map.of("type","clipboard_result","id",token.toUpperCase(java.util.Locale.ROOT),"result","ok"),100);
        visible.receipt(java.util.Map.of("type","clipboard_result","id",token,"result","denied"),100);
        check(next.send(null,null,null,null,null,null)==ConfirmedPaste.Result.WRITTEN);
        visible.cancel();
        // A queued local write invalidated before dispatch must not be retried on another socket.
        next=visible.begin();
        next.prepareInput(BLOCK,queue);
        check(visible.takeInput(queue.poll(),false)==null);
        check(next.send(null,null,null,null,null,null)==ConfirmedPaste.Result.UNCONFIRMED);
        visible.cancel();
        for(int i=0;i<3;i++)check(queue.offer(new byte[]{1}));
        next=visible.begin();
        next.prepareInput(BLOCK,queue);
        check(next.send(null,null,null,null,null,null)==ConfirmedPaste.Result.UNCONFIRMED);
        visible.cancel();
    }

    void automatic(String mode) throws Exception {
        boolean[] current={true};
        link.syncText(BLOCK,41,main::add,()->current[0],message->failures.incrementAndGet());
        Runnable first=null;
        if(mode.equals("auto-finished"))first=waitReceipt();
        if(mode.startsWith("auto-ime")) {
            String document=mode.equals("auto-ime-folded")?BLOCK.replace("e\u0301","é"):BLOCK;
            link.pasteLocal(document,main::add,()->focused,message->failures.incrementAndGet());
        } else if(!mode.equals("auto-only")) {
            link.pasteLocal(mode.equals("auto-other-text")?"other":BLOCK,mode.equals("auto-other-id")?42:41,
                            main::add,()->focused,message->failures.incrementAndGet());
        }
        if(mode.equals("auto-finished")) {
            // ACK arrived before the gesture, but its UI callback is still queued.
            first.run();first.run();
            check(main.isEmpty()&&failures.get()==0);
            return;
        }
        if(mode.equals("auto-stale")) current[0]=false;
        if(mode.equals("auto-blur"))focused=false;
        System.out.println("attached");System.out.flush();
        Runnable receipt=waitReceipt();
        if(mode.equals("auto-split")) {link.suspendInput(true);link.suspendInput(false);}
        receipt.run();receipt.run();
        check(failures.get()==(mode.equals("auto-other-id")||mode.equals("auto-other-text")||
                mode.equals("auto-ime-folded")||mode.equals("auto-denied")?1:0));
    }
    /** The parent changes only its in-memory pasteboard between key chords. */
    void repeated(String mode) throws Exception {
        boolean mirror=mode.equals("repeat-auto");
        long[] current={41};
        for(int i=0;i<7;i++) {
            if(i==3)current[0]++; // New copy of identical text.
            if(i==6){link.suspendInput(true);link.suspendInput(false);}
            long revision=current[0];
            java.util.function.BooleanSupplier valid=()->focused&&current[0]==revision;
            java.util.function.Consumer<String> errorNote=m->failures.incrementAndGet();
            if(i==0&&mirror) {
                link.syncText("甲",revision,main::add,valid,errorNote);
                waitReceipt().run();
            }
            if(i==4)link.pasteLocal("丙",main::add,valid,errorNote); // Explicit IME insertion
            else link.pasteLocal("甲",revision,main::add,valid,errorNote);
            if(i==0&&!mirror||i==3||i==4||i==6) {
                Runnable receipt=waitReceipt();
                receipt.run();receipt.run();
            }
            step(i);
        }
    }
    void step(int index) throws Exception {
        check(failures.get()==0&&error==null&&main.isEmpty());
        System.out.println("step "+index);System.out.flush();
        check(System.in.read()=='+');
    }
    void targetEdit(int key,long revision) {
        int modifier=link.isMacPeer()?91:17;
        byte down=com.limelight.nvstream.input.KeyboardPacket.KEY_DOWN;
        byte up=com.limelight.nvstream.input.KeyboardPacket.KEY_UP;
        check(link.offerKeyboardInput((short)modifier,down));
        check(link.offerKeyboardInput((short)key,down));
        link.preferDesktop(revision);
        check(link.offerKeyboardInput((short)key,up));
        check(link.offerKeyboardInput((short)modifier,up));
    }
    void ordered() throws Exception {
        boolean windows=!link.isMacPeer();
        java.util.function.Consumer<String> fail=s->failures.incrementAndGet();
        java.util.function.BooleanSupplier active=()->focused;
        check(link.needsWindowsBaseline()==windows);
        if(windows) {
            link.preferDesktop(40);
            check(!link.needsWindowsBaseline()&&!link.needsWindowsWrite(40));
            check(link.pasteIfConfirmed(40,active,null,fail));
        } else check(!link.pasteIfConfirmed(40,active,null,fail));
        step(0);
        targetEdit('C',0);
        for(int i=1;i<=2;i++) {
            check(link.pasteIfConfirmed(0,active,null,fail));
            step(i);
        }
        check(!link.pasteIfConfirmed(41,active,null,fail));
        check(link.needsWindowsWrite(41)==windows);
        link.pasteSelected("甲",41,main::add,active,fail);
        Runnable stale=waitReceipt();
        step(3); // Receipt queued on the UI thread, no V yet.
        targetEdit('X',41);
        stale.run();stale.run();
        link.syncText("甲",41,main::add,active,fail); // Late notification of the old copy.
        step(4);
        for(int i=5;i<=6;i++) {
            check(link.pasteIfConfirmed(41,active,null,fail));
            step(i);
        }
        check(!link.pasteIfConfirmed(42,active,null,fail)); // Same text, new copy.
        link.pasteLocal("甲",42,main::add,active,fail);
        Runnable current=waitReceipt();
        step(7);
        current.run();current.run();
        step(8);
        check(!link.needsWindowsWrite(42));
        check(link.pasteIfConfirmed(42,active,null,fail));
        step(9);
        link.suspendInput(true);link.suspendInput(false);
        check(link.pasteIfConfirmed(42,active,null,fail));
        step(10);
        link.pasteSelected("甲",42,main::add,active,fail); // Explicit local source.
        waitReceipt().run();
        step(11);
        link.preferDesktop(-1); // Missing counter, recover conservatively.
        check(!link.needsWindowsWrite(43));
        check(link.pasteIfConfirmed(43,active,null,fail));
        step(12);
        check(!link.pasteIfConfirmed(44,active,null,fail));
        check(link.needsWindowsWrite(44)==windows);
        PcIdentity.forget(context,entry);
        check(!link.canPasteLocal()&&!link.needsWindowsWrite(45));
        check(!link.pasteIfConfirmed(43,active,null,fail));
    }
    void replaced(String mode) throws Exception {
        long[] revision={68};
        java.util.function.Consumer<String> failure=m->failures.incrementAndGet();
        link.pasteLocal("甲",68,main::add,()->revision[0]==68,failure);
        Runnable stale=waitReceipt();
        if(mode.equals("repeat-denied")) {
            stale.run();check(failures.get()==1);
        } else {
            revision[0]++;
            stale.run();check(failures.get()==0);
        }
        System.out.println("discarded");System.out.flush();
        check(System.in.read()=='+');
        // A denied or obsolete receipt never authorizes a key-only retry.
        long fresh=revision[0];
        link.pasteLocal("甲",fresh,main::add,()->revision[0]==fresh,failure);
        stale.run();
        waitReceipt().run();
        check(failures.get()==(mode.equals("repeat-denied")?1:0));
    }

    /** Optional local timing probe. The parent samples both ends on one monotonic clock. */
    void timing() throws Exception {
        System.out.println("ready");System.out.flush();
        for(long revision=1;;revision++) {
            int mode=System.in.read();
            if(mode=='!')return;
            check(mode=='m'||mode=='s');
            if(mode=='m')link.syncText(BLOCK,revision,main::add,()->true,s->failures.incrementAndGet());
            link.pasteLocal(BLOCK,revision,main::add,()->true,s->failures.incrementAndGet());
            waitReceipt().run();
            check(failures.get()==0&&error==null);
            System.out.println("queued");System.out.flush();
        }
    }

    void verify(String mode) throws Exception {
        link.start();
        try {
            check(image.await(6,TimeUnit.SECONDS));
            if(link.isVersion4())check(input.await(6,TimeUnit.SECONDS));
            check(error==null&&link.isInputChannelReady());
            if(mode.equals("timing")) {timing();return;}
            if(mode.equals("order")) {
                ordered();
            } else if(mode.equals("repeat-manual")||mode.equals("repeat-auto")) {
                repeated(mode);
            } else if(mode.startsWith("repeat-")) {
                replaced(mode);
            } else if(mode.startsWith("auto-")) {
                automatic(mode);
            } else if(mode.startsWith("panel-")) {
                boolean upload=mode.equals("panel-write")||mode.equals("panel-styled");
                boolean unavailable=mode.equals("panel-old")||mode.equals("panel-revoked");
                check(link.canReadClipboard()!=unavailable);
                boolean[] accepted={false};
                link.clipboardText(upload?BLOCK:null,mode.equals("panel-styled")?7:0,
                        main::add,()->focused,(ok,text)->{accepted[0]=ok;note=text;failures.incrementAndGet();});
                if(!unavailable) {
                    Runnable receipt=waitReceipt();
                    if(mode.equals("panel-hidden"))focused=false;
                    if(mode.equals("panel-cancel"))link.cancelLocalPaste();
                    receipt.run();receipt.run();
                }
                if(mode.equals("panel-hidden")||mode.equals("panel-cancel")) {
                    check(failures.get()==0&&note==null);
                } else {
                    check(failures.get()==1&&accepted[0]==(upload||mode.equals("panel-read")));
                    if(mode.equals("panel-read"))check(BLOCK.equals(note));
                    else check(!BLOCK.equals(note));
                }
            } else if(mode.equals("permission")) {
                check(!link.canPasteLocal());
                begin("never");
                check(failures.get()==1);
            } else if(mode.equals("oversize")) {
                check(link.canPasteLocal());
                begin("a".repeat(16381)+"🙂");
                check(failures.get()==1&&note.contains("16 KiB"));
                begin("\n".repeat(16384));
                check(failures.get()==2&&note.contains("32 KiB")&&main.isEmpty());
            } else if(mode.equals("text")) {
                check(link.offerText(EXACT));
            } else {
                check(link.canPasteLocal());
                begin(mode.equals("exact")?EXACT:mode.equals("escaped")?"\n".repeat(4096):"联调 🖱\n下一行");
                begin("duplicate");
                check(failures.get()==1);
                Runnable ui=waitReceipt();
                switch(mode) {
                    case "blur":focused=false;break;
                    case "switch":link.suspendInput(true);link.suspendInput(false);break;
                    case "cancel":link.cancelLocalPaste();break;
                    case "close":link.close();break;
                    case "forget":
                        var other=PcIdentity.clipboardSession("other");
                        PcIdentity.forget(context,entry);
                        check(!link.canPasteLocal()&&other.getAsBoolean());
                        break;
                }
                String before=note;
                ui.run();ui.run();
                if(mode.equals("forget"))check(before==note&&!link.canPasteLocal()); // A revoked callback is silent.
                check(failures.get()==(Arrays.asList("denied","failed","unexpected","lost","timeout","wrong","overlong").contains(mode)?2:1));
            }
            System.out.println("finished");System.out.flush();
            check(System.in.read()=='!');
        } finally {link.close();}
    }
    public static void main(String[] args)throws Exception {
        matrix();
        inputMatrix();
        if(args.length==0)return;
        Context context=new Context(new File(args[0]));
        int port=Integer.parseInt(args[1]);
        PcPairing pair=new PcPairing(context,"127.0.0.1",port);
        check(pair.run(code->pair.approve())==null);
        PcIdentity.Entry saved=PcIdentity.saved(context).get(0);
        new PcConfirmedPasteTest(context,saved,port).verify(args[2]);
    }
}
