"""Synthetic, post-authentication PC interoperability fixtures."""
import base64
import hashlib
import json
from pathlib import Path
import re
import struct

from tests.test_office_server import service
from tests.test_pc_remote import approved
from windows.office_adaptive import VIDEO_HEADER
from windows.pc_client import Channel
from windows.pc_desktop import Decoder


ROOT = Path(__file__).resolve().parents[1] / 'docs' / 'protocol'


def test_progressive_pc_canvas_preserves_snapshots_and_matches_final_pixels():
    sample = json.loads((ROOT / 'pc-v3-refine.json').read_text('utf8'))
    assert sample['schema'] == 1 and sample['rate_kbps'] == 256
    items = sample['packets']
    assert ''.join(p['kind'] for p in items) == 'VFFFHFFFFFF'
    d = Decoder()
    saved = []
    for index, item in enumerate(items, 1):
        wire = base64.b64decode(item['wire_base64'], validate=True)
        assert struct.unpack_from('!I', wire)[0] == len(wire) - 4
        kind, body = Channel.decode(wire[4:])
        assert kind.decode() == item['kind'] and body[0] == 1
        assert body[1] == item['flags'] == (3 if index in (1, 5, 11) else 2)
        if kind == b'F':
            copies, patches = struct.unpack_from('!HH', body, 15)
            assert copies == 0
            assert patches == (0, 0, 64, 8, 0, 1, 1, 64, 6, 0, 72)[index - 1]
        seq, image, cursor = d.decode(kind, body)
        assert seq == item['sequence'] == index
        assert list(image.size) == item['size'] and list(cursor) == item['cursor']
        pixels = image.tobytes()
        if index in (4, 9, 10, 11):
            assert hashlib.sha256(pixels).hexdigest() == item['rgb8_sha256']
        else:
            assert 'rgb8_sha256' not in item
        if index in (2, 10):
            assert pixels == saved[-1][1]
        if index == 7:
            assert image.getpixel((575, 511)) == (255, 0, 127)
        saved.append((image, pixels))
    assert all(image.tobytes() == pixels for image, pixels in saved)
    assert saved[3][1] == saved[-1][1]


def test_avc_multiple_slices_prediction_odd_size_and_lossless_repair():
    document = json.loads((ROOT/'pc-v3-video.json').read_text('utf8'))
    assert document['schema'] == 1 and document['rgb_tolerance'] == 14
    packets = document['packets']
    assert [(p['kind'], p['flags']) for p in packets] == [
        ('H', 3), ('H', 2), ('H', 2), ('H', 3), ('H', 2), ('F', 3)]
    decoder = Decoder()
    for index, item in enumerate(packets, 1):
        wire = base64.b64decode(item['wire_base64'], validate=True)
        assert struct.unpack_from('!I', wire)[0] == len(wire) - 4
        kind, body = Channel.decode(wire[4:])
        assert kind.decode() == item['kind'] and body[0] == 1 and body[1] == item['flags']
        seq, image, cursor = decoder.decode(kind, body)
        assert index == seq == item['sequence']
        assert list(image.size) == item['size'] and list(cursor) == item['cursor']
        if kind == b'F':
            assert hashlib.sha256(image.tobytes()).hexdigest() == item['rgb8_sha256']
            continue
        raw = body[VIDEO_HEADER.size:]
        assert hashlib.sha256(raw).hexdigest() == item['access_unit_sha256']
        units = [v[0] & 31 for v in re.split(b'\0\0(?:\0)?\x01', raw) if v]
        assert units == item['nal_types']
        assert units.count(5 if body[1] & 1 else 1) >= 2
        if body[1] & 1:
            assert units[:2] == [7, 8]
            assert Decoder().decode(kind, body)[1].size == image.size
        assert [(x+1)//2*2 for x in image.size] == item['coded_size']
        for x, y, *rgb in item['rgb_samples']:
            assert max(abs(a-b) for a, b in zip(image.getpixel((x, y)), rgb)) <= document['rgb_tolerance']


def test_file_examples_against_real_windows_receiver(service):
    document = json.loads((ROOT/'pc-v3-files.json').read_text('utf8'))
    assert document['schema'] == 1 and document['codec'] == 'files-v1'
    peer = approved(service)
    assert [s['scenario'] for s in document['sessions']] == [
        'upload_empty', 'upload_boundary', 'upload_collision', 'reject_checksum',
        'download_boundary', 'list_end']
    for session in document['sessions']:
        first, *events = session['events']
        assert first == dict(direction='host_to_client', message={'type': 'files'})
        with peer.connect('files-v1') as channel:  # Also verifies the first files message.
            for event in events:
                client = event['direction'] == 'client_to_host'
                assert client or event['direction'] == 'host_to_client'
                if 'message' in event:
                    if client:
                        channel.send(event['message'])
                    else:
                        # Read error bodies directly to check the deliberate checksum failure.
                        size, = struct.unpack('!I', channel.exact(4))
                        assert 1 < size <= 32769
                        value = channel.exact(size)
                        assert value[:1] == b'J' and json.loads(value[1:]) == event['message']
                    continue
                count = 0
                for part in event['chunks']:
                    n = part['length']
                    prefix = bytes.fromhex(part['prefix_hex'])
                    assert prefix == struct.pack('!I', n) and 0 <= n <= 65536
                    data = bytes(i % 251 for i in range(count, count+n))
                    if n:
                        assert part['sha256'] == hashlib.sha256(data).hexdigest()
                    if client:
                        channel.sock.sendall(prefix + data)
                    else:
                        assert channel.exact(4) == prefix and channel.exact(n) == data
                    count += n
    rows, more = peer.listing()
    assert not more and sorted(rows) == sorted([
        ('空文件.txt', 0), ('协作 café 📄.bin', 65537), ('协作 café 📄 (1).bin', 65537)])
    assert len(list((service[-1]/'Transfers').iterdir())) == 3
