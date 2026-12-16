"""Feedback sequences for a shared downlink. All clocks and image data are synthetic."""
import pytest
from PIL import Image

from windows.office_adaptive import AdaptiveEncoder, AdaptivePolicy


def sample(policy, seq, at, lag, size=6400, *, video=True, repeat=False):
    policy.sent(seq, size, now=at, video=video)
    assert policy.ack(seq, now=at + lag)
    if repeat:
        assert policy.ack(seq, now=at + lag + .001)


def _start_pc_motion(*, preview_size=140000, preview_rtt=.66, start=1., scene='steady', switch=None,
                     pc=True, size=(960, 540), budget=4096, sample_size=7000):
    # Exercise the same preview, H1 encoder start and ACK path as a real session.
    p = AdaptivePolicy(pc_cadence=pc)
    e = AdaptiveEncoder(policy=p, enable_video=True)
    e.dict_tiles = True
    e.pc_tiles = e.pc_cadence = pc
    e.mobile_60 = e.mobile_tiles = not pc
    e.configure_strategy('auto', budget)
    try:
        p.sent(1, preview_size, 0, preview=True)
        assert p.ack(1, preview_rtt)
        assert p.video_limit() == 4_000_000
        e._h264(Image.new('RGB', size), (0, 0, False), start)
        if switch is not None:
            if switch in ('config', 'rate'):
                e.configure_strategy('auto', 2048)
            if switch in ('rate', 'area'):
                next_size = size if switch == 'rate' else (1922, 1080)
                e._h264(Image.new('RGB', next_size), (0, 0, False), start+.01)
            if switch == 'disabled':
                e.configure_video(False)
            if switch == 'fast':
                # A newly warmed 60 Hz decoder must not remain eligible
                # for the special 2 Mbps startup estimate.
                for i in range(148):
                    at = start+(i+1)/60
                    e._h264(Image.new('RGB', size), (0, 0, False), at)
                    sample(p, i+2, at, .009, 3500)
                assert e.video_fps == 60 and e.video_parameters[2] == 4_000_000
                for i in range(48):
                    sample(p, i+150, start+2.5+i/60, .074, 3500)
                return p
        latest = preview_rtt
        for i in range(52):
            # Only steady, repeated pressure should qualify. 65 ms of excess
            # is below the normal estimator's 100 ms threshold.
            above = (i >= 9 and scene == 'steady') or (12 <= i < 16 and scene == 'brief')
            at = start+i/30
            latest = max(latest+.001, at+.205+(.065 if above else 0))
            sample(p, i+2, at, latest-at, sample_size)
        return p
    finally:
        e.close()


def test_pc_motion_can_use_a_slow_preview_and_a_full_window_of_video_receipts():
    p = _start_pc_motion()
    assert 1_250_000 <= p.video_limit() <= 1_500_000
    assert not p.constrained()
    # A new session or strategy must not inherit this ceiling.
    p.configure_strategy('office')
    p.configure_strategy('auto')
    assert p.video_limit() == 4_000_000


@pytest.mark.parametrize('case', [
    {'preview_size': 8192}, {'preview_rtt': .23}, {'start': 6.},
    {'scene': 'brief'}, {'scene': 'clean'}, {'sample_size': 14000}, {'sample_size': 2100},
    {'pc': False}, {'budget': 2048}, {'size': (1922, 1080)},
])
def test_pc_motion_early_cap_requires_fresh_matching_evidence(case):
    assert _start_pc_motion(**case).video_limit() == 4_000_000


@pytest.mark.parametrize('switch', ['config', 'rate', 'area', 'disabled', 'fast'])
def test_pc_startup_measurement_stops_when_the_initial_band_ends(switch):
    assert _start_pc_motion(switch=switch, size=(320, 240)).video_limit() == 4_000_000


def crowded(strategy='auto'):
    policy = AdaptivePolicy(max_fps=60)
    policy.configure_strategy(strategy)
    for index in range(48):
        # 30 fps at 1.54 Mbps over an increasingly busy 1.3 Mbps path.
        sample(policy, index, index / 30, .19 + max(0, index - 9) * .006, repeat=True)
    return policy


