"""One file operation per authenticated connection, confined to the transfer folder."""
import asyncio
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import tempfile

CHUNK = 64 * 1024
PAGE_SIZE = 64
TEMP_PREFIX = '.lanremote-tmp-'
RESERVED = re.compile(r'(?:con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[0-9¹²³])', re.I)


class TransferError(Exception):
    """A fixed, client-safe failure reason."""


def _reparse(info):
    return bool(getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def transfer_folder(data):
    folder = Path(data) / 'Transfers'
    folder.mkdir(parents=True, exist_ok=True)
    info = folder.lstat()
    if not stat.S_ISDIR(info.st_mode) or _reparse(info):
        raise TransferError('folder_unavailable')
    return folder


def _valid_name(name):
    if not isinstance(name, str) or not name or len(name) > 255:
        return False
    if name[-1] in ' .' or name.lower().startswith(TEMP_PREFIX) or re.search(r'[\x00-\x1f<>:"/\\|?*\ud800-\udfff]', name):
        return False
    return not RESERVED.fullmatch(name.split('.')[0].rstrip()) and len(name.encode('utf-16-le')) <= 510


def _ordinary_file(info):
    return stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and not _reparse(info)


def _page(folder, offset):
    files = []
    with os.scandir(folder) as entries:
        for entry in entries:
            if not _valid_name(entry.name):
                continue
            try:
                # Windows DirEntry caches st_nlink as zero. Query the file itself for link count.
                info = os.lstat(entry.path)
            except OSError:
                continue
            if _ordinary_file(info):
                files.append((entry.name, info.st_size, info.st_mtime_ns))
    files.sort(key=lambda item: (-item[2], item[0].casefold(), item[0]))
    return files[offset:offset + PAGE_SIZE], len(files) > offset + PAGE_SIZE


def _open_download(folder, name):
    path = folder / name
    before = path.lstat()
    if not _ordinary_file(before) or path.resolve().name != name:
        raise TransferError('file_unavailable')
    stream = path.open('rb')
    try:
        actual = os.fstat(stream.fileno())
        if not _ordinary_file(actual) or not os.path.samestat(before, actual):
            raise TransferError('file_unavailable')
        return stream, actual
    except BaseException:
        stream.close()
        raise


def _publish(temporary, target):
    # Use a single filesystem operation that fails on collision even for simultaneous senders.
    for index in range(10000):
        path = target if index == 0 else target.with_name(f'{target.stem} ({index}){target.suffix}')
        try:
            if os.name == 'nt':
                os.rename(temporary, path)
            else:
                os.link(temporary, path)
            return path.name
        except FileExistsError:
            continue
    raise TransferError('name_conflict')


def _check_space(folder, needed):
    if shutil.disk_usage(folder).free < needed + 8 * 1024 * 1024:
        raise TransferError('disk_full')


async def _upload(folder, request, reader, receive, send, authorize, check_active=None):
    size = request['size']
    if type(size) is not int or not -1 <= size < 2**63:
        raise TransferError('invalid_size')
    await asyncio.to_thread(_check_space, folder, max(0, size))
    digest = hashlib.sha256()
    count = 0
    stream = tempfile.NamedTemporaryFile(dir=folder, prefix=TEMP_PREFIX, delete=False)
    try:
        with stream:
            await send({'type':'accept'})
            next_check = 0
            while True:
                length, = struct.unpack('!I', await asyncio.wait_for(reader.readexactly(4), 30))
                if length == 0:
                    break
                if length > CHUNK or (size >= 0 and count + length > size):
                    raise TransferError('invalid_size')
                if count >= next_check:
                    await asyncio.to_thread(_check_space, folder, length)
                    next_check = count + 8 * 1024 * 1024
                data = await asyncio.wait_for(reader.readexactly(length), 30)
                if check_active:
                    check_active()
                await asyncio.to_thread(stream.write, data)
                digest.update(data)
                count += length
            finish = await receive()
            if (finish != dict(type='finish', size=count, sha256=digest.hexdigest())
                    or type(finish.get('size')) is not int or (size >= 0 and count != size)):
                raise TransferError('checksum')
            await asyncio.to_thread(stream.flush)
        authorize()
        saved = _publish(stream.name, folder / request['name'])
        await send(dict(type='saved', name=saved))
    finally:
        Path(stream.name).unlink(missing_ok=True)


async def _download(folder, name, writer, send, check_active=None):
    stream, info = _open_download(folder, name)
    with stream:
        await send(dict(type='download', size=info.st_size))
        digest = hashlib.sha256()
        remaining = info.st_size
        while remaining:
            data = await asyncio.to_thread(stream.read, min(CHUNK, remaining))
            if not data:
                raise TransferError('file_changed')
            if check_active:
                check_active()
            writer.write(struct.pack('!I', len(data)) + data)
            await asyncio.wait_for(writer.drain(), 30)
            digest.update(data)
            remaining -= len(data)
        after = os.fstat(stream.fileno())
        if (after.st_size, after.st_mtime_ns) != (info.st_size, info.st_mtime_ns):
            raise TransferError('file_changed')
        writer.write(bytes(4))
        await send(dict(type='finish', size=info.st_size, sha256=digest.hexdigest()))


async def serve(data, reader, writer, receive, send, authorize, *, check_active=None):
    try:
        folder = transfer_folder(data)
        await send({'type':'files'})
        request = await receive()
        authorize()
        operation = request.get('type')
        if operation == 'list' and set(request) == {'type', 'offset'}:
            offset = request['offset']
            if type(offset) is not int or not 0 <= offset <= 2**31-1:
                raise TransferError('invalid_request')
            files, more = await asyncio.to_thread(_page, folder, offset)
            for name, size, _ in files:
                if check_active:
                    check_active()
                await send(dict(type='file', name=name, size=size))
            await send(dict(type='end', more=more))
        elif not _valid_name(request.get('name')):
            raise TransferError('invalid_name')
        elif operation == 'upload' and set(request) == {'type','name','size'}:
            await _upload(folder, request, reader, receive, send, authorize, check_active)
        elif operation == 'download' and set(request) == {'type','name'}:
            await _download(folder, request['name'], writer, send, check_active)
        else:
            raise TransferError('invalid_request')
    except TransferError as error:
        await send(dict(type='error', code=-7, message=str(error)))
    except FileNotFoundError:
        await send(dict(type='error', code=-7, message='file_unavailable'))
    except (ConnectionError, TimeoutError):
        raise
    except OSError:
        await send(dict(type='error', code=-7, message='storage_error'))
