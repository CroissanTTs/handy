import base64
import hashlib

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from windows.approval import ApprovalInbox
from windows.host_runtime import HostRuntime


def b64(value):
    return base64.urlsafe_b64encode(value).decode().rstrip('=')


@pytest.fixture
def setup(tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    path = tmp_path / 'credentials/key.pem'
    path.parent.mkdir()
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                      serialization.NoEncryption()))
    inbox = ApprovalInbox(path, clock=lambda: 1000)
    return key, inbox


def request(key, *, nonce='a'*32, expires=1120, pin='0371', name='我的安卓'):
    label = name.encode()
    plaintext = f'LR1|{expires}|{nonce}|{pin}|{hashlib.sha256(label).hexdigest()}'.encode()
    encrypted = key.public_key().encrypt(plaintext, padding.OAEP(
        mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None))
    return {'id': 'b'*32, 'name': f'LR1.{nonce}.{b64(encrypted)}.{b64(label)}', 'address': '192.0.2.21'}


def test_review_does_not_authorize_or_expose_pin(setup):
    key, inbox = setup
    item = request(key)
    view = inbox.review(item)
    assert view == {'id': 'b'*32, 'nonce': 'a'*32, 'name': '我的安卓',
                    'address': '192.0.2.21', 'expires': 1120}
    assert '0371' not in repr(view)
    assert inbox.review(item) == view
    assert inbox.take(item) == ('0371', '我的安卓')
    with pytest.raises(ValueError):
        inbox.take(item)


@pytest.mark.parametrize('change', ['expired', 'future', 'tampered_name', 'tampered_nonce', 'ciphertext', 'legacy'])
def test_untrusted_expired_or_changed_requests_cannot_be_approved(setup, change):
    key, inbox = setup
    item = request(key, expires=999 if change == 'expired' else 1400 if change == 'future' else 1120)
    if change == 'tampered_name': item['name'] = item['name'].rsplit('.', 1)[0] + '.' + b64(b'Other')
    if change == 'tampered_nonce': item['name'] = item['name'].replace('a'*32, 'c'*32)
    if change == 'ciphertext': item['name'] = item['name'][:38] + '!' + item['name'][39:]
    if change == 'legacy': item['name'] = 'roth'
    with pytest.raises(ValueError): inbox.take(item)


def test_replay_with_new_sunshine_id_is_rejected(setup):
    key, inbox = setup
    item = request(key)
    inbox.take(item)
    item['id'] = 'c'*32
    with pytest.raises(ValueError): inbox.take(item)


def test_only_explicit_allow_submits_pin_to_loopback(setup, tmp_path):
    key, inbox = setup
    item = request(key)
    calls = []
    class Client:
        def request(self, method, path, payload=None):
            calls.append((method, path, payload))
            return {'pairings': [item]} if method == 'GET' else {'status': True}
    runtime = HostRuntime(tmp_path/'sunshine.exe', tmp_path)
    runtime.approval = inbox
    runtime.client = Client()
    assert runtime.approval_requests()[0]['name'] == '我的安卓'
    assert all(method == 'GET' for method, _, _ in calls)
    assert runtime.approve_request(item['id'])
    assert calls[-1] == ('POST', '/api/pin', {'pairing_id': 'b'*32, 'pin': '0371', 'name': '我的安卓'})
    with pytest.raises(ValueError): runtime.approve_request(item['id'])
    assert len([call for call in calls if call[0] == 'POST']) == 1


def test_reject_only_cancels_that_request_without_revoking_devices(setup, tmp_path):
    key, inbox = setup
    item = request(key)
    calls = []
    class Client:
        def request(self, method, path, payload=None):
            calls.append((method, path, payload))
            return {'pairings': [item]} if method == 'GET' else {'status': True}
    runtime = HostRuntime(tmp_path/'sunshine.exe', tmp_path)
    runtime.approval, runtime.client = inbox, Client()
    assert runtime.reject_request(item['id'])
    assert calls[-1] == ('DELETE', '/api/pin', {'pairing_id': item['id']})
    with pytest.raises(ValueError): runtime.approve_request(item['id'])
    assert not any(call[0] == 'POST' for call in calls)
