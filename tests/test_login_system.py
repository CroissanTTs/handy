"""Sign-in health checks never connect to the console or change Windows in tests."""
from pathlib import Path
import socket
import struct

import pytest

from windows.login_system import (INSTALL, Installation, AccessFiles, provider_socket, provider_owner,
                                  lookup_installation, marker, accept_boot, required_files)


def install(tmp_path):
    base = tmp_path / 'LANRemote'
    (base/'credentials').mkdir(parents=True)
    for n in ('credentials/key.pem','credentials/cert.pem','paired-state.json','pc-authorized.json'):
        (base/n).write_text('synthetic')
    return Installation(base, 'a'*64, '1'*32, 'S-1-5-80-11-22-33-44-55', 5900, INSTALL)


def test_enrollment_is_bound_to_the_exact_service_and_has_no_default(tmp_path):
    cfg = install(tmp_path)
    assert not accept_boot(cfg)
    AccessFiles(lambda *_: None).enable(cfg)
    assert accept_boot(cfg)
    assert cfg.data.joinpath('credentials/key.pem').read_text() == 'synthetic'
    assert str(cfg.data) not in marker(cfg).read_text()
    other = cfg._replace(installation='2'*32)
    assert not accept_boot(other)
    assert not accept_boot(cfg._replace(pin='b'*64))
    for text in ('{}','', '{"enabled": true}', 'false', '{"enabled":1}', 'x'*4096):
        marker(cfg).write_text(text)
        assert not accept_boot(cfg)


def test_project_only_service_read_to_explicit_files(tmp_path):
    cfg = install(tmp_path)
    changes = []
    def edit(path, sid, enable):
        changes.append((path.relative_to(cfg.data).as_posix(),sid,enable))
    grants = AccessFiles(edit)
    (cfg.data/'pc-authorized.json').unlink()
    (cfg.data/'credentials/pc-client.key').write_text('never expose')
    grants.enable(cfg)
    assert {p for p,_,_ in changes} == {'credentials/key.pem','credentials/cert.pem','paired-state.json',marker(cfg).name}
    assert all(sid == cfg.service_sid and enable for name,sid,enable in changes)
    changes.clear()
    grants.refresh(cfg)
    assert not changes
    # The two pairing databases can be atomically replaced while the host is online.
    (cfg.data/'pc-authorized.json').write_text('synthetic')
    grants.refresh(cfg)
    assert changes == [('pc-authorized.json',cfg.service_sid,True)]
    changes.clear()
    grants.disable(cfg)
    assert not accept_boot(cfg)
    assert all(not enable for name,sid,enable in changes)
    assert {name for name,_,_ in changes} == set(required_files())


def test_no_more_trust_on_failed_acl_update(tmp_path):
    cfg = install(tmp_path)
    def failure(path, sid, enable):
        if path.name == 'key.pem' and enable:
            raise PermissionError()
    with pytest.raises(PermissionError):
        AccessFiles(failure).enable(cfg)
    assert not accept_boot(cfg)


def test_multiple_hardlinks_do_not_gain_access(tmp_path):
    cfg = install(tmp_path)
    (tmp_path/'other').hardlink_to(cfg.data/'credentials/key.pem')
    with pytest.raises(OSError):
        AccessFiles(lambda *_: None).enable(cfg)
    assert not marker(cfg).exists()


def test_registry_values_have_no_remote_or_arbitrary_paths():
    data = dict(Version=INSTALL, Source=r'C:\Users\guest\AppData\Local\LANRemote', Port=5900,
                Fingerprint='a'*64, Installation='a'*32, ServiceSid='S-1-5-80-11-22-33-44-55')
    assert lookup_installation(data).port == 5900
    for k,v in [('Source',r'\\host\share\LANRemote'),('Source',r'C:\a\..\LANRemote'),
                ('Port',338),('Source', r'E:\Unrelated'), ('Fingerprint','a'*8),
                ('Installation','no'),('ServiceSid','S-1-1-0'), ('Port',47993),('Version','')]:
        with pytest.raises(ValueError):
            lookup_installation(dict(data,**{k:v}))


class Sock:
    def __init__(self):
        self.closed = False
    def close(self):
        self.closed = True
    def getsockname(self):
        return '127.0.0.1', 44441
    def getpeername(self):
        return '127.0.0.1', 5900


def row(pid=101, *, l='127.0.0.1', r='127.0.0.1', port=5900, peer=44441, state=5):
    return struct.pack('<I4sI4sII', state,socket.inet_aton(l),socket.htons(port),
                       socket.inet_aton(r),socket.htons(peer),pid)


def test_provider_must_be_the_known_service_at_both_ends_of_handshake():
    assert provider_owner(row(), 44441, 5900, 101)
    for table in (row(pid=102), row(r='10.1.2.3'), row(peer=44442), row(port=5000), row(state=1),
                  row() + row(pid=1), row() + row(l='0.0.0.0',state=2)):
        assert not provider_owner(table,44441,5900,101)
    seen = []
    peer = Sock()

    def dial(addr, timeout):
        seen.append(addr)
        return peer

    assert provider_socket(5900, dial=dial, pid=lambda:101, table=lambda:row()) is peer
    assert seen == [('127.0.0.1',5900)]
    ids = iter([101,102])
    with pytest.raises(OSError):
        provider_socket(5900, dial=dial, pid=lambda:next(ids), table=lambda:row())
    assert peer.closed


def test_protected_provider_config_never_needs_new_registry_permissions(monkeypatch):
    from windows import login_system as system
    # Server installations can grant HKLM read only to Administrators and SYSTEM.
    # The UI may check the OS listener. The owner-only guard checks all settings.
    def restricted(*args):
        raise PermissionError()
    table = row(state=2)
    monkeypatch.setattr(system, '_values', restricted)
    monkeypatch.setattr(system, 'provider_pid', lambda:101)
    monkeypatch.setattr(system, '_tcp_rows', lambda:table)
    assert system.provider_port() == 5900
    for table in (b'', row(), row(pid=44,state=2), row(l='0.0.0.0',state=2),
                  row(state=2,port=47993), row(state=2) + row(state=2,port=5901),
                  row(state=2) + row(state=2,l='0.0.0.0'), row(state=2)+b'x'):
        with pytest.raises(OSError):
            system.provider_port()
    table = row(state=2)
    ids = iter([101,102])
    monkeypatch.setattr(system, 'provider_pid', lambda:next(ids))
    with pytest.raises(OSError):
        system.provider_port()


def test_mismatch_or_invalid_settings_still_blocks_known_loopback(monkeypatch):
    from windows import login_system as system
    monkeypatch.setattr(system, 'provider_pid', lambda:101)
    monkeypatch.setattr(system, '_tcp_rows', lambda:row(state=2))
    for values in (dict(system.REQUIRED,RfbPort=5901),
                   dict(system.REQUIRED,RfbPort=5900,AllowLoopback=0)):
        monkeypatch.setattr(system, '_values', lambda *args:values)
        with pytest.raises(OSError):
            system.provider_port()
