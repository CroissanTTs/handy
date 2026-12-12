import com.limelight.control.OfficeInputQueue;
import java.util.*;
import java.util.concurrent.*;
public final class OfficeInputQueueTest {
    static byte[] bytes(int n){return Integer.toString(n).getBytes(java.nio.charset.StandardCharsets.UTF_8);}
    static void check(boolean b,String m){if(!b)throw new AssertionError(m);}
    public static void main(String[] args)throws Exception{
        OfficeInputQueue q=new OfficeInputQueue(4);
        for(int n=0;n<10000;n++)check(q.offerMove(bytes(n)),"pending moves must not exhaust queue");
        check(q.size()==1&&Arrays.equals(q.remove(),bytes(9999)),"latest unsent position wins");
        byte[] down=bytes(-1),up=bytes(-2);
        q.offerMove(bytes(1));q.offer(down);q.offerMove(bytes(2));q.offerMove(bytes(3));q.offer(up);
        check(!q.offer(bytes(5)),"reliable full queue must report pressure");
        check(Arrays.equals(q.remove(),bytes(1))&&q.remove()==down&&Arrays.equals(q.remove(),bytes(3))&&q.remove()==up,"buttons are barriers and never dropped");
        q.offerMove(bytes(1));q.offer(bytes(-3));q.offerMove(bytes(2));q.offer(bytes(-4));
        check(q.size()==4,"keyboard, ACK, config and heartbeat use reliable barriers");q.clear();
        ExecutorService worker=Executors.newSingleThreadExecutor();
        try{Future<byte[]> waiting=worker.submit(()->q.poll(2,TimeUnit.SECONDS));q.offerMove(bytes(90));check(Arrays.equals(waiting.get(1,TimeUnit.SECONDS),bytes(90)),"producer wakes idle writer");}
        finally{worker.shutdownNow();}
        Thread.currentThread().interrupt();try{q.poll(1,TimeUnit.SECONDS);throw new AssertionError("close must interrupt idle wait");}catch(InterruptedException expected){}finally{Thread.interrupted();}
        check(q.poll(0,TimeUnit.SECONDS)==null,"empty immediate poll");
        System.out.println("OfficeInputQueueTest passed: latest positions, reliable barriers, pressure, wake and cancellation");
    }
}
