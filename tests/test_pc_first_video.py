"""PC H1 startup over a real preview. No device capture or system input."""
from contextlib import closing
import io

from PIL import Image
import pytest

from tests.office_workload_benchmark import Settings, Workload
from windows.office_adaptive import AdaptiveEncoder, AdaptivePolicy, VIDEO_HEADER, ACK_TIMEOUT
from windows.pc_desktop import Decoder


def pc(strategy='auto', rate=4096, *, enabled=True, tiles=True):
    encoder = AdaptiveEncoder(AdaptivePolicy(pc_cadence=tiles), enable_video=enabled)
    encoder.pc_cadence = encoder.dict_tiles = encoder.pc_tiles = tiles
    encoder.configure_strategy(strategy, rate)
    return encoder


def first(encoder, image):
    (kind, payload), = encoder.encode(image, now=0)
    assert kind == b'V'
    assert VIDEO_HEADER.unpack_from(payload)[:5] == (1, 3, 1, *image.size)
    encoder.policy.sent(1, len(payload) + 5, 0, preview=True)
    return payload


@pytest.fixture(scope='module')
def movie():
    workload = Workload(Settings(fps=60), 'video-full')
    return [workload.frame(n)[0] for n in (0, 6, 12, 14, 15)]


def test_first_huffman_change_preserves_every_decoded_pixel_and_source(movie):
    image = movie[0]
    with closing(pc()) as enc:
        original = enc._startup_jpeg(image)
        candidate = first(enc, image)[VIDEO_HEADER.size:]
        assert len(candidate) < len(original)
        assert Image.open(io.BytesIO(original)).convert('RGB').tobytes() == Image.open(
            io.BytesIO(candidate)).convert('RGB').tobytes()
        assert enc.previous.tobytes() == image.tobytes()
        assert enc.policy.ack(1, .08)
        enc.request_reset()
        # A resize/reset in the same session is not a new cold start.
        assert enc.encode(image, now=.5)[0][1][VIDEO_HEADER.size:] == original


def test_optional_huffman_encoder_failure_retries_standard_jpeg(movie, monkeypatch):
    with closing(pc()) as enc:
        image = movie[0]
        expected = enc._startup_jpeg(image)
        original = Image.Image.save
        attempts = []

        def force_fallback(source, stream, *args, **kwargs):
            if kwargs.get('optimize'):
                attempts.append(True)
                stream.write(b'unusable partial output')
                raise OSError('synthetic optional encoder failure')
            return original(source, stream, *args, **kwargs)

        monkeypatch.setattr(Image.Image, 'save', force_fallback)
        assert first(enc, image)[VIDEO_HEADER.size:] == expected
        assert attempts == [True]


@pytest.mark.parametrize('strategy,rate,enabled,tiles', [
    ('office',4096,True,True), ('auto',4096,False,True), ('auto',4096,True,False),
    ('auto',1024,True,True), ('video',2048,True,True)])
def test_no_change_to_unnegotiated_office_or_lower_rate(movie, strategy, rate, enabled, tiles):
    with closing(pc(strategy, rate, enabled=enabled, tiles=tiles)) as enc:
        assert first(enc, movie[0])[VIDEO_HEADER.size:] == enc._startup_jpeg(movie[0])
        for index in (1,2,3):
            assert not enc.encode(movie[index], now=.40+.1*index)
        assert enc.sequence == 1 and enc.video_encoder is None


@pytest.mark.parametrize('scene', ['static','coding','typing','scroll','video-window'])
def test_text_preview_is_unchanged_and_pending_text_does_not_become_a_movie(scene):
    scene = Workload(Settings(fps=60), scene)
    with closing(pc()) as enc:
        image = scene.frame(0)[0]
        assert first(enc, image)[VIDEO_HEADER.size:] == enc._startup_jpeg(image)
        for n in (1,2,3,4):
            assert not enc.encode(scene.frame(n*6)[0], now=.40+n*.1)
        assert enc.sequence == 1 and enc.video_encoder is None


def test_static_oversize_photo_and_single_pixel_edit_are_restored(movie):
    with closing(pc()) as enc:
        image = movie[0]
        viewer = Decoder(dict_tiles=True)
        viewer.decode(b'V', first(enc, image))
        for n in (1,2,3):
            assert not enc.encode(image, now=.4+n*.1)
        assert enc.policy.ack(1,.77)
        restored = enc.encode(image, now=1.25)
        assert restored
        for kind, payload in restored:
            assert kind == b'F'
            decoded = viewer.decode(kind, payload)
            if decoded is not None:
                _, shown, _ = decoded
        assert shown.tobytes() == image.tobytes()
        edit = image.copy()
        edit.putpixel((813,321), (249,22,181))
        packets = enc.encode(edit, now=1.6)
        assert packets
        for kind, payload in packets:
            assert kind == b'F'
            decoded = viewer.decode(kind, payload)
            if decoded is not None:
                _, shown, _ = decoded
        assert shown.tobytes() == edit.tobytes()


