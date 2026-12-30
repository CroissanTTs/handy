"""This suite neither registers nor starts any service. Native checks have no OS side effects."""
from pathlib import Path
import os
import subprocess

import pytest

from scripts import package_windows as package
from windows import login_system


def test_login_target_binds_payload_and_does_not_copy_user_data(tmp_path):
    source = tmp_path/'HandySignIn'
    source.mkdir()
    (source/'HandySignIn.exe').write_bytes(b'not a real application')
    (source/'_internal').mkdir()
    (source/'_internal'/'module.dll').write_bytes(b'not a library')
    records = package.sign_in_manifest(source)
    assert len(records.splitlines()) == 2
    assert package.digest(source/'HandySignIn.exe') in records
    assert package.digest(source/'_internal'/'module.dll') in records
    (source/'credentials').mkdir()
    (source/'credentials'/'key.pem').write_bytes(b'synthetic')
    with pytest.raises((ValueError, OSError)):
        package.sign_in_manifest(source)


@pytest.mark.skipif(os.name != 'nt', reason='Windows .NET Framework')
def test_native_boot_policy_and_no_install_test(tmp_path):
    app = Path(__file__).parents[1]
    fake = tmp_path/'HandySignIn'
    fake.mkdir()
    payload = fake/'HandySignIn.exe'
    payload.write_bytes(b'not executable')
    exe = package.session_helper(app, tmp_path, fake)
    flags = dict(check=False, timeout=18, creationflags=subprocess.CREATE_NO_WINDOW)
    assert subprocess.run([exe,'--synthetic-check'], **flags).returncode == 0
    payload.write_bytes(b'has been replaced')
    assert subprocess.run([exe,'--synthetic-check'], **flags).returncode != 0
    assert subprocess.run([exe,'--invalid'], **flags).returncode != 0


def test_helper_uses_only_signed_in_owner_and_limited_service_scopes():
    text = (Path(__file__).parents[1]/'windows'/'HandySession.cs').read_text('utf-8')
    for required in ('NT AUTHORITY\\LocalService', 'LocalSubnet', '100.64.0.0/10', 'localport=47993',
                     'HandySignIn', 'HandySession', 'WTSQuerySessionInformation', 'SessionLogon',
                     'SessionUnlock', 'DataProtectionScope.LocalMachine', 'Cryptographic',
                     'AllowLoopback', 'LoopbackOnly', 'UseVncAuthentication', 'UseControlAuthentication',
                     'ExtraPorts', 'BlockRemoteInput', 'BlockLocalInput', 'EventWaitHandleRights.ReadPermissions',
                     'Lease(id,"ready"', 'Setup.Provider()', 'Probe', 'Hash', login_system.INSTALL):
        assert required in text, required
    for forbidden in ('CreateProcessAsUser', 'SetThreadDesktop', 'SendInput', 'OpenInputDesktop',
                      'LogonUser', 'WriteProcessMemory', 'cmd.exe', 'powershell', 'AutoAdminLogon'):
        assert forbidden not in text
