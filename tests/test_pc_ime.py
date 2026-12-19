"""Offline IME routing. No Windows input, clipboard, focus change or real IME."""
import ctypes
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from windows.pc_ime import (CanvasComposition, CompositionReader, GCS_RESULTSTR, GCS_COMPSTR,
                            WM_IME_STARTCOMPOSITION, WM_IME_COMPOSITION, WM_IME_ENDCOMPOSITION)
from windows.pc_viewer import Viewer


class FakeImm:
    def __init__(self, raw, size=None, short=False):
        self.raw, self.size, self.short = raw, size, short
        self.released, self.reads = [], []

    def ImmGetContext(self, hwnd):
        return 21 if hwnd == 11 else None

    def ImmReleaseContext(self, hwnd, context):
        self.released.append((hwnd, context))
        return 1

    def ImmGetCompositionStringW(self, context, code, buffer, size):
        assert context == 21 and code == GCS_RESULTSTR
        self.reads.append(size)
        if not size:
            assert buffer is None
            return len(self.raw) if self.size is None else self.size
        assert size == len(self.raw)
        ctypes.memmove(buffer, self.raw, size)
        return size - int(self.short)


def test_inline_composition_does_not_read_pinyin_or_repeat_commit():
    value = 'Handy 中文🙂'
    api = FakeImm(value.encode('utf-16-le'))
    received, messages = [], []
    ime = CanvasComposition(CompositionReader(api), received.append, messages.append)
    assert not ime.process(11, WM_IME_STARTCOMPOSITION, 0)
    assert not ime.process(11, WM_IME_COMPOSITION, GCS_COMPSTR)
    assert ime.process(12, WM_IME_COMPOSITION, GCS_RESULTSTR)
    assert not received and not api.reads
    assert ime.process(11, WM_IME_COMPOSITION, GCS_RESULTSTR)
    assert not ime.process(11, WM_IME_ENDCOMPOSITION, 0)
    assert api.reads == [0, len(api.raw)] and api.released == [(11,21)]
    assert received == [dict(type='text', text=value)] and not messages
    assert all(value not in str(v) for v in vars(ime).values())


@pytest.mark.parametrize('args', [(b'',-1), (b'',32770), (b'0',1), (b'\x00\xd8',),
                                   (b'A\0',2,True), (b'\x00\x00',), ('字'.encode('utf-16-le')*5500,)])
def test_ime_invalid_size_short_read_invalid_utf16_control_and_oversize(args):
    api = FakeImm(*args)
    received, messages = [], []
    ime = CanvasComposition(CompositionReader(api), received.append, messages.append)
    ime.process(11, WM_IME_COMPOSITION, GCS_RESULTSTR)
    assert not received and len(messages) == 1 and '未发送' in messages[0]
    assert api.released == [(11,21)]


def test_no_late_commit_after_focus_loss_or_during_context_read():
    received = []
    ime = CanvasComposition(Mock(return_value='甲'), received.append, Mock())
    ime.process(11, WM_IME_STARTCOMPOSITION, 0)
    ime.reset()
    assert ime.process(11, WM_IME_COMPOSITION, GCS_RESULTSTR)
    assert not received and not ime.read.called
    ime.process(11, WM_IME_STARTCOMPOSITION, 0)
    ime.read.side_effect = lambda _: ime.reset() or '乙'
    ime.process(11, WM_IME_COMPOSITION, GCS_RESULTSTR)
    assert not received
    ime.read.side_effect = None
    ime.process(11, WM_IME_STARTCOMPOSITION, 0)
    ime.process(11, WM_IME_COMPOSITION, GCS_RESULTSTR)
    assert received == [dict(type='text', text='甲')]


def test_no_missing_context_read_or_unrequested_raw_input():
    api = FakeImm(b'')
    with pytest.raises(OSError):
        CompositionReader(api)(12)
    assert not api.reads and not api.released
    assert CompositionReader(api)(11) == ''
    assert api.reads == [0] and api.released == [(11,21)]


@pytest.mark.parametrize('blocked', ['closed', 'no_arm', 'view', 'unfocused', 'no_frame', 'reconnect',
                                     'resize', 'clipboard', None])
