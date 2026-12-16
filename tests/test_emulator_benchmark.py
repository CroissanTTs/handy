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


def test_pc_static_recovery_includes_both_mobile_editor_exceptions():
    from tests.office_emulator_benchmark import Capture, editor_reference, final_editor_reference
    assert sections_for('scroll-to-static') == ((0, 'scroll'), (10, 'static'))
    capture = Capture('scroll-to-static', source_fps=60, fixed_pointer=True)
    image, _ = capture.frame_at(600)
    assert image.tobytes() == capture.scenes['static'].base.tobytes()
    for scene in ('static','video-to-static','scroll-to-static'):
        last = Capture(scene, source_fps=60, fixed_pointer=True).frame_at(1079)[0]
        assert editor_reference(last,full=True) == final_editor_reference(full=True)
    assert editor_reference(Capture('coding').scenes['coding'].base,full=True) != final_editor_reference(full=True)
    assert capture.frame_at(599)[0].tobytes() != image.tobytes()
    for y in (0, 67, 544, 607):
        changed = image.copy()
        changed.putpixel((0, y), (42, 37, 22))
        assert editor_reference(image, full=True) != editor_reference(changed, full=True)


def test_pc_display_contract_uses_negotiation_not_appearance_or_permission():
    from tests.office_emulator_benchmark import check_pc_config
    first = dict(type='config', width=1920, height=1080, display=True, adapt=False, role='display',
                 video=True, strategy='auto', rate_kbps=4096, input=False, tile_codec='dict-v1')
    plain = 'handy-pc-tiles-v1'
    hints = 'handy-pc-tiles-hints-v1'
    check_pc_config(first, plain, 4096, True, False)
    for kind in ('android', 'droidpad', 'fold'):
        for only in (True, False):
            check_pc_config(dict(first, device_kind=kind, input=not only), hints, 4096, only, False)
    for change in (dict(device_kind='android'), dict(input=True), dict(input=0), dict(timing='ping-v1'),
                   dict(video_scale='compact'), dict(adapt=True), dict(strategy='office'), dict(video=False),
                   dict(tile_codec=None), dict(width=1280), dict(rate_kbps=1024)):
        with pytest.raises(RuntimeError):
            check_pc_config(dict(first, **change), plain, 4096, True, False)
    legacy = dict(first, strategy='office', video=False)
    del legacy['tile_codec']
    check_pc_config(legacy, 'handy-pc-v4', 4096, True, True)
    for config, alpn, old in [(first, 'handy-pc-v4', True), (legacy, plain, True),
                              (legacy, 'handy-pc-v4', False), (first, None, False),
                              (dict(first, device_kind='ipad'), hints, False)]:
        with pytest.raises(RuntimeError):
            check_pc_config(config, alpn, 4096, True, old)


def test_pc_reject_changes_only_the_baseline_sps_in_the_first_reset():
    import struct
    from tests.office_emulator_benchmark import reject_h1
    prefix = b'\x00\x00\x00\x01'
    picture = prefix + b'\x09\xf0' + prefix + b'\x67\x42\xc0\x20\x01\xee' + prefix + b'\x68\x03' + prefix + b'\x65\x04'
    header = struct.pack('!BBIHHHHBI', 1, 3, 10, 1920, 1080, 0, 0, 0, len(picture))
    first = header + picture
    assert reject_h1(first) == first.replace(b'\x67\x42', b'\x67\x4d')
    for bad in (b'', first[:-1], b'\x01\x02' + first[2:], b'\x02' + first[1:], reject_h1(first)):
        with pytest.raises(ValueError):
            reject_h1(bad)


def test_pc_h1_ack_metrics_exclude_other_frames_and_include_window_edges():
    from tests.office_emulator_benchmark import h1_window
    stats = h1_window([1.99, 2, 3.25, 4, 17, 18], 2, 18)
    assert stats == dict(h1_acks=4, h1_acks_s=.25, h1_ack_gap_ms=13000)
    assert h1_window([], 2, 18)['h1_ack_gap_ms'] == 16000
    assert h1_window([16], 2, 18)['h1_ack_gap_ms'] == 14000
    assert h1_window([2.125], 2, 18)['h1_ack_gap_ms'] == 15875
    with pytest.raises(ValueError):
        h1_window([], 2, 2)


