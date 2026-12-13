"""Cross-platform sample for the existing PC protocol. No live device required."""
import base64
import hashlib
import json
from pathlib import Path
import struct

import pytest
from cryptography.exceptions import InvalidSignature

from windows import pc_pairing
from windows.pc_client import Channel
from windows.pc_desktop import Decoder, configuration


def fixture():
    path = Path(__file__).resolve().parents[1] / 'docs/protocol/pc-v3-fixture.json'
    return json.loads(path.read_text(encoding='utf-8'))


def test_offline_pairing_proof_is_bound_to_channel():
    pair = fixture()['pairing']
    auth = pair['auth']
    assert pc_pairing.verify(auth, pair['host'], pair['nonce']).hex() == auth['key']
    assert pc_pairing.check_code(auth) == pair['check']
    with pytest.raises(InvalidSignature):
        pc_pairing.verify(dict(auth, codec='adaptive-v3'), pair['host'], pair['nonce'])


def test_complete_offline_frames_and_cursor():
    packets = fixture()['packets']
    assert [v['kind'] for v in packets] == list('JVFFFF')
    decoder = Decoder()
    for packet in packets:
        raw = base64.b64decode(packet['wire_base64'], validate=True)
        assert struct.unpack_from('!I', raw)[0] == len(raw)-4
        kind, body = Channel.decode(raw[4:])
        assert kind.decode() == packet['kind']
        if kind == b'J':
            assert body == packet['expected'] == configuration('office')
            continue
        sequence, picture, cursor = decoder.decode(kind, body)
        assert sequence == packet['sequence']
        assert list(picture.size) == packet['size']
        assert list(cursor) == packet['cursor']
        if kind == b'F':
            assert hashlib.sha256(picture.tobytes()).hexdigest() == packet['rgb8_sha256']
