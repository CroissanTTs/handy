"""Only synthetic loopback TLS, mock clipboard and fake input. No desktop reads."""
import struct

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from tests.test_office_server import service, b64, send, receive, until
from tests.test_office_split import open_screen, input_socket
from tests.test_mobile_paste import active, upload, fragment
from tests.test_pc_remote import wait_for
from windows import mobile_clipboard


def edit_socket(service, session, codec='mobile-sync-v1', *, proof=None, challenge=None):
    _, connect, _, _, _, _, root = service
    sock = connect()
    hello = until(sock, 'hello')
    key = serialization.load_der_private_key((root/'client.pk8').read_bytes(), password=None)
    text = '\n'.join(['LRO1', hello['host'], hello['nonce'], proof or codec, challenge or session])
    send(sock, dict(type='auth', cert=b64((root/'client.der').read_bytes()), codec=codec, session=session,
                    signature=b64(key.sign(text.encode('ascii'), padding.PKCS1v15(), hashes.SHA256()))))
    return sock


def packet(sock, kind):
    typ, value = receive(sock)
    assert typ == b'J' and value.get('type') == kind, value
    return value


class Memory:
    def __init__(self):
        self.current = 51
        self.baselines = 0
        self.reads, self.writes = [], []
        self.value = b'never export initial'
        self.html = b''
        self.busy = self.conflict = False
        self.ignore = False

    def sequence(self):
        self.baselines += 1
        return self.current

    def read(self, expected, *, authorize, cancelled):
        authorize()
        assert not cancelled()
        self.reads.append(expected)
        if self.busy:
            self.busy = False
            raise OSError()
        if self.ignore:
            return None
        return mobile_clipboard.Snapshot(expected, self.value, self.html)

    def write(self, content, *, authorize, cancelled, expected_sequence):
        authorize()
        assert not cancelled() and expected_sequence
        if self.conflict or expected_sequence != self.current:
            raise mobile_clipboard.ConflictError()
        self.writes.append(content)
        self.current += 1
        return bool(content.html), self.current


def enable(service):
    host, *_ = service
    host.mobile_clipboard = memory = Memory()
    return host, memory


def approve(host, sock, *, remember=False):
    assert packet(sock, 'sync_wait') == {'type':'sync_wait'}
    ticket = host.clipboard_grants.current()
    assert ticket and not ticket.allowed.is_set()
    assert host.clipboard_grants.decide(ticket, allow=True, remember=remember)
    return packet(sock, 'sync_ready')['base']


def local(sock, base, text=b'phone', html=b''):
    send(sock, dict(type='put', base=base, text=len(text), html=len(html)))
    sock.sendall(text + html)
    return packet(sock, 'result')


def remote(sock, value, html=b''):
    note = packet(sock, 'clip')
    assert (note['text'], note['html']) == (len(value), len(html))
    raw = bytearray()
    while len(raw) < len(value) + len(html):
        data = sock.recv(len(value) + len(html) - len(raw))
        assert data
        raw.extend(data)
    assert bytes(raw) == value + html
    return note['base']


def test_output_uses_existing_worker_preserves_rich_and_reports_copy_instead_of_paste(service):
    host, _, _, _, inputs, *_ = service
    screen, nonce = open_screen(service)
    seen = []
    with screen, input_socket(service, nonce) as control:
        wait_for(lambda: nonce in host._mobile_sessions and inputs)
        def output(content, authorize, cancelled):
            authorize()
            assert not cancelled()
            seen.append(content)
            return 'rich' if content.html else 'copied'
        inputs[0].output = output
        for text, rich, expected in [(b'copy here', b'', 'copied'), (b'a', b'<b>a</b>', 'rich')]:
            with edit_socket(service, nonce, 'mobile-output-v1') as sock:
                packet(sock, 'output')
                assert upload(sock, text, rich) == {'type':'output_result','result':expected}
        assert seen[0].unicode.decode('utf-16-le') == 'copy here\0'
        assert fragment(seen[1].html) == '<b>a</b>'
        assert inputs[0].events == []
        send(control, {'type':'key','code':17,'down':True})
        wait_for(lambda: inputs[0].events)
        with edit_socket(service, nonce, 'mobile-output-v1') as sock:
            packet(sock, 'output')
            assert upload(sock,b'busy')['result'] == 'busy'
        assert len(seen) == 2


