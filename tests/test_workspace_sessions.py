"""Multi-session workspace. No actual UI, socket, desktop or OS credentials."""
from types import SimpleNamespace
from unittest.mock import Mock

from windows.devices_ui import Devices
from windows.files_ui import FilesPage
from windows.pc_ui import Hub
from windows import session_tabs


A, B, C = '192.0.2.23', '192.0.2.87', '192.0.2.37'


class Desktop:
    def __init__(self, ip, events):
        self.address, self.closed = ip, False
        self.foreground = self.pause_supported = True
        self.window, self.canvas = Mock(), Mock()
        self.native = SimpleNamespace(enabled=False)
        self.engaged = self.clip_job = None
        self.events = events
        self.interactive = True

    def lost_focus(self):
        self.engaged = False
        self.events.append((self.address, 'release'))

    def set_foreground(self, active):
        if self.foreground != active:
            self.foreground = active
            self.events.append((self.address, active))


def devices():
    hub = Devices.__new__(Devices)
    events = []
    hub.viewers = {ip:Desktop(ip, events) for ip in [A,B]}
    a, b = hub.viewers.values()
    b.foreground = False
    hub.current_viewer = a
    hub.window, hub.home, hub.refresh, hub.note = Mock(), Mock(), Mock(), Mock()
    hub.job = None
    hub.refresh_tabs = Mock()
    hub.device_label = lambda ip: {A:'卧室',B:'办公'}[ip]
    return hub, a, b, events


def test_names_preserve_ordinary_titles_disambiguate_peers_and_hide_default_addresses():
    names = {A:'Study', B:'study', C:C}
    one = session_tabs.labels(names)
    assert one == session_tabs.labels(dict(reversed(list(names.items()))))
    assert one[A].startswith('Study') and one[B].startswith('study')
    assert one[A].casefold() != one[B].casefold()
    assert one[C] and all(ip not in label for ip, label in one.items())
    assert session_tabs.labels({A:' 书房的 Mac  '})[A] == '书房的 Mac'
    assert session_tabs.labels({A:'', B:None})[A] != session_tabs.labels({A:'', B:None})[B]


def test_switch_pauses_before_resume_and_stale_callbacks_are_ignored():
    hub, a, b, events = devices()
    a.engaged = True
    hub.switch(b)
    assert events == [(A, 'release'), (A, False), (B, True)]
    assert hub.current_viewer is b
    a.window.withdraw.assert_called_once()
    b.window.deiconify.assert_called_once()
    hub.viewer_hidden(a)
    hub.switch(b)
    assert hub.current_viewer is b and len(events)==3
    hub.switch(a)
    assert events[-2:] == [(B, False), (A, True)]
    old = hub.viewers[B]
    hub.viewers[B] = Desktop(B, [])
    hub.switch(old)
    assert hub.current_viewer is a
    hub.show()
    assert hub.current_viewer is None
    assert not a.foreground
    hub.home.select_page.assert_called_with('devices')


def test_minimize_only_pauses_the_active_session_and_never_revives_it_on_its_own():
    hub, a, b, events = devices()
    hub.viewer_hidden(b)
    assert not events
    hub.viewer_hidden(a)
    assert events == [(A, False)] and hub.current_viewer is None
    a.window.deiconify.assert_not_called()
    hub.switch(a)
    assert events[-1] == (A, True)


def test_close_background_does_not_replace_owner_or_retry():
    hub, a, b, events = devices()
    hub.reconnect = Mock()
    hub.viewer_closed(b, '断开', plan=object())
    assert hub.current_viewer is a and not events and list(hub.viewers) == [A]
    hub.reconnect.assert_not_called()
    hub.viewer_closed(b, '迟到的回调')
    assert hub.current_viewer is a


def file_page(hub):
    page = FilesPage.__new__(FilesPage)
    page.home = SimpleNamespace(hub=hub, current='files', select_page=Mock(), root=Mock())
    page.detach, page.refresh, page._show = Mock(), Mock(), Mock()
    page.active = None
    page.choose, page.detail, page.name, page.open = Mock(), Mock(), Mock(), Mock()
    page._picker = Mock()
    return page


def test_global_files_never_open_the_desktop_selection_even_if_its_browser_is_live():
    hub, a, b, events = devices()
    hub.selected = Mock(return_value=B)
    hub.choose, hub.start = Mock(), Mock()
    page = file_page(hub)
    hub.transfers[B] = Mock(closed=False)
    page.landing()
    assert page.address is None and page.origin is None
    hub.selected.assert_not_called()
    hub.start.assert_not_called()
    hub.choose.assert_not_called()
    hub.transfers[B].activate.assert_not_called()


def test_file_back_uses_specific_original_viewer_and_drops_replaced_binding():
    hub,a,b,_ = devices()
    page = file_page(hub)
    page.address, page.origin = B, b
    page.back()
    assert hub.current_viewer is b
    page.address, page.origin = A, a
    hub.viewers[A] = Desktop(A, [])
    page.back()
    assert hub.current_viewer is b and page.origin is None and page.address is None
    a.window.deiconify.assert_not_called()


def test_file_picker_uses_explicit_binding_not_a_home_selection(tmp_path,monkeypatch):
    hub = Hub.__new__(Hub)
    hub.setup_connections(tmp_path, [])
    hub.address = Mock(get=Mock(return_value=B))
    hub.note, hub.cancel_button, hub._clear_offer = Mock(), Mock(), Mock()
    from windows import pc_ui
    monkeypatch.setattr(pc_ui, 'Job', lambda peer,operation:SimpleNamespace(peer=peer))
    hub.start('files', file_address=A)
    assert hub.job.peer.address==A
    hub.address.set.assert_not_called()
    hub.address.get.assert_not_called()
