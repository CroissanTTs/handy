import queue
import threading
import pytest


def test_tail_absolute_moves_coalesce_but_actions_are_ordered_barriers():
    from windows.office_input_queue import LatestInputQueue
    q=LatestInputQueue(4)
    for x in range(10000):q.put_nowait(dict(type='move_abs',x=x,y=0))
    assert q.qsize()==1 and q.get(timeout=0)['x']==9999
    a=dict(type='move_abs',x=10,y=20);down=dict(type='button',button=1,down=True)
    q.put_nowait(a);q.put_nowait(down)
    q.put_nowait(dict(type='move_abs',x=30,y=20));q.put_nowait(dict(type='move_abs',x=40,y=20))
    up=dict(type='button',button=1,down=False);q.put_nowait(up)
    with pytest.raises(queue.Full):q.put_nowait(dict(type='key',code=65,down=True))
    assert [q.get(timeout=0) for _ in range(4)]==[a,down,dict(type='move_abs',x=40,y=20),up]
    with pytest.raises(queue.Empty):q.get(timeout=0)


def test_slow_input_worker_skips_obsolete_pending_positions_without_dropping_click():
    from windows.office_server import _InputWorker
    entered,resume,finished=threading.Event(),threading.Event(),threading.Event()
    events=[]
    class Target:
        def apply(self,event):
            events.append(event)
            if len(events)==1:entered.set();assert resume.wait(2)
            if event.get('type')=='button' and not event['down']:finished.set()
        def release_all(self):pass
    worker=_InputWorker(Target)
    try:
        worker.apply(dict(type='move_abs',x=0,y=0));assert entered.wait(1)
        for x in range(1,1001):worker.apply(dict(type='move_abs',x=x,y=x))
        worker.apply(dict(type='button',button=1,down=True));worker.apply(dict(type='button',button=1,down=False))
        resume.set();assert finished.wait(1)
        assert events==[dict(type='move_abs',x=0,y=0),dict(type='move_abs',x=1000,y=1000),dict(type='button',button=1,down=True),dict(type='button',button=1,down=False)]
    finally:resume.set();worker.close();assert worker.finished.wait(1)


def test_pointer_wait_is_preempted_by_input_and_closed_on_worker_exit():
    from windows.office_server import _InputWorker

    waiting, wake, received, disposed = (threading.Event() for _ in range(4))
    start = threading.Event()

    class Timer:
        def wait(self, deadline):
            waiting.set()
            assert wake.wait(1)

        def wake(self):
            wake.set()

        def close(self):
            disposed.set()

    class Target:
        def advance_pointer(self):
            assert start.wait(1)
            return .05 if received.is_set() else .008

        def apply(self, event):
            if event == dict(type='button', button=1, down=True):
                received.set()

        def release_all(self):
            pass

    worker = _InputWorker(Target)
    try:
        worker.queue._timer = Timer()
        worker.queue._can_time_frames = True
        start.set()
        assert waiting.wait(1)
        worker.apply(dict(type='button', button=1, down=True))
        assert received.wait(1)
    finally:
        worker.close()
        assert worker.finished.wait(1)
    assert not worker.failed.is_set() and disposed.is_set()


def test_timer_failure_falls_back_to_normal_queue_and_keeps_actions():
    from windows.office_input_queue import LatestInputQueue

    class FailedTimer:
        def wait(self, deadline):
            raise OSError('simulated timer failure')

        def close(self):
            pass

    q = LatestInputQueue()
    q._timer = FailedTimer()
    q._can_time_frames = True
    with pytest.raises(queue.Empty):
        q.get(timeout=.008)
    assert not q._can_time_frames
    q.put_nowait(dict(type='button', button=3, down=False))
    assert q.get(timeout=.008)['button'] == 3
    q.close_timer()
