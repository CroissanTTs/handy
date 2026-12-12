"""Bounded input worker queue; actions fence coalescing of pending absolute moves."""
from collections import deque
import os
import queue
import threading
import time


class LatestInputQueue:
    def __init__(self,maxsize=128):
        if type(maxsize) is not int or maxsize<1:raise ValueError('Invalid input capacity')
        self.maxsize=maxsize
        self._items=deque()
        self._condition=threading.Condition()
        self._timer=None
        self._can_time_frames=os.name=='nt'
        self._timing=False

    def put_nowait(self,event):
        with self._condition:
            if (event.get('type')=='move_abs' and self._items and self._items[-1].get('type')=='move_abs'):
                self._items[-1]=dict(event)
            else:
                if len(self._items)>=self.maxsize:raise queue.Full
                self._items.append(dict(event))
            self._condition.notify()
            if self._timing:
                self._timer.wake()

    def get(self,block=True,timeout=None):
        if timeout is not None and timeout<0:raise ValueError('Negative timeout')
        deadline=None if timeout is None else time.perf_counter()+timeout
        while True:
            with self._condition:
                if self._items:return self._items.popleft()
                if not block:raise queue.Empty
                remaining=None if deadline is None else deadline-time.perf_counter()
                if remaining is not None and remaining<=0:raise queue.Empty
                # Only the single input worker waits for animation ticks. Idle
                # connections use the ordinary condition and no periodic timer.
                if remaining is not None and remaining<=.010 and self._can_time_frames:
                    if self._timer is None:
                        try:
                            from windows.office_pointer_wait import PointerWait
                            self._timer=PointerWait()
                        except (OSError, AttributeError):
                            self._can_time_frames=False
                            continue
                    self._timing=True
                else:
                    self._condition.wait(remaining)
                    continue
            try:
                self._timer.wait(deadline)
            except OSError:
                self._can_time_frames=False
            finally:
                with self._condition:
                    self._timing=False

    def close_timer(self):
        # Called only by the waiting thread, after its last get().
        with self._condition:
            if self._timer is not None:
                self._timer.close()
                self._timer=None
            self._can_time_frames=False

    def qsize(self):
        with self._condition:return len(self._items)
