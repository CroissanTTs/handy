"""Synthetic pixels and deterministic clocks; no desktop or OS input."""
import io
import random
import struct

import pytest
from PIL import Image

from tests.test_office_delta import Decoder, HEADER as PNG_HEADER

V_HEADER = struct.Struct('!BBIHHHHBI')


def encoder(**kwargs):
    from windows.office_adaptive import AdaptiveEncoder
    return AdaptiveEncoder(**kwargs)


def test_first_jpeg_then_stable_lossless_reset_is_pixel_exact():
    e = encoder()
    image = Image.new('RGB', (137, 75), '#112233')
    kind, packet = e.encode(image, (10, 20, True), now=0)[0]
    assert kind == b'V'
    assert V_HEADER.unpack_from(packet)[:-1] == (1, 3, 1, 137, 75, 10, 20, 1)
    assert V_HEADER.unpack_from(packet)[-1] == len(packet) - V_HEADER.size
    assert Image.open(io.BytesIO(packet[V_HEADER.size:])).size == image.size
    assert e.encode(image, (10, 20, True), now=.349) == []
    frames = e.encode(image, (10, 20, True), now=.350)
    assert all(kind == b'F' for kind, _ in frames)
    assert frames[0][1][1] & 1
    assert PNG_HEADER.unpack_from(frames[0][1])[2] == 2
    assert Decoder().apply([body for _, body in frames]).tobytes() == image.tobytes()
    assert e.encode(image, (10, 20, True), now=1) == []


def test_small_animation_is_lossless_and_large_motion_returns_jpeg():
    e, d = encoder(), Decoder()
    image = Image.new('RGB', (256, 192), 'white')
    e.encode(image, now=0)
    d.apply([body for _, body in e.encode(image, now=.4)])
    small = image.copy()
    small.paste('blue', (10, 10, 30, 30))
    frames = e.encode(small, now=.5)
    assert {kind for kind, _ in frames} == {b'F'}
    assert not frames[0][1][1] & 1
    assert d.apply([body for _, body in frames]).tobytes() == small.tobytes()
    assert e.encode(Image.new('RGB', image.size, 'red'), now=.6)[0][0] == b'V'
    # Any lossless update after JPEG resets; never scroll-copy a lossy base.
    moved = Image.new('RGB', image.size, 'red')
    moved.paste('white', (2, 2, 8, 8))
    frames = e.encode(moved, now=.7)
    assert frames[0][1][1] & 1
    assert PNG_HEADER.unpack_from(frames[0][1])[-2] == 0
    assert d.apply([body for _, body in frames]).tobytes() == moved.tobytes()


def test_sparse_changes_across_entire_canvas_do_not_count_as_large_motion():
    e = encoder()
    image = Image.new('RGB', (256, 192), 'white')
    e.encode(image, now=0)
    e.encode(image, now=.4)
    image.putpixel((0, 0), (0, 0, 0))
    image.putpixel((255, 191), (0, 0, 0))
    assert e.encode(image, now=.5)[0][0] == b'F'


def test_oversized_jpeg_falls_back_to_bounded_png(monkeypatch):
    import windows.office_adaptive as module
    monkeypatch.setattr(module.AdaptiveEncoder, '_jpeg', lambda self, image: bytes(1048576))
    e = encoder()
    image = Image.frombytes('RGB', (320, 256), random.Random(1).randbytes(320 * 256 * 3))
    frames = e.encode(image, now=0)
    assert len(frames) > 1
    assert all(kind == b'F' and len(body) <= 65536 for kind, body in frames)
    assert Decoder().apply([body for _, body in frames]).tobytes() == image.tobytes()


@pytest.mark.parametrize('size,cursor', [((4097, 1), (0, 0, False)), ((1, 4097), (0, 0, False)),
    ((5, 5), (5, 0, True)), ((5, 5), (True, 0, True)), ((5, 5), (0, 0, 1))])
def test_adaptive_rejects_invalid_size_or_cursor(size, cursor):
    with pytest.raises(ValueError):
        encoder().encode(Image.new('RGB', size), cursor, now=0)


def test_v_and_f_share_uint32_sequence_including_wrap_and_resize():
    e = encoder()
    e.sequence = 0xfffffffe
    image = Image.new('RGB', (80, 80), 'white')
    assert V_HEADER.unpack_from(e.encode(image, now=0)[0][1])[2] == 0xffffffff
    assert PNG_HEADER.unpack_from(e.encode(image, now=.4)[0][1])[2] == 0
    resized = e.encode(image.resize((81, 80)), now=.5)
    assert resized[0][0] == b'V'
    assert V_HEADER.unpack_from(resized[0][1])[2] == 1