@pytest.mark.parametrize('strategy', ['auto','video'])
def test_delivered_frames_limit_the_next_upgrade_before_the_emergency_brake(strategy):
    policy = crowded(strategy)
    assert 875000 <= policy.video_limit() <= 1375000
    assert not policy.constrained()
    cap = policy.video_limit()
    for i in range(70):
        sample(policy, i+48, 2 + i/30, .2, 4200)
    assert policy.video_limit() == cap
    for i in range(300):
        sample(policy, i+118, 4.5+i/30, .2, 4200)
    assert cap < policy.video_limit() <= 2 * cap
    for i in range(2200):
        size = int(policy.video_limit()*.9 / 8 / 30)
        sample(policy, i+418, 15+i/30, .2, size)
    assert policy.video_limit() == 4000000


def test_motion_budget_does_not_apply_to_office_or_to_stable_propagation():
    assert crowded('office').video_limit() == 4000000
    for video in (False, True):
        policy = AdaptivePolicy()
        policy.configure_strategy('auto')
        for i in range(180):
            delay = .85 + (i % 4)*.011 if video else .25+i*.005
            sample(policy,i,i/30,delay,video=video)
        assert policy.video_limit() == 4000000


def test_launch_and_an_isolated_stall_cannot_cut_a_healthy_stream():
    policy = AdaptivePolicy()
    policy.configure_strategy('auto')
    for i in range(140):
        lag = .73 if i < 3 or i==38 else .073
        sample(policy, i, i/30 + (i>2) + (i>38), lag, 15500)
    assert policy.video_limit()==4000000


def test_small_stale_frames_do_not_create_a_limit_or_accelerate_recovery():
    policy = crowded()
    cap = policy.video_limit()
    for i in range(700):
        sample(policy, i+48, 2 + i/30, .16, size=30)
    assert policy.video_limit()==cap
    policy.configure_strategy('office')
    assert policy.video_limit()==4000000


def test_encoder_reduces_immediately_and_avoids_restarting_every_picture():
    pytest.importorskip("av")
    encoder = AdaptiveEncoder(enable_video=True)
    encoder.configure_strategy('auto',4096)
    source = Image.new('RGB',(384,256),'#375b5d')
    try:
        encoder.policy.quality = 92
        encoder._h264(source, (0,0,False), 0)
        assert encoder.video_parameters[2] == 4000000
        encoder.policy = crowded()
        _, reduced = encoder._h264(source, (0,0,False), 1.8)[0]
        assert reduced[1] & 1
        assert encoder.video_parameters[2] == encoder.policy.video_limit()
        assert encoder.video_parameters[:2] == source.size
        assert not (encoder._h264(source, (0,0,False), 1.9)[0][1][1] & 1)
        encoder.configure_strategy("auto", 1024, False)
        encoder._h264(source, (0,0,False), 2.0)
        assert encoder.video_parameters[2] <= 1024000
    finally:
        encoder.close()



def test_brief_large_keyframe_must_not_lower_the_sustained_quality():
    p = AdaptivePolicy()
    p.configure_strategy('auto')
    # A large picture followed by small frames whose acknowledgements catch
    # back up within 100 ms. This happens even with spare link capacity.
    for i in range(150):
        position = i % 60
        extra = max(0, .110 - .010 * (position - 20)) if 20 <= position < 31 else 0
        sample(p, i, i/30, .12 + extra, 58000 if position==20 else 12000)
    assert p.video_limit() == 4000000


def test_link_limit_uses_cumulative_acknowledged_bytes_and_wraps():
    p = AdaptivePolicy()
    p.configure_strategy('auto')
    # Batch pairs of receipts. Skipped ACKs still represent delivered frames.
    for i in range(48):
        sequence = (0xfffffff3 + i) & 0xffffffff
        p.sent(sequence, 6400, now=i/30, video=True)
        if i%2:
            assert p.ack(sequence, now=i/30 + .19 + max(0, i - 9)*.006)
    assert 875000 <= p.video_limit() <= 1375000
    assert p.delivery()[0] == 0



def test_preview_is_only_a_starting_hint_once_warm_frames_and_a_measured_route_exist():
    p = AdaptivePolicy()
    p.configure_strategy('auto')
    p.sent(1, 140000, 0, preview=True)
    p.ack(1, .8)
    assert p.video_limit() == 4000000
    p.can_capture(.81, video=True, route_ms=190)
    assert p.video_limit() == 4000000
    for i in range(10):
        sample(p, i+2, 1+i/30, .25)
    p.can_capture(2, video=True)
    assert p.video_limit() == 4000000
    p.can_capture(2, video=True, route_ms=190)
    assert 1125000 <= p.video_limit() <= 1500000
    assert not p.constrained()
    p.configure_strategy('office')
    p.configure_strategy('auto')
    assert p.video_limit() == 4000000


