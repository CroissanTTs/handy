"""Synthetic sender and WinMM API doubles only. Never open a capture device."""
from contextlib import contextmanager
import ctypes as c
import threading
import time

import pytest

from tests.test_office_server import service
from tests.test_pc_mic_session import prepared, scoped, CONTROL, running, Desktop
from tests.test_pc_remote import wait_for
from windows import pc_mic as mic, voice_input, pc_mic_wire as wire


@contextmanager
def microphone_session(service):
    host = prepared(service)
    desk = Desktop(scoped(service, CONTROL), ack_on_paint=True)
    with running(desk) as main:
        yield desk, host, main


@pytest.mark.parametrize('stop', ['manual', 'background', 'pause', 'socket', 'device', 'route', 'reset'])
def test_explicit_lifetime(service, stop):
    with microphone_session(service) as (desk, host, main):
        active = threading.Event()
        active.set()
        opened = []
        stopped = threading.Event()

        def capture(cancelled):
            assert host._split_sessions[next(iter(host._split_sessions))].microphone is not None
            opened.append(True)
            try:
                i = 0
                while not cancelled.wait(.020):
                    if stop == 'route' and i == 3:
                        raise OSError('simulated source change')
                    yield i, time.monotonic(), bytes(1920)
                    i += 1
            finally:
                stopped.set()

        sender = mic.Sender(desk, active.is_set, capture=capture)
        assert not opened and not sender.live.is_set()
        sender.start()
        wait_for(lambda: sender.done.is_set() or len(host._mic_endpoint.frames) >= 2)
        assert len(host._mic_endpoint.frames) >= 2, sender.error
        if stop == 'manual':
            sender.stop()
        elif stop == 'background':
            active.clear()
        elif stop == 'device':
            host._mic_endpoint.available = False
        elif stop == 'pause':
            desk.set_foreground(False)
        elif stop == 'socket':
            sender.side.cancel()
        elif stop == 'reset':
            with desk._lock:
                desk._generation += 1
        assert sender.done.wait(2) and stopped.is_set() and not sender.live.is_set()
        assert host._mic_endpoint.closed.wait(2)
        active.set()
        assert not main.done() and opened == [True]
        assert not voice_input._ACTIVE.locked()
        with pytest.raises(ValueError):
            sender.start()


def test_no_capture_when_binding_is_rejected(service):
    with microphone_session(service) as (desk, host, main):
        opened = []
        sender = mic.Sender(desk, lambda: True, capture=lambda _: opened.append(1))
        host._mic_endpoint.available = False
        sender.start()
        assert sender.done.wait(2) and sender.error
        assert not opened and not main.done()


def test_busy_and_foreground_are_checked_before_handshake(service):
    with microphone_session(service) as (desk, host, main):
        with voice_input._ACTIVE:
            with pytest.raises(ValueError):
                mic.Sender(desk, lambda: True, capture=None).start()
        inactive = mic.Sender(desk, lambda: False, capture=None)
        with pytest.raises(ValueError):
            inactive.start()
        assert not voice_input._ACTIVE.locked()
        assert not main.done() and not host._mic_endpoint.frames


class FakeWave:
    def __init__(self):
        self.blocks, self.close = [], []
        self.name = 'Test capture'
        self.recording = False

    def waveInMessage(self, handle, message, device, flags):
        assert message == 0x2015
        device._obj.value = 2
        return 0

    def waveInGetDevCapsW(self, index, info, size):
        info._obj.name = self.name
        return 0

    def waveInOpen(self, device, index, fmt, *rest):
        assert fmt._obj.rate == 48000 and fmt._obj.channels == 1
        device._obj.value = 981
        return 0

    def waveInPrepareHeader(self, device, header, size):
        self.blocks.append(header._obj)
        return 0

    def waveInAddBuffer(self, device, header, size):
        header._obj.flags = 0
        return 0

    def waveInStart(self, device):
        self.recording = True
        for i in range(2):
            buf = self.blocks[i]
            c.memset(buf.data, 73+i, buf.capacity)
            buf.flags, buf.used = 1, buf.capacity
        return 0

    def waveInReset(self, device):
        self.close.append('reset')
        return 0

    def waveInUnprepareHeader(self, *args):
        self.close.append('unprepare')
        return 0

    def waveInClose(self, *args):
        self.close.append('close')
        return 0


def test_loss_of_focus_during_driver_setup_never_starts_recording(service, monkeypatch):
    driver = FakeWave()
    focused = threading.Event()
    focused.set()
    prepared_header = driver.waveInPrepareHeader

    def lose_focus(*args):
        focused.clear()
        return prepared_header(*args)

    monkeypatch.setattr(driver, 'waveInPrepareHeader', lose_focus)
    with microphone_session(service) as (desk, host, main):
        sender = mic.Sender(desk, focused.is_set, capture=lambda guard: mic.capture(guard, driver=driver))
        sender.start()
        assert sender.done.wait(2)
        assert not driver.recording
        assert driver.close == ['reset', 'unprepare', 'close']
        assert not sender.live.is_set() and not host._mic_endpoint.frames and not main.done()


def test_mute_while_sending_does_not_rearm_or_take_another_block(monkeypatch):
    from unittest.mock import Mock
    desk = Mock()
    desk.mic_session.return_value = 'generation'
    channel = Mock(traffic=None)
    requests = []

    def capture(_):
        requests.append('first')
        yield 0, time.monotonic(), bytes(1920)
        requests.append('after mute')
        yield 1, time.monotonic(), bytes(1920)

    sender = mic.Sender(desk, lambda: True, capture=capture)
    channel.sock.sendall.side_effect = lambda _: sender.stop()
    monkeypatch.setattr(mic, '_receipts', lambda *args: None)
    sender._send(channel, wire.Encoder())
    assert not sender.live.is_set()
    assert requests == ['first']


def test_winmm_consumes_both_blocks_then_clears_on_route_change():
    driver = FakeWave()
    cancel = threading.Event()
    blocks = mic.capture(cancel, driver=driver)
    assert next(blocks)[2] == b'I'*wire.PCM_BYTES
    assert next(blocks)[2] == b'J'*wire.PCM_BYTES
    driver.name = 'Changed device'
    with pytest.raises(OSError):
        next(blocks)
    assert driver.close == ['reset'] + ['unprepare']*3 + ['close']


@pytest.mark.parametrize('name', ['', 'Handy 麦克风', 'Microphone (Handy Microphone)'])
def test_no_feedback_loop(name):
    driver = FakeWave()
    driver.name = name
    with pytest.raises(OSError):
        next(mic.capture(threading.Event(), driver=driver))
    assert not driver.recording


def test_cancel_during_device_setup(monkeypatch):
    driver = FakeWave()
    cancel = threading.Event()
    prepare = driver.waveInPrepareHeader

    def abort(*args):
        cancel.set()
        return prepare(*args)
    monkeypatch.setattr(driver, 'waveInPrepareHeader', abort)
    assert not list(mic.capture(cancel, driver=driver))
    assert not driver.recording and driver.close[-1] == 'close'
