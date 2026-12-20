"""Paste on a synthetic PC-authenticated Android desktop. No system input or clipboard."""
from concurrent.futures import ThreadPoolExecutor
import subprocess
import time

import pytest

from tests.test_android_pc import JDK, java
from tests.test_office_server import service
from tests.test_office_session_v3 import setup
from tests.test_pc_remote import wait_for
from tests.test_pc_split_client import record_requests
from windows import pc_clipboard, pc_pairing


def test_android_paste_payload_whitespace_and_envelope(java):
    subprocess.run([JDK/'java.exe', '-cp', java, 'com.limelight.control.PcConfirmedPasteTest'],
                   check=True, timeout=12)


@pytest.mark.parametrize('platform,mode', [
    ('windows','ok'), ('macos','ok'), ('macos','blur'), ('windows','switch'),
    ('windows','permission'), ('macos','denied'), ('windows','unexpected'),
    ('macos','lost'), ('windows','close'), ('macos','cancel'),
    ('windows','exact'), ('macos','exact'), ('windows','oversize'), ('macos','oversize'),
    ('windows','text'), ('macos','text'),
])
def test_confirmed_paste_only_on_original_authorized_desktop(service, java, platform, mode, monkeypatch):
    receiver, _, _, _, inputs, _, directory = service
    setup(receiver)
    sent, written = [], []
    requests = record_requests(receiver, monkeypatch)
    original = receiver._write
    block = '  甲  乙\n\n\n\t丙  \r\n\r\n丁　e\u0301🙂\n\n'
    dense = '\n' * 7900 + '\t' * 100 + block
    exact = ' ' * (16384 - len(dense.encode())) + dense
    source = exact if mode in ('exact', 'text') else '联调 🖱\n下一行'
    sends_clipboard = mode not in ('permission', 'oversize', 'text')
    pastes = mode in ('ok', 'exact')

    def events():
        return [v for device in inputs for v in device.events if v['type'] == 'key']

    def typed():
        # The host's input arbiter delivers a single validated message in
        # cancellable 64-character chunks. This never simulates Return keys.
        return ''.join(v['text'] for device in inputs for v in device.events if v['type'] == 'text')

    def memory(value=None):
        assert not events() and value.encode() == source.encode()
        if mode == 'denied':
            raise OSError('Memory only')
        written.append(value)

    async def scripted(writer, lock, kind, value, *args, **kwargs):
        if kind == b'J':
            if value.get('type') == 'ready':
                value = dict(value, platform=platform)
            if value.get('type') == 'done':
                assert written and not events()
                sent.append('done')
                if mode == 'lost':
                    writer.close()
                    return
                if mode == 'unexpected':
                    value = dict(value, unexpected=True)
        await original(writer, lock, kind, value, *args, **kwargs)

    monkeypatch.setattr(pc_clipboard, 'clipboard', memory)
    monkeypatch.setattr(receiver, '_write', scripted)
    command = [JDK/'java.exe', '-cp', java, 'com.limelight.control.PcConfirmedPasteTest',
               directory, str(receiver.port), mode]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as jvm:
        with ThreadPoolExecutor(1) as pool:
            done = pool.submit(jvm.stdout.readline)
            try:
                wait_for(lambda: receiver.pc_pairs.reviews() or done.done(), seconds=9)
                if done.done():
                    pytest.fail(jvm.stderr.read().decode(errors='replace')[:500])
                row, = receiver.pc_pairs.reviews()
                assert receiver.pc_pairs.decide(row['id'], True,
                        access=pc_pairing.Access(control=True, files=True, clipboard=mode!='permission'))
                if done.result(timeout=13).strip() != b'finished':
                    pytest.fail(jvm.stderr.read().decode(errors='replace')[:500])
                if pastes:
                    wait_for(lambda: len(events()) >= 4)
                if mode == 'text':
                    wait_for(lambda: len(typed()) >= len(source))
                # A late key on the existing connection must be visible to the assertion.
                time.sleep(.1)
                jvm.stdin.write(b'!')
                jvm.stdin.flush()
                assert jvm.wait(timeout=4) == 0
            finally:
                if jvm.poll() is None:
                    jvm.kill()
                    jvm.wait(timeout=4)
    modifier = 91 if platform == 'macos' else 17
    assert [(v['code'],v['down']) for v in events()] == (
        [(modifier,True),(86,True),(86,False),(modifier,False)] if pastes else [])
    assert typed().encode() == (source.encode() if mode == 'text' else b'')
    assert [v['text'].encode() for _, v in requests if v['type'] == 'text'] == (
        [source.encode()] if sends_clipboard or mode == 'text' else [])
    expected = [source] if sends_clipboard and mode != 'denied' else []
    assert written == expected and len(sent) == len(expected)
    proof = [(reader, p['codec']) for reader, p in requests if p['type']=='pc_auth']
    assert [codec for _, codec in proof] == (['pair', 'adaptive-v4', 'input-v1'] +
                                             (['clipboard-v1'] if sends_clipboard else []))
    assert len(set(reader for reader, _ in proof)) == len(proof)
