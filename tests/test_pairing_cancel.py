import json

import pytest

from windows.host_core import PinnedLocalClient
from windows.host_runtime import HostRuntime


class Client:
    def __init__(self):
        self.calls = []

    def request(self, method, path, payload=None):
        self.calls.append((method, path, payload))
        return {'status': True}


def test_cancel_only_targets_selected_pending_request_and_preserves_pairing(tmp_path):
    state = tmp_path / 'paired-state.json'
    state.write_text('{"authorized":"keep"}', encoding='utf-8')
    runtime = HostRuntime(tmp_path / 'sunshine.exe', tmp_path)
    runtime.client = Client()
    assert runtime.cancel_pairing('a' * 32)
    assert runtime.client.calls == [('DELETE', '/api/pin', {'pairing_id': 'a' * 32})]
    assert json.loads(state.read_text()) == {'authorized': 'keep'}


@pytest.mark.parametrize('pairing_id', ['', 'a' * 31, 'g' * 32, None])
def test_cancel_rejects_invalid_ids_without_sending_requests(tmp_path, pairing_id):
    runtime = HostRuntime(tmp_path / 'sunshine.exe', tmp_path)
    runtime.client = Client()
    with pytest.raises(ValueError):
        runtime.cancel_pairing(pairing_id)
    assert runtime.client.calls == []


def test_delete_is_restricted_to_pending_pairing_endpoint():
    client = PinnedLocalClient('127.0.0.1', 47990, '0' * 64, 'user', 'test')
    with pytest.raises(ValueError):
        client.request('DELETE', '/api/clients/unpair-all')
