"""Local, per-pairing disk authorizations. Synthetic TLS and scratch storage only."""
import json
import os
import uuid

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from tests.test_office_server import b64, receive, send, service, until, identity
from tests.test_pc_permissions import scoped, change
from windows import file_grants, file_transfer, pc_client, pc_pairing, pc_share
from windows.host_runtime import HostRuntime
from windows.office_server import OfficeReceiver


def phone(service):
    _, connect, *_, data = service
    sock = connect()
    hello = until(sock, 'hello')
    key = serialization.load_der_private_key((data/'client.pk8').read_bytes(), None)
    proof = ('LRO1\n' + hello['host'] + '\n' + hello['nonce'] + '\nfiles-v2').encode('ascii')
    send(sock, dict(type='auth', cert=b64((data/'client.der').read_bytes()), codec='files-v2',
                    signature=b64(key.sign(proof, padding.PKCS1v15(), hashes.SHA256()))))
    assert receive(sock)[1]['type'] == 'files'
    return sock


def positions(service):
    with phone(service) as sock:
        send(sock, {'type':'roots'})
        result = {}
        while True:
            row = receive(sock)[1]
            if row['type']=='end':
                return result
            assert row['type']=='root'
            result[row['id']] = row['writable']


def change_phone(data, **kw):
    path = data/'paired-state.json'
    state = json.loads(path.read_text('utf8'))
    state['root']['named_devices'][0].update(**kw)
    path.write_text(json.dumps(state), encoding='utf8')


def full_host(service):
    server, *_, data = service
    host = HostRuntime(data/'dummy.exe', data)
    assert hasattr(host, 'file_grants'), 'Full host must own its permissions even while offline'
    server.file_grants = host.file_grants
    return server


def test_offline_host_owns_file_permissions_without_starting_server(tmp_path):
    host = HostRuntime(tmp_path/'dummy.exe', tmp_path)
    assert host.office is None
    assert hasattr(host, 'file_grants'), 'File access must also be manageable while stopped'
    assert not host.file_grants.entries()


@pytest.fixture
def session(service, monkeypatch):
    data = service[-1]
    change_phone(data, uuid=str(uuid.uuid4()))
    volume = data/'disposable volume'
    volume.mkdir()
    (volume/'demo.txt').write_text('fixture')
    monkeypatch.setattr(file_transfer, '_device_roots', lambda: {'V': (volume, True)})
    return full_host(service)


@pytest.mark.parametrize('write', [False, True])
def test_phone_direct_access_and_restart_without_requests(session, service, write):
    device, = file_grants.paired_devices(session)
    assert positions(service) == {'transfer': True}
    stale = session.file_grants.bind(device.cert, 'files-v2')
    file_grants.authorize_device(session, device, writable=write, seconds=None)
    with pytest.raises(PermissionError):
        stale.check()
    key, grant, deadline = session.file_grants.entries()[0]
    assert deadline is None and grant.writable is write
    assert positions(service) == {'transfer':write, 'V':write}
    captured = session.file_grants.bind(device.cert,'files-v2')
    session.stop()
    with pytest.raises(PermissionError):
        captured.check()
    full_host(service)
    session.start()
    assert positions(service) == {'transfer':write, 'V':write}
    assert session.file_grants.bind(device.cert,'files-v1').scope=='transfer'
    assert session.file_grants.bind(device.cert,'files-v1').writable is write
    assert not session.file_grants.revoke_if_current(key,grant)
    restored = session.file_grants.bind(device.cert,'files-v2')
    key, grant, _ = session.file_grants.entries()[0]
    assert session.file_grants.revoke_if_current(key,grant)
    with pytest.raises(PermissionError):
        restored.check()
    full_host(service)
    assert positions(service)=={'transfer':True}
    assert not service[3] and not service[4]


@pytest.mark.parametrize('payload', [
    {'type':'request_access','writable':True}, {'type':'request_access','writable':False},
    {'type':'request_access'}, {'type':'request_access','writable':1},
    {'type':'request_access','writable':'write'}, {'type':'request_access','writable':False,'scope':'device'},
    {'type':'request_access','writable':False,'root':'V'}, {'type':'request_access','writable':True,'seconds':30},
    {'type':'roots','writable':True}, {'type':'grant','scope':'device'}])
def test_remote_never_changes_permissions_or_displays_request(service, payload):
    receiver = service[0]
    assert not hasattr(receiver, 'file_requests'), 'There must be no remote prompt queue'
    with phone(service) as sock:
        send(sock,payload)
        assert receive(sock)[1] == {'type':'error','code':-7,'message':'invalid_request'}
    assert not receiver.file_grants.entries()
    assert not receiver.reviewing_files()


