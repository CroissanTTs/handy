"""Unit checks for the reporting code. Do not start ADB or any GUI."""
import pytest

from tests.office_emulator_benchmark import Lab, interval, local_target, quantile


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


@pytest.mark.parametrize('fps', [0, -1, 31, True, 2.5])
def test_fixture_rejects_impossible_avatar_frequency(fps):
    from tests.office_emulator_benchmark import Capture
    with pytest.raises(ValueError):
        Capture('coding', avatar_fps=fps)
