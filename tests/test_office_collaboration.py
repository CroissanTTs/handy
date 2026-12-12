import threading

import pytest


class Sink:
    def __init__(self): self.events = []
    def apply(self, event): self.events.append(dict(event))


def arbiter():
    from windows.office_collaboration import SharedInputArbiter
    sink = Sink()
    shared = SharedInputArbiter(sink)
    return sink, shared, shared.owner('a'), shared.owner('b')


def test_owned_keys_release_only_after_final_owner():
    sink, shared, a, b = arbiter()
    a.apply({'type':'key','code':17,'down':True})
    b.apply({'type':'key','code':17,'down':True})
    a.release_all()
    assert sink.events == [{'type':'key','code':17,'down':True}]
    b.release_all()
    assert sink.events[-1] == {'type':'key','code':17,'down':False}


def test_atomic_click_drag_blocks_other_pointer_without_moving_it():
    sink, shared, a, b = arbiter()
    a.apply({'type':'pointer_button','x':4,'y':8,'button':1,'down':True})
    assert sink.events == [{'type':'move_abs','x':4,'y':8}, {'type':'button','button':1,'down':True}]
    assert b.apply({'type':'pointer_wheel','x':20,'y':30,'vertical':120,'horizontal':0}) == 'pointer_busy'
    assert len(sink.events) == 2
    a.request_stop(); a.release_all()
    b.apply({'type':'pointer_wheel','x':20,'y':30,'vertical':120,'horizontal':0})
    assert sink.events[-2:] == [{'type':'move_abs','x':20,'y':30}, {'type':'wheel','vertical':120,'horizontal':0}]
    assert shared.pointer_owner == 'b'


def test_text_is_chunked_and_owner_cancellation_does_not_cancel_other_owner():
    sink, shared, a, b = arbiter()
    original = sink.apply
    def apply(event):
        original(event)
        if event['type'] == 'text': a.request_stop()
    sink.apply = apply
    a.apply({'type':'text','text':'a'*200})
    assert [len(e['text']) for e in sink.events] == [64]
    b.apply({'type':'key','code':65,'down':True})
    assert sink.events[-1]['type'] == 'key'


@pytest.mark.parametrize('event', [
    {'type':'pointer_button','x':True,'y':2,'button':1,'down':True},
    {'type':'pointer_button','x':0,'y':2,'button':1,'down':1},
    {'type':'pointer_wheel','x':0,'y':4096,'vertical':0,'horizontal':0},
    {'type':'pointer_wheel','x':0,'y':0,'vertical':0,'horizontal':0,'extra':0},
])
def test_atomic_input_validation_is_strict_and_does_not_touch_target(event):
    sink, _, a, _ = arbiter()
    with pytest.raises(ValueError): a.apply(event)
    assert sink.events == []


def test_atomic_position_and_action_share_one_physical_lock():
    sink, shared, a, b = arbiter()
    entered, resume = threading.Event(), threading.Event()
    original = sink.apply
    def apply(event):
        original(event)
        if event['type']=='move_abs' and event['x']==1:
            entered.set(); assert resume.wait(1)
    sink.apply = apply
    one = threading.Thread(target=a.apply, args=({'type':'pointer_wheel','x':1,'y':1,'vertical':1,'horizontal':0},))
    two = threading.Thread(target=b.apply, args=({'type':'move_abs','x':2,'y':2},))
    one.start(); assert entered.wait(1); two.start(); resume.set()
    one.join(1); two.join(1)
    assert [e['type'] for e in sink.events] == ['move_abs','wheel','move_abs']


def test_failed_release_still_releases_other_owned_buttons_and_unblocks_pointer():
    sink, shared, a, b = arbiter()
    a.apply({'type':'key','code':65,'down':True})
    a.apply({'type':'button','button':1,'down':True})
    original = sink.apply
    def apply(event):
        if event['type']=='key' and not event['down']: raise OSError('synthetic')
        original(event)
    sink.apply = apply
    with pytest.raises(OSError): a.release_all()
    assert sink.events[-1] == {'type':'button','button':1,'down':False}
    b.apply({'type':'move_abs','x':2,'y':3})
    assert sink.events[-1]['type'] == 'move_abs'