def test_sync_only_after_consent_only_changes_and_no_echo(service):
    host, memory = enable(service)
    screen, nonce = open_screen(service)
    with screen, input_socket(service, nonce), edit_socket(service, nonce) as sock:
        packet(sock, 'sync_wait')
        assert memory.baselines == 0
        ticket = host.clipboard_grants.current()
        assert not memory.reads and not memory.writes
        assert host.clipboard_grants.decide(ticket, allow=True)
        base = packet(sock, 'sync_ready')['base']
        assert memory.reads == []
        assert local(sock, base, '手机复制🙂'.encode(), b'<img src="blocked"><b>ok</b>')['result'] == 'ok'
        assert memory.writes[0].unicode.decode('utf-16-le') == '手机复制🙂\0'
        assert 'blocked' not in fragment(memory.writes[0].html)
        memory.value = '电脑复制✓'.encode()
        memory.html = '<u>电脑复制✓</u>'.encode()
        memory.busy = True
        memory.current += 1
        new = remote(sock, memory.value, memory.html)
        assert new != base and memory.reads == [53, 53]
        assert local(sock, base)['result'] == 'conflict'
        memory.conflict = True
        assert local(sock, new)['result'] == 'conflict'
        assert len(memory.writes) == 1
        memory.conflict = False
        assert local(sock, new)['result'] == 'ok'
        assert len(memory.writes) == 2
        assert host.clipboard_grants.decide(ticket, allow=False)
        packet(sock, 'sync_closed')
        assert memory.reads == [53, 53]
    log = (host.data/'office.log').read_text('utf8')
    assert all(word not in log for word in ('手机复制', '电脑复制', 'never export', nonce))


@pytest.mark.parametrize('codec', ['mobile-sync-v1', 'mobile-output-v1'])
def test_channels_must_be_bound_to_live_input_and_own_proof(service, codec):
    host, memory = enable(service)
    screen, nonce = open_screen(service, control=False)
    with screen:
        with edit_socket(service, nonce, codec) as sock:
            assert packet(sock,'error')['code'] == -4
        with edit_socket(service, nonce, codec, proof='input-v1') as sock:
            assert packet(sock,'error')['code'] == -2
        with edit_socket(service, nonce, codec, challenge='a'*43) as sock:
            assert packet(sock,'error')['code'] == -2
    assert memory.baselines == 0


def test_standalone_controller_has_no_clipboard_export(service):
    host, memory = enable(service)
    screen, nonce = active(service, 'controller')
    with screen, edit_socket(service, nonce) as sock:
        assert packet(sock, 'error')['code'] == -4
    assert not memory.baselines


def test_legacy_view_still_accepts_explicit_batch(service):
    screen, nonce = active(service, 'controller')
    service[4][0].output = lambda *args: 'typed'
    with screen, edit_socket(service, nonce, 'mobile-output-v1') as sock:
        packet(sock, 'output')
        assert upload(sock,b'normal')['result'] == 'typed'


def test_duplicate_sync_and_preconsent_write_cannot_touch_clipboard(service):
    host, memory = enable(service)
    screen, nonce = open_screen(service)
    with screen, input_socket(service, nonce), edit_socket(service, nonce) as first:
        packet(first, 'sync_wait')
        with edit_socket(service, nonce) as second:
            assert packet(second, 'error')['code'] == -4
        send(first, dict(type='put', base=1, text=1, html=0))
        first.sendall(b'X')
        packet(first, 'error')
        assert not memory.writes and not memory.baselines