@pytest.mark.parametrize('action', ['removed','remade','disabled','ambiguous','renamed','no_uuid','new_host'])
def test_mobile_binding_cannot_follow_a_new_pair(session, service, action):
    device, = file_grants.paired_devices(session)
    file_grants.authorize_device(session,device,writable=True,seconds=None)
    held = session.file_grants.bind(device.cert, 'files-v2')
    path = session.data/'paired-state.json'
    if action == 'removed':
        path.unlink()
    elif action == 'disabled':
        change_phone(session.data,enabled=False)
    elif action == 'remade':
        change_phone(session.data,uuid=str(uuid.uuid4()))
    elif action == 'no_uuid':
        change_phone(session.data,uuid='')
    elif action == 'renamed':
        change_phone(session.data,name='new name')
    elif action == 'new_host':
        (session.data/'credentials/cert.pem').write_bytes(identity()[1].public_bytes(serialization.Encoding.PEM))
    else:
        state = json.loads(path.read_text('utf8'))
        state['root']['named_devices'] *= 2
        path.write_text(json.dumps(state),encoding='utf8')
    fresh = full_host(service)
    assert (fresh.file_grants.bind(device.cert,'files-v2').scope == 'device') == (action=='renamed')
    if action != 'renamed':
        assert not fresh.file_grants.entries()
        with pytest.raises((PermissionError, ValueError)):
            file_grants.authorize_device(fresh,device,writable=True,seconds=None)
        with pytest.raises(PermissionError):
            held.check(refresh=True)


@pytest.mark.parametrize('change_type', ['remove','revoke','same_key','disable_files','no_change'])
def test_reauth_is_not_regrant_even_with_same_public_key(service,session,change_type):
    ability = pc_pairing.Access(files=True)
    peer=scoped(service,ability)
    device, = [d for d in file_grants.paired_devices(session) if isinstance(d.cert,bytes)]
    file_grants.authorize_device(session,device,writable=False,seconds=None)
    assert {root.key for root in peer.roots()} == {'transfer', 'V'}
    other = pc_pairing.PcPairs(session.data)
    held = session.file_grants.bind(device.cert,'files-v2')
    if change_type=='remove':
        other.remove(device.cert.hex())
    if change_type=='revoke':
        other.revoke()
    if change_type=='disable_files':
        change(service,pc_pairing.Access())
        change(service,ability)
    elif change_type!='no_change':
        scoped(service,ability,again=peer)
    else:
        change(service,ability)
    if change_type!='no_change':
        with pytest.raises(PermissionError):
            held.check()
        with pytest.raises(PermissionError):
            file_grants.authorize_device(session,device,writable=True,seconds=None)
    fresh=full_host(service)
    if change_type=='no_change':
        assert fresh.file_grants.bind(device.cert,'files-v2').scope=='device'
        assert not fresh.file_grants.bind(device.cert,'files-v2').writable
    else:
        assert not fresh.file_grants.entries()
        assert peer.browse().location.root=='transfer'


def test_temporary_replaces_permanent_instead_of_reappearing_on_restart(session,service):
    device,=file_grants.paired_devices(session)
    file_grants.authorize_device(session,device,writable=True,seconds=None)
    file_grants.authorize_device(session,device,writable=False,seconds=900)
    assert positions(service)=={'V':False,'transfer':False}
    full_host(service)
    assert positions(service)=={'transfer':True}


def test_read_only_retained_after_restart_and_independent_of_other_peer(session,service):
    peer=scoped(service,pc_pairing.Access(files=True))
    mobile, pc=sorted(file_grants.paired_devices(session),key=lambda d:isinstance(d.cert,bytes))
    file_grants.authorize_device(session,mobile,writable=True,seconds=None)
    file_grants.authorize_device(session,pc,writable=False,seconds=None)
    new=full_host(service)
    assert len(new.file_grants.entries())==2
    assert positions(service)=={'transfer':True,'V':True}
    assert not peer.browse(pc_client.Location('V',())).writable
    source=peer.data/'a.txt'
    source.write_text('fixture')
    with pytest.raises(pc_client.PeerError):
        peer.upload(source,lambda *_:None,location=pc_client.Location('V',()))
    new.file_grants.revoke(mobile.cert)
    assert positions(service)=={'transfer':True}
    assert len(full_host(service).file_grants.entries())==1
    new.file_grants.revoke()
    assert not full_host(service).file_grants.entries()