@pytest.mark.parametrize("dt, route, preview_size", [(1.52, 1450, 140000), (8, 190, 140000), (.8,190,1024)])
def test_preview_not_used_after_idle_or_when_route_accounts_for_the_wait(dt,route,preview_size):
    p = AdaptivePolicy()
    p.configure_strategy('auto')
    p.sent(1, preview_size, 0, preview=True)
    p.ack(1, min(dt,1.52))
    for i in range(9):
        sample(p, i+2, dt+i/30, route/1000 + .04)
    p.can_capture(dt+2, video=True, route_ms=route)
    assert p.video_limit() == 4000000


def test_paced_video_with_recurring_short_keyframe_jitter_keeps_its_quality():
    p = AdaptivePolicy()
    p.configure_strategy('video')
    for i in range(155):
        extra = .085 if 20 <= i%60 < 27 else max(0,(30-i%60)*.025) if 27<=i%60<30 else .035
        sample(p,i,i/30, .200 if i==4 else .200+extra, 5000)
    assert p.video_limit()==4000000


def test_short_decoder_hiccup_clears_before_the_next_cut():
    p = AdaptivePolicy()
    p.configure_strategy('auto')
    for i in range(74):
        # One long paint is followed by seven elevated samples and then
        # a catch-up. There is no sustained reduction in capacity.
        lag = .095 + (.13 if 32<=i<=39 else max(0,.13-.025*(i-39)) if 39<i<45 else 0)
        sample(p, i, i/30, lag, 13500)
    assert p.video_limit() == 4000000


def test_old_canvas_updates_cannot_warm_up_a_new_video_decoder():
    p = AdaptivePolicy()
    p.configure_strategy('auto')
    for i in range(5):
        sample(p, i, i * .25, .21, 1300, video=False)
    # All six text edits are in flight when the first video picture is sent.
    for i in range(5,11):
        p.sent(i, 1500, 1.30 + .026*(i - 5))
    p.sent(11, 50000, 1.46, video=True)
    for i in range(5,11):
        assert p.ack(i, 1.51 + .026*(i - 5))
    for i in range(12,14):
        assert p.can_capture(1.68, video=True, route_ms=185)
        p.sent(i, 7000, 1.68, video=True)
    assert not p.can_capture(1.8, video=True, route_ms=185)
    for i in range(11,14):
        assert p.ack(i, 2 + i*.01)
    for i in range(14,20):
        sample(p, i, 2.2+(i-14)*.25, .211, 8500)
    for i in range(20,26):
        assert p.can_capture(4, video=True, route_ms=185)
        p.sent(i, 7000, 4, video=True)


def test_slow_jpeg_followed_by_a_tile_repair_does_not_queue_a_full_screen():
    p = AdaptivePolicy()
    p.configure_strategy('auto')
    p.sent(1, 78000, 0, preview=True)
    assert p.ack(1, .625)
    p.sent(2, 32400, .65)
    assert p.can_capture(.7, route_ms=182)
    p.sent(3, 32100, .70)
    assert not p.can_capture(.72, route_ms=184)
    assert p.can_capture(.72, route_ms=551)  # Almost all the time was propagation.
    assert p.can_capture(.72)  # Older non-split connections have no such signal.
    assert not p.can_capture(.72, measuring=True)  # The first two heartbeats are still in flight.
    assert p.can_capture(1.5, measuring=True)
    assert p.can_capture(5, route_ms=185)
    assert p.ack(2, 1.025)
    assert p.can_capture(1.025, route_ms=181)
    assert p.video_limit() == 4000000
    p.reset_delivery()
    p.sent(4, 89000, 1.05)
    assert p.can_capture(1.07, route_ms=183)


def test_small_or_healthy_preview_does_not_throttle_canvas_delivery():
    for size, delay in [(78000, .19), (40000, .6)]:
        p = AdaptivePolicy()
        p.configure_strategy('auto')
        p.sent(1, size, 0, preview=True)
        p.ack(1, delay)
        p.sent(2, 122000, .62)
        assert p.can_capture(.7, route_ms=120)


