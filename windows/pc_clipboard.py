"""On-demand clipboard exchange during an approved desktop session."""
import asyncio
from contextvars import ContextVar
import ctypes as c
from html import escape
import json
from pathlib import Path
import struct
import threading
import time

from windows import file_transfer as files
from windows.mobile_paste import Paste, html_clipboard, windows_unicode

MAX_FILES = 16

# Only the receiving worker inherits this guard via asyncio.to_thread. The
# local controller's clipboard and writes from other sessions stay independent.
_incoming_text_guard = ContextVar('incoming_pc_text_guard', default=None)


def paths_from_drop(handle):
    query = c.WinDLL('shell32').DragQueryFileW
    query.argtypes = [c.c_void_p, c.c_uint, c.c_wchar_p, c.c_uint]
    query.restype = c.c_uint
    count = query(handle, 0xffffffff, None, 0)
    if not 1 <= count <= MAX_FILES:
        raise ValueError('每次请选择 1 至 16 个文件')
    paths = []
    for index in range(count):
        size = query(handle, index, None, 0)
        if not 0 < size < 32768:
            raise ValueError('无效的文件路径')
        name = c.create_unicode_buffer(size + 1)
        if query(handle, index, name, size + 1) != size:
            raise ValueError('无法读取文件路径')
        path = Path(name.value)
        if not path.is_absolute() or str(path).startswith('\\\\') or not files._valid_name(path.name):
            raise ValueError('仅支持本机普通文件')
        paths.append(path)
    return paths


def text_value(text):
    if not isinstance(text, str) or '\0' in text or not text or len(text.encode('utf-8')) > 16384:
        raise ValueError('请复制不超过 16 KiB 的纯文字')
    return text


def text_message(text):
    """Keep the original UTF-8 on the wire, or reject the entire operation."""
    message = dict(type='text', text=text_value(text))
    # Match Channel.encode and OfficeReceiver._write. Escaped whitespace can
    # exceed the framing limit even when the source is exactly 16 KiB.
    if len(json.dumps(message, ensure_ascii=False, separators=(',', ':')).encode()) > 32768:
        raise ValueError('文字编码后超过 32 KiB，未发送，请缩短后重试')
    return message


