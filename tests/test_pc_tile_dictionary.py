"""dict-v1 on the Windows PC viewer. Generated RGB, ephemeral loopback TLS and fake input."""
import io
import random
import ssl
import zlib

import pytest
from PIL import Image, ImageDraw

from tests.test_office_server import FakeCapture, service
from tests.test_pc_remote import approved, setup_display, wait_for
from tests.test_pc_split_client import record_requests, running
from windows import pc_client, pc_pairing
from windows.office_adaptive import VIDEO_HEADER
from windows.office_delta import HEADER, PATCH, TileEncoder
from windows.pc_client import PeerError
from windows.pc_desktop import Decoder, Desktop, VideoError, configuration


def frame(*patches, flags=2, seq=2):
    return HEADER.pack(1, flags, seq, 64, 64, 0, 0, 0, 0, len(patches)) + b''.join(patches)


def patch(slot, source, data, size=(8, 8), x=0, y=0):
    return PATCH.pack(x, y, *size, slot | (source << 16), len(data)) + data


def compressed(raw, dictionary):
    stream = zlib.compressobj(5, zdict=dictionary)
    return stream.compress(raw) + stream.flush()


def encoded(image, fmt):
    output = io.BytesIO()
    image.save(output, format=fmt)
    return output.getvalue()


START = bytes(range(192))
NEXT = START[::-1]
FIRST = frame(patch(1, 257, zlib.compress(START)), flags=3, seq=1)


def test_same_slot_replacement_uses_prior_owned_bytes_then_references_the_new_tile():
    decoder = Decoder(dict_tiles=True)
    _, old, _ = decoder.decode(b'F', FIRST)
    packed = patch(1, 1, compressed(NEXT, START), (16, 4))
    assert decoder.decode(b'F', frame(packed, flags=0)) is None
    _, image, _ = decoder.decode(b'F', frame(patch(1, 0, b'', (16, 4), x=48)))
    assert decoder.packed_frame  # the last fragment contained only a reference
    assert old.crop((0, 0, 8, 8)).tobytes() == START
    assert image.crop((0, 0, 16, 4)).tobytes() == NEXT
    assert image.crop((48, 0, 64, 4)).tobytes() == NEXT
    with pytest.raises(PeerError):
        decoder.decode(b'F', frame(patch(1, 0, b''), seq=3))


def test_maximum_dictionary_slot_and_incompressible_rgb_tile():
    basis = random.Random(19).randbytes(64 * 64 * 3)
    decoder = Decoder(dict_tiles=True)
    packet = frame(patch(256, 257, zlib.compress(basis), (64, 64)), flags=3, seq=1)
    _, image, _ = decoder.decode(b'F', packet)
    assert image.tobytes() == basis
    payload = compressed(NEXT, basis)
    _, image, _ = decoder.decode(b'F', frame(patch(1, 256, payload)))
    assert image.crop((0, 0, 8, 8)).tobytes() == NEXT


@pytest.mark.parametrize('source,slot,payload', [
    (257, 0, zlib.compress(START)), (257, 257, zlib.compress(START)),
    (258, 1, zlib.compress(START)), (65535, 1, zlib.compress(START)),
    (257, 1, b''), (257, 1, b'short'), (257, 1, bytes(321)),
    (2, 2, compressed(NEXT, START)),                # missing basis
    (1, 1, compressed(NEXT, NEXT)),                # wrong basis checksum
    (1, 2, zlib.compress(NEXT)),                   # header did not request the declared dictionary
    (257, 2, compressed(NEXT, START)),              # header requested an undeclared dictionary
    (257, 2, zlib.compress(NEXT)[:-1]),             # truncated trailer
    (257, 2, zlib.compress(NEXT)[:-1] + b'\x00'),   # corrupt checksum
    (257, 2, zlib.compress(NEXT[:-1])), (257, 2, zlib.compress(NEXT + b'x')),
    (257, 2, zlib.compress(b'a' * 128_000)),        # small stream, excessive output
    (257, 2, zlib.compress(NEXT) + b'x'),
    (1, 2, compressed(NEXT, START) + zlib.compress(b'')),
])
def test_reject_invalid_extent_dictionary_and_stream_without_poisoning_cache(source, slot, payload):
    decoder = Decoder(dict_tiles=True)
    decoder.decode(b'F', FIRST)
    with pytest.raises(PeerError):
        decoder.decode(b'F', frame(patch(slot, source, payload)))
    _, restored, _ = decoder.decode(b'F', frame(patch(1, 0, b'', x=8), seq=3))
    assert restored.crop((8, 0, 16, 8)).tobytes() == START


