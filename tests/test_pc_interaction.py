"""Synthetic timing, input and pacing checks. No system input or desktop access."""
import asyncio
import ctypes
import time

import pytest

from windows.office_input import INPUT, NativeInput
from windows.pc_input_status import InputTotals, ObservedInput


@pytest.mark.parametrize('text', ['a'*63+'🙂', '中'*63+'👩🏽‍💻'+'z'*128, '🖱'*65, 'e\u0301\t\r\n'])
def test_windows_unicode_batches_never_cut_a_surrogate_pair(text):
    batches = []

    def send(n, events, size):
        assert 2 <= n <= 128 and size == ctypes.sizeof(INPUT)
        assert all(record.type == 1 for record in events[:n])
        raw = bytearray()
        for i in range(0, n, 2):
            down, up = events[i].ki, events[i+1].ki
            assert (down.wVk, down.dwFlags, up.wVk, up.dwFlags) == (0, 4, 0, 6)
            assert down.wScan == up.wScan
            raw.extend(down.wScan.to_bytes(2, 'little'))
        batches.append(raw.decode('utf-16-le'))
        return n

    NativeInput(send_input=send).text(text)
    assert ''.join(batches) == text


def test_button_feedback_excludes_old_and_unrelated_pictures():
    timeline = [100.0]
    def now():
        return timeline[0]

    class Sink:
        def button_at(self, x, y, button, down, cancelled):
            timeline[0] += .002
            return not cancelled()

        def apply(self, event):
            timeline[0] += .003

    meter = InputTotals(clock=now)
    driver = ObservedInput(Sink(), meter)
    assert meter.timing_label() == ''
    driver.button_at(902, 811, 3, True, lambda: False)
    timeline[0] += .217
    driver.apply(dict(type='button', button=3, down=False))
    assert meter.timing() == (3, 220, 3, None)
    # A capture that started before the up and an ACK for an earlier frame must not count.
    meter.picture(7, 100.221)
    meter.acknowledged(7)
    assert meter.timing()[-1] is None
    meter.picture(8, 100.23)
    meter.picture(9, 100.24)
    timeline[0] += .056
    meter.acknowledged(7)
    assert meter.timing()[-1] is None
    meter.acknowledged(9)
    assert meter.timing() == (3, 220, 3, 56)
    assert '右键' in meter.timing_label() and '56 ms' in meter.timing_label()
    assert all(v not in meter.timing_label() for v in ('902', '811'))
    timeline[0] += .4
    meter.acknowledged(10)
    assert meter.timing()[-1] == 56
    driver.button_at(1, 2, 1, True, lambda: True)
    driver.button_at(1, 2, 1, False, lambda: True)
    assert meter.timing() == (3, 220, 3, 56)
    driver.button_at(1, 2, 1, True, lambda: False)
    driver.button_at(1, 2, 1, False, lambda: False)
    assert meter.timing() == (1, 2, 2, None)
    # A late unrelated picture is not feedback for an idle click.
    timeline[0] += 6
    meter.picture(10, now())
    meter.acknowledged(10)
    assert meter.timing()[-1] is None


def test_early_poll_preserves_explicit_limit_and_coalesces_a_burst():
    from windows.office_server import _InteractionPacer
    async def run():
        pacer = _InteractionPacer()
        now = 100.0
        assert pacer.due(now, 2, 60) == pytest.approx(now+.5)
        pacer.signal(now)
        for i in range(40):
            pacer.signal(now+.001*i)
        assert pacer.due(now, 2, 60) == pytest.approx(now+1/20)
        assert pacer.due(now, 2, 2) == pytest.approx(now+.5)
        assert pacer.due(now, 2, 5) == pytest.approx(now+.2)
        assert pacer.due(now, 30, 60) == pytest.approx(now+1/30)
        assert pacer.due(now+.05, 2, 60) == pytest.approx(now+.14)
        assert pacer.due(now+.14, 2, 60) == pytest.approx(now+.64)
        assert pacer.due(now+1, 2, 60) == pytest.approx(now+1.5)
        # A fresh action after the prior burst gets another opportunity.
        pacer.signal(now+1.2)
        assert pacer.due(now+1, 2, 60) == pytest.approx(now+1.22)
    asyncio.run(run())