def test_h1_reset_gaps_compare_only_two_consecutive_acknowledged_video_pictures():
    from tests.office_emulator_benchmark import h1_reset_gaps
    # Insertion order follows the wire, including uint32 wrap. Skip first H, H after a
    # bitmap, dropped groups and the tail outside this half-open sample.
    pics = {0xffffffff:('H1', True), 0:('H1', True), 1:('H1', False),
            2:('V1', True), 3:('H1', True), 4:('H1', False), 5:('H1', True),
            6:('H1', True), 7:('H1', True)}
    received={0xffffffff:10.0,0:10.05,1:10.1,2:10.3,3:10.4,5:10.5,6:10.7,7:10.8}
    assert h1_reset_gaps(pics, received, 10, 10.8)==[50.0,200.0]
    assert h1_reset_gaps(pics, received, 10.3, 10.7)==[]
    assert h1_reset_gaps(pics, received, 10.6, 10.8)==[]
    assert not h1_reset_gaps({}, {}, 0, 2)


def test_pc_scroll_keeps_dictionary_requirement_and_verifies_the_low_rate_repair():
    from tests.office_emulator_benchmark import verify_pc_scroll
    pics = {0xffffffff:('H1', True),0:('H1',False),1:('F1',False)}
    info = {'sawVideo': 'true', 'matchedPixels':'2073600'}
    verify_pc_scroll(4096, 4, pics, {1}, info, {1})
    verify_pc_scroll(1024, 0, pics, {0,1}, info, {1})
    # An ACK of a cursor-only F cannot establish repaired pixels. A later
    # independent reset can match the reference without fixing the prior H.
    with pytest.raises(RuntimeError):
        verify_pc_scroll(1024, 0, pics, {0,1}, info, set())
    for later in [('V1',True), ('F1',True), ('H1',True), ('H1',False)]:
        with pytest.raises(RuntimeError):
            verify_pc_scroll(1024, 0, {**pics, 2:later}, {0,1,2}, info, {1,2})
    verify_pc_scroll(1024, 0, {**pics, 2:('F1',False)}, {0,1,2}, info, {1})
    for rate, flags, received, frames in [
        (4096,info,{0,1},pics),
        (2048,info,{0,1},pics),
        (1024,info,{0},pics),
        (1024,info,{1},pics),
        (1024,info,{0,1},{0:('F1',False),1:('H1',True)}),
        (1024,info,{0,1},{0:('H1',True),1:('F1',True)}),
        (1024,dict(info,matchedPixels='123'),{0,1},pics),
        (1024,dict(info,sawVideo='false'),{0,1},pics)]:
        with pytest.raises(RuntimeError):
            verify_pc_scroll(rate,0,frames,received,flags,{1})


def _device_times(*ns):
    import base64
    import struct
    packed = struct.pack('!%dQ'%len(ns), *ns)
    return dict(deviceCount=str(len(ns)), devicePolls='68', deviceNs=base64.b64encode(packed).decode())


def test_device_presentation_clock_is_half_open_and_independent_of_host_acks():
    from tests.office_emulator_benchmark import device_window
    info = _device_times(0,1_999_999_999,2_000_000_000,2_999_999_999,3_000_000_000,17_999_999_999)
    report = device_window(info, 18000)
    assert 'deviceNs' not in info
    assert report['seconds'] == [2,18]
    assert report['callbacks'] == 4 and report['callbacks_s'] == .25
    assert report['per_second'] == [2,1]+[0]*13+[1]
    assert report['longest_gap_ms'] == report['interval_p95_ms'] == 15000
    frozen = device_window(_device_times(0, 2_500_000_000), 18000)
    assert frozen['longest_gap_ms'] == 15500 and frozen['interval_p95_ms'] is None
    pc = dict(client=frozen, stable=dict(h1_acks=800, h1_ack_gap_ms=30))
    with pytest.raises(RuntimeError, match='Android presentation'):
        verify_delivery(dict(pc_delivery=pc,rtt_ms=4,steady=[]))
    for bad in (_device_times(), _device_times(1), _device_times(0,5,5), _device_times(0,5,3),
                _device_times(0,18_000_000_000), dict(_device_times(0), deviceCount='2')):
        with pytest.raises(RuntimeError):
            device_window(bad, 18000)