def test_feedback_bounds_hysteresis_history_and_byte_backpressure():
    from windows.office_adaptive import AdaptivePolicy
    p = AdaptivePolicy(max_fps=60)
    initial = p.settings()
    assert initial == (30, 85)
    for seq in range(100):
        p.sent(seq, 1000, now=seq * .2)
        p.drained(1000, .15)
        assert p.ack(seq, now=seq * .2 + .2)
    slow = p.settings()
    assert 1 <= slow[0] < initial[0] <= 60
    assert slow[0] == 1
    assert 65 <= slow[1] < initial[1] <= 92
    assert len(p.history) <= 64
    p.sent(101, 1000, now=21)
    p.drained(1000, .001)
    p.ack(101, now=21.01)
    assert p.settings() == slow  # Recovery needs several good observations.
    for seq in range(102, 140):
        p.sent(seq, 1000, now=seq)
        p.drained(1000, .001)
        p.ack(seq, now=seq + .01)
    assert p.settings()[0] > slow[0]
    assert not p.ack(0, now=141)  # Evicted or forged ACKs never influence policy.
    p.sent(140, 600000, now=140)
    assert not p.can_capture(now=140.01)
    assert p.ack(140, now=140.1)
    assert p.can_capture(now=140.1)
    assert p.outstanding_bytes == 0


def test_feedback_does_not_limit_fast_small_frames_to_two_inflight():
    from windows.office_adaptive import AdaptivePolicy
    p = AdaptivePolicy()
    for seq in range(10):
        assert p.can_capture(now=.001 * seq)
        p.sent(seq, 1000, now=.001 * seq)
    assert p.outstanding_bytes == 10000
    assert p.can_capture(now=119.999)
    with pytest.raises(TimeoutError):
        p.can_capture(now=120)


def test_feedback_cumulative_ack_and_history_stays_bounded_without_ack():
    from windows.office_adaptive import AdaptivePolicy
    p = AdaptivePolicy()
    for seq in range(64):
        p.sent(seq, 100, now=0)
    assert len(p.history) == 64 and not p.can_capture(now=1)
    assert p.ack(63, now=1)
    assert p.outstanding_bytes == 0 and p.can_capture(now=1)


def test_stable_high_rtt_with_fast_pipe_does_not_reduce_fps_or_quality():
    from windows.office_adaptive import AdaptivePolicy
    p = AdaptivePolicy()
    for seq in range(100):
        p.sent(seq, 1000, now=seq)
        p.drained(1000, .001)
        p.ack(seq, now=seq + 1.0)
    assert p.settings()[0] >= 30 and p.settings()[1] >= 85


def test_office_keeps_60hz_after_slow_startup_and_fast_small_updates():
    from windows.office_adaptive import AdaptivePolicy
    p=AdaptivePolicy()
    p.configure_strategy('office')
    assert p.settings()==(60,85)
    samples=[(171594,2.062),(322694,8.312)]+[(4096,.001)]*24
    for seq,(size,elapsed) in enumerate(samples):
        p.sent(seq,size,now=seq*10)
        p.drained(size,elapsed)
        assert p.ack(seq,now=seq*10+elapsed+.5)
        assert p.settings()==(60,85)
    p.sent(99,600000,now=1000)
    assert not p.can_capture(now=1001), 'Office retains bounded outstanding bytes'
    with pytest.raises(TimeoutError):p.can_capture(now=1120)


def test_switching_feedback_strategy_clears_old_pressure_and_respects_maximum():
    from windows.office_adaptive import AdaptivePolicy
    p=AdaptivePolicy(max_fps=48)
    for _ in range(30):p.drained(100000,2)
    assert p.settings()[0]==1
    p.configure_strategy('office')
    assert p.settings()==(48,85)
    p.configure_strategy('auto')
    assert p.settings()==(30,85)
    for _ in range(8):p.drained(4096,.001)
    assert p.settings()[0]>=30


def test_office_incremental_path_compares_pixels_once_and_reuses_owned_snapshot(monkeypatch):
    from PIL import ImageChops
    e=v3('office');image=Image.new('RGB',(1920,1080),'white')
    e.encode(image,now=0)
    baseline=e.encode(image,now=.4)
    d=Decoder();d.apply([body for _,body in baseline])
    original=ImageChops.difference;calls=[]
    def difference(a,b):calls.append(1);return original(a,b)
    monkeypatch.setattr(ImageChops,'difference',difference)
    image.paste('blue',(10,10,30,30))
    frames=e.encode(image,now=.5)
    assert len(calls)==1,'Office must not duplicate the full-screen difference'
    assert e.previous is e.tiles.previous,'Use the TileEncoder-owned immutable snapshot'
    assert d.apply([body for _,body in frames]).tobytes()==image.tobytes()