def test_private_or_temporary_receivers_never_load_or_remove_persistent_grants(session,service):
    scoped(service,pc_pairing.Access(files=True))
    pc,=[d for d in file_grants.paired_devices(session) if isinstance(d.cert,bytes)]
    file_grants.authorize_device(session,pc,writable=True,seconds=None)
    for target in (OfficeReceiver(session.data),pc_share.OneSessionReceiver(
            session.data,'127.0.0.1','127.0.0.1',selected=pc.cert.hex(),
            scope=pc_pairing.Access(files=True),file_scope='transfer')):
        assert target.file_grants.bind(pc.cert,'files-v2').scope=='transfer'
        target.stop()
    assert full_host(service).file_grants.bind(pc.cert,'files-v2').scope=='device'


def test_save_errors_never_open_disks_and_failed_revoke_remains_visible(service,session,monkeypatch):
    phone,=file_grants.paired_devices(session)
    def broken(*args,**kwargs):
        raise OSError('simulated write denied')
    with monkeypatch.context() as m:
        m.setattr(os,'replace',broken)
        with pytest.raises(OSError):
            file_grants.authorize_device(session,phone,writable=True,seconds=None)
        assert not session.file_grants.entries()
    file_grants.authorize_device(session,phone,writable=False,seconds=None)
    ticket=session.file_grants.bind(phone.cert,'files-v2')
    with monkeypatch.context() as m:
        m.setattr(os,'replace',broken)
        with pytest.raises(OSError):
            session.file_grants.revoke()
        with pytest.raises(PermissionError):
            ticket.check()
        assert session.file_grants.pending_revoke()
        assert session.file_grants.bind(phone.cert,'files-v2').scope=='transfer'
    session.file_grants.revoke()
    assert not session.file_grants.pending_revoke()
    assert not full_host(service).file_grants.entries()


def test_stopped_host_restores_local_permissions_only_in_full_receiver(service,session,monkeypatch):
    from windows import office_server
    dev,=file_grants.paired_devices(session)
    file_grants.authorize_device(session,dev,writable=True,seconds=None)
    host=HostRuntime(session.data/'dummy.exe',session.data)
    assert host.file_grants.bind(dev.cert,'files-v2').scope=='device'
    monkeypatch.setattr(office_server.OfficeReceiver,'start',lambda self:None)
    host._start_office()
    assert host.office.file_grants is host.file_grants
    assert not host.office.reviewing_files()
    host.file_grants.reviewing.set()
    assert host.office.reviewing_files()
    host.file_grants.reviewing.clear()
    host.office.stop()
    host.file_grants.revoke()
    assert positions(service)=={'transfer': True}


def test_policy_recheck_reads_each_pairing_snapshot_once_and_only_when_needed(session, service, monkeypatch):
    from collections import Counter
    from pathlib import Path
    device, = file_grants.paired_devices(session)
    file_grants.authorize_device(session, device, writable=False, seconds=None)
    path = session.data / 'paired-state.json'
    state = json.loads(path.read_text('utf8'))
    entries = state['root']['named_devices']
    for _ in range(3):
        entries.append(dict(name='other', uuid=str(uuid.uuid4()), enabled=True,
                            cert=identity()[1].public_bytes(serialization.Encoding.PEM).decode('ascii')))
    path.write_text(json.dumps(state), encoding='utf8')
    opened = Counter()
    original = Path.open
    def counted(p, *args, **kwargs):
        if p in (path, session.pc_pairs.path, session.data / 'credentials/cert.pem'):
            opened[p.name] += 1
        return original(p, *args, **kwargs)
    monkeypatch.setattr(Path, 'open', counted)
    assert len(file_grants.paired_devices(session)) == 4
    assert opened['paired-state.json'] == opened['cert.pem'] == 1
    opened.clear()
    held = session.file_grants.bind(device.cert, 'files-v2')
    assert held.scope == 'device' and not held.writable
    assert opened == {'paired-state.json': 1, 'cert.pem': 1}
    held.check(refresh=True)
    assert opened == {'paired-state.json': 2, 'cert.pem': 2}
    assert 'pc-authorized.json' not in opened
    entries.append(dict(entries[0], enabled=False))
    path.write_text(json.dumps(state), encoding='utf8')
    with pytest.raises(PermissionError):
        held.check(refresh=True)
    assert all(d.cert != device.cert for d in file_grants.paired_devices(session))


@pytest.mark.parametrize('kind', ['remove', 'revoke', 'disable'])
def test_bad_policy_cannot_prevent_pc_revocation(session, service, kind):
    peer = scoped(service, pc_pairing.Access(files=True))
    device, = [dev for dev in file_grants.paired_devices(session) if isinstance(dev.cert, bytes)]
    file_grants.authorize_device(session, device, writable=True, seconds=None)
    path = session.data / 'file-access.json'
    path.write_bytes(b'{"version":1,')
    assert session.file_grants.entries() == [] and session.file_grants.unavailable
    if kind == 'remove':
        session.pc_pairs.remove(device.cert.hex())
    elif kind == 'revoke':
        session.pc_pairs.revoke()
    else:
        session.pc_pairs.update_access(device.cert.hex(), pc_pairing.Access())
    with pytest.raises(pc_client.PeerError):
        peer.roots()
    assert session.file_grants.bind(device.cert, 'files-v2').scope == 'transfer'
    assert path.read_bytes() == b'{"version":1,'
    session.file_grants.revoke()
    assert session.file_grants.entries() == [] and not session.file_grants.unavailable