def test_window_rechecks_input_authority_at_commit_time(blocked):
    v = Viewer.__new__(Viewer)
    v.desktop = SimpleNamespace(send=Mock(), waiting_for_frame=blocked=='resize')
    v.closed, v.engaged, v.interactive = blocked=='closed', blocked!='no_arm', blocked!='view'
    v.native = SimpleNamespace(enabled=blocked!='unfocused')
    v.frame, v.resume_wait = blocked!='no_frame', blocked=='reconnect'
    v.clip_job = object() if blocked=='clipboard' else None
    value = dict(type='text', text='中文')
    v.commit(value)
    if blocked:
        v.desktop.send.assert_not_called()
    else:
        v.desktop.send.assert_called_once_with(value)


def test_local_candidates_use_a_line_near_the_click_in_the_fitted_image():
    from windows.pc_ime import CaretAnchor
    from windows.pc_controls import fit
    image = (1920, 1080)
    anchor = CaretAnchor((1440, 270), image)
    assert anchor.location(fit(image, (960, 760))) == (720, 236, 18)
    assert anchor.location(fit(image, (1200, 540))) == (840, 126, 18)
    # Clicking at an edge, including when there is only one display pixel.
    assert CaretAnchor((1919, 1079), image).location((5, 25, 960, 540)) == (964, 547, 18)
    assert CaretAnchor((0, 0), image).location((5, 25, 960, 540)) == (5, 25, 18)
    assert anchor.location((40, 20, 1, 1)) == (40, 20, 1)


def test_left_click_drives_ime_without_changing_pointer_traffic_or_following_hover(tmp_path):
    from tests.test_pc_multi_windows import pair_of_windows
    from PIL import Image
    _, first, other = pair_of_windows(tmp_path)
    first.frame = (1, Image.new('RGB', (960, 540)), (13, 17, True))
    first.bounds = lambda: (960, 760)
    point = SimpleNamespace(x=600, y=410)
    first.click(point, 1, True)
    first.click(point, 1, False)
    assert first.native.position_ime.call_args.args == ((600, 401, 18),)
    assert [first.desktop.commands.get(timeout=1) for _ in range(2)] == [
        dict(type='pointer_button', x=600, y=300, button=1, down=down) for down in (True, False)]
    first.last_move = 0
    first.move(SimpleNamespace(x=25, y=140))
    first.click(SimpleNamespace(x=55, y=280), 3, True)
    first.click(SimpleNamespace(x=55, y=280), 3, False)
    first.click(SimpleNamespace(x=200, y=10), 1, True)  # letterbox
    first.focused()
    assert first.native.position_ime.call_args.args == ((600, 401, 18),)
    first.bounds = lambda: (1200, 540)
    first.focused()
    assert first.native.position_ime.call_args.args == ((720, 291, 18),)
    other.click(SimpleNamespace(x=12, y=30), 1, True)
    first.native.position_ime.reset_mock()
    first.focused()
    first.click(point, 1, False)
    first.native.position_ime.assert_not_called()
    assert other.native.position_ime.call_args.args == ((12, 21, 18),)


@pytest.mark.parametrize('blocked', ['view', 'keyboard', 'rearm', 'waiting', 'no_frame'])
def test_no_placement_for_blocked_clicks(tmp_path, blocked):
    from tests.test_pc_multi_windows import pair_of_windows
    _, v, _ = pair_of_windows(tmp_path)
    v.interactive = blocked != 'view'
    v.keyboard.set(blocked != 'keyboard')
    v.resume_wait = blocked == 'rearm'
    v.desktop.waiting_for_frame = blocked == 'waiting'
    if blocked == 'no_frame':
        v.frame = None
    v.click(SimpleNamespace(x=42, y=22), 1, True)
    assert v.ime_anchor is None
    if blocked != 'rearm':
        v.native.position_ime.assert_not_called()


class PositionImm(FakeImm):
    def __init__(self):
        super().__init__(b'')
        self.windows = []

    def ImmSetCompositionWindow(self, context, ptr):
        form = ptr._obj
        assert context == 21 and ctypes.sizeof(form) == 28
        self.windows.append(('compose', form.dwStyle, form.ptCurrentPos.x, form.ptCurrentPos.y))
        return 1

    def ImmGetCandidateWindow(self, context, index, ptr):
        form = ptr._obj
        form.dwIndex, form.dwStyle = index, 0x40
        form.ptCurrentPos.x, form.ptCurrentPos.y = 11, 12
        return 1

    def ImmSetCandidateWindow(self, context, ptr):
        form = ptr._obj
        assert context == 21 and ctypes.sizeof(form) == 32
        r = form.rcArea
        self.windows.append(('list', form.dwIndex, form.dwStyle, form.ptCurrentPos.x, form.ptCurrentPos.y,
                             (r.left, r.top, r.right, r.bottom)))
        return 1


