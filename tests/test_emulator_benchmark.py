"""Unit checks for the reporting code. Do not start ADB or any GUI."""
import pytest

from tests.office_emulator_benchmark import Lab, interval, local_target, quantile, sections_for, verify_delivery


def test_editor_reference_is_exact_and_skips_only_the_two_moving_bands():
    from tests.office_emulator_benchmark import Settings, Workload, editor_reference
    scene = Workload(Settings(), 'coding')
    digest = editor_reference(scene.base)
    for tick in (0, 31, 167, 334):
        frame, _ = scene.frame(tick)
        assert editor_reference(frame) == digest
    for y in (68, 543, 608, 1079):
        image = scene.base.copy()
        image.putpixel((1919,y), (0,0,1))
        assert editor_reference(image) != digest
    with pytest.raises(ValueError):
        editor_reference(scene.base.resize((960,540)))


def test_benchmark_verifies_actual_delivery_instead_of_a_retained_preview():
    assert sections_for('video-to-code') == ((0, 'video-full'), (10, 'coding'))
    intervals = [dict(scene='static', start=2, end=7), dict(scene='coding', start=8, end=20)]
    pixels = [(t, 'F', 56, True, False) for t in range(8, 20)]
    feedback = [(t+.5, t, 500, 1) for t in range(8, 20)]
    sample = dict(rtt_ms=500, steady=intervals, packets=pixels, ack=feedback)
    verify_delivery(sample)
    for bad in ([], pixels[:3], pixels[:3]+pixels[-3:], [(t, 'F', 24, False, False) for t in range(8,20)]):
        with pytest.raises(RuntimeError, match='coding .pixels'):
            verify_delivery(dict(sample, packets=bad))
    with pytest.raises(RuntimeError, match='coding .feedback'):
        verify_delivery(dict(sample, ack=feedback[:3]))
    verify_delivery(dict(sample, ack=[]), switching=True)


@pytest.mark.parametrize("serial", ["", "-d", "device", "emulator-0", "192.0.2.1:5555", "127.0.0.1:65536"])
def test_target_must_be_an_explicit_local_emulator(serial):
    with pytest.raises(ValueError):
        local_target(serial,5188)


def test_rejects_wrong_guest_before_instrumentation(monkeypatch):
    commands = []
    def execute(_, *args):
        commands.append(args)
        return "1" if args[-1]=="ro.kernel.qemu" else "different"
    monkeypatch.setenv("ANDROID_HOME", "test-only")
    monkeypatch.setattr(Lab, "execute", execute)
    with pytest.raises(RuntimeError):
        Lab("emulator-5670", 5188)
    assert [c[1] for c in commands] == ["getprop","getprop"]


def test_frame_envelopes_and_acknowledged_updates_are_separate():
    packets = [(0,'V',60000,True,True), (1,'F',24,False,False), (2,'H',1976,True,True), (3,'H',230,True,False)]
    ack = [(1.1,2,12.1,0), (3,3,119.0,0)]
    stats = interval(packets,ack,1,3)
    assert stats['media_kB_s']==1 and stats['envelopes_s']==1
    assert stats['pixel_envelopes_s']==.5 and stats['acknowledgments_s']==.5
    assert stats['video']==1 and stats['send_to_ack_p95_ms']==12.1
    assert interval([],[],1,2)['send_to_ack_p50_ms'] is None
    assert quantile([12,10,11,6,7],.5)==10
    with pytest.raises(ValueError):
        interval([],[],1,1)



def test_link_models_shared_capacity_but_pipelines_propagation():
    from tests.office_emulator_benchmark import Direction
    direction = Direction(50, 1000)
    # Two different sessions may fill the same link in the same clock tick.
    # 1250 bytes occupy 10 ms. Propagation overlaps across both messages.
    assert direction.due(1250, 2.0) == pytest.approx(2.060)
    assert direction.due(1250, 2.0) == pytest.approx(2.070)
    assert direction.due(1250, 3.0) == pytest.approx(3.060)
    assert direction.total == 3750
    assert Direction(0, 0).due(2000, 2.0) == 2.0
    for bad in (-1, 50001):
        with pytest.raises(ValueError):
            Direction(0, bad)
        with pytest.raises(ValueError):
            Direction(bad, 0)