def test_disconnect_or_stale_confirmation_never_inherits_new_session(service):
    host, memory = enable(service)
    screen, nonce = open_screen(service)
    with screen, input_socket(service, nonce):
        with edit_socket(service, nonce) as first:
            packet(first, 'sync_wait')
            old = host.clipboard_grants.current()
        wait_for(lambda: host.clipboard_grants.current() is None)
        with edit_socket(service, nonce) as second:
            packet(second,'sync_wait')
            assert not host.clipboard_grants.decide(old,allow=True)
            assert not memory.baselines
            assert host.clipboard_grants.decide(host.clipboard_grants.current(),allow=False)
            packet(second,'sync_closed')


def test_display_change_retires_old_sync_without_revoking_phone_preference(service):
    from tests.test_office_session_v3 import configured

    host, memory = enable(service)
    screen, nonce = open_screen(service)
    gate = host.clipboard_grants
    with screen, input_socket(service, nonce) as side:
        with edit_socket(service, nonce) as old:
            approve(host, old)
            send(screen, configured(role='display', display=True, width=96, adapt=True))
            assert until(screen, 'state')['adapted']
            # Android retries a transport interruption. Only sync_closed
            # means that the user denied sharing and clears the preference.
            assert old.recv(1) == b''
        assert gate.current() is None and gate.granted()
        assert not memory.reads and not memory.writes
        while True:
            kind, value = receive(screen)
            if kind in (b'F', b'V', b'H') and value[1] & 2:
                send(screen, dict(type='ack', sequence=struct.unpack_from('!I', value, 2)[0]))
                break
        for _ in range(4):
            ping = until(side, 'ping')
            if 'fence' in ping:
                break
        send(side, dict(type='pong', fence=ping['fence']))
        wait_for(lambda: not host._split_sessions[nonce].blocked)
        with edit_socket(service, nonce) as resumed:
            base = packet(resumed, 'sync_ready')['base']
            assert local(resumed, base, b'after resize')['result'] == 'ok'
            assert len(memory.writes) == 1 and not memory.reads
            gate.revoke()
            packet(resumed, 'sync_closed')


def test_input_disconnect_interrupts_upload_without_sending_a_denial(service):
    host, memory = enable(service)
    screen, nonce = open_screen(service)
    with screen, input_socket(service, nonce) as side, edit_socket(service, nonce) as sync:
        base = approve(host, sync)
        send(sync, dict(type='put', base=base, text=2, html=0))
        sync.sendall(b'A')
        side.close()
        assert sync.recv(1) == b''
        assert host.clipboard_grants.current() is None and host.clipboard_grants.granted()
        assert not memory.writes and not memory.reads


def test_reauthorization_retains_only_explicit_permission_never_existing_value(service):
    host, memory = enable(service)
    screen, nonce = open_screen(service)
    with screen, input_socket(service, nonce):
        with edit_socket(service, nonce) as first:
            approve(host, first, remember=True)
            assert host.clipboard_grants.remembered()
        wait_for(lambda: host.clipboard_grants.current() is None)
        memory.current += 1
        with edit_socket(service, nonce) as second:
            packet(second,'sync_ready')
            assert memory.reads == []
            host.clipboard_grants.revoke()
            packet(second,'sync_closed')
            assert not host.clipboard_grants.remembered()
        metadata = (host.data/'mobile-clipboard.json').read_text('utf8')
        assert all(item not in metadata for item in ['synthetic phone', nonce, memory.value.decode()])


@pytest.mark.parametrize('invalid',[dict(text=0),dict(text=65537),dict(html=262145),dict(html=True),dict(unexpected=1)])
def test_limits_are_enforced_before_read_and_do_not_kill_control(service, invalid):
    host, memory = enable(service)
    screen, nonce = open_screen(service)
    with screen, input_socket(service, nonce) as control, edit_socket(service, nonce) as sock:
        base = approve(host, sock)
        note = dict(type='put',base=base,text=1,html=0)
        note.update(invalid)
        send(sock, note)
        packet(sock,'error')
        assert not memory.writes
        send(control, {'type':'text','text':'still works'})
        wait_for(lambda: service[4][0].events)


