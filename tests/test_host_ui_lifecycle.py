import queue
import threading
import time
from types import SimpleNamespace

from windows.host import Companion


class Value:
    def __init__(self):
        self.value = ''
    def set(self, value):
        self.value = value


class Root:
    destroyed = False
    def after(self, *args):
        pass
    def destroy(self):
        self.destroyed = True


class Runtime:
    def __init__(self):
        self.canceled = threading.Event()
        self.stopped = threading.Event()
    def request_stop(self):
        self.canceled.set()
    def stop(self):
        self.stopped.set()


def companion():
    ui = Companion.__new__(Companion)
    ui.root, ui.runtime = Root(), Runtime()
    ui.events = queue.Queue()
    ui.tray_actions = queue.Queue()
    ui.tray = SimpleNamespace(stop=lambda: None)
    ui.status = Value()
    ui.working = False
    ui.closing = ui.closed = False
    ui.operation_id = 0
    return ui


def drain(ui, condition):
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        ui.pump()
        if condition():
            return
        time.sleep(0.01)
    raise AssertionError('UI operation did not complete')


def test_stop_cancels_startup_and_ignores_its_stale_ready_result():
    ui = companion()
    release = threading.Event()
    ui.background(lambda: release.wait(1), lambda _: ui.status.set('STALE READY'))
    try:
        ui.stop()
        assert ui.runtime.canceled.is_set()
        assert ui.runtime.stopped.wait(1), 'Stop must bypass the busy gate'
        drain(ui, lambda: not ui.working)
        release.set()
        time.sleep(0.03)
        ui.pump()
        assert ui.status.value != 'STALE READY'
    finally:
        release.set()


def test_close_while_busy_stops_owned_host_before_destroying_window():
    ui = companion()
    ui.working = True
    ui.close()
    assert ui.runtime.canceled.is_set()
    drain(ui, lambda: ui.root.destroyed)
    assert ui.runtime.stopped.is_set()