class PositionUser:
    def ClientToScreen(self, hwnd, ptr):
        assert hwnd == 41
        ptr._obj.x -= 1700
        ptr._obj.y += 100
        return 1

    def ScreenToClient(self, hwnd, ptr):
        assert hwnd == 11
        ptr._obj.x += 1725
        ptr._obj.y -= 20
        return 1


def test_native_position_uses_receiving_window_coordinates_and_releases_the_context():
    from windows.pc_ime import ImePlacement
    api = PositionImm()
    placement = ImePlacement(41, PositionUser(), api)
    placement.apply(11)
    assert not api.windows
    placement.anchor = (300, 160, 20)
    placement.apply(11)
    assert api.windows == [('compose', 2, 325, 240), ('list', 0, 128, 325, 240, (325, 240, 326, 260))]
    assert api.released == [(11, 21)] and not api.reads
    # A candidate opening a second list must not replace the saved original.
    placement.apply(11, 0b110)
    assert [event[1] for event in api.windows[-2:]] == [1, 2]
    placement.restore()
    assert {event[1] for event in api.windows[-3:]} == {0, 1, 2}
    assert all(event[2:5] == (0x40, 11, 12) for event in api.windows[-3:])
    assert api.released == [(11, 21)] * 3 and not api.reads
    placement.restore()
    assert len(api.released) == 3


def test_missing_ime_or_coordinate_failure_never_uses_screen_origin():
    from windows.pc_ime import ImePlacement
    api, user = PositionImm(), PositionUser()
    placement = ImePlacement(41, user, api)
    placement.anchor = (90, 45, 18)
    user.ClientToScreen = Mock(return_value=0)
    placement.apply(11)
    assert not api.windows and not api.reads
    placement = ImePlacement(12, user, api)
    placement.anchor = (56, 34, 18)
    placement.apply(12)
    assert not api.windows and not api.reads
    placement = ImePlacement(11, user, api)
    placement.anchor = (56, 34, 18)
    api.ImmSetCompositionWindow = Mock(side_effect=OSError('IME unavailable'))
    placement.apply(11)
    assert not api.windows and api.released[-1] == (11, 21)


def blink_frames(box=(220, 70, 222, 90), shade=10):
    from PIL import Image
    off = Image.new('RGB', (960, 540), 'white')
    on = off.copy()
    on.paste((shade, shade, shade), box)
    return off, on


def test_track_only_a_confirmed_blink_after_a_local_edit():
    from windows.pc_ime import CaretAnchor
    off, on = blink_frames()
    rect = (30, 50, 960, 540)
    a = CaretAnchor((100, 80), off.size)
    a.edited(5.)
    assert not a.observe(off, on, (192, 64, 256, 128), 5.10)
    assert a.location(rect) == (130, 121, 18)
    assert not a.observe(off, on, (192, 64, 256, 128), 5.20)
    assert a.observe(on, off, (192, 64, 256, 128), 5.60)
    assert a.location(rect) == (250, 120, 20)
    # A far left line break must still follow typing in the same editor.
    a.edited(6.)
    off, on = blink_frames((12, 96, 13, 116))
    assert not a.observe(on, off, (0, 64, 64, 128), 6.2)
    assert a.observe(off, on, (0, 64, 64, 128), 6.7)
    assert a.location(rect) == (42, 146, 20)
    assert not any(hasattr(value, 'getpixel') for value in vars(a).values())


@pytest.mark.parametrize('box,shade', [
    ((208, 80, 233, 83), 0), ((215, 65, 221, 78), 0), ((220, 6, 221, 120), 0),
    ((220, 72, 221, 78), 0), ((220, 70, 221, 90), 240),
    ((220, 450, 221, 470), 0), ((880, 70, 882, 90), 0)])
def test_animations_far_marks_noise_and_non_caret_shapes_cannot_move_input(box, shade):
    from windows.pc_ime import CaretAnchor
    off, on = blink_frames(box, shade)
    a = CaretAnchor((100, 80), off.size)
    a.edited(10.)
    assert not a.observe(off, on, box, 10.1)
    assert not a.observe(on, off, box, 10.6)
    assert a.point == (100, 80)


