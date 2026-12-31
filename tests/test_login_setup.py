"""All setup tests use disposable data. No user credential, service, UAC or restart."""
from hashlib import sha256
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from windows import login_setup as setup
from windows import login_system as system
from windows.network_access import NetworkAccess, NetworkError
from windows.login_item import LoginItem


class Startup(LoginItem):
    def __init__(self):
        self.state = self.OFF
        self.saved = []

    def snapshot(self):
        return self.state, None

    def update(self, snapshot, enable):
        if snapshot != self.snapshot() or self.state == self.UNAVAILABLE:
            return False
        self.saved.append(enable)
        self.state = self.REGISTERED if enable else self.OFF
        return True


@pytest.fixture
def home(tmp_path, monkeypatch):
    data = tmp_path/'LANRemote'
    (data/'credentials').mkdir(parents=True)
    for name in system.required_files():
        (data/name).write_text('test')
    cfg = system.Installation(data, 'a'*64, '0'*32, 'S-1-5-80-21-22-23-24-25', 5900, system.INSTALL)
    current = SimpleNamespace(cfg=cfg, pin=cfg.pin, port=cfg.port, guard=4, provider=271, entries=[])
    monkeypatch.setattr(system,'installed',lambda: current.cfg)
    monkeypatch.setattr(system,'provider_port',lambda: current.port)
    monkeypatch.setattr(system,'provider_pid',lambda: current.provider)
    current.attested = True
    monkeypatch.setattr(system,'guard_event',lambda cfg, kind: cfg == current.cfg and kind == 'ready'
                        and current.attested)
    monkeypatch.setattr(system,'service_state',lambda name: {'CurrentState':current.guard})
    monkeypatch.setattr(setup,'fingerprint',lambda data: current.pin)
    current.files = system.AccessFiles(lambda *args: current.entries.append(args))
    current.network = NetworkAccess(data, command=lambda action: pytest.fail(action))
    current.login = Startup()
    current.owner = setup.Enrollment(data,current.network,current.login,files=current.files)
    current.data = data
    return current


def test_only_explicit_activation_changes_startup_and_enrollment(home):
    e = home.owner
    assert not e.active()
    assert not e.refresh()
    assert not home.entries and not home.login.saved
    home.network.set_auto_receive(False)
    e.enable(home.login.snapshot())
    assert home.network.auto_receive() and e.active() and e.refresh()
    assert home.login.saved == [True]
    assert len(home.entries) == 5
    e.disable()
    assert not e.active() and not system.accept_boot(home.cfg)
    assert home.login.saved == [True]
    assert [v for _,_,v in home.entries[-4:]] == [False]*4


def test_status_only_owner_must_have_confirmation_from_guard(home):
    e = home.owner
    home.attested = False
    with pytest.raises(setup.SetupError):
        e.enable(home.login.snapshot())
    assert not home.entries and not home.login.saved
    home.attested = True
    e.enable(home.login.snapshot())
    assert e.active()
    home.attested = False
    assert not e.active()
    with pytest.raises(setup.SetupError):
        e.refresh()


@pytest.mark.parametrize('change', ['record','version','data','pin','port','guard','provider','pause','login','race'])
def test_invalid_dependencies_cannot_turn_on_access(home,change):
    previous = home.login.snapshot()
    if change == 'record':
        home.cfg = None
    if change == 'version':
        home.cfg = home.cfg._replace(version='0.11.0-rc.3')
    if change == 'data':
        home.cfg = home.cfg._replace(data=home.data.parent/'other')
    if change == 'pin':
        home.pin = 'b'*64
    if change == 'port':
        home.port += 1
    if change == 'guard':
        home.guard = 1
    if change == 'provider':
        home.provider = 0
    if change == 'pause':
        home.network.pause()
    if change == 'login':
        home.login.state = home.login.UNAVAILABLE
        previous = home.login.snapshot()
    if change == 'race':
        home.login.state = home.login.OTHER_BUILD
    with pytest.raises(setup.SetupError):
        home.owner.enable(previous)
    assert not (home.data/system.MARK).exists()
    assert not home.entries and not home.login.saved
    assert not home.owner.active()


def test_failed_startup_does_not_leave_access_enabled(home):
    home.network.set_auto_receive(False)
    home.login.update = lambda *args: False
    with pytest.raises(setup.SetupError,match='登录启动项'):
        home.owner.enable(home.login.snapshot())
    assert not home.owner.active()
    assert not system.accept_boot(home.cfg)
    assert not home.network.auto_receive()


@pytest.mark.parametrize('step,reason',[('files','NTFS'),('auto','自动接收')])
def test_activation_failure_shows_only_the_failed_step(home,monkeypatch,step,reason):
    def fail(*args):
        raise PermissionError('private user data')
    if step=='files':
        monkeypatch.setattr(home.files,'enable',fail)
    else:
        home.network.set_auto_receive(False)
        update=home.network.set_auto_receive
        monkeypatch.setattr(home.network,'set_auto_receive',lambda enable:fail() if enable else update(False))
    with pytest.raises(setup.SetupError,match=reason) as error:
        home.owner.enable(home.login.snapshot())
    assert 'private' not in str(error.value)
    assert not home.login.saved and not system.accept_boot(home.cfg)