def initial_repairs(count=4, size=36000, lag=.4):
    p = AdaptivePolicy()
    p.configure_strategy('auto')
    p.sent(1, 78000, 0, preview=True)
    p.ack(1, .61)
    for i in range(count):
        start = .7 + i*.5
        p.can_capture(start, route_ms=185, measuring=True)
        sample(p, i+2, start, lag, size=size, video=False, repeat=True)
    return p


def test_recent_pixel_delivery_seeds_the_first_video_keyframe_once():
    # A JPEG and several substantial tile batches agree on the path speed.
    # A later transition to a movie should not begin with a 4 Mbit/s burst.
    pytest.importorskip('av')
    p = initial_repairs()
    p.quality = 92
    encoder = AdaptiveEncoder(policy=p,enable_video=True)
    encoder.configure_strategy('auto',4096)
    source = Image.new('RGB',(384,256),'#375b5d')
    try:
        assert p.video_limit() == 4000000
        assert p.can_capture(14, route_ms=190, measuring=True)
        encoder._h264(source, (0,0,False), 14)
        assert 1000000 <= p.video_limit() <= 1500000
        assert encoder.video_parameters[2] == p.video_limit()
    finally:
        encoder.close()


@pytest.mark.parametrize('when, route, count, size, lag, pause', [
    (30, 185, 4, 36000, .4, False),  # Old observation
    (10, 12, 4, 36000, .4, False),   # Changed route
    (10, 185, 2, 36000, .4, False),  # Too few independent batches
    (10, 185, 4, 1400, .4, False),   # Only tiny edits
    (10, 185, 4, 36000, .21, False), # JPEG startup was slow but repairs were fast
    (10, 185, 4, 36000, .4, True),   # A pause invalidates startup estimates
])
def test_stale_or_unconfirmed_repair_rate_is_never_used(when, route, count, size, lag, pause):
    p = initial_repairs(count,size,lag)
    if pause:
        p.reset_delivery()
    p.can_capture(when, route_ms=route, measuring=True)
    p.begin_motion(when)
    assert p.video_limit() == 4000000


def test_fragment_size_tracks_only_fresh_independently_timed_large_previews():
    p = AdaptivePolicy()
    p.configure_strategy('auto')
    p.sent(1, 78000, 0, preview=True)
    p.ack(1, .84)
    p.can_capture(1, route_ms=128, measuring=True)
    assert 8192 <= p.repair_target(51200) <= 12500
    assert p.repair_target(5000) == 5000
    # A longer path at higher capacity has enough in flight for two normal
    # repairs. Shrinking them would repeatedly repaint the same active text.
    p.can_capture(1.1, route_ms=358, measuring=True)
    assert p.repair_target(51200) == 51200
    p.can_capture(1.2, route_ms=775, measuring=True)
    assert p.repair_target(51200) == 51200
    p.can_capture(1.3, route_ms=132, measuring=True)
    assert p.repair_target(51200) < 12500
    p.can_capture(6, route_ms=130, measuring=True)
    assert p.repair_target(51200) == 51200
    p.reset_delivery()
    assert p.repair_target(51200) == 51200


def test_long_path_preview_separates_transit_from_backlog_and_spaces_early_repairs():
    p = AdaptivePolicy()
    p.configure_strategy("auto")
    assert p.can_capture(0, measuring=True, route_ms=1500)
    p.sent(1,78000,0,preview=True)
    assert p.ack(1,1.92)
    assert not p.constrained()
    p.can_capture(1.93, measuring=True, route_ms=1500)
    target = p.repair_target(51200)
    assert 8192 <= target < 24576
    assert .04 <= p.startup_spacing(target, now=1.94) <= .14
    assert p.startup_spacing(1024,now=1.94) == 0
    assert p.startup_spacing(target,now=6) == 0
    assert not p.constrained() and p.video_limit()==4000000