def test_visual_follow_is_bounded_and_stops_at_old_frames_or_resize():
    from windows.pc_ime import CaretAnchor
    off, on = blink_frames()
    a = CaretAnchor((100, 80), off.size)
    # A remote animation without a local edit must not steal the anchor.
    assert not a.observe(off, on, (192, 64, 256, 128), 1.)
    assert not a.observe(on, off, (192, 64, 256, 128), 1.5)
    a.edited(2.)
    assert not a.observe(off, on, (0, 0, 960, 540), 2.1)
    assert not a.observe(on, off, (192, 64, 256, 128), 2.6)
    assert not a.observe(off, on, (192, 64, 256, 128), 6.)
    assert not a.observe(off, on.resize((480, 270)), (0, 0, 64, 64), 6.2)
    assert a.point == (100, 80)


def test_confirmed_text_and_navigation_enable_brief_local_follow_without_sending_position(tmp_path):
    from tests.test_pc_multi_windows import pair_of_windows
    from unittest.mock import patch
    from PIL import Image
    import weakref
    _, view, _ = pair_of_windows(tmp_path)
    off, on = blink_frames()
    view.bounds = lambda: off.size
    view.frame, view.rendered, view.render_bounds = (1, off, (0, 0, False)), off, off.size
    view.background, view.photo, view.cursor = 1, None, Mock()
    view.frame_wait = False
    view.active_until = 0
    for down in (True, False):
        view.click(SimpleNamespace(x=100, y=80), 1, down)
    assert len(view.desktop._take_commands()) == 2
    with patch('windows.pc_viewer.ImageTk.PhotoImage', return_value=None), \
            patch('windows.pc_viewer.time.monotonic', return_value=5.) as clock:
        view.commit(dict(type='text', text='甲乙'))
        assert view.desktop._take_commands() == [dict(type='text', text='甲乙')]
        for seq, frame, when in [(2, on, 5.2), (3, off, 5.7)]:
            frame._handy_delta = weakref.ref(view.rendered), (192, 64, 256, 128)
            clock.return_value = when
            view.desktop.frames.put((seq, frame, (400, 140, True)))
            view.paint()
        assert not view.desktop._take_commands()
        assert view.native.position_ime.call_args.args == ((220, 70, 20),)
        clock.return_value = 9.
        view.key(13, 0, True)
        view.key(13, 0, False)
        assert view.ime_anchor.until > 9.
        assert [e['type'] for e in view.desktop._take_commands()] == ['key', 'key']


def test_focus_arriving_after_both_button_edges_still_gets_clicked_position(tmp_path):
    from tests.test_pc_multi_windows import pair_of_windows
    _, v, _ = pair_of_windows(tmp_path)
    v.window.focus_get.return_value = None
    for down in (True, False):
        v.click(SimpleNamespace(x=12, y=40), 1, down)
    v.native.position_ime.assert_not_called()
    v.window.focus_get.return_value = v.canvas
    v.canvas_focus_in()
    v.native.position_ime.assert_called_with((12, 31, 18))


def test_focus_loss_during_native_update_restores_instead_of_writing_afterwards():
    from windows.pc_ime import ImePlacement
    api = PositionImm()
    placement = ImePlacement(11, PositionUser(), api)
    placement.anchor = (56, 34, 18)
    placement.apply(11)
    def lose_focus(context, ptr):
        placement.anchor = None
        placement.restore()
        return 1
    api.ImmSetCompositionWindow = lose_focus
    placement.apply(11)
    assert len(api.windows) == 3
    assert api.windows[-1][2:5] == (0x40, 11, 12)
    assert len(api.released) == 3


@pytest.mark.parametrize('seq', [0xffffffff, 100])
def test_negotiated_caret_follows_only_frames_after_click_and_never_moves_the_mouse(tmp_path, seq):
    from tests.test_pc_multi_windows import pair_of_windows
    from windows.pc_desktop import ReceiverFeatures
    _, _, v = pair_of_windows(tmp_path)
    v.desktop.receiver = ReceiverFeatures(dict(platform='macos', capabilities=['input', 'ime-caret-v1']))
    image = v.frame[1]
    v.frame, v.rendered, v.render_bounds = (seq, image, (0, 0, False)), image, (80, 80)
    for down in (True, False):
        v.click(SimpleNamespace(x=50, y=40), 1, down)
    assert len(v.desktop._take_commands()) == 2
    v.native.position_ime.reset_mock()
    next_seq = (seq + 1) & 0xffffffff
    v.desktop.record_status(dict(type='status', width=80, height=80, sequence=next_seq, caret=[20, 26, 18]))
    v.paint()
    v.native.position_ime.assert_not_called()
    v.frame = next_seq, image, (0, 0, False)
    v.paint()
    v.native.position_ime.assert_called_with((20, 26, 18))
    assert not v.desktop._take_commands()
    # Reusing a pre-click report would move the UI back to the first field.
    v.click(SimpleNamespace(x=65, y=60), 1, True)
    v.click(SimpleNamespace(x=65, y=60), 1, False)
    v.paint()
    v.native.position_ime.assert_called_with((65, 51, 18))


