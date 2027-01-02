"""No live identities, searches, sockets or desktop capture."""
import gc
import sys
import tkinter as tk
import weakref
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from windows import devices_ui, host_ui, pc_pairing, visuals

WIN = '192.0.2.2'
MAC = '192.0.2.3'
PINS = {WIN: '1' * 64, MAC: '2' * 64}


@pytest.fixture(scope='module')
def workbench():
    if sys.platform != 'win32':
        pytest.skip('Windows Tk')
    gc.collect()
    root = tk.Tk()
    root.withdraw()
    root.geometry('880x655')
    try:
        yield root, host_ui.Theme(root, 1)
    finally:
        root.destroy()
        gc.collect()


@pytest.fixture
def workspace(tmp_path, workbench):
    root, theme = workbench
    errors = []
    root.report_callback_exception = lambda _, error, tb: errors.append(error)
    hub = None
    page = tk.Frame(root)
    try:
        prefs = visuals.Preferences(tmp_path)
        pc_pairing.write_map(tmp_path / 'pc-peers.json', PINS)
        prefs.devices['host:' + PINS[WIN]] = {'label': '工作电脑', 'kind': 'tower'}
        prefs.devices['host:' + PINS[MAC]] = {'label': 'MacBook Air', 'kind': 'air'}
        home = SimpleNamespace(root=root, theme=theme, prefs=prefs, current='devices',
                               canvas=Mock(), _wheel=Mock())
        page.pack(fill='both', expand=True)
        hub = devices_ui.Devices(home, page, [], autoscan=False)
        root.update_idletasks()
        hub.resize(880)
        # Pytest retains fixture return values until after module teardown.
        # Keep the last Tcl variables on the UI thread, away from TLS workers.
        yield weakref.proxy(hub)
        root.update_idletasks()
        assert not errors
    finally:
        if hub is not None:
            hub.close()
        page.destroy()
        del hub, page
        gc.collect()


def test_single_target_and_cancel_restore(workspace):
    hub = workspace
    assert hub.selected() == WIN
    hub.add.invoke()
    assert hub.options.winfo_manager() and not hub.hero.winfo_manager()
    assert not hub.address.get()
    hub.address.set('192.0.2.42')
    hub.collapse()
    assert hub.selected() == WIN and not hub.options.winfo_manager() and hub.hero.winfo_manager()
    assert not hub.job


def test_options_on_existing_device_and_switch(workspace):
    hub = workspace
    hub.choose(MAC)
    hub.options_button.invoke()
    assert hub.options.winfo_manager() and not hub.hero.winfo_manager()
    assert hub.selected() == MAC
    hub.choose(WIN)
    assert hub.selected() == WIN and not hub.options.winfo_manager() and hub.hero.winfo_manager()
    assert hub.state.cget('text') == hub.rows[WIN].status.cget('text')


def test_compact_optional_panel_returns_to_previous_view(workspace):
    hub = workspace
    hub.resize(510)
    assert hub.list_panel.winfo_manager() and not hub.hero.winfo_manager()
    hub.add.invoke()
    assert not hub.list_panel.winfo_manager() and hub.options.winfo_manager()
    hub.collapse()
    assert hub.list_panel.winfo_manager() and not hub.hero.winfo_manager()
    hub.choose(MAC)
    hub.options_button.invoke()
    hub.collapse()
    assert hub.hero.winfo_manager() and hub.selected() == MAC
    hub._back_to_list()
    assert hub.list_panel.winfo_manager()


def test_no_live_target_when_search_result_does_not_match(workspace):
    hub = workspace
    hub.query.set('absent')
    assert not hub.hero.winfo_manager() and not hub.rows
    assert hub.no_result.winfo_manager()
    hub.reset_search.invoke()
    assert hub.hero.winfo_manager() and set(hub.rows) == set(PINS)
    assert not hub.no_result.winfo_manager()
    assert not hub.job


