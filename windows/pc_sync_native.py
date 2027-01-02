"""One authorized Windows clipboard change at a time. No watcher or text cache."""
import ctypes as c

from windows import mobile_clipboard, pc_clipboard
from windows.mobile_clipboard import ConflictError


_TEXT_FORMATS = frozenset((1, 7, 13, 16))  # CF_TEXT, CF_OEMTEXT, CF_UNICODETEXT, CF_LOCALE
_HISTORY_FLAGS = ('CanIncludeInClipboardHistory', 'CanUploadToCloudClipboard')
_MAX_TEXT = 16384
# UTF-16 takes at most two bytes per UTF-8 byte. Allow a terminator and allocation padding.
_MAX_NATIVE = 2 * _MAX_TEXT + 64
_written = 0


def _valid(number):
    return type(number) is int and 0 < number <= 0xffffffff


def sequence():
    """GetClipboardSequenceNumber returns an unsigned DWORD. Zero means unavailable."""
    try:
        number = mobile_clipboard.sequence()
    except AttributeError as error:
        raise OSError('Clipboard unavailable') from error
    if not _valid(number):
        raise OSError('Clipboard counter unavailable')
    return number


def mark_written(number):
    """Record only a proven programmatic write, never the next arbitrary counter."""
    global _written
    if not _valid(number):
        raise OSError('Clipboard counter unavailable')
    _written = number


def is_written(number):
    return _valid(number) and number == _written


def _permission(authorize):
    if authorize() is False:
        raise PermissionError('Clipboard permission no longer active')


def _guard(expected, authorize):
    if not _valid(expected):
        raise ValueError('Invalid clipboard sequence')

    def check():
        _permission(authorize)
        if sequence() != expected:
            raise ConflictError('Local clipboard changed')

    check()
    return check


def _read_locked(desktop, check):
    # Inspect all format IDs before asking an owner to render even the text.
    # Any additional format may be a file, image, private or generated item.
    user = desktop.user
    user.EnumClipboardFormats.argtypes = [c.c_uint]
    user.EnumClipboardFormats.restype = c.c_uint
    count = user.CountClipboardFormats()
    if not 1 <= count <= len(_TEXT_FORMATS) + len(_HISTORY_FLAGS):
        return None
    flags = {desktop._format(name) for name in _HISTORY_FLAGS}
    seen = set()
    fmt = 0
    for _ in range(count):
        fmt = user.EnumClipboardFormats(fmt)
        if fmt in seen or (fmt not in _TEXT_FORMATS and fmt not in flags):
            return None
        seen.add(fmt)
    if 13 not in seen or user.EnumClipboardFormats(fmt):
        return None
    for flag in flags & seen:
        check()
        value = desktop.read_bytes(flag, 64)
        if not value or value[:4] != b'\1\0\0\0':
            return None
    check()
    return desktop.read_bytes(13, _MAX_NATIVE)


def read(expected, *, authorize):
    """Return only intact, plain Unicode from the requested live change."""
    check = _guard(expected, authorize)
    if is_written(expected):
        return None
    desktop = mobile_clipboard._local().backend
    with desktop.open(check, writing=False):
        check()
        raw = None if is_written(expected) else _read_locked(desktop, check)
    text = None
    if raw:
        try:
            value, end, padding = raw.decode('utf-16-le').partition('\0')
            if end and not padding.strip('\0'):
                text = pc_clipboard.text_value(value)
        except ValueError:
            pass  # Invalid UTF-16, empty or too large. Never share a prefix.
    check()
    return None if is_written(expected) else text


def write(text, expected, *, authorize):
    """Record the locked counter and reconcile a proven same-owner close."""
    if type(text) is not str or len(text) > _MAX_TEXT:
        raise ValueError('Invalid clipboard text')
    raw = pc_clipboard.text_value(text).encode('utf-16-le') + b'\0\0'
    check = _guard(expected, authorize)
    board = mobile_clipboard._local()
    desktop = board.backend
    before_empty = True

    def commit():
        # _publish rechecks on both sides of EmptyClipboard, which can wait for
        # the old owner. Only the first check can compare the old sequence.
        nonlocal before_empty
        if before_empty:
            check()
            before_empty = False
        else:
            _permission(authorize)

    def published(owner):
        nonlocal written
        # Sample first, then prove ownership, before DestroyWindow. An
        # intervening writer gets a different owner (or none). Never read
        # the text back, guess a counter offset or use a time window.
        final = desktop.sequence()
        if (_valid(final) and final not in (expected, written)
                and desktop.user.GetClipboardOwner() == owner):
            written = final
            mark_written(written)

    with board._publisher(), desktop.open(check, writing=True, published=published):
        check()
        formats = [(desktop._format(name), bytes(4)) for name in
                   ('ExcludeClipboardContentFromMonitorProcessing', *_HISTORY_FLAGS)]
        formats.append((13, raw))
        pc_clipboard._publish(desktop.user, desktop.kernel, formats, strict_check=commit)
        written = sequence()
        if written == expected:
            raise OSError('Clipboard write unconfirmed')
        mark_written(written)
    _permission(authorize)
    return written