def test_host_can_enable_the_file_channel_locally_for_a_display_only_pair(session, service):
    peer = scoped(service, pc_pairing.Access())
    assert not [d for d in file_grants.paired_devices(session) if isinstance(d.cert, bytes)]
    disabled, = [d for d in file_grants.paired_devices(session, include_disabled=True)
                 if isinstance(d.cert, bytes)]
    assert not disabled.files
    with pytest.raises(pc_client.PeerError):
        peer.roots()
    for seconds in (None, 900):
        with pytest.raises(PermissionError):
            file_grants.authorize_device(session, disabled, writable=True, seconds=seconds)
    file_grants.enable_file_channel(session, disabled)
    assert session.pc_pairs.require(disabled.cert) == pc_pairing.Access(files=True)
    assert {root.key for root in peer.roots()} == {'transfer'}
    with pytest.raises(PermissionError):
        file_grants.enable_file_channel(session, disabled)
    enabled, = [d for d in file_grants.paired_devices(session) if isinstance(d.cert, bytes)]
    assert enabled.files
    file_grants.authorize_device(session, enabled, writable=False, seconds=None)
    assert {root.key for root in peer.roots()} == {'transfer', 'V'}
    assert not peer.browse(pc_client.Location('V', ())).writable
    change(service, pc_pairing.Access())
    assert not full_host(service).file_grants.entries()
    with pytest.raises(PermissionError):
        file_grants.enable_file_channel(session, disabled)
    assert not session.pc_pairs.require(disabled.cert).files


def test_timed_permission_does_not_migrate_to_repaired_phone(session, service):
    device, = file_grants.paired_devices(session)
    file_grants.authorize_device(session, device, writable=True, seconds=900)
    original = session.file_grants.bind(device.cert, 'files-v2')
    assert original.scope == 'device'
    change_phone(session.data, uuid=str(uuid.uuid4()))
    assert positions(service) == {'transfer': True}
    with pytest.raises(PermissionError):
        original.check(refresh=True)
    with pytest.raises(PermissionError):
        file_grants.authorize_device(session, device, writable=True, seconds=900)


def test_local_file_review_drops_remote_input_and_releases_held_key(session, service, monkeypatch):
    import threading
    from tests.test_office_session_v2 import setup_display
    from tests.test_pc_remote import wait_for
    from windows.pc_desktop import configuration
    setup_display(session)
    session.readonly_display_factory = session.display_factory
    peer = scoped(service, pc_pairing.Access(view=False, control=True))
    ready = threading.Event()
    read = session._read

    async def observed(reader):
        value = await read(reader)
        if value.get('type') == 'pong':
            ready.set()
        return value

    monkeypatch.setattr(session, '_read', observed)
    with peer.connect('adaptive-v3') as channel:
        channel.send(dict(configuration('office'), role='controller', display=False))
        channel.receive('ready')
        channel.receive('state')
        channel.send(dict(type='key', code=65, down=True))
        wait_for(lambda: service[4] and service[4][0].events)
        events = service[4][0].events
        session.begin_file_review()
        try:
            wait_for(lambda: events[-1] == dict(type='key', code=65, down=False))
            channel.send(dict(type='text', text='ignored'))
            channel.send(dict(type='pong'))
            assert ready.wait(3)
            assert len(events) == 2
        finally:
            session.file_grants.reviewing.clear()
        channel.send(dict(type='text', text='resumed'))
        wait_for(lambda: len(events) >= 3)
        assert events[2:] == [dict(type='text', text='resumed')]
        channel.send(dict(type='stop'))


def test_store_has_no_device_names_or_public_keys_and_rejects_unknown_modes(session,service):
    dev, = file_grants.paired_devices(session)
    file_grants.authorize_device(session,dev,writable=False,seconds=None)
    path = session.data/'file-access.json'
    saved=path.read_text(encoding='utf8')
    assert dev.name not in saved and 'CERTIFICATE' not in saved and 'client.pk8' not in saved
    path.write_text(saved.replace('"read"','"write-all"'),encoding='utf8')
    assert not full_host(service).file_grants.entries()
    assert positions(service)=={'transfer':True}
    session.file_grants.revoke()
    assert not full_host(service).file_grants.entries()
