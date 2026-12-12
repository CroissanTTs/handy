import com.limelight.control.DiagnosticQueue;
import java.util.*;

public class DiagnosticQueueTest {
    static class MemoryStore implements DiagnosticQueue.Store {
        byte[] bytes; boolean fail;
        public byte[] read() { return bytes; }
        public boolean write(byte[] b) { if (fail) return false; bytes = b; return true; }
    }
    static void check(boolean ok, String why) { if (!ok) throw new AssertionError(why); }
    public static void main(String[] args) throws Exception {
        MemoryStore store = new MemoryStore(); DiagnosticQueue q = new DiagnosticQueue(store);
        String a = "a".repeat(64), b = "b".repeat(64);
        for (int i = 0; i < 35; i++) check(q.add(a, "event" + i, "body" + i), "save");
        check(q.size(a) == 32 && q.peek(a).id.equals("event3"), "newest 32 retained");
        q.add(b, "other", "other body");
        DiagnosticQueue restored = new DiagnosticQueue(store);
        check(restored.size(a) == 32 && restored.size(b) == 1, "restart restores host buckets");
        List<String> attempts = new ArrayList<>();
        restored.flush(a, (id, payload) -> { attempts.add(id); return false; });
        check(attempts.size() == 1 && restored.size(a) == 32, "first failure stops and preserves");
        restored.flush(a, (id, payload) -> true);
        check(restored.size(a) == 0 && restored.size(b) == 1, "success removes only matched host");
        check(new DiagnosticQueue(store).size(a) == 0, "removal persisted");
        store.fail = true;
        check(!restored.add(a, "unsaved", "body") && restored.size(a) == 0, "failed save never queued/uploaded");
        restored.flush(b, (id, payload) -> true);
        check(restored.size(b) == 1, "failed deletion keeps record for duplicate-safe retry");
        store.fail = false;
        for (int i = 0; i < 10; i++) restored.add(String.format("%064x", i), "id", "body");
        check(restored.hostCount() == 8 && restored.size(String.format("%064x", 0)) == 0, "host bound evicts oldest");
        restored.add("local", "offline", "kept locally");
        restored.flush(a, (id, payload) -> { throw new AssertionError("unknown pin migrated"); });
        check(new DiagnosticQueue(store).size("local") == 1, "unpaired record stays local");
        MemoryStore concurrentStore = new MemoryStore();
        DiagnosticQueue concurrent = new DiagnosticQueue(concurrentStore);
        concurrent.add(a, "first", "body");
        java.util.concurrent.CountDownLatch sending = new java.util.concurrent.CountDownLatch(1);
        java.util.concurrent.CountDownLatch release = new java.util.concurrent.CountDownLatch(1);
        Thread uploader = new Thread(() -> concurrent.flush(a, (id, payload) -> {
            sending.countDown(); release.await(); return false;
        }));
        uploader.start();
        check(sending.await(2, java.util.concurrent.TimeUnit.SECONDS), "sender started");
        java.util.concurrent.FutureTask<Boolean> save = new java.util.concurrent.FutureTask<>(() -> concurrent.add(a, "second", "body"));
        Thread storage = new Thread(save); storage.start();
        try { check(save.get(2, java.util.concurrent.TimeUnit.SECONDS), "network never holds durable queue lock"); }
        finally { release.countDown(); uploader.join(2000); storage.join(2000); }
        check(concurrent.size(a) == 2, "concurrent save survives failed network attempt");
        System.out.println("DiagnosticQueueTest passed");
    }
}
