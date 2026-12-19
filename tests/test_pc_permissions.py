"""Host-enforced PC grants. Only fake pixels, fake input and local TLS."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from tests.test_office_server import service
from tests.test_office_session_v2 import setup_display
from tests.test_pc_remote import approved, wait_for
from windows import pc_pairing as pairing
from windows.pc_client import Peer, PeerError
from windows.pc_desktop import Desktop, configuration


def scoped(service, grant, *, again=None):
    receiver, *_, data = service
    peer = again or Peer(data/'client', receiver.host, receiver.port)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(peer.prepare, lambda msg: None, True)
        wait_for(lambda: receiver.pc_pairs.reviews() or task.done())
        if task.done():
            task.result()
        row, = receiver.pc_pairs.reviews()
        assert receiver.pc_pairs.decide(row['id'], True, access=grant)
        task.result(5)
    return peer


def change(service, grant):
    pairs = pairing.PcPairs(service[-1])
    identity, = pairs.devices()
    pairs.update_access(identity, grant)
    return bytes.fromhex(identity)


def test_viewer_only_has_no_input_worker_desktop_change_or_files(service):
    receiver, _, _, captures, inputs, _, data = service
    displays = setup_display(receiver)
    peer = scoped(service, pairing.Access())
    desk = Desktop(peer, ack_on_paint=True)
    other = Peer(peer.data, peer.address, peer.port)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, configuration('office', adapt=True))
        try:
            seq, _, _ = desk.frames.get(timeout=4)
            assert desk.presented(seq)
            assert all(not desk.receiver.supports(name) for name in
                       ('input','files-v1','clipboard-v1','display-mode','viewport'))
            assert desk.receiver.supports('reconfigure')
            assert captures and not inputs and not any(c[2] for c in displays[0].calls)
            with pytest.raises(PeerError):
                other.listing()
            assert not (data/'Transfers').exists()
            with pytest.raises(PeerError):
                other.connect('clipboard-v1')
            assert not task.done()
        finally:
            peer.cancel()


@pytest.mark.parametrize('event', [
    dict(type='button', button=1, down=True),
    dict(type='text', text='synthetic'),
    dict(type='key', code=65, down=True),
    dict(type='move_abs', x=5, y=7),
])
def test_host_rejects_input_even_if_viewer_has_no_local_gate(service, event):
    setup_display(service[0])
    peer = scoped(service, pairing.Access())
    with peer.connect('adaptive-v3') as channel:
        channel.send(configuration('office'))
        assert 'input' not in channel.receive('ready')['capabilities']
        channel.receive('state')
        channel.send(event)
        wait_for(lambda: service[0].pc_viewer is None)
    assert not service[4]


def test_cannot_claim_controller_with_only_view_right(service):
    peer = scoped(service, pairing.Access())
    with peer.connect('adaptive-v3') as channel:
        channel.send(dict(configuration('office'), role='controller', display=False))
        with pytest.raises(PeerError):
            channel.receive('ready')
    assert not service[3] and not service[4]


def test_files_only_pair_can_transfer_but_no_screen_or_control(service):
    setup_display(service[0])
    peer = scoped(service, pairing.Access(view=False, files=True))
    sample = peer.data/'示例.bin'
    sample.write_bytes(bytes(range(250)) * 640)
    assert peer.upload(sample, lambda *_: None) == sample.name
    assert peer.download(sample.name, peer.data, lambda *_: None).read_bytes() == sample.read_bytes()
    for role in ('display', 'controller'):
        with peer.connect('adaptive-v3') as channel:
            channel.send(dict(configuration('office'), role=role, display=(role == 'display')))
            with pytest.raises(PeerError):
                channel.receive('ready')
    assert not service[3] and not service[4]


def test_controller_only_cannot_enable_capture(service):
    setup_display(service[0])
    service[0].readonly_display_factory = service[0].display_factory
    peer = scoped(service, pairing.Access(view=False, control=True))
    with peer.connect('adaptive-v3') as channel:
        channel.send(dict(configuration('office'), role='controller', display=False))
        assert 'input' in channel.receive('ready')['capabilities']
        assert not channel.receive('state')['display']
        channel.send(dict(type='text', text='模拟输入'))
        wait_for(lambda: service[4] and service[4][0].events)
        channel.send(dict(type='stop'))
    wait_for(lambda: not service[0]._collaborators)
    assert service[4][0].events == [dict(type='text', text='模拟输入')]
    with peer.connect('adaptive-v3') as channel:
        channel.send(configuration('office'))
        with pytest.raises(PeerError):
            channel.receive('ready')
    assert not service[3]


def test_limited_grant_is_closed_to_legacy_reader_and_removable(service):
    receiver = service[0]
    peer = approved(service, clipboard=True)
    raw = change(service, pairing.Access())
    assert raw.hex() not in pairing.read_map(receiver.pc_pairs.path)
    assert receiver.pc_pairs.require(raw) == pairing.Access()
    with pytest.raises(PermissionError):
        receiver.pc_pairs.require(raw, clipboard=True)
    with pytest.raises(PeerError):
        peer.listing()
    assert receiver.pc_pairs.devices()[raw.hex()]['files'] is False
    receiver.pc_pairs.remove(raw.hex())
    assert not receiver.pc_pairs.devices() and not pairing.read_map(receiver.pc_pairs.path)
    with pytest.raises(PermissionError):
        receiver.pc_pairs.update_access(raw.hex(), pairing.Access(files=True))


def test_manual_downgrade_terminates_existing_input_and_releases_keys(service):
    setup_display(service[0])
    peer = approved(service)
    desk = Desktop(peer)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, configuration('office'))
        try:
            desk.frames.get(timeout=4)
            desk.send(dict(type='key', code=65, down=True))
            wait_for(lambda: service[4] and service[4][0].events)
            change(service, pairing.Access())
            with pytest.raises(PeerError, match='撤销|权限'):
                task.result(4)
            wait_for(lambda: not service[0].pc_viewer)
            # Clipboard access is revoked before the input worker drains its
            # held keys. The display claim only clears after release_all().
            wait_for(lambda: service[0]._viewer is None)
            assert service[4][0].events[-1] == dict(type='key', code=65, down=False)
        finally:
            peer.cancel()


def test_malformed_grants_and_invalid_combinations_fail_closed(tmp_path):
    pairs = pairing.PcPairs(tmp_path)
    raw = bytes(32)
    for args in [dict(view=False),dict(files=1),dict(clipboard=True),
                 dict(view=True, control=True, clipboard=True, files=False)]:
        with pytest.raises(ValueError):
            pairing.Access(**args)
    for value in (None, {}, {'name':'fake','files':'false'}, {'name':'test','clipboard':'0'}):
        pairing.write_map(pairs.path, {raw.hex():value})
        with pytest.raises(PermissionError):
            pairs.require(raw)


def test_existing_pair_keeps_exact_original_access_until_local_edit(tmp_path):
    raw = bytes(32)
    pairs = pairing.PcPairs(tmp_path)
    pairing.write_map(pairs.path, {raw.hex():dict(name='old', clipboard=False)})
    assert pairs.require(raw) == pairing.Access(control=True, files=True)
    lease = pairs.lease(raw)
    pairing.PcPairs(tmp_path).update_access(raw.hex(), pairing.Access())
    with pytest.raises(PermissionError):
        lease.check()
    restricted = pairs.lease(raw)
    pairing.PcPairs(tmp_path).remove(raw.hex())
    with pytest.raises(PermissionError):
        restricted.check()