def test_input_worker_wakes_an_idle_display_only_for_deliberate_actions():
    from windows.office_server import _InputWorker, _InteractionPacer
    from threading import Event
    class Sink:
        def __init__(self):
            self.moved = Event()
        def apply(self, event):
            self.moved.set()
        def release_all(self):
            pass

    async def run():
        sink = Sink()
        pace = _InteractionPacer()
        worker = _InputWorker(lambda: sink, interaction=pace)
        try:
            worker.apply(dict(type='move_abs', x=5, y=8))
            assert await asyncio.to_thread(sink.moved.wait, 1)
            await asyncio.sleep(0)
            started = time.perf_counter()
            assert pace.due(started, 1, 60) == started+1
            loop = asyncio.get_running_loop()
            loop.call_later(.02, worker.apply, dict(type='pointer_button', x=5, y=8, button=3, down=False))
            await asyncio.wait_for(pace.wait(started, 1, 60), timeout=.6)
            assert time.perf_counter() - started >= .045
        finally:
            worker.close()
            assert await asyncio.to_thread(worker.finished.wait, 2)

    asyncio.run(run())


@pytest.mark.parametrize('kind,vertical,horizontal', [
    ('wheel', 120, 0), ('pointer_wheel', 0, -12),
])
def test_scroll_only_restores_idle_samples_and_never_replays_input(kind, vertical, horizontal):
    from windows.office_server import _InputWorker, _InteractionPacer

    async def run():
        events = []
        class Sink:
            def apply(self, event):
                events.append(event)
            def release_all(self):
                pass
        pacer = _InteractionPacer()
        worker = _InputWorker(Sink, interaction=pacer)
        try:
            marker = dict(type='pointer_wheel', x=5, y=8, vertical=0, horizontal=0)
            inputs = [marker, dict(marker, type=kind, vertical=vertical, horizontal=horizontal),
                      dict(marker, type=kind, vertical=-vertical, horizontal=-horizontal)]
            if kind == 'wheel':
                for event in inputs[1:]:
                    del event['x'], event['y']
            for event in inputs:
                worker.apply(dict(event))
            await asyncio.wait_for(pacer._wake.wait(), timeout=1)
            for _ in range(100):
                if len(events) == 3:
                    break
                await asyncio.sleep(.005)
            assert events == inputs
            assert pacer._last == float('-inf')  # No competing click boost.
            assert pacer._wheel > 0
        finally:
            worker.close()
            assert await asyncio.to_thread(worker.finished.wait, 2)
    asyncio.run(run())


def test_idle_wheel_deadlines_obey_caps_and_expire_on_pause():
    from windows.office_server import _InteractionPacer
    async def run():
        p = _InteractionPacer()
        p.submitted(dict(type='pointer_wheel', x=5, y=8, vertical=0, horizontal=0))
        await asyncio.sleep(0)
        assert not p._wake.is_set()
        t = time.perf_counter()
        p.signal_wheel(t)
        assert p.due(t, 15, 60, wheel_fps=60) == pytest.approx(t+1/60)
        assert p.due(t, 15, 60, wheel_fps=30) == pytest.approx(t+1/30)
        assert p.due(t, 5, 5, wheel_fps=60) == pytest.approx(t+.2)
        assert p.due(t, 12, 60) == pytest.approx(t+1/12)
        assert p.due(t+.1, 15, 60, wheel_fps=30) == pytest.approx(t+.1+1/30)
        assert p.due(t+.2, 15, 60, wheel_fps=60) == pytest.approx(t+.2+1/15)
        p.reset()
        p.signal_wheel(t-1)  # A worker notification queued before the pause.
        assert p.due(t, 15, 60, wheel_fps=60) == pytest.approx(t+1/15)
    asyncio.run(run())


@pytest.mark.parametrize('delivery', [(1000, 30, False), (0, 50, True)])
def test_wheel_cannot_override_ack_debt_or_route_backoff(delivery):
    from windows.office_server import _InteractionPacer
    async def run():
        pacer = _InteractionPacer()
        start = time.perf_counter()
        pacer.signal_wheel(start)
        await pacer.wait(start, 8, 60, delivery=lambda: delivery, wheel_fps=60)
        assert time.perf_counter()-start >= .115
    asyncio.run(run())


def test_extra_poll_waits_for_outstanding_picture_to_clear():
    from windows.office_server import _InteractionPacer

    async def run():
        pacer = _InteractionPacer()
        start = time.perf_counter()
        pacer.signal(start)
        await pacer.wait(start, 5, 60, delivery=lambda: (5000, 30, False))
        assert time.perf_counter() - start >= .19

    asyncio.run(run())