def test_android_ring_keeps_every_unique_callback_and_rejects_overruns(tmp_path):
    """Run the actual fixture sampler against an in-memory writer, no Android process."""
    import os
    from pathlib import Path
    import subprocess
    from tests.test_live_ime import java_tool
    sdk = os.environ.get('ANDROID_HOME') or os.environ.get('ANDROID_SDK_ROOT')
    jar = Path(sdk)/'platforms/android-37.0/android.jar' if sdk else None
    if jar is None or not jar.exists():
        pytest.skip('The lab Android SDK is not installed.')
    root = Path(__file__).resolve().parent/'android'
    source = tmp_path/'ProbeClock.java'
    source.write_text("""
import java.lang.reflect.*;
import java.nio.ByteBuffer;
class ProbeClock {
    private final long[] presentedNs=new long[120];
    private int presentedCount, presentedAt, total;
    void write(int n) {
        synchronized(presentedNs) {
            for(int i=0;i<n;i++) {
                presentedNs[presentedAt]=(++total)*16000000L;
                presentedAt=(presentedAt+1)%120;
                presentedCount=Math.min(120,presentedCount+1);
            }
        }
    }
    public static void main(String[] args) throws Exception {
        Class<?> type=Class.forName("org.handy.fixture.HandyAppProbe$PresentationSamples");
        Constructor<?> ctor=type.getDeclaredConstructor(int.class); ctor.setAccessible(true);
        Method take=type.getDeclaredMethod("sample",Object.class,boolean.class); take.setAccessible(true);
        Field series=type.getDeclaredField("samples"); series.setAccessible(true);
        Object probe=ctor.newInstance(18000);
        ProbeClock link=new ProbeClock();
        for(int delta:new int[]{89,80,0,119,10}) {
            link.write(delta);
            take.invoke(probe,link,true);
            ByteBuffer buf=((ByteBuffer)series.get(probe)).duplicate();
            if(buf.position()!=8*link.total)throw new AssertionError("duplicate or missing samples");
            for(int i=0;i<link.total;i++)
                if(buf.getLong(i*8)!=i*16000000L)throw new AssertionError("wrong device clock");
        }
        link.write(120);
        for(Object target:new Object[]{probe,ctor.newInstance(18000)}) {
            try { take.invoke(target,link,true); throw new AssertionError("missed ring overrun"); }
            catch(InvocationTargetException expected) {
                if(!(expected.getCause() instanceof IllegalStateException))throw expected;
            }
        }
    }
}
""", encoding='utf8')
    probes = ['HandyAppProbe', 'HandyInputProbe', 'HandyMouseLayoutProbe', 'HandyHomeLayoutProbe',
              'HandyWorkspaceProbe', 'HandyFileProbe', 'HandyFileProvider']
    subprocess.run([java_tool('javac'), '--release', '17', '-encoding', 'UTF-8', '-cp', jar, '-d', tmp_path,
                    source, *(root/(p+'.java') for p in probes)], check=True, timeout=60)
    subprocess.run([java_tool('java'), '-cp', str(tmp_path)+os.pathsep+str(jar), 'ProbeClock'], check=True, timeout=30)


def _pc_args(**changes):
    from types import SimpleNamespace
    options = dict(pc=False, pc_video=True, pc_legacy=False, rate=4096, scene='static', mode=0, ms=6000,
                   rtt_ms=4, view_only=True, switch_purpose=False, echo_clicks=False, fixed_pointer=True,
                   mac_cursor=False, reject_first_h1=False, reject_mac_base=False, verify_editor=False)
    return SimpleNamespace(**dict(options, **changes))


@pytest.mark.parametrize('changes', [
    dict(pc_video=False, pc_legacy=True), dict(mode=2), dict(rate=512), dict(echo_clicks=True),
    dict(switch_purpose=True), dict(mac_cursor=True), dict(scene='mac-patch', view_only=False),
    dict(scene='mac-patch', pc_legacy=True), dict(scene='video-to-static', reject_first_h1=True),
    dict(reject_first_h1=True, scene='mac-patch', pc_legacy=True),
    dict(reject_mac_base=True), dict(reject_mac_base=True, pc_video=False),
    dict(reject_mac_base=True, scene='mac-patch', reject_first_h1=True)
])
def test_pc_invalid_experiments_are_rejected_before_pairing(changes):
    from tests.office_emulator_benchmark import run
    with pytest.raises(ValueError):
        run(None, _pc_args(**changes))


def test_pc_api_gate_and_identity_cleanup_survive_instrument_failure():
    from tests.office_emulator_benchmark import run
    events = []

    class MockLab:
        api = '28'

        def execute(self, *args):
            if args == ('shell','getprop','ro.build.version.sdk'):
                return self.api
            events.append(args[1])

        def instrument(self, name, **fields):
            events.append(name)
            if name == 'pcIdentity':
                return dict(testPcPublic='a'*64)
            if name == 'pcForget':
                assert fields == dict(testPcPublic='a'*64)
                return dict(removed='true')
            assert name == 'media' and fields['pcVideo'] == fields['readonly'] == 'true'
            raise RuntimeError('simulated app interruption')

    lab = MockLab()
    with pytest.raises(ValueError, match='API 29'):
        run(lab, _pc_args())
    assert not events
    lab.api = '29'
    with pytest.raises(RuntimeError, match='simulated app interruption'):
        run(lab, _pc_args())
    assert events == ['pcIdentity', '--no-rebind', 'media', '--remove', 'pcForget']


