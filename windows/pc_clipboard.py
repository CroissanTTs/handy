"""Explicit clipboard exchange during an approved Windows display session."""
import asyncio
import ctypes as c
from pathlib import Path
import struct
import time

from windows import file_transfer as files
from windows.mobile_paste import Paste

MAX_FILES = 16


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


def names_value(names):
    if (not isinstance(names, list) or not 1 <= len(names) <= MAX_FILES
            or not all(files._valid_name(name) for name in names)):
        raise ValueError('无效的剪贴板文件列表')
    return names


def _publish(u, k, formats):
    """Allocate all formats before replacing anything. Only free untransferred handles."""
    handles = {}
    try:
        for fmt, raw in formats:
            handle = k.GlobalAlloc(2, len(raw))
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
        if not u.EmptyClipboard():
            raise OSError('写入剪贴板失败')
        # Publish the richest format first. Plain text remains the fallback.
        for fmt, _ in formats:
            if u.SetClipboardData(fmt, handles[fmt]):
                del handles[fmt]
            elif fmt in (13, 15):
                raise OSError('写入剪贴板失败')
        return len(formats) > 1 and not handles
    finally:
        for handle in handles.values():
            k.GlobalFree(handle)


def clipboard(value=None):
    """CF_UNICODETEXT, CF_HDROP or a write-only mobile paste with optional HTML."""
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
            fmt, raw = 13, (text_value(value) + '\0').encode('utf-16-le')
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
            if value is None:
                handle = u.GetClipboardData(15)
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
            rich = _publish(u, k, formats)
            if isinstance(value, Paste):
                return rich, u.GetClipboardSequenceNumber()
        finally:
            u.CloseClipboard()
    finally:
        u.DestroyWindow(hwnd)


def sequence():
    return c.WinDLL('user32').GetClipboardSequenceNumber()


async def serve(data, writer, receive, send, authorize, *, check_active=None):
    await send(dict(type='clipboard'))
    request = await receive()
    authorize()
    try:
        if request == dict(type='finish'):
            await send(dict(type='done'))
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
                await send(dict(type='text', text=text_value(value)))
            else:
                # Only local Explorer selections supply paths. Never accept a read path from the peer.
                names = names_value([p.name for p in value])
                await send(dict(type='names', names=names))
                for path in value:
                    authorize()
                    await files._download(path.parent, path.name, writer, send, check_active or authorize)
            return
        if set(request) == {'type', 'text'} and request['type'] == 'text':
            value = text_value(request['text'])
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
        await asyncio.to_thread(clipboard, value)
        await send(dict(type='done'))
    except (OSError, ValueError, files.TransferError):
        await send(dict(type='error', code=-9))


def exchange(peer, push, progress, copy=None):
    with peer.connect('clipboard-v1') as channel:
        if push:
            value = clipboard()
            if isinstance(value, str):
                channel.send(dict(type='text', text=text_value(value)))
                channel.receive('done')
                return
            else:
                # File transfers have their own connections and may outlive the command timeout.
                channel.send(dict(type='finish'))
                channel.receive('done')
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
            else:
                folder = files.transfer_folder(peer.data)
                value = [peer.read_file(channel, name, folder, progress) for name in names_value(result['names'])]
            if not peer.cancelled.is_set():
                clipboard(value)
            return
    names_value([p.name for p in value])
    names = [peer.upload(path, progress) for path in value]
    with peer.connect('clipboard-v1') as channel:
        channel.send(dict(type='names', names=names))
        channel.receive('done')