@pytest.mark.parametrize('replacement', ['png', 'reset', 'jpeg', 'h264', 'failed-avc'])
def test_only_packed_slots_survive_as_dictionary_bases(replacement, monkeypatch):
    decoder = Decoder(dict_tiles=True)
    decoder.decode(b'F', FIRST)
    if replacement == 'png':
        tile = Image.frombytes('RGB', (8, 8), START)
        decoder.decode(b'F', frame(patch(1, 0, encoded(tile, 'PNG'))))
    elif replacement == 'reset':
        decoder.decode(b'F', frame(flags=3))
    else:
        picture = Image.new('RGB', (64, 64), '#214264')
        data = encoded(picture, 'JPEG') if replacement == 'jpeg' else b'fake'
        packet = VIDEO_HEADER.pack(1, 3, 2, 64, 64, 0, 0, 0, len(data)) + data
        if replacement == 'jpeg':
            decoder.decode(b'V', packet)
        elif replacement == 'h264':
            monkeypatch.setattr(decoder, 'h264', lambda *_: picture)
            decoder.decode(b'H', packet)
        else:
            def fail(*args):
                raise ValueError()
            monkeypatch.setattr(decoder, 'h264', fail)
            with pytest.raises(VideoError):
                decoder.decode(b'H', packet)
    with pytest.raises(PeerError):
        decoder.decode(b'F', frame(patch(2, 1, compressed(NEXT, START)), seq=3))


def test_v3_and_unnegotiated_v4_reject_rgb_patch():
    for platform in ('windows', 'macos', ''):
        with pytest.raises(PeerError):
            Decoder(source_platform=platform).decode(b'F', FIRST)


def test_exact_short_text_strips_do_not_need_the_full_tile_compression_cost():
    total = previous = 0
    # Antialias-free line fragments with changing backgrounds and glyph spans.
    dictionary = bytes(64 * 64 * 3)
    for n in range(96):
        image = Image.new('RGB', (64, 12), (221 + n % 23, 224 + n % 27, 225 + n % 29))
        ImageDraw.Draw(image).rectangle((n % 8, 2, 23 + n % 41, 8), (25, 61 + n % 31, 83))
        raw = image.tobytes()
        payload = TileEncoder._deflate(raw, dictionary)
        reader = zlib.decompressobj(zdict=dictionary)
        assert reader.decompress(payload) == raw and reader.eof and not reader.unused_data
        total += len(payload)
        previous += len(compressed(raw, dictionary))
        dictionary = raw
    assert total < previous


@pytest.mark.parametrize('rows', [1, 15, 16, 17, 64])
def test_short_strip_transition_remains_compatible_with_full_dictionaries(rows):
    rng = random.Random(406)
    basis = rng.randbytes(64 * 64 * 3)
    raw = rng.randbytes(rows * 64 * 3)
    data = TileEncoder._deflate(raw, basis)
    reader = zlib.decompressobj(zdict=basis)
    assert reader.decompress(data) == raw and reader.eof and not reader.unused_data
    if rows > 16:
        assert data == compressed(raw, basis)