@pytest.mark.parametrize('action',['manual','stop','remove'])
def test_explicit_stop_or_startup_change_removes_consent(home,action):
    e = home.owner
    e.enable(home.login.snapshot())
    if action == 'manual':
        home.network.set_auto_receive(False)
    if action == 'stop':
        home.network.pause()
    if action == 'remove':
        home.login.update(home.login.snapshot(),False)
    assert not e.active()
    assert not e.refresh()
    assert not (home.data/system.MARK).exists()


def test_no_runtime_activation_from_old_install(home):
    e = home.owner
    e.enable(home.login.snapshot())
    home.cfg = home.cfg._replace(installation='1'*32)
    assert not e.active()
    assert not e.refresh()
    home.cfg = home.cfg._replace(data=home.data.parent/'other')
    e.disable()
    assert not (home.data/system.MARK).exists()


def test_restart_readiness_keeps_checking_provider_and_identity(home):
    e = home.owner
    e.enable(home.login.snapshot())
    home.guard = 1
    assert not e.active()
    home.guard = 4
    assert e.active()
    home.pin = 'b'*64
    assert not e.active()
    home.pin = home.cfg.pin
    home.provider = 0
    assert not e.active()


def test_local_confirmation_helper_is_pinned_and_uses_only_fixed_arguments(tmp_path,monkeypatch):
    folder = tmp_path/'_internal'/'SignIn'
    (folder/'HandySignIn').mkdir(parents=True)
    program = folder/'HandySession.exe'
    program.write_bytes(b'fake')
    expected = sha256(b'fake').hexdigest()
    with setup.verified_setup(tmp_path, expected) as candidate:
        assert candidate == program
    for filename in ['HandySession.exe.config','evil.dll']:
        (folder/filename).write_bytes(b'bogus')
        with pytest.raises(NetworkError):
            with setup.verified_setup(tmp_path, expected):
                pytest.fail()
        (folder/filename).unlink()
    program.write_bytes(b'fake1')
    with pytest.raises(NetworkError):
        with setup.verified_setup(tmp_path, expected):
            pytest.fail()
    user = 'S-1-5-21-123-456-789-1000'
    pin = 'b'*64
    assert setup.fixed_arguments('install',user,pin) == '--install '+user+' '+pin
    assert setup.fixed_arguments('uninstall',user,pin).startswith('--uninstall ')
    for action,sid,p in (('install /q',user,pin),('start',user,pin),('install',user+' ',pin),
                         ('install',user,'a'*63),('install',user,pin+'\n')):
        with pytest.raises(ValueError):
            setup.fixed_arguments(action,sid,p)


def test_visible_provider_wizard_only_accepts_exact_package_and_loopback_defaults(tmp_path,monkeypatch):
    source = tmp_path/'local installer.msi'
    source.write_bytes(b'fixture')
    events = []
    system_folder = tmp_path/'Windows'
    def capture(argv,**options):
        events.append((argv,options))
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(setup, 'provider_present', lambda:False)
    with pytest.raises(setup.SetupError):
        setup.provider_wizard(source,run=capture,system_folder=system_folder)
    assert not events
    monkeypatch.setattr(setup,'PROVIDER_DIGEST',sha256(b'fixture').hexdigest())
    setup.provider_wizard(source,run=capture,system_folder=system_folder)
    (argv,options), = events
    assert argv[:3] == [str(system_folder/'msiexec.exe'),'/i',str(source)]
    assert '/norestart' in argv and 'ADDLOCAL=Server' in argv
    assert 'SET_LOOPBACKONLY=1' in argv and 'VALUE_OF_LOOPBACKONLY=1' in argv
    assert 'VALUE_OF_ALLOWLOOPBACK=1' in argv
    assert 'VALUE_OF_ENABLEFILETRANSFERS=0' in argv and 'VALUE_OF_ACCEPTHTTPCONNECTIONS=0' in argv
    assert 'ADD_FIREWALL_EXCEPTION=0' in argv and 'SERVER_ADD_FIREWALL_EXCEPTION=0' in argv
    assert 'ALLOW_SAS=0' in argv and not options.get('shell')
    assert not any('passw' in v.lower() or v.startswith('/q') for v in argv)
    monkeypatch.setattr(setup,'provider_present',lambda:True)
    with pytest.raises(setup.SetupError):
        setup.provider_wizard(source,run=capture,system_folder=system_folder)
    assert len(events)==1


@pytest.mark.skipif(os.name != 'nt', reason='Windows file security descriptors')
def test_native_service_read_grant_roundtrip_on_a_synthetic_file(tmp_path,monkeypatch):
    sec = pytest.importorskip('win32security')
    p = tmp_path/'dummy.txt'
    p.write_bytes(b'example')
    sid = 'S-1-5-80-2111001-2111002-2111003-2111004-2111005'
    target = sec.ConvertStringSidToSid(sid)
    monkeypatch.setattr(sec, 'LookupAccountName',lambda *args: (target,None,0))

    def rows():
        info = sec.GetFileSecurity(str(p),sec.DACL_SECURITY_INFORMATION)
        acl = info.GetSecurityDescriptorDacl()
        return [(h,m,str(s)) for h,m,s in map(acl.GetAce, range(acl.GetAceCount()))]

    before = rows()
    try:
        system._edit_read_access(p,sid,True)
        system._edit_read_access(p,sid,True)
        assert [r for r in rows() if r not in before] == [((0,0),system.SERVICE_ACCESS,str(target))]
    finally:
        system._edit_read_access(p,sid,False)
    assert rows() == before
