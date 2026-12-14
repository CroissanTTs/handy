"""Ephemeral certificates, synthetic volumes, no desktop or real drive access."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.test_office_server import service, until
from tests.test_pc_permissions import scoped, change
from windows import file_grants as grants, file_transfer, pc_client, pc_pairing
from windows.pc_client import PeerError


def test_grant_list_selection_is_bound_to_one_issuance_even_with_identical_text():
    clock = [100.]
    book = grants.FileGrants(lambda: clock[0])
    first, second = bytes(32), bytes([1])*32
    leases = {key: SimpleNamespace(public=key, check=lambda **kwargs: None) for key in (first, second)}

    def allow(cert, target=book):
        target.allow(cert, writable=False, seconds=900, lease=leases[cert], label='同名设备')

    allow(first)
    allow(second)
    (a, original, _), (b, other, _) = book.entries()
    assert book.summary() == [('同名设备', False, 900)]*2
    assert not book.revoke_if_current(b, original)
    allow(first)
    replacement = book.current(a)
    assert replacement == original and replacement is not original
    assert not book.revoke_if_current(a, original)
    assert book.current(a) is replacement
    second_ticket = book.bind(second, 'files-v2')
    clock[0] += 42
    assert book.entries()[1][1] is other and book.entries()[1][2] == 858
    assert book.revoke_if_current(b, other)
    with pytest.raises(PermissionError):
        second_ticket.check()
    assert book.current(a) is replacement
    assert not book.revoke_if_current(b, other)
    restarted = grants.FileGrants(lambda: clock[0])
    allow(first, restarted)
    assert not restarted.revoke_if_current(a, replacement)
    assert restarted.bind(first, 'files-v2').scope == 'device'


@pytest.mark.parametrize('reason', ['expired', 'lease', 'cleared'])
def test_grant_list_stale_selection_never_targets_the_next_row(reason):
    clock = [10.]
    book = grants.FileGrants(lambda: clock[0])
    first, second = bytes(32), bytes([1])*32
    revoked = False

    def check(**kwargs):
        if revoked:
            raise PermissionError()

    book.allow(first, writable=True, seconds=5, lease=SimpleNamespace(public=first, check=check))
    key, old, _ = book.entries()[0]
    if reason == 'expired':
        clock[0] += 5
    elif reason == 'lease':
        revoked = True
    else:
        book.revoke()
    book.allow(second, writable=False, seconds=60, lease=SimpleNamespace(public=second, check=lambda **kw: None))
    assert not book.revoke_if_current(key, old)
    assert not book.revoke_if_current(key, None)
    assert book.summary() == [('', False, 60)]
    assert book.bind(second, 'files-v2').scope == 'device'


@pytest.fixture
def browser(service, monkeypatch):
    receiver, *_, data = service
    device = data/'fake_volume'
    (device/'项目'/'资料').mkdir(parents=True)
    (device/'项目'/'资料'/'测试.txt').write_bytes(b'example')
    monkeypatch.setattr(file_transfer, '_device_roots', lambda: {'V': (device, True)})
    peer = scoped(service, pc_pairing.Access(view=False, files=True))
    phone, pc = sorted(grants.paired_devices(receiver), key=lambda item: isinstance(item.cert, bytes))
    return receiver, peer, phone, pc, device


def test_default_has_no_volumes_browse_with_exact_peer_and_revoke(browser):
    receiver, peer, phone, pc, _ = browser
    first = peer.browse()
    assert first.location.root == 'transfer' and first.location.path == ()
    assert [x.key for x in first.roots] == ['transfer']
    grants.authorize_device(receiver, phone, writable=True)
    assert [x.key for x in peer.roots()] == ['transfer']
    grants.authorize_device(receiver, pc, writable=False)
    page = peer.browse(pc_client.Location('V', ('项目',)), refresh=True)
    assert not page.writable and page.rows == [('资料', None)] and not page.more
    with pytest.raises(PeerError):
        source = peer.data/'不应写入.txt'
        source.write_bytes(b'test')
        peer.upload(source, lambda *_: None, location=page.location)
    contents = peer.browse(page.location.child('资料'))
    assert contents.rows == [('测试.txt', 7)]
    saved = peer.download('测试.txt', peer.data, lambda *_:None, location=contents.location)
    assert Path(saved).read_bytes() == b'example'
    receiver.file_grants.revoke(pc.cert)
    with pytest.raises(PeerError):
        peer.browse(contents.location)
    assert peer.browse().location.root == 'transfer'
    assert len(receiver.file_grants.summary()) == 1
    assert receiver.file_grants.bind(phone.cert,'files-v1').scope == 'transfer'
    assert receiver.file_grants.bind(phone.cert,'files-v2').scope == 'device'


def test_write_upload_placement_no_overwrite_and_refresh(browser, service):
    receiver, peer, _, pc, root = browser
    grants.authorize_device(receiver, pc, writable=True)
    current = pc_client.Location('V', ('项目','资料'))
    assert current.parent().path == ('项目',)
    source = peer.data/'测试.txt'
    source.write_bytes(b'not original')
    assert peer.upload(source, lambda *_:None, location=current) == '测试 (1).txt'
    assert (root/'项目'/'资料'/'测试 (1).txt').read_bytes() == b'not original'
    assert (root/'项目'/'资料'/'测试.txt').read_bytes() == b'example'
    assert peer.listing() == ([],False)
    assert len(peer.browse(current).rows) == 2
    change(service, pc_pairing.Access(files=False))
    assert receiver.file_grants.summary() == []
    with pytest.raises(pc_client.AuthorizationRequired):
        peer.browse()


def test_expiry_and_reissue_invalidates_active_ticket_and_request(browser):
    receiver, peer, _, pc, _ = browser
    now = [100.]
    receiver.file_grants = grants.FileGrants(lambda:now[0])
    grants.authorize_device(receiver, pc, writable=True, seconds=1)
    with peer.connect('files-v2') as ch:
        ticket = receiver.file_grants.bind(pc.cert, 'files-v2')
        now[0] += 2
        with pytest.raises(PermissionError):
            ticket.check()
        grants.authorize_device(receiver, pc, writable=True)
        with pytest.raises(PermissionError):
            ticket.check()
        ch.send({'type':'list', 'root':'V', 'path':[], 'offset':0})
        with pytest.raises(PeerError):
            ch.receive('dir','file','end')
    receiver.stop()
    assert not receiver.file_grants.summary()


def test_revocation_controls_legacy_path_and_unsigned_upgrade(browser, service):
    receiver, peer, _, pc, _ = browser
    grants.authorize_device(receiver, pc, writable=False)
    assert peer.listing() == ([],False)
    path = peer.data/'test.txt'
    path.write_bytes(b'blocked')
    with pytest.raises(PeerError):
        peer.upload(path, lambda *_: None)
    with service[1]() as sock:
        service[2](sock, {'codec':'files-v2'})
        assert until(sock,'error')['code'] == -2
    with peer.connect('files-v1') as ch:
        ch.send(dict(type='list', offset=0, root='V', path=[]))
        with pytest.raises(PeerError):
            ch.receive('end','dir','file')


@pytest.mark.parametrize('value', [('..',()),('bad root',()),('v',('..',)),('v',('test/',)),
                                   ('v',('a',)*65),('v',('x'*200,)*50)])
def test_reject_bad_location_before_connect(value):
    with pytest.raises(PeerError):
        pc_client.Location(*value)


def test_fallback_strictly_limited_to_legacy_denial_at_probe(browser,monkeypatch):
    _, peer, _, _, _ = browser
    old = peer.connect
    attempts = []
    def legacy(codec, *args, **kwargs):
        attempts.append(codec)
        if codec == 'files-v2':
            pc_client.Channel.decode(b'J'+json.dumps({'type':'error','code':-2,'message':'Invalid PC identity'}).encode())
        return old(codec,*args,**kwargs)
    monkeypatch.setattr(peer, 'connect', legacy)
    assert peer.browse().location is None
    assert attempts == ['files-v2','files-v1']
    attempts.clear()
    with pytest.raises(PeerError):
        peer.browse(pc_client.Location('V'))
    assert attempts == ['files-v2']
    attempts.clear()
    def deny(codec):
        attempts.append(codec)
        raise pc_client.AuthorizationRequired('denied')
    monkeypatch.setattr(peer, 'connect', deny)
    with pytest.raises(pc_client.AuthorizationRequired):
        peer.browse()
    assert attempts == ['files-v2']


def test_mac_volume_without_transfer_folder_is_a_valid_device(browser, monkeypatch):
    receiver, peer, _, pc, root = browser
    grants.authorize_device(receiver, pc, writable=True)
    sent = []
    old = peer.connect

    class RootChannel:
        file_scope = 'device'
        file_write = True

        def __init__(self):
            self.rows = iter([*announced, {'type':'end', 'more':False}])

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def send(self, request):
            sent.append(request)

        def receive(self, *_):
            return next(self.rows)

    announced = [{'type':'root', 'id':'V', 'name':'本机卷', 'writable':True}]
    def connect(codec):
        if not sent:
            return RootChannel()
        return old(codec)
    monkeypatch.setattr(peer, 'connect', connect)
    page = peer.browse()
    assert page.location == pc_client.Location('V')
    assert page.rows == [('项目', None)]
    sent.clear()
    with pytest.raises(PeerError):
        peer.browse(pc_client.Location('transfer'), refresh=True)
    sent.clear()
    announced.append({'type':'root','id':'transfer','name':'传输目录','writable':True})
    assert peer.browse().location.root == 'transfer'
    sent.clear()
    announced.clear()
    with pytest.raises(PeerError):
        peer.browse()
    sent.clear()
    announced.append({'type':'root', 'id':'V', 'name':'本机卷', 'writable':True})
    RootChannel.file_scope = 'transfer'
    with pytest.raises(PeerError):
        peer.browse()