def test_controller_walks_between_sparse_targets_and_keeps_clicks_exact():
    from windows.office_collaboration import SharedInputArbiter

    class CursorSink(Sink):
        point = (100, 200)

        def cursor_position(self): return self.point

        def apply(self, event):
            super().apply(event)
            if event['type'] == 'move_abs':
                self.point = event['x'], event['y']

    now = [0.0]
    target = CursorSink()
    shared = SharedInputArbiter(target)
    owner = shared.owner('controller', smooth=True, clock=lambda: now[0])
    owner.apply(dict(type='move_abs', x=900, y=200))
    assert target.point == (100, 200)
    for tick in range(1, 13):
        now[0] = tick / 120
        owner.advance_pointer()
    xs = [event['x'] for event in target.events]
    assert len(xs) >= 10 and xs[-1] == 900
    assert all(0 < b-a <= 80 for a, b in zip([100]+xs, xs))

    owner.apply(dict(type='move_abs', x=1200, y=200))
    owner.apply(dict(type='pointer_button', x=950, y=300, button=1, down=True))
    assert target.events[-2:] == [dict(type='move_abs', x=950, y=300), dict(type='button', button=1, down=True)]
    now[0] += 1
    owner.advance_pointer()
    assert target.point == (950, 300)

    owner.apply(dict(type='move_abs', x=1500, y=500))
    owner.release_all()
    now[0] += 1
    owner.advance_pointer()
    assert target.point == (950, 300) and target.events[-1] == dict(type='button', button=1, down=False)


def test_controller_fine_moves_and_clicks_follow_the_displayed_cursor():
    from windows.office_collaboration import SharedInputArbiter

    class Cursor(Sink):
        point = (40, 40)

        def cursor_position(self):
            return self.point

        def apply(self, event):
            super().apply(event)
            if event['type'] == 'move_abs':
                self.point = event['x'], event['y']

    target = Cursor()
    now = [0.0]
    owner = SharedInputArbiter(target).owner('remote', smooth=True, clock=lambda: now[0])
    owner.apply(dict(type='move_abs', x=44, y=42))
    assert target.point == (44, 42)
    for i in range(1, 9):
        now[0] = i / 50
        owner.apply(dict(type='move_abs', x=44+i*20, y=42))
        now[0] += .017
        owner.advance_pointer()
        assert target.point == (44+i*20, 42)
    now[0] += .25
    owner.apply(dict(type='move_abs', x=700, y=42))
    now[0] += .009
    owner.advance_pointer()
    aimed = target.point
    assert 204 < aimed[0] < 700
    for button in (1, 3, 1, 1):
        for down in (True, False):
            owner.apply(dict(type='button', button=button, down=down))
            now[0] += .1
            owner.advance_pointer()
            assert target.point == aimed
    assert [event['type'] for event in target.events[-8:]] == ['button'] * 8
    owner.apply(dict(type='move_abs', x=720, y=40))
    now[0] += .008
    target.point = (88, 89)
    now[0] += .020
    owner.advance_pointer()
    assert target.point == (88, 89)


def test_controller_late_ticks_and_bursts_cannot_skip_across_the_desktop():
    from windows.office_collaboration import SharedInputArbiter
    from math import dist

    class Cursor(Sink):
        point = (10, 10)

        def cursor_position(self):
            return self.point

        def apply(self, event):
            super().apply(event)
            if event['type'] == 'move_abs':
                self.point = event['x'], event['y']

    target = Cursor()
    now = [0.0]
    owner = SharedInputArbiter(target).owner('phone', smooth=True, clock=lambda: now[0])
    start = target.point
    for x in (150, 700, 1100, 1800):
        owner.apply(dict(type='move_abs', x=x, y=x//2))
    now[0] += .080
    owner.advance_pointer()
    first = target.point
    assert 0 < dist(first, start) <= 81
    for _ in range(10):
        owner.advance_pointer()
    assert target.point == first, 'no catch-up burst at the same instant'
    for i in range(36):
        now[0] += .009
        before = target.point
        owner.advance_pointer()
        assert dist(before, target.point) <= 81
        if target.point == (1800, 900):
            break
    assert target.point == (1800, 900) and i < 32
    owner.apply(dict(type='move_abs', x=10, y=900))
    now[0] += .009
    owner.advance_pointer()
    here = target.point
    owner.apply(dict(type='move_abs', x=1900, y=900))
    now[0] += .009
    owner.advance_pointer()
    assert here[0] < target.point[0] < 1900, 'a reversal replaces the old path immediately'
    owner.apply(dict(type='button', button=1, down=True))
    held = target.point
    now[0] += .20
    owner.advance_pointer()
    assert held == target.point
    owner.release_all()
