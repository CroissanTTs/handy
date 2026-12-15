"""Synchronous Windows text clipboard for the authorized mobile connection.

The owner establishes a baseline with sequence() and calls read() only for a
subsequent change. No clipboard history or payload cache is maintained. Only
explicit output() can attempt text entry. A result describes delivery to the
OS, never whether another application accepted or displayed anything.
"""
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import lru_cache
from html.parser import HTMLParser
import re
import struct
import threading

from windows import mobile_paste
from windows.mobile_clipboard_win32 import ClipboardBusy, Desktop

MAX_TEXT, MAX_HTML = mobile_paste.MAX_TEXT, mobile_paste.MAX_HTML
# A UTF-8 wire newline may become two UTF-16 code units on Windows.
_MAX_UNICODE = MAX_TEXT * 4 + 2
_NO_EXPORT = (15, 'FileGroupDescriptor', 'FileGroupDescriptorW', 'FileContents',
              'Shell IDList Array', 'FileName', 'FileNameW', 'Preferred DropEffect',
              'ExcludeClipboardContentFromMonitorProcessing', 'Clipboard Viewer Ignore')
_HISTORY_FLAGS = ('CanIncludeInClipboardHistory', 'CanUploadToCloudClipboard')
_OFFSETS = re.compile(rb'(?im)^(StartHTML|EndHTML|StartFragment|EndFragment):[ \t]*(-?\d{1,10})[ \t]*\r?$')


class ConflictError(OSError):
    """An intervening local clipboard change won the race."""


@dataclass(frozen=True)
class Snapshot:
    sequence: int
    text: bytes = field(repr=False)
    html: bytes = field(default=b'', repr=False)


def _check(authorize, cancelled):
    if cancelled() or authorize() is False or cancelled():
        raise PermissionError('Clipboard permission no longer active')


def _text(raw):
    if not raw or len(raw) > _MAX_UNICODE:
        raise ValueError('Invalid text size')
    # GlobalSize can include trailing padding. Only an aligned NUL ends CF_UNICODETEXT.
    end = raw.find(b'\0\0')
    while end >= 0 and end & 1:
        end = raw.find(b'\0\0', end+1)
    if end <= 0:
        raise ValueError('Missing clipboard text')
    text = raw[:end].decode('utf-16-le').replace('\r\n', '\n').replace('\r', '\n').encode()
    mobile_paste.prepare(text, b'')  # same byte limit and text controls as the wire
    return text


def _fragment(raw):
    # CF_HTML offsets are byte positions. Never send headers, SourceURL or
    # surrounding HTML. Unknown layouts fall back to plain text.
    if not raw or len(raw) > MAX_HTML + 4096:
        return b''
    fields = list(_OFFSETS.finditer(raw[:4096].partition(b'<')[0]))
    offsets = {m[1].lower(): int(m[2]) for m in fields}
    if len(fields) != 4 or len(offsets) != 4:
        return b''
    start, end = offsets[b'startfragment'], offsets[b'endfragment']
    lo, hi = offsets[b'starthtml'], offsets[b'endhtml']
    if not (fields[-1].end() <= start < end <= len(raw) and end-start <= MAX_HTML
            and (lo == -1 or fields[-1].end() <= lo <= start)
            and (hi == -1 or end <= hi <= len(raw))):
        return b''
    return raw[start:end]


class _VisibleText(HTMLParser):
    _BLOCKS = frozenset(('p div br hr blockquote pre ul ol li dl dt dd h1 h2 h3 h4 h5 h6 '
                         'table thead tbody tfoot tr th td caption').split())

    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in self._BLOCKS:
            self.parts.append(' ')

    def handle_endtag(self, tag):
        if tag in self._BLOCKS:
            self.parts.append(' ')

    def handle_data(self, data):
        self.parts.append(data)


def _content(text, html):
    data = mobile_paste.prepare(text, _fragment(html))
    if data.html:
        # Formatting is optional. Drop a divergent rich representation rather
        # than transmit hidden/unrelated content absent from the plain text.
        cleaned = _fragment(data.html)
        visible = _VisibleText()
        visible.feed(cleaned.decode())
        visible.close()
        if not cleaned or ''.join(visible.parts).split() != text.decode().split():
            return mobile_paste.Paste(data.unicode, None)
    return data


def _validate(data):
    if not isinstance(data, mobile_paste.Paste):
        raise ValueError('Expected prepared text')
    return _content(_text(data.unicode), data.html)


class _Blocked(Exception):
    pass


