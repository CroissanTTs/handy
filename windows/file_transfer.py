"""One file operation per authenticated connection, under a host-selected grant."""
import asyncio
from contextlib import asynccontextmanager, contextmanager, ExitStack, suppress
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import sys
import uuid

from windows.file_access import (TransferError, device_roots as _device_roots, directory,
                                 guarded_folder, guarded_open, reparse as _reparse)

CHUNK = 64 * 1024
PAGE_SIZE = 64
TEMP_PREFIX = '.lanremote-tmp-'
RESERVED = re.compile(r'(?:con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[0-9¹²³])', re.I)


def transfer_folder(data):
    folder = Path(data) / 'Transfers'
    folder.mkdir(parents=True, exist_ok=True)
    info = folder.lstat()
    if not directory(info):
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


def _page(folder, offset, *, tree=False, private=None):
    rows = []
    with os.scandir(folder) as entries:
        for entry in entries:
            if not _valid_name(entry.name):
                continue
            try:
                # Windows DirEntry caches st_nlink as zero. Query the file itself for link count.
                info = os.lstat(entry.path)
            except OSError:
                continue
            if tree and directory(info, private):
                rows.append((entry.name, None, info.st_mtime_ns))
            elif _ordinary_file(info):
                rows.append((entry.name, info.st_size, info.st_mtime_ns))
    if tree:
        rows.sort(key=lambda item: (item[1] is not None, item[0].casefold(), item[0]))
    else:
        rows.sort(key=lambda item: (-item[2], item[0].casefold(), item[0]))
    return rows[offset:offset + PAGE_SIZE], len(rows) > offset + PAGE_SIZE


def _valid_location(root, path):
    return (isinstance(root, str) and re.fullmatch('[A-Za-z0-9_-]{1,48}', root) is not None
            and isinstance(path, list) and len(path) <= 64 and all(map(_valid_name, path))
            and len('/'.join(path).encode('utf-8')) <= 8192)


def _operation(request, tree):
    fields = {'list': {'offset'}, 'upload': {'name', 'size'}, 'download': {'name'}}
    kind = request.get('type')
    if not isinstance(kind, str) or kind not in fields:
        raise TransferError('invalid_request')
    required = {'type', 'root', 'path'} if tree else {'type'}
    if set(request) != required | fields[kind]:
        raise TransferError('invalid_request')
    if tree and not _valid_location(request['root'], request['path']):
        raise TransferError('invalid_path')
    if kind == 'list':
        offset = request['offset']
        if type(offset) is not int or not 0 <= offset <= 2**31 - 1:
            raise TransferError('invalid_request')
    elif not _valid_name(request['name']):
        raise TransferError('invalid_name')
    return kind


async def _roots(scope, writable, send, check):
    check()
    await send(dict(type='root', id='transfer', name='传输目录', writable=writable))
    if scope == 'device':
        check()
        volumes = await asyncio.to_thread(_device_roots)
        for letter, (_, write) in volumes.items():
            check()
            await send(dict(type='root', id=letter, name=letter + ':\\', writable=writable and write))
    check()
    await send(dict(type='end', more=False))


def _location(data, key, scope, writable):
    if key == 'transfer':
        root = transfer_folder(data) if writable else Path(data) / 'Transfers'
        return root, writable, None
    if scope == 'device':
        volumes = _device_roots()
        if key in volumes:
            root, write = volumes[key]
            return root, writable and write, Path(data).stat()
    raise TransferError('root_unavailable')


def _open_download(folder, name, *, remote=False):
    path = folder / name
    before = path.lstat()
    if not _ordinary_file(before) or path.resolve().name != name:
        raise TransferError('file_unavailable')
    # A local picker may select a file already being edited. Its caller checks
    # the source again before commit. Remote paths additionally disallow reparse.
    stream = open(path, 'rb', opener=guarded_open if remote else None)
    try:
        actual = os.fstat(stream.fileno())
        if not _ordinary_file(actual) or not os.path.samestat(before, actual):
            raise TransferError('file_unavailable')
        return stream, actual
    except BaseException:
        stream.close()
        raise


