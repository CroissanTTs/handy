"""Paste on a synthetic PC-authenticated Android desktop. No system input or clipboard."""
from concurrent.futures import ThreadPoolExecutor
import subprocess
import threading
import uuid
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
    ('windows','panel-read'), ('macos','panel-read'), ('windows','panel-old'),
    ('windows','panel-write'), ('macos','panel-styled'), ('windows','panel-styled'),
    ('windows','panel-files'), ('windows','panel-revoked'), ('macos','panel-hidden'),
    ('windows','panel-cancel'), ('windows','panel-malformed'),
    ('macos','auto-join'), ('macos','auto-only'), ('macos','auto-finished'),
    ('macos','auto-ime'), ('macos','auto-ime-folded'),
    ('macos','auto-denied'), ('macos','auto-other-id'), ('macos','forget'),
    *(('macos','inline-'+case) for case in (
        'ok','denied','failed','unexpected','overlong','wrong','timeout','duplicate','blur','switch','close','cancel','forget',
        'exact','escaped','panel-write','panel-read','panel-styled','auto-join','auto-only','auto-finished',
        'auto-denied','auto-other-id','auto-other-text','auto-blur','auto-split','auto-stale','auto-ime','auto-ime-folded')),
    *(('windows','inline-'+case) for case in (
        'ok','denied','exact','escaped','panel-write','panel-read','panel-styled','permission')),
])
def test_confirmed_paste_only_on_original_authorized_desktop(service, java, platform, mode, monkeypatch):
    receiver, _, _, _, inputs, _, directory = service
    setup(receiver)
    offered = mode.startswith('inline-')
    mode = mode.removeprefix('inline-')
    auto = mode.startswith('auto-')
    attached = threading.Event()
    receiver._input_clipboard_enabled = offered
    receiver._desktop_available = lambda: True
    sent, written = [], []
    requests = record_requests(receiver, monkeypatch)
    original = receiver._write
    block = '  甲  乙\n\n\n\t丙  \r\n\r\n丁　e\u0301🙂\n\n'
    dense = '\n' * 7900 + '\t' * 100 + block
    exact = ' ' * (16384 - len(dense.encode())) + dense
    source = exact if mode in ('exact', 'text') else '联调 🖱\n下一行'
    sheet = mode.startswith('panel-')
    sends_clipboard = mode not in ('permission', 'oversize', 'text', 'panel-old', 'panel-revoked')
    inline = offered and sends_clipboard and mode not in ('exact', 'escaped', 'panel-read', 'panel-styled')
    pastes = mode in ('ok', 'exact', 'escaped', 'duplicate', 'auto-join', 'auto-finished', 'auto-ime')
    count = 1
    reads = []
    if sheet or auto:
        source = block
    if mode == 'escaped':
        source = '\n' * 4096

    def events():
        return [v for device in inputs for v in device.events if v['type'] == 'key']

    def typed():
        # The host's input arbiter delivers a single validated message in
        # cancellable 64-character chunks. This never simulates Return keys.
        return ''.join(v['text'] for device in inputs for v in device.events if v['type'] == 'text')

    def memory(value=None, *, text_guard=None):
        if value is None:
            assert sheet and not events()
            if platform == 'windows':
                assert text_guard is not None
                text_guard()
            reads.append(True)
            if mode == 'panel-files':
                raise ValueError('File selections are not text')
            return block
        assert not events() and value.encode() == source.encode()
        if auto and mode != 'auto-finished':
            assert attached.wait(5)
        if mode in ('denied', 'auto-denied'):
            raise PermissionError('Memory only')
        if mode == 'failed':
            raise OSError('Memory only')
        written.append(value)

    def styles(value, check):
        check()
        assert mode == 'panel-styled' and not events() and value.html
        assert value.unicode == pc_clipboard.windows_unicode(block)
        written.append(block)

    async def scripted(writer, lock, kind, value, *args, **kwargs):
        if kind == b'J':
            if value.get('type') == 'ready':
                value = dict(value, platform=platform)
                if offered:
                    assert ('clipboard-input-v1' in value['capabilities']) == sends_clipboard
                if mode == 'panel-old' or platform == 'macos':
                    value['capabilities'] = [x for x in value['capabilities'] if x != 'clipboard-text-read-v1']
            if mode == 'panel-malformed' and value.get('type') == 'text':
                value = dict(value, extra=True)
            if value.get('type') == 'clipboard_result':
                assert inline and not events()
                if mode in ('denied', 'auto-denied', 'failed'):
                    assert value['result'] == ('failed' if mode == 'failed' else 'denied')
                else:
                    assert value['result'] == 'ok' and written
                    sent.append('ok')
                # Swift UUID.uuidString is uppercase. The text is never echoed.
                value = dict(value, id=value['id'].upper())
                if mode == 'timeout':
                    return
                if mode == 'wrong':
                    value['id'] = str(uuid.uuid4())
                if mode == 'unexpected':
                    value['extra'] = True
                if mode == 'overlong':
                    # Oversized JSON with otherwise valid fields.
                    import json
                    import struct
                    raw = b'J' + json.dumps(value).encode() + b' ' * 256
                    async with lock:
                        writer.write(struct.pack('!I', len(raw)) + raw)
                        await writer.drain()
                    return
                if mode == 'duplicate':
                    await original(writer, lock, kind, value, *args, **kwargs)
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
    monkeypatch.setattr(pc_clipboard, '_write_styled', styles)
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
                        access=pc_pairing.Access(control=True, files=True,
                                                clipboard=mode not in ('permission','panel-revoked')))
                if auto and mode != 'auto-finished':
                    assert done.result(timeout=13).strip() == b'attached'
                    attached.set()
                    done = pool.submit(jvm.stdout.readline)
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
        [source.encode()] * count if not inline and (
            (not sheet and sends_clipboard) or mode in ('text','panel-write')) else [])
    if sheet:
        is_read = sends_clipboard and mode not in ('panel-write','panel-styled')
        assert len(reads) == int(is_read)
        assert [v for _, v in requests if v['type'] in ('get','get_text')] == (
            [dict(type='get' if platform == 'macos' else 'get_text')] if is_read else [])
        assert [v for _, v in requests if v['type']=='styled'] == (
            [dict(type='styled', text=block, runs=[dict(start=0,length=len(block.encode('utf-16-le'))//2,
                                                      style=7)])] if mode=='panel-styled' else [])
    expected = [source] * count if sends_clipboard and mode not in ('denied','failed','auto-denied') and (
        not sheet or mode in ('panel-write','panel-styled')) else []
    assert written == expected and len(sent) == len(expected)
    proof = [(reader, p['codec']) for reader, p in requests if p['type']=='pc_auth']
    assert [codec for _, codec in proof] == (['pair', 'adaptive-v4', 'input-v1'] +
                                             (['clipboard-v1'] * count if sends_clipboard and not inline else []))
    assert len(set(reader for reader, _ in proof)) == len(proof)
    writes = [(reader, r) for reader, r in requests if r['type'] == 'clipboard_write']
    assert len(writes) == (count if inline else 0)
    assert len({uuid.UUID(r['id']) for _, r in writes}) == len(writes)
    for reader, r in writes:
        assert reader is proof[2][0] and r['text'].encode() == source.encode()