def test_synthetic_link_keeps_bytes_in_order_and_eof_after_the_last_packet():
    import socket
    import time
    from tests.office_emulator_benchmark import SyntheticLink
    guest, host = socket.socketpair()
    with guest, host:
        guest.settimeout(3)
        model = SyntheticLink(60, 4096)
        with model.attach(host) as app:
            app.settimeout(3)
            start = time.perf_counter()
            payload = b"test" * 4096
            guest.sendall(b"call")
            assert app.recv(4) == b"call"
            app.sendall(payload)
            app.shutdown(socket.SHUT_WR)
            received = bytearray()
            while True:
                packet = guest.recv(8192)
                if not packet:
                    break
                received.extend(packet)
            assert received == payload
            assert time.perf_counter() - start >= .085
            assert model.down.total == len(payload) and model.up.total == 4


def test_transition_trial_requires_the_original_session_and_paired_releases():
    from tests.office_emulator_benchmark import verify_switches
    info = dict(switched='true', bounced='true', paused='true')
    expected = dict(type='text', text='Handy 端侧合成校验')
    held = [dict(type='key', code=17, down=True), dict(type='button', button=1, down=True)]
    released = [dict(item,down=False) for item in reversed(held)]
    valid = [expected,*held,*released,expected,expected]
    verify_switches(info, [True,False,True], valid)
    for broken in ([expected,*held,expected], [*valid,dict(type='move_abs',x=0,y=0)],
                   [*valid,dict(type='text',text='wrong')], [*valid,held[0]]):
        with pytest.raises(RuntimeError):
            verify_switches(info, [True,False,True], broken)
    for configs in ([True],[True,False],[True,False,True,False]):
        with pytest.raises(RuntimeError):
            verify_switches(info, configs, valid)
    with pytest.raises(RuntimeError):
        verify_switches(dict(info,bounced="false"), [True,False,True], valid)


def test_busy_coding_fixture_changes_actual_pixels_with_the_pointer_parked():
    from PIL import ImageChops
    from tests.office_emulator_benchmark import Capture

    source = Capture('coding', avatar_fps=30, fixed_pointer=True)
    first, position = source.frame_at(0)
    second, other = source.frame_at(1)
    assert position == other and position[2] is False
    assert ImageChops.difference(first, second).getbbox()
    # At the normal 12 Hz avatar cadence the first pair differs only in pointer data.
    default = Capture('coding')
    first, position = default.frame_at(0)
    second, other = default.frame_at(1)
    assert position != other
    assert ImageChops.difference(first, second).getbbox() is None


def test_prepared_motion_excludes_picture_construction_and_never_duplicates_a_turn(monkeypatch):
    from tests import office_emulator_benchmark as fixture
    calls = []

    class Source:
        def __init__(self, spec, key):
            assert key == "video-full"
        def frame(self, index):
            calls.append(index)
            return index, (0, 0, True)

    monkeypatch.setattr(fixture, "Workload", Source)
    source = fixture.Capture("video-full", source_fps=60, fixed_pointer=True, prepared_motion=True)
    assert len(calls) == 16
    frames = [source.frame_at(i)[0] for i in range(92)]
    assert len(calls) == 16
    assert frames[:30] == list(range(16)) + list(range(14,0,-1))
    assert all(abs(a-b) == 1 for a,b in zip(frames, frames[1:]))
    source.close()
    assert not source.prepared
    for name in ("static", "coding", "mixed"):
        with pytest.raises(ValueError):
            fixture.Capture(name, fixed_pointer=True, prepared_motion=True)
    with pytest.raises(ValueError):
        fixture.Capture("video-full", prepared_motion=True)


def test_sixty_hz_is_unique_pixel_work_and_keeps_transition_timestamps_in_seconds():
    from tests.office_emulator_benchmark import Capture
    from PIL import ImageChops
    source = Capture('coding', source_fps=60, avatar_fps=60, fixed_pointer=True)
    samples = [source.frame_at(i) for i in range(6)]
    assert all(p == (0, 0, False) for _, p in samples)
    assert all(ImageChops.difference(a[0], b[0]).getbbox() for a, b in zip(samples, samples[1:]))
    # A real 30 Hz animation must not become a 60 Hz animation with 2x speed.
    control = Capture('coding', source_fps=60, avatar_fps=30, fixed_pointer=True)
    assert ImageChops.difference(control.frame_at(0)[0], control.frame_at(1)[0]).getbbox() is None
    mixed = Capture('video-to-code', source_fps=60)
    seconds, scene = mixed.segments[1]
    assert mixed.scenes[scene].spec.fps == 60
    assert mixed.frame_at(seconds * 60)[0] == mixed.scenes[scene].frame(0)[0]


