package com.limelight.control;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.PrivateKey;
import java.security.cert.X509Certificate;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicInteger;

/** Keep both local copies when a remote frame and a pending upload cross. */
public final class MobileSyncOrderTest {
    static void check(boolean condition) {if(!condition)throw new AssertionError();}
    public static void main(String[] args) throws Exception {
        MobileSyncLink link=new MobileSyncLink();
        AtomicInteger conflicts=new AtomicInteger(), receives=new AtomicInteger();
        check(link.settledRevision()==0);
        link.run("fixture",0,null,null,null,"fixture",new MobileSyncLink.Listener(){
            public void status(String value) {
                switch(value) {
                    case "ready":
                        check(link.settledRevision()==300);
                        check(!link.offer("stale","",299));
                        check(link.offer("pending","",300));
                        check(link.settledRevision()==0);
                        break;
                    case "conflict":
                        check(link.settledRevision()==301);
                        check(!link.offer("stale","",300));
                        conflicts.incrementAndGet();
                        break;
                    case "denied": break;
                    default: throw new AssertionError(value);
                }
            }
            public void received(String plain,String html) {
                check(plain.equals("fresh")&&html.isEmpty()&&link.settledRevision()==302);
                check(conflicts.get()==1);
                long version=link.copyStamp();
                check(link.unchanged(version));
                check(link.offer("new","",302));
                check(!link.unchanged(version));
                receives.incrementAndGet();
            }
        });
        check(conflicts.get()==1&&receives.get()==1&&link.settledRevision()==0);
        check(FileTransfer.writes.equals(List.of("pending","new")));
        System.out.println("OK");
    }
}

final class FileTransfer {
    static final List<String> writes=new CopyOnWriteArrayList<>();
    final BlockingQueue<Integer> sends=new LinkedBlockingQueue<>();
    int phase;
    void sync(String host,int port,X509Certificate a,X509Certificate b,PrivateKey c,String s) {}
    void syncReply(){}
    void abort(){}
    void close(){}
    void syncPut(int base,byte[] text,byte[] html) throws IOException {
        writes.add(new String(text,StandardCharsets.UTF_8));
        sends.add(base);
    }
    private void await(int expected) throws IOException {
        try {
            if(!Integer.valueOf(expected).equals(sends.poll(3,TimeUnit.SECONDS)))throw new IOException("missing upload");
        } catch(InterruptedException e){throw new IOException(e);}
    }
    Map<String,Object> syncNote() throws IOException {
        switch(++phase) {
            case 1:return Map.of("type","sync_ready","base",300L);
            case 2:
                await(300);
                return Map.of("type","clip","base",301L,"text",5L,"html",0L);
            case 3:return Map.of("type","result","result","conflict");
            case 4:return Map.of("type","clip","base",302L,"text",5L,"html",0L);
            case 5:
                await(302);
                return Map.of("type","result","result","ok");
            case 6:return Map.of("type","sync_closed");
            default:throw new IOException("extra packet");
        }
    }
    String syncText(int count) {
        return count==0?"":phase==2?"older":"fresh";
    }
}