@pytest.mark.parametrize('platform,inline,mode', [
    (platform, inline, mode)
    for platform in ('macos', 'windows') for inline in (False, True)
    for mode in ('repeat-manual', 'repeat-auto', 'repeat-denied', 'repeat-stale', 'order')
    if platform == 'macos' or mode != 'repeat-auto'])
def test_mobile_reuses_only_current_confirmed_copy(service, java, platform, inline, mode, monkeypatch):
    """Android short input writes and legacy clipboard-v1 both target a memory sink."""
    receiver, _, _, _, inputs, _, directory = service
    setup(receiver)
    receiver._input_clipboard_enabled = inline
    receiver._desktop_available = lambda: True
    requests = record_requests(receiver, monkeypatch)
    original = receiver._write
    board, writes, reads = [], [], []

    def memory(value=None, **_):
        if value is None:
            reads.append(True)
            raise AssertionError('A paste must not read the target')
        writes.append(value)
        if mode == 'repeat-denied' and len(writes) == 1:
            raise PermissionError('Synthetic denial')
        board[:] = [value]

    def keys():
        return [(e['code'], e['down']) for device in inputs for e in device.events if e['type'] == 'key']

    async def scripted(writer, lock, kind, value, *args, **kwargs):
        if kind == b'J' and value.get('type') == 'ready':
            value = dict(value, platform=platform)
        await original(writer, lock, kind, value, *args, **kwargs)

    monkeypatch.setattr(pc_clipboard, 'clipboard', memory)
    monkeypatch.setattr(receiver, '_write', scripted)
    command = [JDK/'java.exe', '-cp', java, 'com.limelight.control.PcConfirmedPasteTest',
               directory, str(receiver.port), mode]
    mod = 91 if platform == 'macos' else 17
    chord = [(mod, True), (86, True), (86, False), (mod, False)]
    expected = ['甲', '乙', '乙', '甲', '丙', '丙', '甲']
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as jvm:
        with ThreadPoolExecutor(1) as pool:
            def read():
                return pool.submit(jvm.stdout.readline).result(timeout=12).strip()

            def proceed():
                jvm.stdin.write(b'+')
                jvm.stdin.flush()

            try:
                wait_for(lambda: receiver.pc_pairs.reviews() or jvm.poll() is not None, seconds=9)
                row, = receiver.pc_pairs.reviews()
                assert receiver.pc_pairs.decide(row['id'], True, access=pc_pairing.Access(control=True, files=True, clipboard=True))
                if mode == 'order':
                    def edit(code):
                        return [(mod, True), (ord(code), True), (ord(code), False), (mod, False)]
                    expected_keys = []
                    board[:] = ['电脑']
                    windows = platform == 'windows'
                    for index, count in enumerate((0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3)):
                        if read() != f'step {index}'.encode():
                            pytest.fail(jvm.stderr.read().decode(errors='replace')[:500])
                        if index in (1, 4):
                            expected_keys += edit('C' if index == 1 else 'X')
                        if index in (1, 2, 5, 6, 8, 9, 10, 11, 12) or (windows and index == 0):
                            expected_keys += chord
                        wait_for(lambda: len(keys()) >= len(expected_keys))
                        assert keys() == expected_keys
                        assert writes == ['甲'] * count
                        if index in (1, 4, 8):
                            board[:] = ['电脑']  # Target changed, with no read by the controller.
                        if index in (0, 2, 5, 6, 9, 10):
                            assert board == ['电脑']
                        proceed()
                    if read() != b'finished':
                        pytest.fail(jvm.stderr.read().decode(errors='replace')[:500])
                elif mode in ('repeat-stale', 'repeat-denied'):
                    assert read() == b'discarded'
                    assert writes == ['甲'] and not keys()
                    proceed()
                    expected = ['甲']
                    assert read() == b'finished'
                    wait_for(lambda: len(keys()) >= 4)
                    assert writes == ['甲', '甲']
                else:
                    for index, copied in enumerate(expected):
                        assert read() == f'step {index}'.encode()
                        count = [1, 1, 1, 2, 3, 3, 4][index]
                        wait_for(lambda: len(keys()) >= 4 * (index + 1) or len(writes) > count)
                        assert len(writes) == count and board == [copied]
                        assert keys() == chord * (index + 1)
                        if index == 0:
                            board[:] = ['乙']  # Copy from the desktop application's menu.
                        proceed()
                    assert read() == b'finished'
                    assert writes == ['甲', '甲', '丙', '甲']
                jvm.stdin.write(b'!')
                jvm.stdin.flush()
                assert jvm.wait(timeout=4) == 0
            finally:
                if jvm.poll() is None:
                    jvm.kill()
                    jvm.wait(timeout=4)
    assert keys() == (expected_keys if mode == 'order' else chord * len(expected)) and not reads
    assert not [v for _, v in requests if v['type'] in ('get', 'get_text')]
    assert [v['text'] for _, v in requests if v['type'] == ('clipboard_write' if inline else 'text')] == writes