@pytest.mark.parametrize('strategy', ['auto','video'])
def test_one_independent_pc_idr_then_wait_for_a_real_ack(movie, strategy):
    pytest.importorskip('av')
    with closing(pc(strategy)) as enc:
        p = enc.policy
        preview = first(enc, movie[0])
        assert not enc.encode(movie[1], now=.08)    # Too soon even if the screen has changed.
        assert not enc.encode(movie[2], now=.48)    # One broad change is not sustained motion.
        assert not enc.encode(movie[2], now=.57)    # Holding the second still image is not either.
        (kind, frame), = enc.encode(movie[3], now=.66)
        assert kind == b'H' and VIDEO_HEADER.unpack_from(frame)[:5] == (1,3,2,1920,1080)
        assert len(frame)+5 <= 65536
        assert Decoder().decode(kind, frame)[1].size == movie[0].size
        p.sent(2, len(frame)+5, .68, video=True)
        assert p.preview_pending() and p.delivery()[0] == len(preview) + len(frame) + 10
        assert not p.can_capture(.71, video=True) and not p.can_capture(.74)
        assert p._video_delivery.pc_ramp
        with pytest.raises(TimeoutError):
            p.can_capture(ACK_TIMEOUT+.1, video=True)
        assert p.ack(1, .81)
        assert not p.preview_pending() and p.can_capture(.83, video=True)
        assert p._video_delivery.pc_ramp and p._video_delivery.preview[1] == len(preview)+5
        assert p.delivery()[0] == len(frame)+5
        assert p.ack(2, .84) and p.delivery()[0] == 0
        assert enc.encode(movie[4], now=.89)[0][0] == b'H'


def test_receipt_between_first_idr_encode_and_last_byte_keeps_startup_evidence(movie):
    pytest.importorskip('av')
    with closing(pc()) as enc:
        preview = first(enc,movie[0])
        p = enc.policy
        assert not enc.encode(movie[1],now=.45)
        (kind, data), = enc.encode(movie[2],now=.56)
        assert kind == b'H' and p._video_delivery.pc_ramp
        # The reader can receive the preview ACK while the IDR is waiting
        # for a media budget or a dispatch callback on the sender thread.
        assert p.ack(1,.57)
        p.sent(2,len(data)+5,.59,video=True)
        assert p._video_delivery.pc_ramp
        assert p._video_delivery.preview[1] == len(preview)+5
        assert p.can_capture(.60, video=True)
        assert p.ack(2,.78) and p.delivery()[0] == 0
        enc.configure_video(False)
        assert not p._video_delivery.pc_ramp


def test_cumulative_h1_ack_does_not_fabricate_a_preview_sample():
    p = AdaptivePolicy(pc_cadence=True)
    p.configure_strategy('auto')
    p.sent(1, 131072, 0, preview=True)
    p.sent(2, 36000, .55, video=True)
    assert not p.can_capture(.6, video=True)
    assert p.ack(2, .83) and not p.preview_pending()
    assert p._video_delivery.preview is None and p.delivery()[0] == 0
    assert p.ack(1,.84) and p._video_delivery.preview is None
    assert p.can_capture(.85, video=True)


@pytest.mark.parametrize('case', ['small','large','drain','other','expired','late','reset','config'])
def test_no_speculation_outside_a_single_clean_first_preview(movie, case):
    with closing(pc()) as enc:
        p = enc.policy
        if case=='late':
            p.sent(0, 480, -.1)
            assert p.ack(0, -.03)
        (kind, data), = enc.encode(movie[0], now=0)
        assert kind == b'V'
        size = {'small':65000,'large':220000}.get(case,len(data)+5)
        p.sent(1, size, 0, preview=True)
        if case=='drain':
            p.drained(size,.15)
        if case=='other':
            p.sent(2, 24, .1)
        if case=='reset':
            p.reset_delivery()
            p.sent(2,size,.01,preview=True)
        if case=='config':
            enc.configure_strategy('video',4096)
        for n in (1,2):
            now = (1.3 if case=='expired' else .4)+n*.1
            assert not enc.encode(movie[n],now=now)
        assert enc.video_encoder is None and enc.sequence==1


def test_large_early_keyframe_consumes_no_sequence_and_is_not_retried(movie, monkeypatch):
    pytest.importorskip('av')
    import windows.office_video as video
    closed = []
    class Large:
        def __init__(self, *args, **kwargs):
            pass
        def encode(self, image):
            return bytes(65536)
        def close(self):
            closed.append(True)
    monkeypatch.setattr(video, 'H264Encoder', Large)
    with closing(pc()) as enc:
        first(enc,movie[0])
        for n in range(1,5):
            assert not enc.encode(movie[n], now=.4+n*.1)
        assert closed == [True] and enc.sequence == 1 and enc.video_encoder is None
        assert enc.enable_video and not enc.video_failed
        assert enc.previous.tobytes() == movie[0].tobytes()
        assert enc.policy.ack(1,.84)