def test_pc_dictionary_usage_excludes_copies_and_cache_references():
    from tests.office_emulator_benchmark import HEADER, COPY, PATCH, packed_count
    header = HEADER.pack(1,2,1,1920,1080,0,0,0,1,3)
    body = COPY.pack(0,0,64,64,64,64) + PATCH.pack(0,0,64,64,1,0)
    for basis in (257, 17):
        body += PATCH.pack(64,64,64,64,2 | basis<<16,13) + b'x'*13
    assert packed_count(header + body) == 2


@pytest.mark.parametrize('cursor', [False, True])
@pytest.mark.parametrize('reject,base', [(False,False), (True,False), (False,True)])
def test_pc_mac_odd_canvas_transition_over_pinned_synthetic_tls(tmp_path, cursor, reject, base):
    """Use a local software sink to validate the replay itself. No Android score is inferred."""
    from contextlib import ExitStack
    import json
    import struct
    import time
    from tests.office_emulator_benchmark import pc_host, pc_report, SyntheticLink
    from tests.video_path_probe import credentials, channels
    from tests.test_office_server import receive, send
    from windows.pc_desktop import Decoder
    args = _pc_args(scene='mac-patch', mac_cursor=cursor, reject_first_h1=reject, reject_mac_base=base)
    fault = 4 + int(cursor)
    config = dict(type='config', width=1920, height=1080, display=True, role='display',
                  adapt=False, video=True, strategy='auto', rate_kbps=4096, input=False, tile_codec='dict-v1')
    with ExitStack() as stack:
        host = pc_host(tmp_path, args, SyntheticLink(4,10000), stack)
        pin = credentials(tmp_path, host, False, True)
        host.start()
        stack.callback(host.stop)
        screen, = channels(tmp_path, host, False, pin, config, stack)
        decoder = Decoder(source_platform='macos')
        screen.settimeout(4)
        end = time.monotonic()+8
        while time.monotonic() < end:
            kind, body = receive(screen)
            if kind == b'J':
                if body['type'] == 'ping':
                    send(screen, dict(type='pong'))
                continue
            seq = struct.unpack_from('!I',body,2)[0]
            if reject and kind == b'H':
                assert seq == 2 and b'\x00\x00\x01\x67\x4d' in body
                send(screen, dict(type='video_error'))
                continue
            if reject and cursor and seq == 3:
                assert kind == b'F' and len(body) == 19
                continue
            if base and seq in (fault, fault + 1):
                assert kind == b'F' and body[1] == 2 and len(body) > 19
                if seq == fault:
                    assert set(host.received) == set(range(1, fault))
                    send(screen, dict(type='video_error'))
                continue
            if base and seq == fault + 2:
                # A receiver starting with no desktop must be able to apply this V1.
                assert kind == b'V' and body[1] == 3
                decoder = Decoder(source_platform='macos')
            _, image, _ = decoder.decode(kind, body)
            if seq == 1:
                assert image.getpixel((110,76))[1] < 40
            send(screen, dict(type='ack', sequence=seq))
            if kind == b'F' and len(body)>19:
                assert body[1] == 2 and image.size == (321,181)
                assert image.getpixel((17,17)) == (132,29,232)
                source = image.getpixel((110,76))
                assert image.getpixel((206,76)) == source
                if reject or base:
                    assert max(abs(a-b) for a,b in zip(source, (40,190,84))) <= 5
                else:
                    assert max(abs(a-b) for a,b in zip(source, (241,158,73))) <= 14
                    assert max(abs(a-b) for a,b in zip(image.getpixel((160,169)), (190,64,81))) <= 14
                while seq not in host.received and time.monotonic()<end:
                    time.sleep(.005)
                assert seq in host.received
                break
        else:
            pytest.fail('No non-reset Mac frame')
    flags = dict(v4='true', side='false', enabled=str(not reject and not base).lower(),
                 sawVideo=str(not reject).lower(), macPatch='true')
    if base:
        flags.update(baseUnavailable='true', baseWaiting='true', baseRecovered='true')
    report = pc_report(host, flags, args)
    assert report['screen'] == [321,181] and not report['side']
    assert report['warmup_and_run']['h1_acks'] == (0 if reject else 2)
    assert report['warmup_and_run']['tls_down_B_s'] > 0
    assert report['warmup_and_run']['inflight_peak'][0] >= 1
    assert report['recovery'] == ('V1' if reject or base else None)
    assert '127.0.0.1' not in json.dumps(report)
    if base:
        assert list(host.received) == [*range(1, fault), fault+2, fault+3]
        assert report['video_errors'] == 1
        for flag in ('sawVideo','baseUnavailable','baseWaiting','baseRecovered'):
            with pytest.raises(RuntimeError, match='readback'):
                pc_report(host, {**flags, flag:'false'}, args)
        for seq in (fault,fault+1):
            host.received[seq] = host.trace.started
            with pytest.raises(RuntimeError, match='readback'):
                pc_report(host, flags, args)
            del host.received[seq]
        host.commands['video_error'] += 1
        with pytest.raises(RuntimeError, match='readback'):
            pc_report(host, flags, args)
        host.commands['video_error'] -= 1
        host.pictures[fault+2] = ('V1',False)
        with pytest.raises(RuntimeError, match='readback'):
            pc_report(host, flags, args)
        host.pictures[fault+2] = ('V1',True)
    if reject:
        host.received[2] = host.trace.started
        with pytest.raises(RuntimeError, match='no presentation ACK'):
            pc_report(host, flags, args)
        del host.received[2]
        if cursor:
            host.received[3] = host.trace.started
            with pytest.raises(RuntimeError, match='without ACK'):
                pc_report(host, flags, args)
            del host.received[3]
        host.pictures[3 + int(cursor)] = ('F1', False)
        with pytest.raises(RuntimeError, match='independent'):
            pc_report(host, flags, args)
    host.auth['input-v1'] += 1
    with pytest.raises(RuntimeError, match='input channel'):
        pc_report(host, flags, args)