def _numbered(target, index):
    marker = f' ({index})'
    suffix = target.suffix
    # Make room for the suffix on a full-length name without splitting a
    # surrogate pair. An unusually long extension is treated as part of the stem.
    if len((marker + suffix).encode('utf-16-le')) > 506:
        suffix = ''
    stem = target.stem if suffix else target.name
    space = 510 - len((marker + suffix).encode('utf-16-le'))
    short = stem.encode('utf-16-le')[:space].decode('utf-16-le', errors='ignore')
    return target.with_name(short + marker + suffix)


def _publish(temporary, target, *, owned=None, check=None):
    # Use a single filesystem operation that fails on collision even for simultaneous senders.
    for index in range(10000):
        path = target if index == 0 else _numbered(target, index)
        if check:
            check()
        if owned is not None:
            current = os.lstat(temporary)
            if (not _ordinary_file(current) or not os.path.samestat(owned, current)
                    or owned.st_size != current.st_size):
                raise TransferError('file_changed')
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


async def _disk(call, *args, **kwargs):
    """Cancellation must not release parent handles while a worker still uses them."""
    pending = asyncio.create_task(asyncio.to_thread(call, *args, **kwargs))
    try:
        return await asyncio.shield(pending)
    except asyncio.CancelledError:
        await asyncio.gather(pending, return_exceptions=True)
        raise


@asynccontextmanager
async def _resource(context):
    stack = ExitStack()
    try:
        yield await _disk(stack.enter_context, context)
    finally:
        await _disk(stack.close)


def _check_runtime_destination(folder):
    """A remote upload must never supply code or configuration to our own helpers."""
    if not getattr(sys, 'frozen', False):
        return
    install = Path(sys.executable).parent
    if os.name == 'nt' and not str(install).startswith('\\\\'):
        install = Path('\\\\?\\' + str(install))
    protected = set()
    for part in ('_internal', 'Sunshine', 'voice'):
        try:
            info = (install/part).stat()
            protected.add((info.st_dev, info.st_ino))
        except FileNotFoundError:
            continue
    target = folder.stat()
    if os.path.samestat(target, install.stat()):
        raise TransferError('read_only')
    for path in (folder, *folder.parents):
        info = path.stat()
        if (info.st_dev, info.st_ino) in protected:
            raise TransferError('read_only')


@contextmanager
def _pending_upload(folder, size):
    _check_runtime_destination(folder)
    _check_space(folder, max(0, size))
    path = folder / (TEMP_PREFIX + uuid.uuid4().hex)
    stream = open(path, 'xb', opener=guarded_open)
    original = None
    try:
        original = os.fstat(stream.fileno())
        yield stream
    finally:
        try:
            stream.close()
        finally:
            with suppress(FileNotFoundError):
                # Do not unlink an unrelated local file substituted under the temporary name.
                if original is None or os.path.samestat(original, path.lstat()):
                    path.unlink()


def _commit_upload(stream, target, count, check):
    owned = os.fstat(stream.fileno())
    if not _ordinary_file(owned) or owned.st_size != count:
        raise TransferError('file_changed')
    stream.close()
    return _publish(stream.name, target, owned=owned, check=check)


@contextmanager
def _download_source(folder, name):
    stream, info = _open_download(folder, name, remote=True)
    with stream:
        yield stream, info


