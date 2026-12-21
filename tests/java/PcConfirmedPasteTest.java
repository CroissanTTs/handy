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
    volatile String error, note;
    static final String BLOCK="  甲  乙\n\n\n\t丙  \r\n\r\n丁　e\u0301🙂\n\n";
    static final String DENSE="\n".repeat(7900)+"\t".repeat(100)+BLOCK;
    static final String EXACT=" ".repeat(16384-DENSE.getBytes(StandardCharsets.UTF_8).length)+DENSE;
    boolean focused=true;
    PcConfirmedPasteTest(Context context,PcIdentity.Entry entry,int port) {
        link=new OfficeConnection(context,entry.host,entry.pin,this,
                (channel,host,pin,notify)->OfficeChannel.connect(channel,host,pin,notify,port));
        link.setSavedPcPeer((host,nonce,codec,session)->
                PcIdentity.open(context,entry.host,entry.pin,entry.client).auth(host,nonce,codec,session),true);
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
    void verify(String mode) throws Exception {
        link.start();
        try {
            check(image.await(6,TimeUnit.SECONDS));
            if(link.isVersion4())check(input.await(6,TimeUnit.SECONDS));
            check(error==null&&link.isInputChannelReady());
            if(mode.startsWith("panel-")) {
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
                begin(mode.equals("exact")?EXACT:"联调 🖱\n下一行");
                begin("duplicate");
                check(failures.get()==1);
                Runnable ui=waitReceipt();
                switch(mode) {
                    case "blur":focused=false;break;
                    case "switch":link.suspendInput(true);link.suspendInput(false);break;
                    case "cancel":link.cancelLocalPaste();break;
                    case "close":link.close();break;
                }
                ui.run();ui.run();
                check(failures.get()==(mode.equals("denied")||mode.equals("unexpected")||mode.equals("lost")?2:1));
            }
            System.out.println("finished");System.out.flush();
            check(System.in.read()=='!');
        } finally {link.close();}
    }
    public static void main(String[] args)throws Exception {
        matrix();
        if(args.length==0)return;
        Context context=new Context(new File(args[0]));
        int port=Integer.parseInt(args[1]);
        PcPairing pair=new PcPairing(context,"127.0.0.1",port);
        check(pair.run(code->pair.approve())==null);
        PcIdentity.Entry saved=PcIdentity.saved(context).get(0);
        new PcConfirmedPasteTest(context,saved,port).verify(args[2]);
    }
}
