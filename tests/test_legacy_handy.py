"""Legacy handoff with synthetic windows only. Never inspect the tester's desktop."""
from contextlib import contextmanager
import hashlib
import os
from pathlib import PureWindowsPath
from unittest.mock import Mock

import pytest

from windows import legacy_handy as old


class Desktop:
    """No Win32 calls or real process handles."""

    def __init__(self, edition='full'):
        self.edition = edition
        self.pid = os.getpid() + 1
        self.root = old._Window(11, 2, self.pid, 'TkTopLevel')
        self.tray = [old._Window(h, 3, self.pid, 'LANRemote12345SystemTrayIcon') for h in (22, 23)]
        self.popup = old._Window(44, 3, self.pid, '#32768')
        self.items = [self.root, *self.tray]
        self.seen = []
        self.release = 5
        self.title = 'Handy  ·  Windows 0.15.0 RC 5' if edition == 'full' else 'Handy PC 0.15.0 RC 5  /  仅显示'
        self.current = Mock(return_value=True)
        self.alive = Mock(return_value=True)
        self.valid_menu = Mock(return_value=True)
        self.wait_clean = Mock(return_value=True)
        self.issued = False

    def windows(self, thread=None):
        if self.issued and self.popup in self.items:
            assert thread == self.tray[0].thread
        return [w for w in self.items if thread is None or w.thread == thread]

    @contextmanager
    def product(self, pid, edition):
        assert pid == self.pid
        yield (91, self.release) if self.edition == edition and self.release else None

    def text(self, hwnd, limit):
        assert hwnd == self.root.handle
        return self.title[:limit]

    def menu_owner(self, tid):
        assert tid == self.tray[0].thread
        return self.tray[1].handle if self.issued else 0

    def post(self, hwnd, message, value, detail):
        self.seen.append((hwnd, message, value, detail))
        if message == 0x40b and not self.issued:
            self.issued = True
            self.items.append(self.popup)
        return True


def run(api, edition='full'):
    return old._retire(api, edition, .25, confirm=lambda: True)


def test_full_uses_only_the_matching_tray_and_verified_exit_item():
    api = Desktop()
    assert run(api) == 1
    assert api.seen == [(22, 0x40b, 0, 0x205), (23, 0x40b, 0, 0x205), (44, 0x102, ord('退'), 1)]
    api.valid_menu.assert_called_with(44)
    api.wait_clean.assert_called_once()


def test_pc_does_not_use_the_tray_and_waits_for_cleanup():
    api = Desktop('pc')
    assert run(api, 'pc') == 1
    assert api.seen == [(11, 0x10, 0, 0)]
    api.wait_clean.assert_called_once()


def test_self_non_product_and_other_edition_are_left_alone():
    api = Desktop()
    api.items = [old._Window(41, 8, os.getpid(), 'TkTopLevel'), *api.tray]
    assert run(api) == 0
    api.items.append(api.root)
    assert run(api, 'pc') == 0
    api.release = None
    api.text = Mock(side_effect=AssertionError('title read before verifying product'))
    assert run(api) == 0
    assert not api.seen


def test_a_title_or_process_name_alone_is_never_enough(tmp_path):
    assert len(old._RELEASES['full']) == len(old._RELEASES['pc']) == 5
    app = tmp_path/'LANRemote.exe'
    app.write_bytes(b'synthetic impostor')
    assert old._release(app, 'full') is None
    assert old._release(app, 'pc') is None
    api = Desktop()
    api.title = 'Handy  ·  Windows 0.15.0 RC 4'
    assert run(api) == 0
    assert not api.seen


def test_exact_sha256_and_filename_for_edition(tmp_path, monkeypatch):
    payload = b'local synthetic application'
    monkeypatch.setitem(old._RELEASES, 'full', {hashlib.sha256(payload).hexdigest(): 1})
    for name in ('LANRemote.exe', 'Handy.exe', 'Other.exe'):
        app = tmp_path / name
        app.write_bytes(payload)
        assert old._release(app, 'full') == (1 if name == 'LANRemote.exe' else None)