async def _upload(folder, request, reader, receive, send, authorize, check_active=None):
    size = request['size']
    if type(size) is not int or not -1 <= size < 2**63:
        raise TransferError('invalid_size')
    digest = hashlib.sha256()
    count = 0
    async with _resource(_pending_upload(folder, size)) as stream:
        if check_active:
            check_active()
        await send({'type':'accept'})
        next_check = 0
        while True:
            length, = struct.unpack('!I', await asyncio.wait_for(reader.readexactly(4), 30))
            if length == 0:
                break
            if length > CHUNK or (size >= 0 and count + length > size):
                raise TransferError('invalid_size')
            if count >= next_check:
                await _disk(_check_space, folder, length)
                next_check = count + 8 * 1024 * 1024
            data = await asyncio.wait_for(reader.readexactly(length), 30)
            if check_active:
                check_active()
            await _disk(stream.write, data)
            digest.update(data)
            count += length
        finish = await receive()
        if (finish != dict(type='finish', size=count, sha256=digest.hexdigest())
                or type(finish.get('size')) is not int or (size >= 0 and count != size)):
            raise TransferError('checksum')
        await _disk(stream.flush)
        authorize()
        saved = await _disk(_commit_upload, stream, folder / request['name'], count, check_active)
        await send(dict(type='saved', name=saved))


async def _download(folder, name, writer, send, check_active=None):
    async with _resource(_download_source(folder, name)) as (stream, info):
        if check_active:
            check_active()
        await send(dict(type='download', size=info.st_size))
        digest = hashlib.sha256()
        remaining = info.st_size
        while remaining:
            data = await _disk(stream.read, min(CHUNK, remaining))
            if not data:
                raise TransferError('file_changed')
            if check_active:
                check_active()
            writer.write(struct.pack('!I', len(data)) + data)
            await asyncio.wait_for(writer.drain(), 30)
            digest.update(data)
            remaining -= len(data)
        after = await _disk(os.fstat, stream.fileno())
        if (after.st_size, after.st_mtime_ns) != (info.st_size, info.st_mtime_ns):
            raise TransferError('file_changed')
        if check_active:
            check_active()
        writer.write(bytes(4))
        await send(dict(type='finish', size=info.st_size, sha256=digest.hexdigest()))


async def serve(data, reader, writer, receive, send, authorize, *, check_active=None,
                codec='files-v1', scope='transfer', writable=True, request_access=None):
    """The authenticated listener supplies the grant. No request may enlarge it."""
    try:
        if (codec not in ('files-v1', 'files-v2') or scope not in ('transfer', 'device')
                or type(writable) is not bool):
            raise TransferError('invalid_request')
        tree = codec == 'files-v2'
        check = check_active or authorize
        check()
        if tree:
            await send(dict(type='files', scope=scope, writable=writable))
        else:
            if writable:
                await _disk(transfer_folder, data)
            await send({'type':'files'})
        request = await receive()
        authorize()
        if tree and request.get('type') == 'request_access':
            # This connection never acquires file access. Only a new authenticated
            # channel can bind a ticket issued after explicit host approval.
            if (request_access is None or set(request) != {'type', 'writable'}
                    or type(request['writable']) is not bool):
                raise TransferError('invalid_request')
            return await request_access(request['writable'])
        if tree and request == {'type': 'roots'}:
            return await _roots(scope, writable, send, check)
        operation = _operation(request, tree)
        key = request.get('root', 'transfer')
        parts = request.get('path', [])
        root, write, private = await _disk(_location, data, key, scope, writable)
        check()
        if operation == 'upload' and not write:
            raise TransferError('read_only')
        if key == 'transfer' and not write and operation == 'list' and not parts and not await _disk(root.exists):
            return await send(dict(type='end', more=False))
        async with _resource(guarded_folder(root, parts, private)) as folder:
            check()
            if operation == 'list':
                rows, more = await _disk(_page, folder, request['offset'], tree=tree, private=private)
                for name, size, _ in rows:
                    check()
                    await send(dict(type='dir', name=name) if size is None else
                               dict(type='file', name=name, size=size))
                check()
                await send(dict(type='end', more=more))
            elif operation == 'upload':
                await _upload(folder, request, reader, receive, send, authorize, check)
            else:
                await _download(folder, request['name'], writer, send, check)
    except TransferError as error:
        await send(dict(type='error', code=-7, message=str(error)))
    except FileNotFoundError:
        await send(dict(type='error', code=-7, message='file_unavailable'))
    except (ConnectionError, TimeoutError):
        raise
    except OSError:
        await send(dict(type='error', code=-7, message='storage_error'))
