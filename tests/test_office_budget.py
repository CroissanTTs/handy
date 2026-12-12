"""Media pacing with synthetic clocks only."""
import math

import pytest


def budget(**kwargs):
    from windows.office_budget import MediaBudget
    return MediaBudget(**kwargs)


def test_budget_delays_without_reserving_then_debits_on_retry():
    b = budget(clock=lambda: 0)
    assert b.delay_for(65536, now=0) == 0
    assert b.delay_for(16384, now=0) == pytest.approx(.128)
    assert b.delay_for(16384, now=0) == pytest.approx(.128)
    assert b.delay_for(16384, now=.128) == 0
    assert b.delay_for(16384, now=.128) == pytest.approx(.128)


@pytest.mark.parametrize('rate', [256, 512, 1024, 2048, 4096])
def test_budget_average_and_idle_burst_are_bounded(rate):
    clock = [0.0]
    b = budget(rate_kbps=rate, clock=lambda: clock[0])
    total = 0
    for _ in range(160):
        wait = b.delay_for(16384)
        assert math.isfinite(wait) and wait >= 0
        if wait:
            clock[0] += wait + 1e-10
            assert b.delay_for(16384) == 0
        total += 16384
        assert total <= 65536 + clock[0] * rate * 1000 / 8 + 1
    clock[0] += 100
    assert b.delay_for(65536) == 0
    assert b.delay_for(1) > 0


def test_reconfigure_preserves_spent_budget_and_refills_at_old_rate():
    clock = [0.0]
    b = budget(clock=lambda: clock[0])
    b.delay_for(65536)
    b.configure(4096)
    assert b.delay_for(16384) == pytest.approx(.032)
    clock[0] = .01
    b.configure(256)
    assert b.delay_for(16384) == pytest.approx((16384 - 5120) / 32000)
    clock[0] = 100
    b.configure(4096)
    assert b.delay_for(65536) == 0
    assert b.delay_for(1) > 0


@pytest.mark.parametrize('value', [0, 1, 255, 300, 8192, True, 1024.0, float('inf')])
def test_budget_rejects_non_enumerated_rates(value):
    with pytest.raises(ValueError):
        budget(rate_kbps=value)


@pytest.mark.parametrize('size', [-1, 65537, True, 1.5, float('nan')])
def test_fragment_must_fit_finite_burst(size):
    with pytest.raises(ValueError):
        budget(clock=lambda: 0).delay_for(size)


def test_invalid_clock_and_backward_time_cannot_create_tokens():
    b = budget(clock=lambda: 10)
    assert b.delay_for(65536, now=10) == 0
    assert b.delay_for(1, now=9) > 0
    for now in [float('nan'), float('inf')]:
        with pytest.raises(ValueError):
            b.delay_for(1, now=now)
    assert b.delay_for(0, now=10) == 0