def styled_value(request):
    """Convert A-007 UTF-16 ranges into local markup. No remote markup is parsed."""
    if (type(request) is not dict or set(request) != {'type', 'text', 'runs'}
            or request['type'] != 'styled' or type(request['runs']) is not list
            or not 1 <= len(request['runs']) <= 128):
        raise ValueError('无效的富文本')
    raw = text_value(request['text']).encode('utf-16-le')

    def portion(first, last):
        # Strict decoding rejects a start or end inside a surrogate pair.
        return escape(raw[first*2:last*2].decode('utf-16-le'), quote=False)

    markup, end = ['<span style="white-space:pre-wrap">'], 0
    for run in request['runs']:
        if (type(run) is not dict or set(run) != {'start', 'length', 'style'}
                or any(type(value) is not int for value in run.values())):
            raise ValueError('无效的样式')
        start, length, style = run['start'], run['length'], run['style']
        if start < end or length < 1 or start + length > len(raw)//2 or not 1 <= style <= 7:
            raise ValueError('无效的样式范围')
        tags = [tag for bit, tag in ((1, 'b'), (2, 'i'), (4, 'u')) if style & bit]
        markup.append(portion(end, start))
        end = start + length
        markup.extend(f'<{tag}>' for tag in tags)
        markup.append(portion(start, end))
        markup.extend(f'</{tag}>' for tag in reversed(tags))
    markup.extend((portion(end, len(raw)//2), '</span>'))
    # Runs index the original UTF-16; CRLF expansion before slicing shifts them.
    return Paste(windows_unicode(request['text']), html_clipboard(''.join(markup)))


def names_value(names):
    if (not isinstance(names, list) or not 1 <= len(names) <= MAX_FILES
            or not all(files._valid_name(name) for name in names)):
        raise ValueError('无效的剪贴板文件列表')
    return names


def _publish(u, k, formats, *, strict_check=None):
    """Allocate all formats before replacing anything. Only free untransferred handles."""
    handles = {}
    try:
        for fmt, raw in formats:
            handle = k.GlobalAlloc(0x42 if strict_check is not None else 2, len(raw))
            if not handle:
                raise OSError('剪贴板内存不足')
            handles[fmt] = handle
            pointer = k.GlobalLock(handle)
            if not pointer:
                raise OSError('剪贴板内存不足')
            try:
                c.memmove(pointer, raw, len(raw))
            finally:
                k.GlobalUnlock(handle)
        if strict_check is not None:
            strict_check()
        if not u.EmptyClipboard():
            raise OSError('写入剪贴板失败')
        if strict_check is not None:
            # The previous owner may have stalled while handling WM_DESTROYCLIPBOARD.
            strict_check()
        # Only the legacy mobile paste allows a plain text fallback.
        for fmt, _ in formats:
            if u.SetClipboardData(fmt, handles[fmt]):
                del handles[fmt]
            elif strict_check is not None:
                u.EmptyClipboard()
                raise OSError('无法写入完整的富文本')
            elif fmt in (13, 15):
                raise OSError('写入剪贴板失败')
        return len(formats) > 1 and not handles
    finally:
        for handle in handles.values():
            k.GlobalFree(handle)


def _write_styled(value, check):
    from windows import mobile_clipboard
    check()
    board = mobile_clipboard._local()
    desktop = board.backend
    # Share the publisher lock with mobile output and prevent export to
    # clipboard monitors. All private markers and both formats are required.
    formats = [(desktop._format(name), bytes(4)) for name in (
        'ExcludeClipboardContentFromMonitorProcessing', 'CanIncludeInClipboardHistory',
        'CanUploadToCloudClipboard')]
    formats.extend(((desktop._format('HTML Format'), value.html), (13, value.unicode)))
    with board._publisher(), desktop.open(check, writing=True):
        _publish(desktop.user, desktop.kernel, formats, strict_check=check)


def clipboard(value=None, *, text_guard=None):
    """CF_UNICODETEXT, CF_HDROP or a write-only mobile paste with optional HTML."""
    incoming = _incoming_text_guard.get() if isinstance(value, str) else None
    u, k = c.WinDLL('user32', use_last_error=True), c.WinDLL('kernel32', use_last_error=True)
    for fn, args, result in (
        (u.CreateWindowExW, [c.c_uint, c.c_wchar_p, c.c_wchar_p, c.c_uint, c.c_int, c.c_int,
                             c.c_int, c.c_int, c.c_void_p, c.c_void_p, c.c_void_p, c.c_void_p], c.c_void_p),
        (u.DestroyWindow, [c.c_void_p], c.c_int), (u.OpenClipboard, [c.c_void_p], c.c_int),
        (u.RegisterClipboardFormatW, [c.c_wchar_p], c.c_uint),
        (u.GetClipboardData, [c.c_uint], c.c_void_p), (u.SetClipboardData, [c.c_uint, c.c_void_p], c.c_void_p),
        (k.GlobalAlloc, [c.c_uint, c.c_size_t], c.c_void_p), (k.GlobalLock, [c.c_void_p], c.c_void_p),
        (k.GlobalSize, [c.c_void_p], c.c_size_t), (k.GlobalUnlock, [c.c_void_p], c.c_int),
        (k.GlobalFree, [c.c_void_p], c.c_void_p)):
        fn.argtypes, fn.restype = args, result
    if value is not None:
        if isinstance(value, Paste):
            fmt, raw = 13, value.unicode
        elif isinstance(value, str):
            fmt, raw = 13, windows_unicode(text_value(value))
        else:
            names_value([path.name for path in value])
            fmt = 15
            raw = struct.pack('<IiiII', 20, 0, 0, 0, 1)
            raw += ('\0'.join(map(str, value)) + '\0\0').encode('utf-16-le')
    hwnd = u.CreateWindowExW(0, 'STATIC', '', 0, 0, 0, 0, 0, None, None, None, None)
    if not hwnd:
        raise OSError('剪贴板窗口不可用')
    try:
        for _ in range(10):
            if u.OpenClipboard(hwnd):
                break
            time.sleep(.025)
        else:
            raise OSError('剪贴板忙，请重试')
        try:
            if text_guard is not None:
                # Check under OpenClipboard, not just before the network round
                # trip. Never enumerate file names on an automatic text action.
                text_guard()
            if value is None:
                if text_guard is not None and u.IsClipboardFormatAvailable(15):
                    raise ValueError('快捷粘贴仅传文字，文件请使用「文件传输」')
                handle = u.GetClipboardData(15) if text_guard is None else None
                if handle:
                    return paths_from_drop(handle)
                handle = u.GetClipboardData(13)
                if not handle or not 2 <= k.GlobalSize(handle) <= 65536:
                    raise ValueError('请先复制文字或本机文件')
                pointer = k.GlobalLock(handle)
                if not pointer:
                    raise OSError('无法读取剪贴板')
                try:
                    return text_value(c.wstring_at(pointer, k.GlobalSize(handle) // 2).split('\0', 1)[0])
                finally:
                    k.GlobalUnlock(handle)
            formats = [(fmt, raw)]
            if isinstance(value, Paste) and value.html:
                html = u.RegisterClipboardFormatW('HTML Format')
                if html:
                    formats.insert(0, (html, value.html))
            rich = _publish(u, k, formats, strict_check=incoming)
            if isinstance(value, (Paste, str)):
                # Capture the exact revision before releasing OpenClipboard.
                # A different application can copy again before the UI polls.
                number = u.GetClipboardSequenceNumber() & 0xffffffff
                if number:
                    from windows import pc_sync_native
                    pc_sync_native.mark_written(number)
                return (rich, number) if isinstance(value, Paste) else number
        finally:
            u.CloseClipboard()
    finally:
        u.DestroyWindow(hwnd)


def sequence():
    return c.WinDLL('user32').GetClipboardSequenceNumber() & 0xffffffff


async def _write_authorized_text(value, authorize):
    """The native worker rechecks under OpenClipboard and before publishing."""
    stopped = threading.Event()

    def guard():
        if stopped.is_set() or authorize() is False or stopped.is_set():
            raise PermissionError()

    def publish():
        guard()
        clipboard(value)
        guard()

    snapshot = _incoming_text_guard.set(guard)
    try:
        await asyncio.to_thread(publish)
        guard()
    finally:
        stopped.set()
        _incoming_text_guard.reset(snapshot)


async def input_write(value, authorize):
    """A single receipt, independent of the keyboard and the media stream."""
    try:
        await _write_authorized_text(value, authorize)
    except PermissionError:
        return 'denied'
    except (OSError, ValueError, c.ArgumentError):
        return 'failed'
    return 'ok'


async def serve(data, writer, receive, send, authorize, *, check_active=None, authorize_styled=None):
    await send(dict(type='clipboard'))
    request = await receive()
    authorize()
    try:
        if request.get('type') == 'styled':
            if authorize_styled is None:
                return await send(dict(type='error', code=-8))
            stopped = threading.Event()

            def check():
                if stopped.is_set() or authorize_styled() is False or stopped.is_set():
                    raise PermissionError()

            try:
                check()
                value = styled_value(request)
                await asyncio.to_thread(_write_styled, value, check)
                check()
            except PermissionError:
                return await send(dict(type='error', code=-8))
            finally:
                # Cancelling the coroutine does not stop a blocked to_thread call.
                stopped.set()
            return await send(dict(type='done'))
        if request == dict(type='finish'):
            await send(dict(type='done'))
            return
        if request == dict(type='get_text'):
            # A text editor must never use the legacy get operation: on a file
            # selection it also streams the files. Check the grant under the
            # clipboard lock and explicitly disable CF_HDROP enumeration. The
            # desktop check ties this read to the same active screen/input
            # generation as an explicit text write, even across a reconnect.
            if authorize_styled is None:
                return await send(dict(type='error', code=-8))
            stopped = threading.Event()

            def text_only():
                if stopped.is_set() or authorize_styled() is False or stopped.is_set():
                    raise PermissionError()

            try:
                text_only()
                value = await asyncio.to_thread(clipboard, text_guard=text_only)
                text_only()
                message = text_message(value)
            except PermissionError:
                return await send(dict(type='error', code=-8))
            finally:
                stopped.set()
            await send(message)
            return
        if request == dict(type='copy'):
            # Arm before the viewer forwards Ctrl+C. Never return the previous
            # clipboard if the active program ignores Copy.
            before = sequence()
            await send(dict(type='copy_ready'))
            deadline = time.monotonic() + 8
            while sequence() == before:
                if time.monotonic() >= deadline:
                    await send(dict(type='error', code=-10))
                    return
                await asyncio.sleep(.05)
            authorize()
        if request in (dict(type='get'), dict(type='copy')):
            value = await asyncio.to_thread(clipboard)
            authorize()
            if isinstance(value, str):
                await send(text_message(value))
            else:
                # Only local Explorer selections supply paths. Never accept a read path from the peer.
                names = names_value([p.name for p in value])
                await send(dict(type='names', names=names))
                for path in value:
                    authorize()
                    await files._download(path.parent, path.name, writer, send, check_active or authorize)
            return
        if set(request) == {'type', 'text'} and request['type'] == 'text':
            value = text_message(request['text'])['text']
        elif set(request) == {'type', 'names'} and request['type'] == 'names':
            folder = files.transfer_folder(data)
            value = []
            for name in names_value(request['names']):
                stream, _ = files._open_download(folder, name)
                stream.close()
                value.append(folder / name)
        else:
            raise ValueError()
        authorize()
        if isinstance(value, str) and authorize_styled is not None:
            await _write_authorized_text(value, authorize_styled)
        else:
            await asyncio.to_thread(clipboard, value)
            authorize()
        await send(dict(type='done'))
    except (OSError, ValueError, files.TransferError):
        await send(dict(type='error', code=-9))


def exchange(peer, push, progress, copy=None, *, text_sequence=None):
    def receipt(channel):
        if channel.receive('done') != {'type': 'done'}:
            raise ValueError('未收到有效剪贴板确认，未发送粘贴按键')

    def check():
        if peer.cancelled.is_set() or sequence() != text_sequence:
            raise ValueError('本机剪贴板已变化或操作已取消，请重新复制粘贴')

    def write_selection(value):
        # A clipboard owner can block while processing EmptyClipboard. Check
        # the old sequence up to that call, then just cancellation: the native
        # clear already changed the counter.
        before_empty = True

        def active():
            nonlocal before_empty
            if before_empty:
                check()
                before_empty = False
            elif peer.cancelled.is_set():
                raise PermissionError('已取消剪贴板传输')

        guard = _incoming_text_guard.set(active)
        try:
            return clipboard(value, text_guard=check)
        finally:
            _incoming_text_guard.reset(guard)

    automatic = text_sequence is not None
    with peer.connect('clipboard-v1') as channel:
        if push:
            revision = text_sequence if automatic else sequence()
            value = clipboard(text_guard=check) if automatic else clipboard()
            if peer.cancelled.is_set():
                return
            if automatic and not isinstance(value, str):
                raise ValueError('快捷粘贴仅传文字，文件请使用「文件传输」')
            if isinstance(value, str):
                if automatic:
                    check()
                channel.send(text_message(value))
                receipt(channel)
                if automatic:
                    check()
                return revision
            else:
                # File transfers have their own connections and may outlive the command timeout.
                channel.send(dict(type='finish'))
                receipt(channel)
        else:
            channel.send(dict(type='copy' if copy else 'get'))
            if copy:
                channel.receive('copy_ready')
                if peer.cancelled.is_set():
                    return
                copy()
            result = channel.receive('text', 'names')
            if result['type'] == 'text':
                value = text_value(result['text'])
            elif automatic:
                raise ValueError('快捷复制仅传文字，文件请使用「文件传输」')
            else:
                folder = files.transfer_folder(peer.data)
                value = [peer.read_file(channel, name, folder, progress) for name in names_value(result['names'])]
            if not peer.cancelled.is_set():
                if automatic:
                    return write_selection(value)
                return clipboard(value)
            return
    names_value([p.name for p in value])
    names = [peer.upload(path, progress) for path in value]
    with peer.connect('clipboard-v1') as channel:
        channel.send(dict(type='names', names=names))
        receipt(channel)