def test_timing_accepts_cumulative_ack_after_wrap_but_rejects_stale_ack():
    meter = InputTotals(clock=lambda: 123.0)
    meter.submitted_button(positioned=True, button=3, down=True, started=123.0)
    meter.submitted_button(positioned=True, button=3, down=False, started=123.0)
    meter.picture(0xffffffff, 123.0)
    meter.acknowledged(0xfffffffe)
    assert meter.timing()[-1] is None
    meter.acknowledged(0)
    assert meter.timing() == (3, 0, 0, 0)


def test_video_poll_does_not_sleep_again_after_one_full_frame(monkeypatch):
    import types
    import windows.office_server as module
    delays = []
    async def observe(delay):
        delays.append(delay)
    async def run():
        pace = module._InteractionPacer()
        # 19 ms of work on a host whose slower clock advanced only one tick.
        monkeypatch.setattr(module, "time", types.SimpleNamespace(
            perf_counter=lambda: 20.019, monotonic=lambda: 20.015625))
        monkeypatch.setattr(module.asyncio, "sleep", observe)
        await pace.wait(20, 60, 60)
        await pace.wait(20, 30, 60)
    asyncio.run(run())
    assert delays == pytest.approx([0, 1/30-.019])


@pytest.mark.parametrize('control,arrow', [(17, 37), (163, 39), (0x11d, 0x1cb), (0x19d, 0x1cd),
                                           (0x8011, 0x8027)])
def test_pc_motion_only_tracks_an_accepted_chord_and_cancels_on_edit(control, arrow):
    from windows.office_server import _PcMotion
    hint = _PcMotion()
    def key(code, down=True):
        hint.note(dict(type='key', code=code, down=down), 12)
    key(arrow)
    assert hint.at is None
    key(control)
    key(arrow)
    key(arrow, False)
    key(control, False)
    assert hint.at == 12  # Releases precede the compositor's first picture.
    hint.note(dict(type='text'), 12.03)
    assert hint.at is None
    key(control)
    hint.note(dict(type='stop'), 13)
    key(arrow)
    assert hint.at is None and not hint.controls


def test_pc_motion_rejects_a_single_notch_and_ordinary_pointer_motion():
    from windows.office_server import _PcMotion
    hint = _PcMotion()
    hint.note(dict(type='move_abs', x=1, y=2), 0)
    hint.note(dict(type='pointer_wheel', vertical=120, horizontal=0), 1)
    hint.note(dict(type='wheel', vertical=1, horizontal=0), 1.008)
    hint.note(dict(type='wheel', vertical=0, horizontal=0), 1.029)
    assert hint.at is None
    hint.note(dict(type='wheel', vertical=0, horizontal=-1), 1.035)
    assert hint.at == 1.035
    hint.note(dict(type='wheel', vertical=7, horizontal=0), 1.160)
    assert hint.at is None
    hint.note(dict(type='pointer_button', button=1, down=True), 2)
    hint.note(dict(type='move', dx=0, dy=0), 2.01)
    assert hint.at is None
    hint.note(dict(type='move', dx=-2, dy=0), 2.02)
    hint.note(dict(type='button', button=1, down=False), 2.03)
    hint.note(dict(type='move_abs', x=4, y=3), 2.05)
    assert hint.at == 2.02


def test_pc_motion_not_carried_across_pause_or_budget_debt():
    from windows.office_server import _InteractionPacer, _EncoderWorker
    from windows.office_budget import MediaBudget
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    async def run():
        owner = _InteractionPacer(pc_motion=True)
        legacy = _InteractionPacer()
        for pace in (legacy, owner):
            pace.submitted(dict(type='pointer_button', button=1, down=True))
            pace.submitted(dict(type='move_abs', x=1, y=3))
        assert legacy.recent_motion() is None
        stamp = owner.recent_motion()
        assert stamp is not None
        budget = MediaBudget(4096, clock=lambda: 0)
        worker = SimpleNamespace(interaction=owner, adaptive=True, pc_cadence=True,
                                 _submit=AsyncMock(), budget=budget)
        await _EncoderWorker.encode(worker, 'image', 'cursor')
        assert worker._submit.call_args.args[1][-1] == stamp
        assert budget.delay_for(budget.burst_bytes) == 0
        await _EncoderWorker.encode(worker, 'image', 'cursor')
        assert worker._submit.call_args.args[1][-1] is None
        assert budget.delay_for(1) > 0
        owner.reset()
        owner.submitted(dict(type='move_abs', x=3, y=1))
        assert owner.recent_motion() is None
    asyncio.run(run())