@pytest.mark.parametrize('rate', [0, 1, 24, 59.94, 61, True])
def test_hfr_fixture_only_accepts_real_30_and_60_hz_clock_modes(rate):
    from tests.office_emulator_benchmark import Capture
    with pytest.raises(ValueError):
        Capture('coding', source_fps=rate)


@pytest.mark.parametrize('fps', [0, -1, 31, True, 2.5])
def test_fixture_rejects_impossible_avatar_frequency(fps):
    from tests.office_emulator_benchmark import Capture
    with pytest.raises(ValueError):
        Capture('coding', avatar_fps=fps)


def test_synthetic_echo_waits_for_a_complete_click_and_preserves_cached_pixels():
    from tests.office_emulator_benchmark import Capture, EchoInput
    sink = EchoInput()
    source = Capture('static', echo=sink)
    initial, _ = source.frame_at(0)
    before = source.scenes['static'].base.getpixel((32,32))
    assert initial.getpixel((32,32)) == (0,0,255)
    sink.apply(dict(type='move_abs',x=2048,y=2048))
    sink.apply(dict(type='button',button=1,down=True))
    sink.apply(dict(type='button',button=1,down=False))
    assert source.frame_at(0)[0].getpixel((32,32)) == (0,0,255)
    sink.apply(dict(type='move_abs',x=32,y=32))
    sink.apply(dict(type='button',button=1,down=True))
    assert source.frame_at(1)[0].getpixel((32,32)) == (0,0,255)
    sink.apply(dict(type='button',button=1,down=False))
    red, _ = source.frame_at(2)
    assert red.getpixel((32,32)) == (255,0,0)
    sink.apply(dict(type='button',button=3,down=True))
    sink.apply(dict(type='button',button=3,down=False))
    green, _ = source.frame_at(3)
    assert green.getpixel((32,32)) == (0,255,0)
    assert red.getpixel((32,32)) == (255,0,0)
    assert initial.getpixel((32,32)) == (0,0,255)
    assert source.scenes['static'].base.getpixel((32,32)) == before


def test_echo_matches_render_timings_to_real_pairs_and_rejects_missing_samples():
    from tests.office_emulator_benchmark import verify_echo
    def pair(b):
        return [dict(type='move_abs',x=32,y=32), dict(type='button',button=b,down=True),
                dict(type='button',button=b,down=False)]
    seq = pair(1)+pair(3)+pair(1)+pair(3)
    info = dict(echoUs='22564,30000,40000,50000',side='true',v4='true',echoPending='false',echoFailed='false')
    got = verify_echo(info, seq)
    assert got['samples']==4 and got['p50_ms']==30 and got['p95_ms']==50
    assert got['left_p50_ms']==22.56 and got['right_p50_ms']==30
    for bad in [seq[:-1],seq[3:],seq+pair(1),pair(3)*4,seq+[dict(type='text',text='invalid')]]:
        with pytest.raises(RuntimeError):
            verify_echo(info,bad)
    for value in ['', '0,1,1,1', '200,300,400', '1,2,3,NaN']:
        with pytest.raises(RuntimeError):
            verify_echo(dict(info,echoUs=value),seq)
    with pytest.raises(RuntimeError):
        verify_echo(dict(info,side='false'),seq)
    with pytest.raises(RuntimeError):
        verify_echo(dict(info,v4='false'),seq)
    with pytest.raises(RuntimeError):
        verify_echo(dict(info,echoPending='true'),seq)
    with pytest.raises(RuntimeError):
        verify_echo(dict(info,echoFailed='true'),seq)
    with pytest.raises(RuntimeError):
        verify_echo(info,[dict(seq[0],y=2048),*seq[1:]])
    with pytest.raises(RuntimeError):
        verify_echo(info,seq[1:])