def test_real_encoder_roundtrip_with_evictions_odd_edges_and_fragmentation():
    rng = random.Random(391)
    image = Image.frombytes('RGB', (261, 199), rng.randbytes(261 * 199 * 3))
    encoder = TileEncoder()
    encoder.dictionary = True
    decoder = Decoder(dict_tiles=True)
    source_ids = set()
    for n in range(290):
        draw = ImageDraw.Draw(image)
        shade = rng.randrange(1 << 24)
        draw.rectangle((n % 14, n % 4, 62, 59), fill=shade)
        draw.line((256, 192, 260, 198), fill=shade)
        chunks = encoder.encode(image, trim_tiles=True)
        if n == 0:
            assert len(chunks) > 1
        else:
            source_ids.add(PATCH.unpack_from(chunks[0], HEADER.size)[4] >> 16)
        for chunk in chunks[:-1]:
            assert decoder.decode(b'F', chunk) is None
        _, decoded, _ = decoder.decode(b'F', chunks[-1])
        assert decoded.tobytes() == image.tobytes()
    assert 257 in source_ids and any(1 <= slot <= 256 for slot in source_ids)
    assert len(decoder.tiles) == len(encoder.cache) == 256
    assert encoder.stats['packed'] > 512


@pytest.mark.parametrize('variant', ['new', 'old-v4', 'old-v3', 'opt-out', 'view-only'])
def test_only_the_selected_display_gets_rgb_tiles_and_only_in_initial_config(request, monkeypatch, variant):
    tiles, split = pc_pairing.PC_TILES_ALPN, pc_pairing.PC_SPLIT_ALPN
    offers = []
    original = ssl.SSLContext.set_alpn_protocols

    def configure(context, protocols):
        if context.protocol == ssl.PROTOCOL_TLS_SERVER:
            if variant in ('old-v4', 'old-v3'):
                protocols = [p for p in protocols if p != tiles]
            if variant == 'old-v3':
                protocols = [p for p in protocols if p != split]
        else:
            offers.append(list(protocols))
        return original(context, protocols)

    monkeypatch.setattr(ssl.SSLContext, 'set_alpn_protocols', configure)
    fixture = request.getfixturevalue('service')
    host = fixture[0]
    setup_display(host)
    peer = approved(fixture)
    assert not offers  # pairing is unchanged
    seen = record_requests(host, monkeypatch)
    shade = [0]

    async def synthetic(capture):
        capture.reads += 1
        picture = Image.new('RGB', (80, 80))
        ImageDraw.Draw(picture).rectangle((4, 4, 25, 25), fill=(shade[0], 0, 0))
        return picture, (0, 0, False)

    monkeypatch.setattr(FakeCapture, 'read', synthetic)
    sources, frames = [], []
    decode = Decoder.decode

    def observe(decoder, kind, packet):
        frames.append((kind, HEADER.unpack_from(packet) if kind == b'F' else len(packet)))
        if kind == b'F' and HEADER.unpack_from(packet)[-2:] == (0, 1):
            sources.append(PATCH.unpack_from(packet, HEADER.size)[4] >> 16)
        return decode(decoder, kind, packet)

    monkeypatch.setattr(Decoder, 'decode', observe)
    desk = Desktop(peer, ack_on_paint=True, dict_tiles=variant != 'opt-out')
    control = variant != 'view-only'
    enabled = variant in ('new', 'view-only')
    initial = dict(configuration('office'), input=control, tile_codec='forged')
    with running(desk, initial) as task:
        assert desk.dict_tiles == enabled
        expected = [[split] if variant == 'opt-out' else [tiles, split]]
        if control and variant != 'old-v3':
            expected.append([split])
        assert offers == expected
        assert desk.split_input == (control and variant != 'old-v3')
        assert peer.sock.selected_alpn_protocol() == (tiles if enabled else None if variant == 'old-v3' else split)
        if desk.split_input:
            assert peer.input_peer.sock.selected_alpn_protocol() == split
        for step in (33, 77, 111):
            shade[0] = step
            wait_for(lambda: not desk.frames.empty() or task.done())
            assert not task.done()
            seq, image, _ = desk.frames.get(timeout=2)
            assert image.getpixel((4, 4)) == (step, 0, 0)
            assert desk.presented(seq)
        assert len(sources) >= 2, frames
        if enabled:
            assert sources[0] == 257 and 1 <= sources[-1] <= 256, (sources, frames)
            assert desk.codec == 'rgb/zlib'
        else:
            assert not any(sources), (sources, frames)
            assert desk.codec == 'png'
        desk.send(dict(configuration('auto'), input=not control, tile_codec='dict-v1'))
        wait_for(lambda: sum(v['type'] == 'config' for _, v in seen) == 2)
        first, later = [v for _, v in seen if v['type'] == 'config']
        if enabled:
            assert first['tile_codec'] == 'dict-v1'
        else:
            assert 'tile_codec' not in first
        assert first.get('input') == (None if variant == 'old-v3' else control)
        assert 'tile_codec' not in later and 'input' not in later
        assert initial['tile_codec'] == 'forged'