def test_startup_window_is_bounded_by_transit_confirmed_by_an_actual_picture():
    p = AdaptivePolicy()
    p.configure_strategy("auto")
    p.can_capture(0, measuring=True, route_ms=1490)
    p.sent(1,141000,0,preview=True)
    assert p.ack(1,2.25)
    for i in range(12):
        t = 2.26+i/12
        assert p.can_capture(t,video=True,route_ms=1490,measuring=True)
        p.sent(i+2,5300,t,video=True)
        assert .06 <= p.startup_spacing(5300,video=True,now=t) <= .14
    assert p.video_limit()==4000000
    # A reported path cannot grant unbounded cold video. An unacknowledged
    # first image and the byte ceiling always take priority.
    for i in range(12,25):
        if not p.can_capture(3.3,video=True,route_ms=1490,measuring=True):
            break
        p.sent(i+2,5300,3.3,video=True)
    assert i < 24
    assert not p.can_capture(3.4,video=True,route_ms=20,measuring=True)
    p.reset_delivery()
    assert p.startup_spacing(24000,video=True,now=3.45)==0


def test_extra_transit_never_waives_a_genuine_preview_or_drain_stall():
    for route,delay in [(None,1.1),(15,1.1),(800,2.1),(1700,3.4)]:
        p = AdaptivePolicy()
        p.configure_strategy("auto")
        p.can_capture(0, measuring=True, route_ms=route)
        p.sent(1,78000,0,preview=True)
        assert p.ack(1,delay) and p.constrained()
    p = AdaptivePolicy()
    p.configure_strategy("auto")
    p.can_capture(0,measuring=True,route_ms=1500)
    p.drained(78000,.4)
    assert p.constrained()
    p.sent(1,35000,0)
    assert not p.can_capture(.25,video=True,measuring=True,route_ms=1500)


def test_signing_time_does_not_allow_a_large_startup_burst_or_set_a_movie_rate():
    # A first handshake can include ~160 ms of signature and device setup.
    # Without any other hint the first repairs filled the path before input.
    for route,delay in [(1660,1.894), (560,.712), (1570,1.99)]:
        p = AdaptivePolicy()
        p.configure_strategy("auto")
        p.can_capture(0, measuring=True, route_ms=route)
        p.sent(1,78043,0,preview=True)
        assert p.ack(1,delay)
        p.can_capture(delay+.02,measuring=True,route_ms=route)
        target=p.repair_target(51200)
        assert 8192 <= target <= 17040
        assert .05 <= p.startup_spacing(target,now=delay+.03) <= .12
        assert p.startup_spacing(2500,now=delay+.1) == 0
        p.begin_motion(delay+.11)
        assert p.video_limit() == 4000000
        p.can_capture(delay+4.5,measuring=True,route_ms=route)
        assert p.repair_target(51200)==51200
    # A genuinely uncongested preview on a long path is still fast.
    p = AdaptivePolicy()
    p.configure_strategy("auto")
    p.sent(1,78043,0,preview=True)
    assert p.ack(1,1.565)
    p.can_capture(1.58,measuring=True,route_ms=1500)
    assert p.repair_target(51200)==51200
    assert not p.startup_spacing(35000,now=1.59)


def test_long_trip_only_primes_a_confirmed_moving_movie_after_the_preview_is_sent():
    pytest.importorskip("av")
    from tests.office_workload_benchmark import Workload, Settings
    scene = Workload(Settings(), "video-full")
    e = AdaptiveEncoder(enable_video=True)
    e.configure_strategy("auto",4096)
    e.mobile_tiles = True
    try:
        preview = e.encode(*scene.frame(0),now=0)
        assert preview[0][0]==b"V"
        p=e.policy
        p.sent(e.sequence,len(preview[0][1])+5,0,preview=True)
        p.can_capture(0,measuring=True,route_ms=1580)
        assert e.encode(*scene.frame(1),now=.04)==[]
        # A single change, even to a dense photo, must not start a movie.
        assert e.encode(*scene.frame(13),now=.45)==[]
        assert e.encode(*scene.frame(13),now=.55)==[]
        frames=e.encode(*scene.frame(21),now=.7)
        assert len(frames)==1 and frames[0][0]==b"H" and frames[0][1][1] & 1
        assert p.preview_pending()
        p.sent(e.sequence,len(frames[0][1])+5,.7,video=True)
        assert .11<=p.startup_spacing(6600,video=True,now=.7)<=.15
        for i in range(3,9):
            assert p.can_capture(.7+i/10,video=True,measuring=True,route_ms=1580)
            p.sent(i,7100,.7+i/10,video=True)
        assert not p.can_capture(3.9,video=True,measuring=True,route_ms=1580)
        assert p.ack(1,2.15)
        assert p.can_capture(2.16,video=True,measuring=True,route_ms=1580)
        assert not p.preview_pending()
    finally:
        e.close()


