"""User-visible, opt-in launch of the installed Handy app at Windows sign-in.

Display registration separately from the OS's startup permission. Only the user
can change the latter in Windows Settings. No service or other user's profile.
"""
import ntpath
import os
from pathlib import Path
import sys

from windows import EXECUTABLE


class LoginItem:
    KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
    NAME = 'Handy'
    OFF, REGISTERED, OTHER_BUILD, UNAVAILABLE = range(4)

    @classmethod
    def installed(cls, data):
        if sys.platform != 'win32' or not getattr(sys, 'frozen', False):
            return None
        local = os.environ.get('LOCALAPPDATA')
        if not local or Path(data) != Path(local) / 'LANRemote':
            return None  # Never launch a different collection of user settings.
        import winreg
        try:
            return cls(winreg, sys.executable)
        except ValueError:
            return None

    def __init__(self, registry, executable):
        self.registry = registry
        self.command = f'"{executable}"'
        if not self._recognized(self.command):
            raise ValueError('Expected a local packaged Handy executable without options')

    @staticmethod
    def _recognized(command):
        if not isinstance(command, str) or len(command.encode('utf-16-le', 'surrogatepass')) > 520:
            return False
        path = command[1:-1]
        drive, tail = ntpath.splitdrive(path)
        return (command == f'"{path}"' and len(drive) == 2 and drive[1] == ':' and drive[0].isascii()
                and drive[0].isalpha() and tail.startswith('\\') and ntpath.normpath(path) == path
                and not any(char in tail for char in '"<>:|?*') and all(ord(char) >= 32 for char in tail)
                and ntpath.basename(path).casefold() == EXECUTABLE.casefold())

    def _read(self, key):
        try:
            value, kind = self.registry.QueryValueEx(key, self.NAME)
        except FileNotFoundError:
            return self.OFF, None
        if kind != self.registry.REG_SZ or not self._recognized(value):
            return self.UNAVAILABLE, None
        return (self.REGISTERED if value.casefold() == self.command.casefold() else self.OTHER_BUILD), value

    def snapshot(self):
        reg = self.registry
        try:
            with reg.OpenKey(reg.HKEY_CURRENT_USER, self.KEY, 0, reg.KEY_QUERY_VALUE) as key:
                return self._read(key)
        except FileNotFoundError:
            return self.OFF, None
        except OSError:
            return self.UNAVAILABLE, None

    def update(self, previous, enable):
        """Only called by the Settings action, after confirming a moved build."""
        reg = self.registry
        if previous[0] not in ((self.OFF, self.OTHER_BUILD) if enable else (self.REGISTERED,)):
            return False
        try:
            with reg.CreateKeyEx(reg.HKEY_CURRENT_USER, self.KEY, 0, reg.KEY_QUERY_VALUE | reg.KEY_SET_VALUE) as key:
                if self._read(key) != previous:
                    return False
                if enable:
                    reg.SetValueEx(key, self.NAME, 0, reg.REG_SZ, self.command)
                else:
                    reg.DeleteValue(key, self.NAME)
                return self._read(key)[0] == (self.REGISTERED if enable else self.OFF)
        except OSError:
            return False
