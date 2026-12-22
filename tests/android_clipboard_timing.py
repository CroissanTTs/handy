"""Opt-in comparison, no device. Run pytest -q -s tests/android_clipboard_timing.py.

The synthetic link delays the TLS bytes by half an RTT each way. The local
TCP connect, OS clipboard, and destination app are outside the measurement.
Only in-memory synthetic text and anonymous timings are used.
"""
from concurrent.futures import ThreadPoolExecutor
import json
import queue
import statistics
import subprocess
import time

import pytest

from tests.office_emulator_benchmark import SyntheticLink
from tests.test_android_pc import JDK, java
from tests.test_office_server import FakeInput, service
from tests.test_office_session_v3 import setup
from tests.test_pc_remote import wait_for
from tests.test_pc_split_client import record_requests
from windows import pc_clipboard, pc_pairing


@pytest.mark.parametrize('rtt', [4, 180])
@pytest.mark.parametrize('platform', ['windows', 'macos'])
@pytest.mark.parametrize('inline', [False, True])
def test_paste_timing_on_loopback(service, java, monkeypatch, platform, inline, rtt):
    host, *_, data = service
    setup(host)
    link = SyntheticLink(rtt, 0)
    direct, emit = host._connection, host._write
    streams = []
    releases = queue.Queue()
    expected_modifier = 91 if platform == 'macos' else 17
    expected = [(expected_modifier, True), (86, True), (86, False), (expected_modifier, False)]
    calls, keys = [], []

    async def delayed(raw):
        with raw, link.attach(raw) as local:
            streams.append(True)
            await direct(local)

    async def identity(writer, lock, kind, value, *args, **kwargs):
        if kind == b'J' and value.get('type') == 'ready':
            value = dict(value, platform=platform)
        await emit(writer, lock, kind, value, *args, **kwargs)

    class TimedInput(FakeInput):
        def apply(self, event):
            if event['type'] == 'key':
                keys.append((event['code'], event['down']))
                if keys[-1] == expected[-1]:
                    releases.put(time.perf_counter_ns())

    def memory(value):
        assert value == '  甲  乙\n\n\n\t丙  \r\n\r\n丁　e\u0301🙂\n\n'
        pc_clipboard._incoming_text_guard.get()()
        calls.append(True)

    host.input_factory = TimedInput
    host._desktop_available = lambda: True
    host._input_clipboard_enabled = inline
    monkeypatch.setattr(host, '_connection', delayed)
    monkeypatch.setattr(host, '_write', identity)
    monkeypatch.setattr(pc_clipboard, 'clipboard', memory)
    requests = record_requests(host, monkeypatch)
    command = [JDK/'java.exe', '-cp', java, 'com.limelight.control.PcConfirmedPasteTest',
               data, str(host.port), 'timing']
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as jvm, ThreadPoolExecutor(1) as pool:
        try:
            ready = pool.submit(jvm.stdout.readline)
            wait_for(lambda: host.pc_pairs.reviews() or ready.done(), seconds=10)
            row, = host.pc_pairs.reviews()
            assert host.pc_pairs.decide(row['id'], True,
                                        access=pc_pairing.Access(control=True, files=True, clipboard=True))
            assert ready.result(timeout=12).strip() == b'ready'
            assert len(streams) == 3
            for mode in ([b's', b'm'] if platform == 'macos' else [b's']):
                samples = []
                for attempt in range(6):
                    before = len(calls)
                    start = time.perf_counter_ns()
                    jvm.stdin.write(mode)
                    jvm.stdin.flush()
                    assert pool.submit(jvm.stdout.readline).result(timeout=8).strip() == b'queued'
                    elapsed = (releases.get(timeout=4) - start) / 1e6
                    assert len(calls) == before + 1
                    assert keys == expected * len(calls)
                    if attempt:
                        samples.append(round(elapsed, 2))
                print('HANDY_CLIPBOARD', json.dumps(dict(
                    target=platform, input_channel=inline, rtt_ms=rtt, joined=mode == b'm',
                    median_ms=statistics.median(samples), samples_ms=samples,
                )), flush=True)
            jvm.stdin.write(b'!')
            jvm.stdin.flush()
            assert jvm.wait(timeout=6) == 0
        finally:
            if jvm.poll() is None:
                jvm.kill()
                jvm.wait(timeout=5)
    assert len(streams) == 3 + (0 if inline else len(calls))
    assert sum(msg['type'] == 'clipboard_write' for _, msg in requests) == (len(calls) if inline else 0)
    assert keys == expected * len(calls)