def test_input_loss_and_pair_revocation_interrupt_inflight_copy(service):
    host, memory = enable(service)
    screen, nonce = open_screen(service)
    with screen, input_socket(service, nonce) as side, edit_socket(service, nonce) as sock:
        base = approve(host, sock)
        send(sock, dict(type='put', base=base, text=2, html=0))
        sock.sendall(b'Y')
        service[5](False)
        sock.sendall(b'Z')
        assert receive(sock)[1]['type'] in ('error','sync_closed')
        assert not memory.writes


@pytest.mark.parametrize("hidden", ["sensitive", "oversized", "empty"])
def test_hidden_host_change_fences_delayed_copy_without_exporting_it(service, hidden):
    host, memory = enable(service)
    screen, nonce = open_screen(service)
    with screen, input_socket(service, nonce), edit_socket(service, nonce) as sock:
        base = approve(host, sock)
        memory.ignore = hidden == "sensitive"
        memory.value = b"x" * 65537 if hidden == "oversized" else b""
        memory.current += 1
        wait_for(lambda: memory.reads)
        assert local(sock, base, b"delayed")["result"] == "conflict"
        assert not memory.writes
        # A fresh user copy is eligible. No private value or OS sequence is sent.
        assert local(sock, base, b"fresh")["result"] == "ok"
        assert len(memory.writes) == 1


def test_grant_state_is_scoped_and_disk_revoke_error_blocks_reuse(service, monkeypatch):
    from cryptography import x509
    host, *_ = service
    gate = host.clipboard_grants
    cert = x509.load_der_x509_certificate((service[-1]/'client.der').read_bytes())
    first = gate.attach(cert, 'a'*64, 'first')
    assert gate.decide(first, allow=True, remember=True)
    gate.detach(first)
    second = gate.attach(cert, 'b'*64, 'second')
    assert not second.allowed.is_set()
    assert gate.decide(second, allow=True)
    assert gate.remembered() and not gate.remembered(second)
    assert gate.decide(second, allow=True, remember=True)
    assert gate.remembered(second)
    gate.detach(second)
    with monkeypatch.context() as patch:
        patch.setattr(gate, '_save', lambda _: (_ for _ in ()).throw(OSError('read only')))
        with pytest.raises(OSError):
            gate.revoke()
        third = gate.attach(cert,'b'*64,'third')
        assert not third.allowed.is_set()
        gate.detach(third)
    gate.revoke()
    assert not gate.remembered()


