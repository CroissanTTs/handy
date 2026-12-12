import copy
import datetime
import json

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from windows.pairing_state import repair_pairing_file, duplicate_client_ids
from windows.host_runtime import HostRuntime


def certificate(name):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.datetime.now(datetime.timezone.utc)
    return x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key()).serial_number(
        x509.random_serial_number()).not_valid_before(now-datetime.timedelta(days=1)).not_valid_after(
        now+datetime.timedelta(days=1)).sign(key, hashes.SHA256()).public_bytes(serialization.Encoding.PEM).decode()


@pytest.fixture
def state():
    first, other = certificate('phone'), certificate('other')
    return {'custom': {'keep': 42}, 'root': {'uniqueid': 'host-keep', 'named_devices': [
        {'uuid': '00000000-0000-0000-0000-000000000001', 'name': 'old', 'cert': first, 'enabled': 'true'},
        {'uuid': '00000000-0000-0000-0000-000000000002', 'name': 'other', 'cert': other, 'enabled': True},
        {'uuid': '00000000-0000-0000-0000-000000000003', 'name': 'latest phone', 'cert': first.replace('\n', '\r\n'), 'enabled': True},
    ]}}


def test_duplicate_migration_preserves_identity_other_devices_and_backup(tmp_path, state):
    path = tmp_path/'paired-state.json'
    path.write_text(json.dumps(state))
    before = path.read_bytes()
    assert repair_pairing_file(path) == 1
    fixed = json.loads(path.read_text())
    assert fixed['custom'] == state['custom'] and fixed['root']['uniqueid'] == 'host-keep'
    assert [d['name'] for d in fixed['root']['named_devices']] == ['other', 'latest phone']
    assert next(tmp_path.glob('paired-state.backup-*.json')).read_bytes() == before
    assert repair_pairing_file(path) == 0


def test_disabled_certificate_is_never_enabled_by_migration(tmp_path, state):
    state['root']['named_devices'][0]['enabled'] = 'false'
    path = tmp_path/'paired-state.json'; path.write_text(json.dumps(state))
    assert repair_pairing_file(path) == 1
    devices=json.loads(path.read_text())['root']['named_devices']
    phone=next(d for d in devices if d['name']=='old')
    assert phone['enabled']=='false'


def test_live_cleanup_only_selects_old_enabled_duplicate_uuid(state):
    clients=[{'uuid': d['uuid'], 'enabled': True} for d in state['root']['named_devices']]
    assert duplicate_client_ids(state, clients) == [state['root']['named_devices'][0]['uuid']]
    clients[-1]['enabled'] = False
    assert duplicate_client_ids(state, clients) == []


def test_ambiguous_uuid_is_not_removed_live(state):
    state['root']['named_devices'][-1]['uuid'] = state['root']['named_devices'][0]['uuid']
    clients=[{'uuid': d['uuid'], 'enabled': True} for d in state['root']['named_devices']]
    assert duplicate_client_ids(state, clients) == []


def test_corrupted_state_is_never_overwritten(tmp_path):
    path=tmp_path/'paired-state.json'; path.write_text('{bad json')
    with pytest.raises(ValueError): repair_pairing_file(path)
    assert path.read_text()=='{bad json'


def test_live_cleanup_removes_only_redundant_record_through_scoped_api(tmp_path, state):
    path=tmp_path/'paired-state.json'; path.write_text(json.dumps(state))
    calls=[]
    class Client:
        def request(self, method, endpoint, payload=None):
            calls.append((method,endpoint,payload))
            value=json.loads(path.read_text())
            if method=='GET':
                return {'named_certs':[{'uuid': d['uuid'], 'enabled': True} for d in value['root']['named_devices']]}
            assert endpoint=='/api/clients/unpair'
            value['root']['named_devices']=[d for d in value['root']['named_devices'] if d['uuid']!=payload['uuid']]
            path.write_text(json.dumps(value)); return {'status':True}
    runtime=HostRuntime(tmp_path/'sunshine.exe',tmp_path); runtime.client=Client()
    runtime.reconcile_client_identities()
    assert calls[-1]==('POST','/api/clients/unpair',{'uuid':state['root']['named_devices'][0]['uuid']})
    assert [d['name'] for d in json.loads(path.read_text())['root']['named_devices']]==['other','latest phone']


def test_start_cannot_rewrite_live_receiver_state(tmp_path, state, monkeypatch):
    executable=tmp_path/'sunshine.exe'; executable.write_bytes(b'placeholder')
    path=tmp_path/'paired-state.json'; path.write_text(json.dumps(state)); before=path.read_bytes()
    class Probe:
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def settimeout(self,value): pass
        def connect_ex(self,address): return 0
    monkeypatch.setattr('windows.host_runtime.socket.socket',Probe)
    runtime=HostRuntime(executable,tmp_path)
    with pytest.raises(RuntimeError,match='端口'): runtime.start()
    assert path.read_bytes()==before and not list(tmp_path.glob('paired-state.backup-*.json'))
