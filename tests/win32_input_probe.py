"""Exercise targeted Unicode insertion in a synthetic, message-only EDIT control.

Run manually on Windows. No shared desktop, clipboard, global focus or input calls.
"""
from contextlib import contextmanager
import ctypes as c
import os

from windows import mobile_clipboard, mobile_clipboard_win32 as win, mobile_paste


def forbidden(*_, **__):
    raise AssertionError('The fixture cannot use input, clipboard or UI Automation.')


class SyntheticEdit(win.Desktop):
    def __init__(self, style):
        super().__init__(probe=forbidden)
        # A child of HWND_MESSAGE is invisible and does not receive broadcast messages.
        self.hwnd = self.user.CreateWindowExW(0, 'EDIT', 'ab', 0x40000000 | style, 0, 0, 240, 60,
                                              c.c_void_p(-3), None, None, None)
        if not self.hwnd:
            raise c.WinError(c.get_last_error())
        self.pid = c.c_uint32()
        self.thread = self.user.GetWindowThreadProcessId(self.hwnd, c.byref(self.pid))
        if self.pid.value != os.getpid() or not self.thread:
            raise RuntimeError('Test window must be owned by this process.')
        self.user.GetWindowTextW.argtypes = [c.c_void_p, c.c_wchar_p, c.c_int]
        self.user.GetWindowTextW.restype = c.c_int

    def _window(self):
        # Synthetic GUI thread metadata only. Never change or query global focus.
        gui = win._GuiThreadInfo()
        gui.hwndCaret = self.hwnd
        gui.rcCaret.bottom = 10
        return (self.hwnd, self.hwnd, self.thread, self.pid.value), gui

    def sequence(self):
        return 123

    def keys_down(self):
        return False

    open = paste = publish = read_bytes = forbidden

    def content(self):
        buf = c.create_unicode_buffer(128)
        if not self.hwnd or self.user.GetWindowTextW(self.hwnd, buf, len(buf)) <= 0:
            raise AssertionError('Test window unavailable')
        return buf.value

    def close(self):
        if not self.user.DestroyWindow(self.hwnd):
            raise c.WinError(c.get_last_error())
        self.hwnd = None


class LimitedEdit(SyntheticEdit):
    saved = None

    @contextmanager
    def open(self, check, *, writing):
        assert writing
        check()
        yield

    def publish(self, data, check):
        check()
        self.saved = data
        return False


def run():
    if os.name != 'nt':
        raise RuntimeError('Windows only')
    checks = 0
    for style, words, expected in [(4, '你好🙂\nworld', 'typed'), (0, '汉字A', 'typed'),
                                    (0x20, 'ignored', 'password')]:
        fake = SyntheticEdit(style)
        try:
            fake._message(fake.hwnd, 0xb1, 1, 1)  # EM_SETSEL in this private text.
            data = mobile_paste.prepare(words.encode(), b'')
            result = mobile_clipboard.Clipboard(fake).output(
                data, authorize=lambda: None, cancelled=lambda: False)
            if result != expected:
                raise AssertionError('Unexpected receipt: '+result)
            wanted = 'ab' if result == 'password' else 'a'+words.replace('\n','\r\n')+'b'
            if fake.content() != wanted:
                raise AssertionError('Text differs in synthetic editor.')
            checks += 1
        finally:
            fake.close()
    for style in (0, 4):
        for capacity, last, expected in ((3,1,'copied'), (4,1,'copied'), (5,1,'typed'), (4,2,'typed')):
            fake = LimitedEdit(style)
            try:
                fake._message(fake.hwnd, 0xc5, capacity)  # EM_SETLIMITTEXT
                fake._message(fake.hwnd, 0xb1, 1, last)
                data = mobile_paste.prepare('好🙂'.encode(), b'')
                result = mobile_clipboard.Clipboard(fake).output(
                    data, authorize=lambda: None, cancelled=lambda: False)
                if result != expected:
                    raise AssertionError('Wrong limited EDIT receipt')
                if result == 'copied':
                    if fake.saved != data or fake.content() != 'ab':
                        raise AssertionError('A partial surrogate reached the private EDIT')
                elif fake.saved is not None or fake.content() != 'a好🙂' + ('b' if last == 1 else ''):
                    raise AssertionError('Replacing the private selection failed')
                checks += 1
            finally:
                fake.close()
    print('Synthetic Win32 edit checks passed:', checks)


if __name__ == '__main__':
    run()
