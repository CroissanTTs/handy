package com.limelight.control;

import android.content.Context;
import java.io.File;
import java.io.IOException;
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
    volatile String error;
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
        link.pasteLocal(text,main::add,()->focused,msg->failures.incrementAndGet());
    }
    Runnable waitReceipt() throws Exception {
        Runnable receipt=main.poll(6,TimeUnit.SECONDS);
        if(receipt==null)throw new AssertionError("Missing paste receipt");
        return receipt;
    }
    static void matrix() throws Exception {
        ConfirmedPaste.payload("中文🙂\r\n\"/\\");
        ConfirmedPaste.payload("x".repeat(16384));
        for(String bad:Arrays.asList(null,"","\0","\ud800","中".repeat(5462),"\n".repeat(6000))) {
            try {ConfirmedPaste.payload(bad);throw new AssertionError("Invalid text");}
            catch(IOException expected) {}
        }
        OfficeInputQueue q=new OfficeInputQueue(4);
        byte[] edge={1};
        check(q.offer(edge)&&!q.offerBatch(edge,edge,edge,edge)&&q.size()==1);
        check(q.poll()==edge&&q.offerBatch(edge,edge,edge,edge)&&q.size()==4);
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
            if(mode.equals("permission")) {
                check(!link.canPasteLocal());
                begin("never");
                check(failures.get()==1);
            } else {
                check(link.canPasteLocal());
                begin("联调 🖱\n下一行");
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
        Context context=new Context(new File(args[0]));
        int port=Integer.parseInt(args[1]);
        PcPairing pair=new PcPairing(context,"127.0.0.1",port);
        check(pair.run(code->pair.approve())==null);
        PcIdentity.Entry saved=PcIdentity.saved(context).get(0);
        new PcConfirmedPasteTest(context,saved,port).verify(args[2]);
    }
}