def test_v3_startup_preview_smaller_native_size_then_pixel_exact_png():
    from PIL import ImageDraw
    image=Image.new('RGB',(1920,1080),'#f9fafb');draw=ImageDraw.Draw(image)
    for i in range(30):
        draw.text((40+(i%2)*900,20+(i//2)*45),f'Assistant thinking: step {i:03d}, cache checks and text update frames',fill='#182638')
    e=v3('office');old_size=len(e._jpeg(image))
    kind,body=e.encode(image,now=0)[0]
    assert kind==b'V' and len(body)<old_size*.75
    decoded=Image.open(io.BytesIO(body[V_HEADER.size:]))
    assert decoded.size==(1920,1080)
    frames=e.encode(image,now=.4)
    assert all(kind==b'F' for kind,_ in frames)
    assert Decoder().apply([packet for _,packet in frames]).tobytes()==image.tobytes()


def test_cursor_only_after_jpeg_keeps_lossy_canvas_until_stable_refinement():
    e = encoder()
    image = Image.new('RGB', (80, 80), 'white')
    assert e.encode(image, now=0)[0][0] == b'V'
    kind, metadata = e.encode(image, (10, 20, True), now=.1)[0]
    assert kind == b'F' and len(metadata) == PNG_HEADER.size
    assert PNG_HEADER.unpack(metadata) == (1, 2, 2, 80, 80, 10, 20, 1, 0, 0)
    assert e.lossy and e.tiles.previous is None
    kind, reset = e.encode(image, (11, 21, True), now=.350)[0]
    assert kind == b'F' and reset[1] & 1
    assert PNG_HEADER.unpack_from(reset)[2] == 3
    assert Decoder().apply([reset]).tobytes() == image.tobytes()


def test_v2_sustained_motion_enters_video_and_stability_repairs_losslessly():
    e = encoder(enable_video=True)
    image = Image.new('RGB', (128, 128), 'white')
    assert e.encode(image, now=0)[0][0] == b'V'
    for timestamp, color in [(.1, 'red'), (.3, 'green'), (.59, 'blue')]:
        assert e.encode(Image.new('RGB', image.size, color), now=timestamp)[0][0] == b'V'
    image = Image.new('RGB', image.size, 'yellow')
    kind, body = e.encode(image, now=.61)[0]
    assert kind == b'H' and body[1] == 3
    kind, body = e.encode(Image.new('RGB', image.size, 'pink'), now=.7)[0]
    assert kind == b'H' and body[1] == 2
    image = Image.new('RGB', image.size, 'pink')
    assert e.encode(image, now=1.19) == []
    frames = e.encode(image, now=1.21)
    assert frames[0][0] == b'F' and frames[0][1][1] & 1
    assert Decoder().apply([body for _, body in frames]).tobytes() == image.tobytes()
    e.close()


@pytest.mark.parametrize('failure', ['oversize', 'exception'])
def test_video_error_or_oversize_never_sends_broken_prediction_chain(monkeypatch, failure):
    from windows.office_video import H264Encoder
    def broken(*args):
        if failure == 'exception':
            raise RuntimeError('synthetic encoder failure')
        return bytes(1048576)
    monkeypatch.setattr(H264Encoder, 'encode', broken)
    e = encoder(enable_video=True)
    for index, color in enumerate(['white', 'red', 'green', 'blue', 'yellow', 'pink']):
        assert e.encode(Image.new('RGB', (80, 80), color), now=index * .3)[0][0] == b'V'
    assert not e.enable_video
    e.configure_video(True)  # A failed session remains disabled even after later config.
    assert not e.enable_video
    e.close()


def test_delivery_reset_unblocks_pure_control_and_accepts_late_ack():
    from windows.office_adaptive import AdaptivePolicy
    policy = AdaptivePolicy()
    policy.sent(1, 600000, now=0)
    assert not policy.can_capture(now=1)
    settings = policy.settings()
    policy.reset_delivery()
    assert policy.can_capture(now=121)
    assert policy.outstanding_bytes == 0
    assert policy.ack(1, now=122)
    assert policy.settings() == settings


def test_active_video_resize_and_coarse_parameter_changes_start_idr_segments():
    e = encoder(enable_video=True)
    for index, color in enumerate(['white', 'red', 'green', 'blue']):
        frames = e.encode(Image.new('RGB', (80, 80), color), now=index * .3)
    assert frames[0][0] == b'H' and frames[0][1][1] == 3
    resized = Image.new('RGB', (81, 83), 'yellow')
    frame = e.encode(resized, now=1)[0]
    assert frame[0] == b'H' and frame[1][1] == 3
    e.policy.quality = 92
    frame = e.encode(Image.new('RGB', resized.size, 'pink'), now=1.2)[0]
    assert frame[0] == b'H' and frame[1][1] == 2  # No per-frame recreation.
    for timestamp, color in [(1.5, 'red'), (1.8, 'blue'), (2.1, 'green'), (2.4, 'pink'), (2.7, 'blue')]:
        assert e.encode(Image.new('RGB', resized.size, color), now=timestamp)[0][1][1] == 2
    frame = e.encode(Image.new('RGB', resized.size, 'red'), now=3.1)[0]
    assert frame[0] == b'H' and frame[1][1] == 3
    e.close()


def test_requested_reset_preserves_sequence_and_resends_unchanged_pixels():
    e = encoder(enable_video=True)
    for index, color in enumerate(['white', 'red', 'green', 'blue']):
        image = Image.new('RGB', (80, 80), color)
        frames = e.encode(image, now=index * .3)
    assert frames[0][0] == b'H'
    sequence = e.sequence
    assert e.encode(image, now=1) == []
    e.request_reset()
    assert e.sequence == sequence
    kind, body = e.encode(image, now=1.1)[0]
    assert kind == b'V' and body[1] == 3
    assert V_HEADER.unpack_from(body)[2] == sequence + 1
    e.close()


def test_costly_quarter_screen_noise_enters_video_but_cheap_ai_loop_keeps_png():
    e = encoder(enable_video=True)
    image = Image.new('RGB', (640, 480), 'white')
    e.encode(image, now=0)
    e.encode(image, now=.6)
    randomizer = random.Random(22)
    kinds = []
    for index in range(15):
        image.paste(Image.frombytes('RGB', (320, 240), randomizer.randbytes(320 * 240 * 3)), (0, 0))
        kinds.append(e.encode(image, now=.7 + index * .1)[0][0])
    assert b'H' in kinds and kinds[-1] == b'H'
    e.close()
    cheap = encoder(enable_video=True)
    image = Image.new('RGB', (640, 480), 'white')
    cheap.encode(image, now=0)
    cheap.encode(image, now=.6)
    for index in range(20):
        image.paste('blue' if index % 2 else 'white', (0, 0, 320, 240))
        frames = cheap.encode(image, now=.7 + index * .1)
        assert all(kind == b'F' for kind, _ in frames)
    cheap.close()


def test_slow_delivery_gap_is_not_mistaken_for_observed_stability(monkeypatch):
    from windows.office_video import H264Encoder
    monkeypatch.setattr(H264Encoder, 'encode', lambda *args: b'\0\0\0\1\x65\x01')
    e = encoder(enable_video=True)
    assert e.encode(Image.new('RGB', (80, 80), 'white'), now=0)[0][0] == b'V'
    assert e.encode(Image.new('RGB', (80, 80), 'red'), now=1)[0][0] == b'V'
    assert e.encode(Image.new('RGB', (80, 80), 'blue'), now=12)[0][0] == b'H'
    e.close()
    observed = encoder(enable_video=True)
    image = Image.new('RGB', (80, 80), 'white')
    observed.encode(image, now=0)
    image = Image.new('RGB', (80, 80), 'red')
    observed.encode(image, now=1)
    observed.encode(image, now=10)  # Actually observed static pixels reset motion.
    assert observed.encode(Image.new('RGB', image.size, 'blue'), now=12)[0][0] == b'V'
    observed.close()


def test_cheap_quarter_palette_over_expensive_static_background_stays_png():
    image = Image.frombytes('RGB', (640, 360), random.Random(8).randbytes(640 * 360 * 3))
    image.paste('white', (0, 0, 200, 180))
    e = encoder(enable_video=True)
    assert e.encode(image, now=0)[0][0] == b'V'
    assert all(kind == b'F' for kind, _ in e.encode(image, now=.6))
    incremental_bytes = independent_jpeg_bytes = 0
    for index in range(18):
        image.paste('blue' if index % 2 else 'red', (0, 0, 200, 180))
        frames = e.encode(image, now=.7 + index * .1)
        assert frames and all(kind == b'F' for kind, _ in frames)
        incremental_bytes += sum(len(body) for _, body in frames)
        independent_jpeg_bytes += len(e._jpeg(image))
    assert incremental_bytes < independent_jpeg_bytes // 20
    e.close()


def v3(strategy='office', limit_kbps=1024):
    e = encoder(enable_video=True)
    e.configure_strategy(strategy, limit_kbps)
    return e


def noise(seed, size=(320, 240)):
    return Image.frombytes('RGB', size, random.Random(seed).randbytes(size[0] * size[1] * 3))


def test_v3_office_never_repeats_jpeg_for_motion_and_reset_keeps_sequence():
    e = v3()
    assert e.encode(noise(0), now=0)[0][0] == b'V'
    assert e.diagnostics() == {'codec': 'jpeg', 'reason': 'first_frame'}
    d = Decoder()
    for index in range(1, 8):
        image = noise(index)
        frames = e.encode(image, now=index * .1)
        assert frames and {kind for kind, _ in frames} == {b'F'}
        assert d.apply([body for _, body in frames]).tobytes() == image.tobytes()
        assert e.diagnostics() == {'codec': 'png', 'reason': 'office'}
    sequence = e.sequence
    e.request_reset()
    assert e.encode(image, now=2)[0][0] == b'V'
    assert e.sequence == sequence + 1
    e.close()


@pytest.mark.parametrize('strategy', ['office', 'auto', 'video'])
def test_v3_cheap_ai_over_noisy_background_remains_png(strategy):
    e = v3(strategy)
    image = noise(20, (640, 360))
    image.paste('white', (0, 0, 200, 180))
    e.encode(image, now=0)
    e.encode(image, now=.4)
    for index in range(30):
        image.paste('blue' if index % 2 else 'red', (0, 0, 200, 180))
        frames = e.encode(image, now=.5 + index * .1)
        assert frames and {kind for kind, _ in frames} == {b'F'}
    assert not e.video_failed
    assert e.diagnostics()['codec'] == 'png'
    snapshot = e.diagnostics()
    snapshot['codec'] = 'mutated'
    assert e.diagnostics()['codec'] == 'png'
    e.close()


def test_v3_auto_large_cost_enters_h_before_sending_full_png_and_resets_on_exit(monkeypatch):
    from windows.office_video import H264Encoder
    monkeypatch.setattr(H264Encoder, 'encode', lambda *args: b'\0\0\0\1\x65\x01')
    e = v3('auto')
    e.sequence = 0xfffffffd
    image = Image.new('RGB', (640, 480), 'white')
    assert e.encode(image, now=0)[0][0] == b'V'
    assert e.encode(image, now=.4)[0][0] == b'F'
    image = noise(1, image.size)
    frames = e.encode(image, now=.5)
    assert frames[0][0] == b'H' and frames[0][1][1] == 3
    assert e.sequence == 0
    assert e.diagnostics() == {'codec': 'h264', 'reason': 'motion_cost'}
    # Tiny H bytes must not be treated as cheap PNG.
    for index in range(2, 5):
        image = noise(index, image.size)
        assert e.encode(image, now=.5 + index * .1)[0][0] == b'H'
    assert e.encode(image, now=1) == []
    assert e.encode(image, now=2.8) == []  # Needs observed quiet for two seconds.
    frames = e.encode(image, now=3.01)
    assert frames[0][0] == b'F' and frames[0][1][1] & 1
    assert Decoder().apply([body for _, body in frames]).tobytes() == image.tobytes()
    assert e.diagnostics() == {'codec': 'png', 'reason': 'sparse_motion'}
    e.close()


@pytest.mark.parametrize('failure', ['encode', 'decode'])
def test_v3_video_failure_returns_lossless_office_without_jpeg_loop(monkeypatch, failure):
    from windows.office_video import H264Encoder
    def encode_image(*args):
        if failure == 'encode':
            raise RuntimeError('synthetic encoder failure')
        return b'\0\0\0\1\x65\x01'
    monkeypatch.setattr(H264Encoder, 'encode', encode_image)
    e = v3('video')
    image = Image.new('RGB', (640, 480), 'white')
    e.encode(image, now=0)
    e.encode(image, now=.4)
    frames = e.encode(noise(1, image.size), now=.5)
    if failure == 'decode':
        assert frames[0][0] == b'H'
        e.configure_video(False, decode_failed=True)
    for index in range(2, 7):
        image = noise(index, image.size)
        frames = e.encode(image, now=index * .5)
        assert frames and {kind for kind, _ in frames} == {b'F'}
        assert e.diagnostics() == {'codec': 'png', 'reason': 'video_' + failure + '_failed'}
    e.configure_video(True)
    assert not e.enable_video
    e.close()


@pytest.mark.parametrize('strategy', ['auto', 'video'])
def test_slow_png_after_decoder_failure_uses_independent_motion_frames_then_exact_repair(strategy):
    e = v3(strategy, 4096)
    try:
        size = (640, 480)
        e.configure_video(False, decode_failed=True)
        base = e.encode(noise(41, size), now=0)
        assert base[0][0] == b'F' and base[0][1][1] & 1
        e.policy.png_delivered(.749)
        assert e.encode(noise(42, size), now=1)[0][0] == b'F'
        e.policy.png_delivered(.8)
        for i in (2, 3):
            current = noise(41+i, size)
            [(kind, body)] = e.encode(current, (7, 12, True), now=i)
            assert kind == b'V' and len(body) < sum(len(b) for _, b in base) // 2
            assert V_HEADER.unpack_from(body)[3:8] == (*size, 7, 12, 1)
            assert Image.open(io.BytesIO(body[V_HEADER.size:])).size == size
        assert not e.encode(current, (7, 12, True), now=3.1)
        repair = e.encode(current, (7, 12, True), now=3.5)
        assert repair[0][0] == b'F' and repair[0][1][1] & 1
        assert Decoder().apply([body for _,body in repair]).tobytes() == current.tobytes()
        current.putpixel((5,5), (0,0,0))
        assert e.encode(current, now=4)[0][0] == b'F'
        e.configure_strategy('office', 4096)
        assert e.encode(noise(47, size), now=5)[0][0] == b'F'
        e.policy.reset_delivery()
        assert not e.policy.slow_png()
    finally:
        e.close()


@pytest.mark.parametrize('strategy,rate', [('bad', 1024), ('auto', 100), ('office', True)])
def test_strategy_rejects_invalid_configuration(strategy, rate):
    with pytest.raises(ValueError):
        encoder().configure_strategy(strategy, rate)


@pytest.mark.parametrize('rate,maximum', [(256, 1000000), (512, 1000000),
                                        (1024, 1024000), (2048, 2048000), (4096, 4096000)])
def test_v3_coarse_h264_bitrate_respects_cap_or_documented_cpu_minimum(monkeypatch, rate, maximum):
    from windows.office_video import H264Encoder
    monkeypatch.setattr(H264Encoder, 'encode', lambda *args: b'\0\0\0\1\x65\x01')
    e = v3('video', rate)
    e.encode(Image.new('RGB', (640, 480)), now=0)
    e.encode(Image.new('RGB', (640, 480)), now=.4)
    assert e.encode(noise(2, (640, 480)), now=.5)[0][0] == b'H'
    assert 1000000 <= e.video_parameters[2] <= maximum
    e.close()


def test_v3_obvious_noise_uses_bounded_png_probe_before_h(monkeypatch):
    from windows.office_delta import TileEncoder
    from windows.office_video import H264Encoder
    monkeypatch.setattr(H264Encoder, 'encode', lambda *args: b'\0\0\0\1\x65\x01')
    e = v3('auto')
    image = Image.new('RGB', (1280, 720), 'white')
    e.encode(image, now=0)
    e.encode(image, now=.4)
    # Selection must precede full-canvas PNG encoding, not merely its send.
    def full_png_forbidden(*args):
        pytest.fail('full PNG encoded before obvious expensive motion decision')
    monkeypatch.setattr(TileEncoder, 'encode', full_png_forbidden)
    assert e.encode(noise(4, image.size), now=.5)[0][0] == b'H'
    e.close()


def test_v3_leaving_h_on_strategy_or_geometry_repairs_with_full_png(monkeypatch):
    from windows.office_video import H264Encoder
    monkeypatch.setattr(H264Encoder, 'encode', lambda *args: b'\0\0\0\1\x65\x01')
    for geometry_change in [False, True]:
        e = v3('video')
        image = Image.new('RGB', (640, 480), 'white')
        e.encode(image, now=0)
        e.encode(image, now=.4)
        image = noise(4, image.size)
        assert e.encode(image, now=.5)[0][0] == b'H'
        if geometry_change:
            image = image.resize((641, 481))
        else:
            e.configure_strategy('office', 1024)
        frames = e.encode(image, now=.51)
        assert frames[0][0] == b'F' and frames[0][1][1] & 1
        assert Decoder().apply([body for _, body in frames]).tobytes() == image.tobytes()
        e.close()


@pytest.mark.parametrize('case', ['steady', 'two_samples', 'gap', 'pending', 'new_wheel',
                                  'changed', 'no_wheel', 'constrained', 'legacy', 'mobile', 'small_budget'])
def test_only_verified_pc_scroll_stillness_can_exit_avc_early(monkeypatch, case):
    from windows.office_video import H264Encoder
    monkeypatch.setattr(H264Encoder, 'encode', lambda *args: b'\0\0\0\1\x65\x01')
    e = v3('auto', 1024 if case == 'small_budget' else 4096)
    e.pc_cadence = e.dict_tiles = e.pc_tiles = case not in ('legacy', 'mobile')
    e.mobile_tiles = case == 'mobile'
    still = Image.new('RGB', (640, 480), 'white')
    try:
        e.encode(still, now=0)
        e.encode(still, now=.4)
        page = noise(7, still.size)
        assert e.encode(page, now=2.0)[0][0] == b'H'
        wheel = None if case == 'no_wheel' else 1.98
        assert not e.encode(page, now=2.04, last_scroll=wheel)
        if case != 'two_samples':
            assert not e.encode(page, now=2.07 if case == 'gap' else 2.14, last_scroll=wheel)
        if case == 'pending':
            monkeypatch.setattr(e.policy, 'delivery', lambda: (1, 31, False))
        if case == 'constrained':
            monkeypatch.setattr(e.policy, 'constrained', lambda: True)
        if case == 'new_wheel':
            wheel = 2.25
        if case == 'changed':
            page = noise(8, still.size)
        frames = e.encode(page, now=2.27, last_scroll=wheel)
        if case == 'steady':
            assert frames and frames[0][0] == b'F'
            assert Decoder().apply([p for _, p in frames]).tobytes() == page.tobytes()
            assert not e.encode(page, now=2.30, last_scroll=wheel)
        else:
            assert e.video_encoder is not None
            assert all(kind == b'H' for kind, _ in frames)
    finally:
        e.close()


@pytest.mark.parametrize('reason', ['settled', 'no_wheel', 'video', 'stale', 'debt',
                                   'route', 'changed_again', 'still_scrolling', 'low_rate'])
def test_auto_finishes_a_scroll_only_after_observed_stillness(monkeypatch, reason):
    from windows.office_video import H264Encoder
    monkeypatch.setattr(H264Encoder, 'encode', lambda *args: b'\0\0\0\1\x65\x01')
    e = v3('video' if reason == 'video' else 'auto', 1024 if reason == 'low_rate' else 4096)
    e.pc_cadence = e.dict_tiles = e.pc_tiles = True
    first = Image.new('RGB', (640, 480), 'white')
    try:
        e.encode(first, now=0)
        e.encode(first, now=.4)
        image = noise(4, first.size)
        assert e.encode(image, now=2.0)[0][0] == b'H'
        wheel = {'no_wheel': None, 'stale': .5}.get(reason, 1.99)
        # One late sample is not evidence that the whole gap was still.
        assert e.encode(image, now=2.10, last_scroll=wheel) == []
        assert e.encode(image, now=2.39, last_scroll=wheel) == []
        if reason == 'debt':
            monkeypatch.setattr(e.policy, 'delivery', lambda: (2, 90, False))
        if reason == 'route':
            monkeypatch.setattr(e.policy, 'constrained', lambda: True)
        if reason == 'changed_again':
            image = noise(5, image.size)
        if reason == 'still_scrolling':
            wheel = 2.59
        frames = e.encode(image, now=2.60, last_scroll=wheel)
        if reason == 'settled':
            assert frames and frames[0][0] == b'F'
            assert Decoder().apply([body for _, body in frames]).tobytes() == image.tobytes()
            assert not e.encode(image, now=2.62, last_scroll=wheel)
        else:
            assert e.video_encoder is not None
            assert all(kind == b'H' for kind, _ in frames)
    finally:
        e.close()


def test_v3_motion_observation_hysteresis_ignores_sampling_gap(monkeypatch):
    from windows.office_video import H264Encoder
    monkeypatch.setattr(H264Encoder, 'encode', lambda *args: b'\0\0\0\1\x65\x01')
    e = v3('auto', 4096)
    image = Image.new('RGB', (640, 480), 'white')
    e.encode(image, now=0)
    e.encode(image, now=.4)
    # Quarter-screen noise is expensive but below severe immediate-entry cost.
    for timestamp, seed in [(.5, 1), (.8, 2), (1.9, 3)]:
        image.paste(noise(seed, (160, 120)), (0, 0))
        assert e.encode(image, now=timestamp)[0][0] == b'F'
    image.paste(noise(4, (160, 120)), (0, 0))
    assert e.encode(image, now=12)[0][0] == b'H'
    e.close()


def test_v3_normal_video_disable_is_reversible_and_resets_pixels(monkeypatch):
    from windows.office_video import H264Encoder
    monkeypatch.setattr(H264Encoder, 'encode', lambda *args: b'\0\0\0\1\x65\x01')
    e = v3('video')
    image = Image.new('RGB', (640, 480), 'white')
    e.encode(image, now=0)
    e.encode(image, now=.4)
    image = noise(4, image.size)
    assert e.encode(image, now=.5)[0][0] == b'H'
    e.configure_video(False)
    frames = e.encode(image, now=.51)
    assert frames[0][0] == b'F' and frames[0][1][1] & 1
    assert not e.video_failed
    assert e.diagnostics()['reason'] == 'sparse_motion'
    e.configure_video(True)
    assert e.enable_video
    assert e.encode(noise(5, image.size), now=3)[0][0] == b'H'
    e.close()


def test_v3_lowered_bitrate_cap_restarts_idr_immediately(monkeypatch):
    from windows.office_video import H264Encoder
    monkeypatch.setattr(H264Encoder, 'encode', lambda *args: b'\0\0\0\1\x65\x01')
    e = v3('video', 4096)
    image = Image.new('RGB', (640, 480), 'white')
    e.encode(image, now=0)
    e.encode(image, now=.4)
    e.encode(noise(4, image.size), now=.5)
    assert e.video_parameters[2] == 2000000
    e.configure_strategy('video', 1024)
    kind, body = e.encode(noise(5, image.size), now=.51)[0]
    assert kind == b'H' and body[1] == 3
    assert e.video_parameters[2] <= 1024000
    e.close()


def test_v3_real_cpu_h264_chain_and_lossless_exit_are_decodable():
    import av
    e = v3('video')
    image = Image.new('RGB', (321, 241), 'white')
    e.encode(image, now=0)
    e.encode(image, now=.4)
    decoder = av.CodecContext.create('h264', 'r')
    sequences = []
    for index in range(4):
        image = noise(index, image.size)
        kind, body = e.encode(image, now=.5 + index * .1)[0]
        assert kind == b'H'
        fields = V_HEADER.unpack_from(body)
        sequences.append(fields[2])
        frames = decoder.decode(av.Packet(body[V_HEADER.size:]))
        assert len(frames) == 1
        assert frames[0].key_frame == (index == 0)
        assert (frames[0].width, frames[0].height) == (322, 242)
    assert sequences == [3, 4, 5, 6]
    e.encode(image, now=.9)
    repaired = e.encode(image, now=3)
    assert repaired[0][0] == b'F' and repaired[0][1][1] & 1
    assert PNG_HEADER.unpack_from(repaired[0][1])[2] == 7
    assert Decoder().apply([body for _, body in repaired]).tobytes() == image.tobytes()
    e.close()


def test_v3_active_video_returns_to_png_for_cheap_changed_pixels_after_hysteresis(monkeypatch):
    from windows.office_video import H264Encoder
    monkeypatch.setattr(H264Encoder, 'encode', lambda *args: b'\0\0\0\1\x65\x01')
    e = v3('auto')
    image = Image.new('RGB', (640, 480), 'white')
    e.encode(image, now=0)
    e.encode(image, now=.4)
    image = noise(4, image.size)
    assert e.encode(image, now=.5)[0][0] == b'H'
    image.paste('white', (0, 0, 128, 128))
    assert e.encode(image, now=.6)[0][0] == b'H'
    for index in range(1, 20):
        image.paste('red' if index % 2 else 'blue', (0, 0, 128, 128))
        assert e.encode(image, now=.6 + index * .1)[0][0] == b'H'
    image.paste('green', (0, 0, 128, 128))
    frames = e.encode(image, now=2.61)
    assert frames[0][0] == b'F' and frames[0][1][1] & 1
    d = Decoder()
    assert d.apply([body for _, body in frames]).tobytes() == image.tobytes()
    for index in range(5):
        image.paste('red' if index % 2 else 'blue', (0, 0, 128, 128))
        frames = e.encode(image, now=2.7 + index * .1)
        assert frames and {kind for kind, _ in frames} == {b'F'}
        assert d.apply([body for _, body in frames]).tobytes() == image.tobytes()
    e.close()

def test_video_window_limits_presentation_debt_even_for_small_pictures():
    from windows.office_adaptive import AdaptivePolicy
    p = AdaptivePolicy()
    p.configure_strategy('auto')
    p.sent(1, 90000, now=0, preview=True)
    assert p.ack(1, now=.22)
    for seq in range(2, 5):
        assert p.can_capture(.25, video=True)
        p.sent(seq, 1100, now=.25)
    assert not p.can_capture(.4, video=True), 'A large cold preview is not proof of a slow route'
    assert p.can_capture(.4), 'PNG updates retain their existing window'
    assert p.ack(4, now=.28)
    for seq in range(5, 8):
        assert p.can_capture(.3, video=True)
        p.sent(seq, 1210, now=.3)
    assert not p.can_capture(.35, video=True)
    assert p.ack(5, now=.36) and p.can_capture(.36, video=True)
    with pytest.raises(TimeoutError):
        p.can_capture(121, video=True)


def test_video_window_keeps_steady_long_distance_pipeline_and_byte_limit():
    from windows.office_adaptive import AdaptivePolicy, MAX_OUTSTANDING_BYTES
    p = AdaptivePolicy(30)
    p.configure_strategy('video')
    for seq in range(1, 8):
        p.sent(seq, 1150, now=seq*.5)
        assert p.ack(seq, now=seq*.5+.42)
    for i in range(12):
        assert p.can_capture(4+i*.033, video=True)
        p.sent(8+i, 8700, now=4+i*.033)
    assert p.ack(19, now=4+.363+.42)
    p.sent(20, MAX_OUTSTANDING_BYTES, now=5)
    assert not p.can_capture(5.01, video=True)

def test_first_decoder_start_is_not_an_excuse_for_a_permanent_half_megabit_limit():
    from windows.office_adaptive import AdaptivePolicy
    p=AdaptivePolicy()
    p.configure_strategy('auto')
    p.sent(1, 25000, now=0, preview=True)
    assert p.ack(1, now=.022)
    for seq in range(2,5):
        p.sent(seq, 8192, now=.03*seq, video=True)
    assert not p.can_capture(.6,video=True)
    for seq in range(2,5):
        assert p.ack(seq, now=.72+.04*seq)
    assert not p.constrained() and p.settings()[0]>=30
    assert p.delivery()[1] >= 700
    # Sustained latency beyond decoder warmup must still engage the limiter.
    p.sent(5,8192,now=1,video=True)
    assert p.ack(5,now=1.65) and p.constrained()
    p.reset_delivery()
    p.sent(6,8192,now=2,video=True)
    p.drained(8192,.38)
    p.ack(6,now=2.65)
    assert p.constrained()


def test_dense_video_probes_are_amortized_but_sparse_corners_cannot_pin_video(monkeypatch):
    from windows.office_video import H264Encoder
    monkeypatch.setattr(H264Encoder, "encode", lambda *args: b"\0\0\0\1\x65\x01")
    size = (640, 360)
    e = v3('auto',4096)
    e.mobile_tiles = True
    try:
        still = Image.new('RGB',size,'black')
        e.encode(still, now=0)
        initial = noise(32, size)
        assert e.encode(initial, now=.1)[0][0] == b'H'
        # Ongoing textured motion may skip a full comparison for half a second.
        assert e._known_motion(noise(33, size), now=.55)
        assert not e._known_motion(noise(34, size), now=.85)
        # Sparse edits at opposite corners span the canvas but are cheap.
        for i in range(25):
            value = 'red' if i%2 else 'blue'
            initial.paste(value,(0,0,16,16))
            initial.paste(value,(624,344,640,360))
            assert not e._known_motion(initial, now=.13+i*.1)
            e.encode(initial, now=.13+i*.1)
        assert e.video_encoder is None
        assert e.diagnostics()['codec'] == 'png'
    finally:
        e.close()


def test_video_routes_limit_decode_debt_without_penalizing_long_paths():
    from windows.office_adaptive import AdaptivePolicy
    p = AdaptivePolicy()
    p.configure_strategy("auto")
    # A slow display may have no faster sample than 310 ms even on a LAN.
    for seq in range(1, 10):
        p.sent(seq, 9000, now=seq/2, video=True)
        p.ack(seq, now=seq/2+.31)
    for seq in range(10, 13):
        assert p.can_capture(6, video=True, route_ms=6)
        p.sent(seq, 9000, now=6, video=True)
    assert not p.can_capture(6.1, video=True, route_ms=6)
    assert p.can_capture(6.1, video=True, route_ms=310)
    assert p.can_capture(6.1, video=True)
    assert p.can_capture(6.1, route_ms=6)
    assert p.ack(10, now=6.31)
    assert p.can_capture(6.31, video=True, route_ms=6)