def test_unpair_attempts_all_revocations_even_if_clipboard_storage_is_readonly(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from windows.host_runtime import HostRuntime
    from windows import device_directory
    calls = []
    def forget(data, group):
        assert data == tmp_path and group == 'mobile'
        calls.append('names')
    monkeypatch.setattr(device_directory, 'forget_group', forget)
    def fail():
        calls.append('clipboard')
        raise OSError('read only')
    runtime = SimpleNamespace(
        data=tmp_path,
        office=SimpleNamespace(clipboard_grants=SimpleNamespace(revoke=fail),
            file_grants=SimpleNamespace(revoke=lambda: calls.append('files')),
            pc_pairs=SimpleNamespace(revoke=lambda: calls.append('computers'))),
        client=SimpleNamespace(request=lambda *args: calls.append('phones') or {'status':True}))
    with pytest.raises(OSError):
        HostRuntime.revoke_all(runtime)
    assert calls == ['clipboard','files','computers','phones','names']


def test_offline_clipboard_revoke_and_retry_survive_receiver_restart(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from windows import mobile_sync, mobile_sync_ui, office_server
    from windows.host_runtime import HostRuntime

    class Receiver:
        def __init__(self, data):
            self.clipboard_grants = mobile_sync.ClipboardGrants(data)

        def start(self):
            assert self.clipboard_grants is gate

        def stop(self):
            self.clipboard_grants.revoke(forget=False)

    monkeypatch.setattr(office_server, 'OfficeReceiver', Receiver)
    cert = SimpleNamespace(fingerprint=lambda _: bytes(32))
    runtime = HostRuntime(tmp_path/'unused.exe', tmp_path)
    gate = runtime.clipboard_grants
    runtime._start_office()
    assert runtime.office is not None
    first = gate.attach(cert, 'ab'*32, 'synthetic')
    assert gate.decide(first, allow=True, remember=True)
    gate.detach(first)
    runtime.stop()
    assert runtime.office is None and gate.remembered()
    with monkeypatch.context() as fail:
        fail.setattr(gate, '_save', lambda _: (_ for _ in ()).throw(PermissionError()))
        with pytest.raises(PermissionError):
            gate.revoke()
    assert gate.pending_revoke() and not gate.granted()
    assert mobile_sync_ui.summary(gate, online=False)[1]
    runtime.reserve_start()
    runtime._start_office()
    assert runtime.clipboard_receiver.clipboard_grants is gate
    retry = gate.attach(cert, 'ab'*32, 'synthetic')
    assert not retry.allowed.is_set()
    runtime.request_stop()
    assert runtime.clipboard_receiver is None
    gate.detach(retry)
    runtime.stop()
    gate.revoke()
    assert not gate.pending_revoke()
    assert not HostRuntime(tmp_path/'unused.exe', tmp_path).clipboard_grants.granted()


def test_dropping_output_socket_cancels_after_focus_check_and_keeps_input_live(service):
    import threading
    screen, nonce = open_screen(service)
    checking, stopped = threading.Event(), threading.Event()
    with screen, input_socket(service, nonce) as side:
        target = service[4][0]
        def output(content, authorize, cancelled):
            authorize()
            checking.set()
            for _ in range(150):
                if cancelled():
                    stopped.set()
                    break
                stopped.wait(.01)
            return 'failed'
        target.output = output
        with edit_socket(service, nonce, 'mobile-output-v1') as sock:
            packet(sock, 'output')
            sock.sendall(struct.pack('!II', 1, 0)+b'X')
            assert checking.wait(2)
        assert stopped.wait(2)
        send(side, {'type':'text','text':'still live'})
        wait_for(lambda: target.events)


def test_resume_only_reuses_revision_for_same_authorized_peer_and_unchanged_host(service):
    host, memory = enable(service)
    screen, nonce = open_screen(service)
    gate = host.clipboard_grants
    with screen, input_socket(service, nonce):
        with edit_socket(service, nonce) as first:
            base = approve(host, first)
            assert local(first, base, b"last")['result'] == 'ok'
        wait_for(lambda: gate.current() is None)
        with edit_socket(service, nonce) as same:
            assert packet(same,'sync_ready')['base'] == base
            memory.ignore = True
            memory.current += 1
            wait_for(lambda: memory.reads)
        wait_for(lambda: gate.current() is None)
        memory.ignore = False
        with edit_socket(service, nonce) as changed:
            other = packet(changed,'sync_ready')['base']
            assert other != base
        wait_for(lambda: gate.current() is None)
        memory.current += 1  # changed while disconnected
        with edit_socket(service, nonce) as changed:
            fresh = packet(changed,'sync_ready')['base']
            assert fresh != other
        wait_for(lambda: gate.current() is None)
        gate.revoke()
        with edit_socket(service, nonce) as reenabled:
            assert approve(host, reenabled) != fresh
            assert len(memory.writes) == 1 and len(memory.reads) == 1


def test_revision_age_device_and_approval_are_independent_of_ordinary_reconnect(monkeypatch):
    import threading
    from types import SimpleNamespace
    from windows import mobile_sync
    monkeypatch.setattr(mobile_sync, 'time', SimpleNamespace(monotonic=lambda: 1000))
    monkeypatch.setattr(mobile_sync.secrets, 'randbelow', lambda _: 99)
    # Force an otherwise identical newly generated base to exercise the non-reuse guard.
    for old_device, sequence, expires, expected in (
            ('other',5,1010,101), ('own',0,1010,101), ('own',5,1000,101),
            ('own',6,1010,101), ('own',5,1010,100)):
        ticket=mobile_sync.Request('own','synthetic',threading.Event())
        ticket.previous=mobile_sync.Checkpoint(old_device,100,sequence,expires)
        assert ticket.start_revision(5)==expected
        assert ticket.previous is None