def test_clear_information_keeps_recovery_and_can_reopen(workspace):
    hub = workspace
    hub.note.set('工作电脑 · 已断开远程桌面')
    assert hub.feedback.winfo_manager() and hub.dismiss_feedback.winfo_manager()
    hub.dismiss_feedback.invoke()
    assert not hub.note.get() and not hub.feedback.winfo_manager()
    hub.renewal = SimpleNamespace(address=WIN)
    try:
        hub.note.set('等待核对授权')
        assert hub.feedback.winfo_manager() and not hub.dismiss_feedback.winfo_manager()
    finally:
        hub.renewal = None


def test_options_keep_native_rate_values_and_cancel(workspace):
    hub = workspace
    hub.options_button.invoke()
    assert hub.rate_box.instate(['readonly'])
    assert tuple(map(int, hub.rate_box['values'])) == devices_ui.ALLOWED_RATES
    hub.rate_box.current(0)
    assert hub.rate.get() == devices_ui.ALLOWED_RATES[0]
    hub.collapse()
    assert hub.rate.get() == 4096


def test_filter_follows_the_visible_computer_without_connecting(workspace):
    hub = workspace
    assert hub.selected() == WIN
    hub.query.set('macbook')
    assert hub.selected() == MAC and list(hub.rows) == [MAC]
    assert hub.title.cget('text') == hub.device_label(MAC)
    hub.query.set('')
    assert hub.selected() == MAC and not hub.job


def test_search_cannot_replace_an_address_being_edited(workspace):
    hub = workspace
    hub.add.invoke()
    hub.address.set('192.0.2.42')
    hub.query.set('macbook')
    assert hub.selected() == '192.0.2.42' and hub.options.winfo_manager()
    hub.collapse()
    assert hub.selected() == MAC and hub.hero.winfo_manager()
    assert not hub.job


def test_medium_width_keeps_details_without_crowding_a_small_window(workspace):
    hub = workspace
    for width in (680, 570, 660):
        hub.resize(width)
        wide = width > 600
        assert hub.compact != wide
        assert bool(hub.hero.winfo_manager()) == wide
        assert bool(hub.rows[WIN].quick.winfo_manager()) != wide
        assert hub.selected() == WIN


def test_short_window_keeps_options_footer_visible_without_losing_target(workspace):
    hub = workspace
    hub.resize(565)
    canvas = hub.home.canvas
    canvas.winfo_height.return_value = 680
    hub.options_button.invoke()
    hub.window.update_idletasks()
    initial = hub.options.winfo_reqheight()
    canvas.winfo_height.return_value = 496
    hub.fit_picture()
    hub.window.update_idletasks()
    assert hub.options.winfo_reqheight() <= 390
    assert hub.options.winfo_reqheight() < initial
    assert hub.direct.winfo_manager() and hub.guest_button.winfo_manager()
    assert hub.adapt_box.winfo_manager() and hub.selected() == WIN
    canvas.winfo_height.return_value = 680
    hub.fit_picture()
    hub.window.update_idletasks()
    assert hub.options.winfo_reqheight() == initial


def test_scan_progress_stays_compact_and_restores_text(workspace, monkeypatch):
    hub = workspace
    monkeypatch.setattr('windows.pc_ui.launch', lambda _: None)
    hub.resize(440)
    assert not hub.scan.cget('text')
    hub.search()
    assert hub.searching and not hub.scan.cget('text')
    assert hub.scan.instate(['disabled']) and hub.find_nearby.instate(['disabled'])
    hub.resize(830)
    assert '搜索中' in hub.scan.cget('text')
    hub.searching = False
    hub.refresh()
    assert hub.scan.instate(['!disabled']) and hub.find_nearby.instate(['!disabled'])
    assert hub.scan.cget('text').strip() == '搜索局域网'


def test_busy_filter_does_not_redirect_an_existing_attempt(workspace):
    hub = workspace
    hub._owner_job = object()
    try:
        hub.query.set('macbook')
        assert hub.selected() == WIN
    finally:
        hub._owner_job = None
