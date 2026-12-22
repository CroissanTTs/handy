package com.limelight.computers;

import org.junit.Test;

import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.Assert.*;

/** Production poll scheduling with a blocked synthetic worker. No service, LAN or device data. */
public class SavedPollTest {
    @Test public void manualWakeAndInFlightRequestsShareOneResult()throws Exception {
        CountDownLatch ready=new CountDownLatch(1),started=new CountDownLatch(1),complete=new CountDownLatch(1);
        CountDownLatch replies=new CountDownLatch(2);
        AtomicInteger polls=new AtomicInteger();
        SavedPollThread worker=new SavedPollThread(){
            @Override protected void poll(){
                try {
                    ready.countDown();
                    awaitInterval(60_000);
                    polls.incrementAndGet();
                    started.countDown();
                    complete.await();
                    completed(false);
                } catch(InterruptedException stopping){interrupt();}
            }
        };
        assertFalse(worker.request(()->fail("not started")));
        worker.start();
        try {
            assertTrue(ready.await(3,TimeUnit.SECONDS));
            assertTrue(worker.request(replies::countDown));
            assertTrue(started.await(3,TimeUnit.SECONDS));
            assertTrue(worker.request(replies::countDown));
            assertEquals(2,replies.getCount());
            complete.countDown();
            assertTrue(replies.await(3,TimeUnit.SECONDS));
            assertEquals(1,polls.get());
        } finally {worker.interrupt();worker.join(3000);}
        assertFalse(worker.isAlive());
        assertFalse(worker.request(()->fail("already stopped")));
    }

    @Test public void stoppingDrainsProgressWithoutStartingAnotherPoll()throws Exception {
        CountDownLatch blocked=new CountDownLatch(1);
        AtomicInteger replies=new AtomicInteger();
        SavedPollThread worker=new SavedPollThread(){
            @Override protected void poll(){
                try {blocked.await();}
                catch(InterruptedException stopping){interrupt();}
            }
        };
        worker.start();
        try {assertTrue(worker.request(replies::incrementAndGet));}
        finally {worker.interrupt();worker.join(3000);}
        assertFalse(worker.isAlive());
        assertEquals(1,replies.get());
    }
}