class Clipboard:
    def __init__(self, backend):
        self.backend = backend
        self._written = 0
        self._publishing = threading.Lock()

    @contextmanager
    def _publisher(self):
        # The sync worker and input worker share one system clipboard. Keep
        # our own writes out of the gap between CloseClipboard and paste.
        if not self._publishing.acquire(blocking=False):
            raise ClipboardBusy('Another mobile clipboard operation is in progress')
        try:
            yield
        finally:
            self._publishing.release()

    def sequence(self):
        return self.backend.sequence()

    def read(self, expected, *, authorize, cancelled):
        """Return only the named live change. A busy clipboard raises OSError."""
        def check():
            _check(authorize, cancelled)

        check()
        os = self.backend
        if (type(expected) is not int or not 0 < expected <= 0xffffffff
                or expected == self._written or expected != self.sequence()):
            return None
        with os.open(check, writing=False):
            check()
            if (expected != self.sequence() or expected == self._written
                    or any(os.has(fmt) for fmt in _NO_EXPORT) or not os.has(13)):
                return None
            for fmt in _HISTORY_FLAGS:
                if os.has(fmt):
                    flag = os.read_bytes(fmt, 64)
                    if not flag or flag[:4] != struct.pack('<I', 1):
                        return None
            check()
            if expected != self.sequence():
                return None
            raw = os.read_bytes(13, _MAX_UNICODE)
            if not raw or expected != self.sequence():
                return None
            html = None
            if os.has('HTML Format'):
                # GetClipboardData may have waited for another app to render.
                check()
                if expected != self.sequence():
                    return None
                html = os.read_bytes('HTML Format', MAX_HTML+4096)
        try:
            text = _text(raw)
            data = _content(text, html)
        except ValueError:
            return None
        check()
        if expected != self.sequence() or expected == self._written:
            return None
        return Snapshot(expected, text, _fragment(data.html))

    def _write(self, data, expected, check, *, before_open=None):
        os = self.backend

        def commit():
            check()
            if expected and self.sequence() != expected:
                raise ConflictError('Local clipboard changed')

        with os.open(before_open or check, writing=True):
            commit()
            rich = os.publish(data, commit)
            self._written = written = self.sequence()
        return rich, written

    def write(self, content, *, authorize, cancelled, expected_sequence=0):
        """Synchronize text only. Never focus a window, type or paste."""
        if type(expected_sequence) is not int or not 0 <= expected_sequence <= 0xffffffff:
            raise ValueError('Invalid clipboard sequence')
        def check():
            _check(authorize, cancelled)
        check()
        data = _validate(content)
        with self._publisher():
            return self._write(data, expected_sequence, check)

    def output(self, content, *, authorize, cancelled, native=None):
        """Explicit batch entry. Unconfirmed editable targets get a copy only."""
        os = self.backend

        def guard():
            if not os.same_window(target):
                raise _Blocked('changed')
            if os.keys_down():
                raise _Blocked('busy')
            if cancelled():
                raise PermissionError('Clipboard permission no longer active')

        def check():
            _check(authorize, cancelled)
            guard()

        def recheck():
            _check(authorize, cancelled)
            current = os.focus()
            if current.kind == 'password':
                raise _Blocked('password')
            if current != target:
                raise _Blocked('changed')
            # Authorization can read pairing records from disk. Keep the
            # last field-level check *after* that potentially slow operation.
            guard()

        attempted = False
        try:
            _check(authorize, cancelled)
            previous = self.sequence()
            target = os.focus()
            if target.kind in ('password', 'changed'):
                return target.kind
            data = _validate(content)
            text = data.unicode[:-2].decode('utf-16-le')
            # A single-line Edit can silently accept only the first line.
            # Count remaining UTF-16 units after replacing the current selection.
            copy_only = (target.kind not in ('edit', 'uia') or (target.single_line and '\n' in text)
                         or (target.limit and target.occupied + len(data.unicode)//2 - 1 > target.limit))
            if target.kind == 'uia' and not copy_only and native is None:
                from windows.office_input import NativeInput
                native = NativeInput(cancelled=cancelled)
            if target.kind == 'edit' and not copy_only and not data.html:
                # EM_REPLACESEL goes directly to this specific Win32 control.
                recheck()
                attempted = True
                os.replace(target, text)
                return 'typed'
            if (target.kind == 'uia' and not copy_only and not data.html and len(data.unicode) <= 130
                    and not any(char in text for char in '\r\n\t')):
                # One Unicode SendInput batch. Never generate Enter or Tab.
                recheck()
                attempted = True
                native.text(text)
                return 'typed'

            if not previous:
                return 'busy'
            with self._publisher():
                # A web page can switch fields while OpenClipboard is busy.
                # Reprobe on every retry, outside the Windows clipboard lock.
                rich, written = self._write(data, previous, check, before_open=recheck)
                if not copy_only:
                    recheck()
                if not written or self.sequence() != written:
                    return 'changed'
                if copy_only:
                    return 'copied'
                attempted = True
                if target.kind == 'edit':
                    os.paste(target)
                else:
                    native.paste_shortcut()
                return 'rich' if rich else 'plain'
        except _Blocked as error:
            return error.args[0]
        except PermissionError:
            raise
        except ClipboardBusy:
            return 'busy'
        except ConflictError:
            return 'changed'
        except OSError:
            return 'partial' if attempted else 'failed'


@lru_cache(maxsize=1)
def _local():
    return Clipboard(Desktop())


def sequence():
    return _local().sequence()


def read(expected, *, authorize, cancelled):
    return _local().read(expected, authorize=authorize, cancelled=cancelled)


def write(content, *, authorize, cancelled, expected_sequence=0):
    return _local().write(content, authorize=authorize, cancelled=cancelled, expected_sequence=expected_sequence)


def output(content, *, authorize, cancelled, native=None):
    return _local().output(content, authorize=authorize, cancelled=cancelled, native=native)