def test_requested_dictionary_never_applicable_to_other_roles(tmp_path, monkeypatch):
    peer = pc_client.Peer(tmp_path, '127.0.0.1')
    monkeypatch.setattr(pc_client.socket, 'create_connection', lambda *a, **k: pytest.fail('unexpected socket'))
    for codec in ('pair', 'files-v1', 'files-v2', 'clipboard-v1', 'input-v1', 'adaptive-v4', 'adaptive-v3'):
        with pytest.raises(PeerError, match='图块'):
            peer.connect(codec, dict_tiles=True)


def test_frequent_animation_can_reuse_an_older_lossless_dictionary_without_pixel_changes():
    from tests.office_workload_benchmark import Settings, Workload
    from windows.office_adaptive import AdaptiveEncoder

    # A moving anti-aliased 48px activity icon has several independent
    # cycles. Reusing only the last update costs about 1.8 kB per picture.
    feed = Workload(Settings(avatar_fps=30),'coding')
    encoder = TileEncoder()
    encoder.dictionary = True
    decoder = Decoder(dict_tiles=True)
    issued = {}
    reused, amount = 0, 0
    for tick in range(333):
        image = feed._avatar(tick)
        chunks = encoder.encode(image,trim_tiles=True)
        assert len(chunks) == 1
        payload = chunks[0]
        if tick:
            code = PATCH.unpack_from(payload, HEADER.size)[4]
            base, slot = code >> 16, code & 0xffff
            if 0 < base <= 256 and base in issued and issued[base] < tick-1:
                reused += 1
            issued[slot] = tick
        if tick >= 100:
            amount += len(payload)+5
        _, decoded, _ = decoder.decode(b'F',payload)
        assert decoded.tobytes() == image.tobytes()
        if tick == 98:
            encoder = AdaptiveEncoder._copy_tiles(encoder)
    assert reused > 175
    assert amount < 1150 * (333-100)
    assert len(encoder.patterns) <= len(encoder.cache) == 256
    assert encoder.patterns.keys() <= encoder.destinations.keys()
    encoder.clear()
    assert not encoder.patterns


def test_animation_search_cost_is_bounded_and_unnegotiated_encoders_skip_it():
    from tests.office_workload_benchmark import Workload, Settings

    feed = Workload(Settings(),'coding')
    for dictionary in (False,True):
        encoder = TileEncoder()
        encoder.dictionary = dictionary
        large = Image.new('RGB', (640,640))
        encoder.encode(large,trim_tiles=True)
        for tick in (17,19,23):
            for n in range(100):
                large.paste(feed._avatar((tick+n)%181), ((n%10)*64,(n//10)*64))
            encoder.encode(large, trim_tiles=True)
            assert 0 <= encoder.search_bytes <= 12288
            if not dictionary:
                assert encoder.search_bytes == 0
                assert not encoder.patterns
        if dictionary:
            assert encoder.search_bytes > 0
