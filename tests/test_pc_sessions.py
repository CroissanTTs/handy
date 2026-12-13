"""Record synthetic PC sessions against the actual TLS receiver, then replay offline."""
import base64
import hashlib
import json
import os
from pathlib import Path
import struct
import time

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization

from tests.test_office_server import service, receive
from tests.test_office_session_v2 import setup_display
from windows import pc_pairing
from windows.pc_client import Channel
from windows.pc_desktop import Decoder, configuration


FIXTURE = Path(__file__).resolve().parents[1] / 'docs/protocol/pc-v3-sessions.json'


def wait_for(check):
    end = time.monotonic() + 3
    while not check():
        assert time.monotonic() < end
        time.sleep(.01)


class Recording:
    """No actual device name, credentials, desktop, clipboard or remote input."""
    def __init__(self, sock, key, scenario, codec, sessions):
        self.sock = sock
        self.decoder = Decoder()
        self.events = []
        self.session = dict(scenario=scenario, codec=codec, events=self.events)
        sessions.append(self.session)
        hello = self.read()
        assert hello['type'] == 'hello'
        assert hashlib.sha256(sock.getpeercert(True)).hexdigest() == hello['host']
        name = 'Handy Loopback'
        public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        signature = key.sign(pc_pairing.challenge(hello['host'], hello['nonce'], codec, name))
        self.send(dict(type='pc_auth', key=public.hex(), signature=signature.hex(), name=name, codec=codec))

    def send(self, value):
        self.sock.sendall(Channel.encode(value))
        self.events.append(dict(direction='client_to_host', kind='J', message=value))

    def read(self):
        kind, value = receive(self.sock)
        if kind == b'J':
            self.events.append(dict(direction='host_to_client', kind='J', message=value))
            if value['type'] == 'ping':
                self.send(dict(type='pong'))
            return value
        packet = struct.pack('!I', len(value)+1) + kind + value
        self.events.append(dict(direction='host_to_client', kind=kind.decode('ascii'),
                                wire_base64=base64.b64encode(packet).decode('ascii')))
        frame = self.decoder.decode(kind, value)
        if frame:
            self.send(dict(type='ack', sequence=frame[0]))
        return {}

    def until(self, name):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            value = self.read()
            if value.get('type') == name:
                return value
            assert value.get('type') != 'error', value
        raise AssertionError(name)


def record(service):
    receiver, connect, _, _, inputs, _, _ = service
    setup_display(receiver)
    key = Ed25519PrivateKey.generate()
    sessions = []
    for allow in (False, True):
        with connect() as sock:
            rec = Recording(sock, key, 'pair_allowed' if allow else 'pair_denied', 'pair', sessions)
            wait_for(receiver.pc_pairs.reviews)
            request, = receiver.pc_pairs.reviews()
            rec.session['check'] = request['check']
            assert receiver.pc_pairs.decide(request['id'], allow)
            assert rec.read() == {'type':'paired' if allow else 'denied'}

    for revoke in (False, True):
        with connect() as sock:
            name = 'display_revoked' if revoke else 'display_stop'
            rec = Recording(sock, key, name, 'adaptive-v3', sessions)
            rec.send(configuration('office'))
            rec.until('ready')
            rec.until('state')
            rec.until('status')
            # Sequential connections can use the same shared input sink.
            wait_for(lambda: bool(inputs))
            events = inputs[-1].events
            events.clear()
            if not revoke:
                rec.until('ping')
                for down in (True, False):
                    rec.send(dict(type='pointer_button', x=12, y=23, button=1, down=down))
                rec.send(dict(type='text', text='输入示例 😀'))
                wait_for(lambda: any(e['type'] == 'text' for e in events))
                rec.send(dict(type='stop'))
            else:
                rec.send(dict(type='key', code=17, down=True))
                rec.send(dict(type='pointer_button', x=12, y=23, button=1, down=True))
                wait_for(lambda: any(e['type']=='button' for e in events))
                rec.session['revoke_after_event_count'] = len(rec.events)
                receiver.pc_pairs.revoke()
                assert rec.until('error')['code'] == -4
                for held in ('key','button'):
                    wait_for(lambda: any(e['type']==held and not e['down'] for e in events))
        wait_for(lambda: receiver.pc_viewer is None and not receiver._collaborators)
    with connect() as sock:
        rec = Recording(sock, key, 'revoked_reconnect', 'adaptive-v3', sessions)
        rec.send(configuration('office'))
        assert rec.until('error')['code'] == -2
    return sessions


def verify(sessions):
    assert [s['scenario'] for s in sessions] == ['pair_denied', 'pair_allowed', 'display_stop',
                                                'display_revoked', 'revoked_reconnect']
    nonces, identities, hosts = set(), set(), set()
    for case in sessions:
        events = case['events']
        hello, auth = [e['message'] for e in events[:2]]
        assert hello['type']=='hello' and auth['codec']==case['codec']
        assert hello['nonce'] not in nonces
        nonces.add(hello['nonce'])
        hosts.add(hello['host'])
        identities.add(pc_pairing.verify(auth, hello['host'], hello['nonce']))
        kinds, pending, decoder = [], [], Decoder()
        for entry in events:
            if entry['kind'] != 'J':
                assert entry['direction'] == 'host_to_client'
                raw = base64.b64decode(entry['wire_base64'], validate=True)
                assert struct.unpack_from('!I', raw)[0] == len(raw)-4
                assert raw[4:5].decode() == entry['kind']
                frame = decoder.decode(raw[4:5], raw[5:])
                if frame:
                    pending.append(frame[0])
                continue
            msg = entry['message']
            action = msg['type']
            kinds.append(action)
            outbound = action in ('pc_auth','config','ack','pong','key','pointer_button','text','stop')
            assert entry['direction'] == ('client_to_host' if outbound else 'host_to_client')
            if action == 'ack':
                assert pending.pop(0) == msg['sequence']
        assert not pending
        if case['codec'] == 'pair':
            assert case['check'] == pc_pairing.check_code(auth)
            assert kinds == ['hello','pc_auth','paired' if case['scenario']=='pair_allowed' else 'denied']
        elif case['scenario'] == 'revoked_reconnect':
            assert kinds == ['hello','pc_auth','config','error'] and msg['code'] == -2
        else:
            assert kinds[:5] == ['hello','pc_auth','config','ready','state']
            assert 'ack' in kinds and 'status' in kinds
            if case['scenario'] == 'display_stop':
                assert kinds[kinds.index('ping')+1] == 'pong' and kinds[-1] == 'stop'
            else:
                assert msg['type'] == 'error' and msg['code'] == -4
                assert events[case['revoke_after_event_count']-1]['message']['down']
    assert len(identities) == len(hosts) == 1


def test_synthetic_windows_tls_sessions(service):
    sessions = record(service)
    verify(sessions)
    if os.environ.get('HANDY_PRINT_PC_SESSIONS') == '1':
        print('HANDY_SESSIONS=' + json.dumps(sessions, separators=(',',':')))


def test_offline_windows_session_capture():
    document = json.loads(FIXTURE.read_text(encoding='utf-8'))
    assert document['schema'] == 1
    verify(document['sessions'])
