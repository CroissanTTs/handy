"""A-069. Simulated controls, temporary certificates and generated pixels only."""
from contextlib import closing

from PIL import Image
import pytest

from tests.pc_sender_window import stamp, identify, run, FINAL
from tests.office_workload_benchmark import Settings, Workload
from tests.test_pc_first_video import pc, first
from windows import office_adaptive as adaptive
from windows.pc_desktop import Decoder


def test_stop_marker_is_distinct_and_does_not_mutate_the_previous_snapshot():
    base = Image.new("RGB", (640, 360), "#eeffaa")
    frames = [stamp(base, n) for n in range(FINAL+1)]
    assert len({identify(frame) for frame in frames}) == FINAL+1
    assert base.tobytes() == Image.new("RGB", base.size, "#eeffaa").tobytes()
    assert [identify(frame.resize((320, 180)).resize(base.size)) for frame in frames] == list(range(FINAL+1))


@pytest.mark.parametrize("release", ["partial", "prefix", "cumulative"])
def test_a_quiet_source_sends_its_last_frame_after_feedback_resumes(release):
    pytest.importorskip("av")
    result = run(False, release)
    assert result["held"] >= 2
    assert result["stale_captures"] == result["before_release"] == result["delayed_old"] == 0
    assert result["first_after"] == result["final"] == FINAL
    assert result["applied"] == 2
    assert result["active_changed"] >= 1 and result["released_to_final_ms"] > 0
    assert result["active_bytes"] <= result["app_bytes"]
    assert result["h264"] > 0 and result["final_ms"] > 0


@pytest.mark.parametrize("constrained, limit", [(False, 524288), (True, 32768)])
def test_video_bytes_block_the_next_capture_and_ignore_duplicate_receipts(constrained, limit):
    with closing(pc()) as enc:
        policy = enc.policy
        if constrained:
            policy.drained(65536, .4)
        assert policy.constrained() is constrained
        # Synthetic accounting at the real thresholds. Two frames fit the
        # frame-count gate, but the second crosses the available byte margin.
        policy.sent(1, limit - 1, .5, video=True)
        assert policy.can_capture(.51, video=True)
        policy.sent(2, 1024, .52, video=True)
        assert not policy.can_capture(.53, video=True)
        assert not policy.ack(3, .54)
        assert policy.delivery()[0] == limit + 1023
        assert policy.ack(1, .55) and policy.can_capture(.56, video=True)
        assert policy.ack(1, .57) and policy.delivery()[0] == 1024
        assert policy.ack(2, .58) and policy.delivery()[0] == 0


def test_one_byte_of_credit_admits_a_whole_predictive_picture_then_blocks(monkeypatch):
    pytest.importorskip("av")
    video = Workload(Settings(fps=60), "video-full")
    film = [stamp(video.frame(i)[0], i) for i in (0, 3, 4, 6)]
    decoder = Decoder(dict_tiles=True, require_reset=True)
    with closing(pc()) as enc:
        p = enc.policy
        preview = first(enc, film[0])
        assert identify(decoder.decode(b"V", preview)[1]) == 0
        assert p.ack(1, .01)

        def receive(image, t, keyframe):
            (kind, data), = enc.encode(image, now=t)
            assert kind == b"H" and bool(data[1] & 1) is keyframe
            p.sent(enc.sequence, len(data) + 5, t, video=True)
            sequence, decoded, _ = decoder.decode(kind, data)
            assert sequence == enc.sequence and identify(decoded) == identify(image)
            return len(data) + 5

        initial = receive(film[1], .10, True)
        # Move just the test ceiling to the observed keyframe size plus one.
        # No encoder mocks, discarded access units or artificial packet sizes.
        monkeypatch.setattr(adaptive, "MAX_OUTSTANDING_BYTES", initial + 1)
        assert p.can_capture(.12, video=True)
        second = receive(film[2], .14, False)
        assert p.delivery()[0] == initial + second and not p.can_capture(.15, video=True)
        assert p.ack(2, .16) and p.delivery()[0] == second
        assert p.ack(3, .17) and p.can_capture(.18, video=True)
        third = receive(film[3], .20, False)
        assert p.delivery()[0] == third
        assert p.ack(4, .21) and p.delivery()[0] == 0