@pytest.mark.parametrize('legacy', [True, False])
def test_pc_windows_static_pixels_after_old_negotiation_or_video_rejection(tmp_path, legacy):
    from contextlib import ExitStack
    import time
    from tests.office_emulator_benchmark import pc_host, pc_report, SyntheticLink, editor_reference, final_editor_reference
    from tests.video_path_probe import credentials, channels
    from tests.test_office_server import receive, send
    from windows.pc_desktop import Decoder
    args = _pc_args(scene='static' if legacy else 'video-to-static', reject_first_h1=not legacy,
                    pc_legacy=legacy, verify_editor=True, ms=18000)
    config = dict(type='config', width=1920, height=1080, display=True, role='display',
                  adapt=False, video=not legacy, strategy='office' if legacy else 'auto', rate_kbps=4096, input=False)
    if not legacy:
        config.update(device_kind='android', tile_codec='dict-v1')
    reference = final_editor_reference(full=True)
    with ExitStack() as stack:
        host = pc_host(tmp_path, args, SyntheticLink(4,10000), stack, source_fps=60, fixed_pointer=True)
        pin = credentials(tmp_path, host, False, True)
        host.start()
        stack.callback(host.stop)
        screen, = channels(tmp_path, host, False, pin, config, stack)
        screen.settimeout(8)
        decoder = Decoder(source_platform='windows', dict_tiles=not legacy)
        end = time.monotonic()+15
        failed = False
        while time.monotonic() < end:
            kind, body = receive(screen)
            if kind == b'J':
                if body['type'] == 'ping':
                    send(screen, dict(type='pong'))
                continue
            if kind == b'H':
                assert not legacy
                if not failed:
                    assert b'\x00\x00\x01\x67\x4d' in body
                    send(screen, dict(type='video_error'))
                    failed = True
                continue  # Never retire a rejected picture or its queued predictions.
            frame = decoder.decode(kind, body)
            if frame is None:
                continue
            seq, image, _ = frame
            send(screen, dict(type='ack', sequence=seq))
            if kind == b'F' and editor_reference(image,full=True) == reference:
                while seq not in host.received and time.monotonic()<end:
                    time.sleep(.005)
                assert seq in host.received
                break
        else:
            pytest.fail('Missing exact native static desktop')
    flags = dict(v4='true', side='false', enabled='false', sawVideo='false')
    report = pc_report(host, flags, args)
    assert report['video_errors'] == int(not legacy)
    assert report['recovery'] in ((None,) if legacy else ('V1','F1'))
    assert report['alpn'] == ('handy-pc-v4' if legacy else 'handy-pc-tiles-hints-v1')
    assert report['warmup_and_run']['h1_acks'] == 0
