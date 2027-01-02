"""Geometry and toolbar behavior for the Windows desktop controller. No live host."""
from types import SimpleNamespace

import pytest

from windows import pc_viewer


class Surface:
    """Tk reports the outer zoomed extent in geometry(), including before a retry."""
    def __init__(self, state='normal'):
        self.mode = state
        self.normal = ''
        self.events = []

    def geometry(self, box=None):
        if box is not None:
            self.normal = box
            self.events.append(('geometry', box))
        return self.normal if self.mode != 'zoomed' else '2544x1340+0+0'

    def state(self, value=None):
        if value is not None:
            self.mode = value
            self.events.append(('state', value))
        return self.mode

    def winfo_screenwidth(self):
        return 2560

    def winfo_screenheight(self):
        return 1440

    def bind(self, event, handler, **opts):
        assert event == '<Configure>'
        self.record = handler

    def minsize(self, *args):
        self.minimum = args


def viewer(state='normal'):
    obj = object.__new__(pc_viewer.Viewer)
    obj.window = Surface(state)
    obj.full = obj.closed = False
    return obj


@pytest.mark.parametrize('plan', [None, SimpleNamespace(geometry='', maximized=False)])
def test_first_desktop_opens_maximized_with_native_frame_and_sensible_restore_box(plan):
    v = viewer()
    v.prepare_window(plan)
    assert v.window.events == [('geometry', '1280x820'), ('state', 'zoomed')]
    assert v.window.minimum == (480, 270) and not v.full and not v.immersive
    assert v._windowed == '1280x820' and v._maximized


@pytest.mark.parametrize('maximized', [False, True])
def test_reconnect_and_fullscreen_keep_the_last_normal_geometry(maximized):
    box = '960x572+130+80'
    v = viewer()
    v.prepare_window(SimpleNamespace(geometry=box, maximized=maximized))
    assert v.window.state() == ('zoomed' if maximized else 'normal')
    assert v._windowed == box
    v.window.record(SimpleNamespace(widget=v.window))
    assert v._windowed == box
    v.window.state('normal')
    v.window.geometry('848x536+50+44')
    v.window.record(SimpleNamespace(widget=object()))
    assert v._windowed == box
    v.window.record(SimpleNamespace(widget=v.window))
    v.window.state('zoomed')
    v.window.record(SimpleNamespace(widget=v.window))
    assert v._maximized
    for mode in ('iconic','withdrawn'):
        v.window.state(mode)
        v.window.record(SimpleNamespace(widget=v.window))
        assert v._maximized
    v.full = True
    v.window.state('normal')
    v.window.geometry('2560x1440+0+0')
    v.window.record(SimpleNamespace(widget=v.window))
    assert v._windowed == '848x536+50+44' and v._maximized


def test_explicitly_hidden_test_or_embedded_windows_are_never_shown_by_preparation():
    v = viewer('withdrawn')
    v.prepare_window(None)
    assert v.window.state() == 'withdrawn'


def test_switching_back_to_a_hidden_maximized_session_restores_zoom(tmp_path):
    from tests.test_pc_viewer_tabs import session
    _, view, _ = session(tmp_path)
    view.window.state.return_value = 'zoomed'
    view._windowed = '842x556+136+112'
    view.set_foreground(False)
    view.window.state.return_value = 'withdrawn'
    view.set_foreground(True)
    view.window.state.assert_any_call('zoomed')
    assert not view.full and view._windowed == '842x556+136+112'


def test_retry_preserves_restore_size_instead_of_zoomed_client_dimensions(tmp_path):
    from tests.test_pc_viewer_tabs import session
    _, view, _ = session(tmp_path)
    view.window.state.return_value = 'zoomed'
    view.window.geometry.return_value = '1920x1014+0+0'
    view._windowed = '868x560+43+60'
    plan = view.reconnect_plan()
    assert plan.maximized and plan.geometry == view._windowed and not plan.full


def test_session_name_uses_actual_glyph_width_and_preserves_duplicate_suffix():
    from windows import session_tabs
    measure = lambda s: sum(7 if ch.isascii() else 13 for ch in s)
    assert session_tabs.fit_title('MacBook Pro', 80, measure) == 'MacBook Pro'
    assert session_tabs.fit_title('编辑电脑 · B4D2', 79, measure).endswith('B4D2')
    for width in (30, 51, 97, 126, 218):
        assert measure(session_tabs.fit_title('影音工作室的剪辑电脑', width, measure)) <= width
        assert measure(session_tabs.fit_title('Studio desktop  ·  E912', width, measure)) <= width


def test_summary_distinguishes_sampling_from_zero_rates_and_retains_display_warnings():
    base = '1661 × 1080    H.264    30 fps'
    stats = dict(fps=30, rates=None)
    assert pc_viewer.session_summary((1661, 1080), 'h.264', stats) == base
    stats.update(rates=dict(up=0, down=24350))
    extra = '  ·  兼容模式，切换后需重连'
    assert pc_viewer.session_summary((1661, 1080), 'h.264', stats, extra) == (
        base + '    下行 24.35 KB/s    上行 0 B/s' + extra)


def test_connection_details_report_rates_once_and_keep_display_warning_at_compact_widths():
    from windows.viewer_bar import summary_labels
    stats = dict(fps=60, rates=dict(up=1200, down=534000))
    line = pc_viewer.session_summary((1920, 1080), 'h.264', stats, '  ·  分辨率切换失败')
    header, choices = summary_labels(line)
    assert header == '1920 × 1080    H.264  ·  分辨率切换失败'
    assert choices[0] == line and '分辨率切换失败' in choices
    assert '下行' not in header
    assert all('分辨率切换失败' in text for text in choices[:-1])
    header, choices = summary_labels('')
    assert not header and choices[-1] == '连接详情'
    header, choices = summary_labels(pc_viewer.session_summary((1920,1080), 'H.264', stats))
    assert header == '1920 × 1080    H.264'
    assert '1920 × 1080    60 fps' in choices