@pytest.mark.parametrize('other', [None, (4, b'other'), (7, b'own')])
def test_fails_closed_before_hashing_for_unknown_identity_other_sid_or_other_session(monkeypatch, other):
    api = old._Windows.__new__(old._Windows)
    api.open = Mock(return_value=91)
    api.close = Mock()
    api.login = 4, b'own'
    api._login = Mock(return_value=other)

    def image(handle, flags, buffer, size):
        buffer.value = r'C:\Handy\LANRemote.exe'
        return True

    api.image = image
    monkeypatch.setattr(old, 'Path', PureWindowsPath)
    monkeypatch.setattr(old, '_release', Mock(side_effect=AssertionError('unexpected lookup')))
    with api.product(42, 'full') as result:
        assert result is None
    api._login.assert_called_once_with(91)
    api.close.assert_called_once_with(91)


def test_tray_can_finish_creating_its_windows_before_the_request():
    api = Desktop()
    original = api.windows
    attempts = 0

    def starting(thread=None):
        nonlocal attempts
        attempts += 1
        return [api.root] if attempts <= 2 else original(thread)

    api.windows = starting
    assert run(api) == 1 and attempts >= 4


def test_distinct_gui_commands_and_exact_order_are_required():
    api = old._Windows.__new__(old._Windows)

    def bar(hwnd, client, index, details):
        details._obj.menu = 91
        return True

    def label(menu, index, buffer, length, mode):
        buffer.value = labels[index]

    labels = ['打开主窗口', '', '退出 Handy']
    flags = [0x1000, 0x803, 0x80]
    api.bar, api.label, api.count = bar, label, lambda _: 3
    api.item = lambda menu, i: [1, 0, 3][i]
    api.state = lambda menu, i, mode: flags[i]
    assert api.valid_menu(44)
    labels[2] = '退出其他软件'
    assert not api.valid_menu(44)
    labels[2], flags[2] = '退出 Handy', 2
    assert not api.valid_menu(44)
    flags[2], flags[1] = 0, 0
    assert not api.valid_menu(44)


@pytest.mark.parametrize('reason', ['missing', 'ambiguous', 'different_owner', 'old_menu', 'reused', 'wrong_label'])
def test_never_confirm_a_menu_if_its_identity_is_uncertain(reason):
    api = Desktop()
    if reason == 'missing':
        api.items.remove(api.tray[1])
    elif reason == 'ambiguous':
        api.items.append(old._Window(55, 3, api.pid, api.tray[0].kind))
    elif reason == 'different_owner':
        api.popup = old._Window(44, 3, api.pid + 100, '#32768')
    elif reason == 'old_menu':
        api.issued = True
    elif reason == 'reused':
        api.current.side_effect = lambda item: item != api.popup
    elif reason == 'wrong_label':
        api.valid_menu.return_value = False
    with pytest.raises(OSError, match='托盘'):
        run(api)
    assert not any(action[1] == 0x102 for action in api.seen)


@pytest.mark.parametrize('edition', ['pc', 'full'])
def test_failed_request_or_unfinished_exit_requires_manual_help(edition):
    for reject in ('request', 'cleanup'):
        api = Desktop(edition)
        if reject == 'request':
            api.post = Mock(return_value=False)
        else:
            api.wait_clean.return_value = False
        with pytest.raises(OSError):
            run(api, edition)


@pytest.mark.parametrize('edition', ['full', 'pc'])
def test_old_releases_never_receive_a_close_before_confirmation(edition):
    api = Desktop(edition)
    ask = Mock(return_value=False)
    assert old._retire(api, edition, .25, confirm=ask) is None
    ask.assert_called_once()
    assert not api.seen
    api.wait_clean.assert_not_called()


@pytest.mark.parametrize('edition', ['full', 'pc'])
def test_legacy_requires_an_explicit_decision_even_without_a_ui_callback(edition):
    api = Desktop(edition)
    assert old._retire(api, edition, .25, confirm=None) is None
    assert not api.seen
    api.wait_clean.assert_not_called()


def test_legacy_rechecks_the_window_after_a_slow_decision(monkeypatch):
    api = Desktop('pc')
    clock = [0.]
    monkeypatch.setattr(old.time, 'monotonic', lambda: clock[0])
    def decide():
        clock[0] += 60
        return True
    assert old._retire(api, 'pc', .25, confirm=decide) == 1
    assert api.wait_clean.call_args.args[1] > 60
    api = Desktop('pc')
    def replaced():
        api.current.return_value = False
        return True
    with pytest.raises(OSError):
        old._retire(api, 'pc', .25, confirm=replaced)
    assert not api.seen