@pytest.mark.parametrize('bad', [
    {'width': 70}, {'height': 50}, {'height': 80.}, {'sequence': True}, {'sequence': 2**32},
    {'sequence': 9}, {'sequence': 10}, {'sequence': 12}, {'caret': [4, 5, True]}, {'caret': []},
    {'caret': [-1, 0, 18]}, {'caret': [80, 0, 18]}, {'caret': [1, 1, 0]}, {'caret': [1, 75, 18]},
    {'caret': [22, 30, 18, 1]}, {'caret': None}, {'caret': 'invalid'}, {'caret': {'x': 0, 'y': 0}},
    {'role': 'controller'}, {'legacy': True}])
def test_malformed_unnegotiated_stale_or_future_caret_is_ignored(tmp_path, bad):
    from tests.test_pc_multi_windows import pair_of_windows
    from windows.pc_desktop import ReceiverFeatures
    _, _, v = pair_of_windows(tmp_path)
    if not bad.get('legacy'):
        v.desktop.receiver = ReceiverFeatures(dict(platform='macos', capabilities=['input', 'ime-caret-v1']))
    image = v.frame[1]
    v.frame, v.rendered, v.render_bounds = (10, image, (0, 0, False)), image, (80, 80)
    for down in (True, False):
        v.click(SimpleNamespace(x=50, y=40), 1, down)
    v.frame = 11, image, (0, 0, False)
    v.desktop.record_status(dict(type='status', width=80, height=80, sequence=11, caret=[25, 26, 18]) | bad)
    v.paint()
    v.native.position_ime.assert_called_with((50, 31, 18))


def test_statistics_cannot_overwrite_unpainted_caret_and_reset_discards_hint(tmp_path):
    from tests.test_pc_multi_windows import pair_of_windows
    from windows.pc_desktop import ReceiverFeatures
    _, _, v = pair_of_windows(tmp_path)
    desk = v.desktop
    desk.receiver = ReceiverFeatures(dict(platform='macos', capabilities=['input', 'ime-caret-v1']))
    image = v.frame[1]
    v.frame, v.rendered, v.render_bounds = (10, image, (0, 0, False)), image, (80, 80)
    desk.record_status(dict(type='status', width=80, height=80, sequence=11, caret=[12, 14, 16]))
    for down in (True, False):
        v.click(SimpleNamespace(x=50, y=40), 1, down)
    v.frame = 11, image, (0, 0, False)
    v.paint()
    v.native.position_ime.assert_called_with((50, 31, 18))
    desk.record_status(dict(type='status', width=80, height=80, sequence=12, caret=[24, 40, 20]))
    desk.record_status(dict(type='status', width=80, height=80, fps=30))
    assert desk.status['fps'] == 30 and 'caret' not in desk.status
    v.frame = 12, image, (0, 0, False)
    v.paint()
    v.native.position_ime.assert_called_with((24, 40, 20))
    with desk._lock:
        desk._invalidate_locked()
    assert desk.ime_hint is None


@pytest.mark.parametrize('control,features', [
    (False, ['input','ime-caret-v1']), (True, ['input']), (True, ['ime-caret-v1'])])
def test_no_hint_retained_without_both_control_and_capability(tmp_path, control, features):
    from tests.test_pc_multi_windows import pair_of_windows
    from windows.pc_desktop import ReceiverFeatures
    _, _, v = pair_of_windows(tmp_path)
    v.desktop.receiver = ReceiverFeatures(dict(platform='macos', capabilities=features), request_control=control)
    v.desktop.record_status(dict(type='status', width=80, height=80, sequence=10, caret=[2, 3, 18]))
    assert v.desktop.ime_hint is None and 'caret' not in v.desktop.status