def test_pending_preview_still_blocks_repaints_and_early_video_is_bounded():
    p=AdaptivePolicy()
    p.configure_strategy("auto")
    p.sent(1,140959,0,preview=True)
    for route in [None,15,199,387,4000]:
        p.can_capture(.5,measuring=True,route_ms=route)
        assert not p.may_prime_video(.5)
    p.can_capture(.5,measuring=True,route_ms=1500)
    assert p.may_prime_video(.5)
    assert not p.may_prime_video(.05)
    for n in range(2,5):
        p.sent(n,34500,n/8,video=True)
    assert not p.can_capture(.75,video=True,measuring=True,route_ms=1500)
    assert not p.may_prime_video(.75)
    assert not p.may_prime_video(2.8)
    assert p.ack(1,2.25)
    assert not p.may_prime_video(2.3)


@pytest.mark.parametrize("mode,scene,route", [("auto","coding",1500), ("video","scroll",1500),
                         ("auto","video-full",45), ("office","video-full",1400)])
def test_pending_preview_does_not_prime_text_or_short_and_legacy_paths(mode, scene, route):
    from tests.office_workload_benchmark import Workload, Settings
    w = Workload(Settings(),scene)
    e=AdaptiveEncoder(enable_video=True)
    e.configure_strategy(mode,4096)
    e.mobile_tiles = True
    try:
        preview=e.encode(*w.frame(0),now=0)
        p=e.policy
        p.sent(e.sequence,len(preview[0][1])+5,0,preview=True)
        p.can_capture(.15,measuring=True,route_ms=route)
        for i in [12,18,24,30]:
            packets=e.encode(*w.frame(i),now=i/30)
            assert all(kind==b'F' and len(body)<40 for kind,body in packets)
        assert p.preview_pending() and not e.video_encoder
    finally:
        e.close()


def test_a_real_delivery_bounds_the_setup_estimate_before_choosing_a_first_movie_rate():
    for route, preview, actual in [(1870,2.225,1.57),(815,1.157,.57)]:
        p=AdaptivePolicy()
        p.configure_strategy('auto')
        p.can_capture(0,measuring=True,route_ms=route)
        p.sent(1,140959,0,preview=True)
        p.ack(1,preview)
        for i in range(6):
            sample(p,i+2,preview+.1+i*.12,actual,6700)
        p.can_capture(preview+1+actual,video=True,measuring=True,route_ms=route)
        assert 1000000 <= p.video_limit() <= 1500000


def test_only_recent_acknowledgements_for_the_current_video_bound_the_startup_estimate():
    p=AdaptivePolicy()
    p.configure_strategy("auto")
    # A fast ACK from a previous route must not be used for the new session.
    p.sent(1,100,0)
    p.ack(1,.03)
    p.can_capture(5,measuring=True,route_ms=1510)
    p.sent(2,131000,5,preview=True)
    p.ack(2,6.56)
    for i in range(6):
        sample(p,i+3,6.6+i*.12,1.57,6700)
    p.can_capture(9,video=True,measuring=True,route_ms=1510)
    assert p.video_limit()==4000000


@pytest.mark.parametrize("route,upper,bytes_queued,enabled", [
    (1507,2375000,447000,True), (1540,4000000,179000,True),
    (511,4000000,447000,True), (1507,4000000,447000,False)
])
def test_high_capacity_long_route_cannot_fill_the_entire_ack_window_each_second(
        route, upper, bytes_queued, enabled):
    p=AdaptivePolicy()
    p.configure_strategy('auto')
    for i in range(8):
        sample(p, i, i*.04, route/1000+.04, 5500)
    p.can_capture(1.9, video=True, route_ms=route, measuring=enabled)
    assert p.video_limit()==4000000
    # Healthy receipts and a large amount of genuine AVC already in flight.
    # A single large preview on a long path did not justify reducing quality.
    for i in range(30):
        p.sent(i+8, bytes_queued//30,2+i*.033,video=True)
    p.can_capture(3.0,video=True,route_ms=route,measuring=enabled)
    if upper < 4000000:
        assert 2000000 <= p.video_limit() <= upper
    else:
        assert p.video_limit()==upper
    assert not p.constrained()
    p.sent(40,520000,3.1,video=True)
    assert not p.can_capture(3.15,video=True,route_ms=route,measuring=enabled)
