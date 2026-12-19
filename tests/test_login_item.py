"""In-memory Windows sign-in registration. Never import or mutate real user settings."""
from contextlib import nullcontext
from unittest.mock import Mock

import pytest

from windows.login_item import LoginItem


class Registry:
    HKEY_CURRENT_USER = 1
    KEY_QUERY_VALUE, KEY_SET_VALUE = 2, 4
    REG_SZ = 7

    def __init__(self):
        self.value = None
        self.writes = []
        self.denied = False

    def OpenKey(self, hive, key, _, rights):
        assert hive == self.HKEY_CURRENT_USER and key == LoginItem.KEY
        assert rights in (self.KEY_QUERY_VALUE, self.KEY_QUERY_VALUE | self.KEY_SET_VALUE)
        if self.denied:
            raise PermissionError
        return nullcontext(self)

    CreateKeyEx = OpenKey

    def QueryValueEx(self, key, name):
        assert key is self and name == 'Handy'
        if self.value is None:
            raise FileNotFoundError
        return self.value

    def SetValueEx(self, key, name, _, kind, command):
        assert key is self and name == 'Handy' and kind == self.REG_SZ
        self.value = command, kind
        self.writes.append(command)

    def DeleteValue(self, key, name):
        assert key is self and name == 'Handy'
        self.value = None
        self.writes.append(None)


def test_visible_user_setting_and_explicit_remove():
    r = Registry()
    item = LoginItem(r, r'C:\My Applications\Handy.exe')
    blank = item.snapshot()
    assert blank[0] == item.OFF and not r.writes
    assert item.update(blank, True)
    ready = item.snapshot()
    assert ready[0] == item.REGISTERED
    assert not item.update(blank, True)
    assert item.update(ready, False) and item.snapshot() == blank
    assert r.writes == [r'"C:\My Applications\Handy.exe"', None]


def test_moved_package_and_concurrent_changes():
    r = Registry()
    first = LoginItem(r, r'C:\Previous\Handy.exe')
    second = LoginItem(r, r'D:\测试\Handy.exe')
    assert first.update(first.snapshot(), True)
    old = second.snapshot()
    assert old[0] == second.OTHER_BUILD and not second.update(old, False)
    assert second.update(old, True)
    assert not second.update(old, True)
    r.denied = True
    assert second.snapshot()[0] == second.UNAVAILABLE
    assert not first.update(old, True)
    assert len(r.writes) == 2


@pytest.mark.parametrize('invalid', [
    r'Handy.exe', r'C:\app\HandyCheck.exe', r'C:\app\Handy.exe" --extra',
    r'\\server\share\Handy.exe', r'C:\..\app\Handy.exe', 'C:\\' + 'a'*256 + '\\Handy.exe'
])
def test_never_register_non_product_commands(invalid):
    r = Registry()
    with pytest.raises(ValueError):
        LoginItem(r, invalid)
    item = LoginItem(r, r'C:\app\Handy.exe')
    for r.value in [(f'"{invalid}"', r.REG_SZ), (item.command, 0)]:
        assert item.snapshot()[0] == item.UNAVAILABLE
        assert not item.update(item.snapshot(), True)
        assert not item.update(item.snapshot(), False)
    assert not r.writes


def test_switching_location_requires_confirmation_and_preserves_pause(monkeypatch):
    from windows.host import Companion
    app = Companion.__new__(Companion)
    app.root, app.status = object(), Mock()
    app.auto_start = Mock()
    r = Registry()
    old = LoginItem(r, r'C:\First\Handy.exe')
    assert old.update(old.snapshot(), True)
    app.login_item = LoginItem(r, r'D:\Second\Handy.exe')
    previous = app.login_item.snapshot()
    decision = Mock(return_value=False)
    monkeypatch.setattr('windows.host.messagebox.askyesno', decision)
    app.edit_login_item(previous, True)
    assert r.writes == [old.command]
    assert decision.call_args.kwargs['default'] == 'no'
    decision.return_value = True
    app.edit_login_item(previous, True)
    assert r.writes == [old.command, app.login_item.command]
    app.edit_login_item(app.login_item.snapshot(), False)
    assert r.value is None
    app.auto_start.assert_not_called()


def test_settings_only_opens_os_startup_page_on_click(monkeypatch):
    from windows.host import Companion
    app = Companion.__new__(Companion)
    app.status = Mock()
    open_page = Mock(side_effect=OSError)
    monkeypatch.setattr('windows.host.os.startfile', open_page, raising=False)
    app.startup_settings()
    open_page.assert_called_once_with('ms-settings:startupapps')
    app.status.set.assert_called_once()
