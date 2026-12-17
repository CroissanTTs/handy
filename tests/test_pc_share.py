"""View-only entry point on the production receiver with synthetic local drivers."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import socket

import pytest

from tests.test_office_server import service
from tests.test_office_session_v2 import setup_display
from tests.test_pc_remote import approved, wait_for
from windows.pc_client import Peer, PeerError
from windows.pc_desktop import Desktop, configuration
from windows.pc_share import ViewReceiver, OneSessionReceiver
from windows.pc_pairing import Access, PcPairs
from tests.test_pc_permissions import scoped
from windows.pc_share_rule import SCRIPT, verified


@pytest.mark.parametrize('existing', [False, True])
def test_view_ceiling_for_new_and_existing_grants(service,existing):
    prev, _, _, captures, inputs, _, folder = service
    if existing:
        approved(service, clipboard=True)
    prev.stop()
    view = ViewReceiver(folder, prev.host, prev.host, port=0,
                        capture_factory=prev.capture_factory, input_factory=prev.input_factory)
    displays = setup_display(view)
    view.start()
    try:
        if existing:
            peer = Peer(folder/'client', view.host, view.port)
        else:
            peer = approved((view,*service[1:]), clipboard=True)
        item, = view.pc_pairs.devices().values()
        assert item['view'] and item['control'] is existing
        assert item['files'] is existing and item['clipboard'] is existing
        desk = Desktop(peer, ack_on_paint=True)
        other = Peer(peer.data, peer.address, peer.port)
        with ThreadPoolExecutor(1) as pool:
            job = pool.submit(desk.run, configuration('office',adapt=True))
            try:
                seq, image, cursor = desk.frames.get(timeout=5)
                assert image.size == (80,80) and desk.presented(seq)
                wait_for(lambda: view.counts['shown'] == 1)
                assert not any(desk.receiver.supports(key) for key in
                               ('input','files-v1','clipboard-v1','display-mode','viewport'))
                assert not any(c[2] for c in displays[0].calls)
                for name in ('files-v1','clipboard-v1'):
                    with pytest.raises(PeerError):
                        other.connect(name)
                assert not job.done() and captures and not inputs
            finally:
                peer.cancel()
        wait_for(lambda: view.done)
    finally:
        view.stop()


def test_fixed_rule_script():
    data=(Path(__file__).resolve().parents[1]/'scripts'/SCRIPT).read_bytes()
    assert verified(data) and not verified(data+b'!')
    assert data.index(b"if ($Mode -eq 'Request')") < data.index(b'Get-NetTCPConnection')
    assert data.index(b'-State Bound -OwningProcess $TestProcessId') < data.index(b'New-NetFirewallRule')
    assert b'-State Bound,Listen -OwningProcess $TestProcessId' in data
    for word in [b'Handy.exe', b"$proc.ProcessName -ne 'Handy'", b'-InterfaceAlias Tailscale', b'-Profile Private',
                 b'-Program $proc.Path', b'-RemoteAddress $PeerIP', b'-LocalPort 47993',
                 b'Remove-NetFirewallRule', b'$deadline.Elapsed.TotalSeconds -lt $DurationSeconds',
                 b'[ValidateRange(60,86400)]', b"'-DurationSeconds',$DurationSeconds", b'$deadline.Restart()']:
        assert word in data


def test_prepare_holds_endpoint_without_listening_then_uses_same_socket(service):
    receiver = service[0]
    receiver.stop()
    receiver.reserve_endpoint()
    sock, context = receiver._reservation
    try:
        assert sock.getsockname()[1] == receiver.port and receiver._thread is None
        assert not sock.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN)
        with pytest.raises(RuntimeError):
            receiver.reserve_endpoint()
        receiver.start()
        assert receiver._listener is sock and receiver._context is context
        assert sock.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN)
        assert receiver._reservation is None
    finally:
        receiver.stop()
    receiver.reserve_endpoint()
    saved = receiver._reservation[0]
    receiver.stop()
    assert saved.fileno()==-1 and receiver._reservation is None


@pytest.mark.parametrize('control,files', [(True,False), (False,True), (True,True)])
def test_one_session_grant_is_bound_to_one_signed_peer_and_does_not_persist(service, control, files):
    prev, _, _, _, inputs, _, folder = service
    first = scoped(service, Access())
    selected, = prev.pc_pairs.devices()
    second = scoped(service, Access(control=True, files=True, clipboard=True),
                    again=Peer(folder/'other', prev.host, prev.port))
    original = prev.pc_pairs.path.read_bytes()
    prev.stop()
    view = OneSessionReceiver(folder, prev.host, prev.host, selected=selected,
                              scope=Access(control=control, files=files), port=0,
                              capture_factory=prev.capture_factory, input_factory=prev.input_factory)
    displays = setup_display(view)
    view.start()
    try:
        def client(which=first):
            return Peer(which.data, view.host, view.port)

        for wrong in (client(second), client()):
            with pytest.raises(PeerError):
                wrong.connect('clipboard-v1')
        with pytest.raises(PeerError):
            client(second).listing()
        with client(second).connect('adaptive-v3') as other:
            other.send(configuration('office'))
            with pytest.raises(PeerError):
                other.receive('ready')
        desk = Desktop(client(), ack_on_paint=True)
        with ThreadPoolExecutor(1) as pool:
            job = pool.submit(desk.run, configuration('office', adapt=True))
            try:
                sequence, _, _ = desk.frames.get(timeout=5)
                assert desk.presented(sequence)
                assert desk.receiver.supports('input') is control
                assert desk.receiver.supports('files-v1') is files
                assert not any(desk.receiver.supports(name) for name in
                               ('display-mode','viewport','clipboard-v1'))
                assert not any(call[-1] for call in displays[0].calls)
                desk.send(dict(type='key', code=65, down=True))
                if control:
                    wait_for(lambda: inputs and inputs[0].events)
                if files:
                    sample = first.data/'汉字.txt'
                    sample.write_bytes(b'abc'*50000)
                    assert client().upload(sample, lambda *_:None) == sample.name
                    dest = client().download(sample.name, first.data, lambda *_:None)
                    assert dest != sample and dest.read_bytes() == sample.read_bytes()
                else:
                    with pytest.raises(PeerError):
                        client().listing()
                assert not job.done()
                view.stop()
                if control:
                    wait_for(lambda: inputs[0].events[-1].get('down') is False)
                else:
                    assert not inputs
            finally:
                desk.peer.cancel()
        assert prev.pc_pairs.path.read_bytes() == original
        assert prev.pc_pairs.require(bytes.fromhex(selected)) == Access()
        with pytest.raises(PermissionError):
            view.pc_pairs.lease(bytes.fromhex(selected))
    finally:
        view.stop()


def test_no_repair_or_grant_reuse_after_revocation(service):
    first, *_, folder = service
    scoped(service, Access())
    key, = first.pc_pairs.devices()
    view = OneSessionReceiver(folder, first.host, first.host, selected=key,
                              scope=Access(control=True), port=0)
    assert not view.allows(dict(type='pc_auth', codec='pair'))
    PcPairs(folder).remove(key)
    with pytest.raises(PermissionError):
        view.pc_pairs.lease(bytes.fromhex(key))
    with pytest.raises(PermissionError):
        OneSessionReceiver(folder, first.host, first.host, selected=key, scope=Access(control=True))
    with pytest.raises(ValueError):
        OneSessionReceiver(folder, first.host, first.host, selected=key,
                           scope=Access(control=True,files=True,clipboard=True))
