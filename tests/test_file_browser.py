"""One-operation file connections with synthetic, temporary drives only."""
import asyncio
import hashlib
import os
import struct
import threading

import pytest

from windows import file_transfer as files
from windows import file_access


class Buffer(bytearray):
    def write(self, data):
        self.extend(data)

    async def drain(self):
        pass


@pytest.fixture
def volume(tmp_path, monkeypatch):
    root = tmp_path / 'mock-volume'
    root.mkdir()
    data = root / 'Handy Data'
    data.mkdir()
    (data / 'pairing.key').write_bytes(b'private fixture')
    # This suite must never enumerate the host's actual drives.
    monkeypatch.setattr(files, '_device_roots', lambda: {'V': (root, True)}, raising=False)
    return root


def exchange(volume, request, *, scope='device', codec='files-v2', writable=True,
             payload=b'', digest=None, raw=None, on_send=None,
             authorize=lambda: None, check_active=None):
    messages = []
    writer = Buffer()
    finish = dict(type='finish', size=len(payload),
                  sha256=digest or hashlib.sha256(payload).hexdigest())
    incoming = iter([request, finish])

    async def receive():
        return next(incoming)

    async def send(message):
        messages.append(message)
        if on_send:
            on_send(message)

    async def run():
        reader = asyncio.StreamReader()
        if raw is None:
            for pos in range(0, len(payload), files.CHUNK):
                block = payload[pos:pos + files.CHUNK]
                reader.feed_data(struct.pack('!I', len(block)) + block)
            reader.feed_data(bytes(4))
        else:
            reader.feed_data(raw)
        reader.feed_eof()
        await files.serve(volume / 'Handy Data', reader, writer, receive, send, authorize,
                          check_active=check_active, codec=codec, scope=scope, writable=writable)

    asyncio.run(run())
    return messages, bytes(writer)


def test_default_grant_does_not_even_query_volumes(volume, monkeypatch):
    monkeypatch.setattr(files, '_device_roots', lambda: pytest.fail('drive access'), raising=False)
    messages, data = exchange(volume, dict(type='roots'), scope='transfer')
    assert messages == [
        dict(type='files', scope='transfer', writable=True),
        dict(type='root', id='transfer', name='传输目录', writable=True),
        dict(type='end', more=False),
    ]
    assert not data
    messages, _ = exchange(volume, dict(type='list', root='V', path=[], offset=0), scope='transfer')
    assert messages[-1]['type'] == 'error'


def test_device_roots_reflect_only_local_grant(volume, monkeypatch):
    other = volume.parent / 'read-only'
    other.mkdir()
    monkeypatch.setattr(files, '_device_roots', lambda: {'V': (volume, True), 'X': (other, False)},
                        raising=False)
    messages, _ = exchange(volume, dict(type='roots'))
    assert messages == [
        dict(type='files', scope='device', writable=True),
        dict(type='root', id='transfer', name='传输目录', writable=True),
        dict(type='root', id='V', name='V:\\', writable=True),
        dict(type='root', id='X', name='X:\\', writable=False),
        dict(type='end', more=False),
    ]
    messages, _ = exchange(volume, dict(type='roots'), writable=False)
    assert all(row.get('writable') is False for row in messages[:-1])
    messages, _ = exchange(volume, dict(type='upload', root='X', path=[], name='file', size=0))
    assert messages[-1]['type'] == 'error' and not list(other.iterdir())


@pytest.mark.parametrize('codec', ['files-v1', 'files-v2'])
def test_read_only_denies_both_protocols_before_accept(volume, codec):
    request = dict(type='upload', name='空.txt', size=0)
    if codec == 'files-v2':
        request.update(root='transfer', path=[])
    messages, _ = exchange(volume, request, codec=codec, writable=False)
    assert [row['type'] for row in messages] == ['files', 'error']
    assert messages[-1]['message'] == 'read_only'
    assert not (volume / 'Handy Data' / 'Transfers' / '空.txt').exists()


def test_v1_never_accepts_device_fields_or_browses_directories(volume):
    shared = volume / 'Handy Data' / 'Transfers'
    shared.mkdir()
    (shared / 'sub').mkdir()
    (shared / 'plain').write_bytes(b'abc')
    messages, _ = exchange(volume, dict(type='list', offset=0), codec='files-v1')
    assert messages == [dict(type='files'), dict(type='file', name='plain', size=3),
                        dict(type='end', more=False)]
    for request in [dict(type='roots'), dict(type='list', root='V', path=[], offset=0),
                    dict(type='upload', root='V', path=[], name='outside', size=0)]:
        messages, _ = exchange(volume, request, codec='files-v1')
        assert messages[-1]['type'] == 'error'
    assert not (volume / 'outside').exists()


def test_only_local_drives_are_offered_and_optical_media_are_read_only():
    class Drives:
        def GetLogicalDrives(self):
            return 0b11111111

        def GetDriveTypeW(self, name):
            return dict(A=0, B=1, C=2, D=3, E=4, F=5, G=6, H=3)[name[0]]

        def QueryDosDeviceW(self, drive, buffer, length):
            buffer.value = r'\??\Z:\alias' if drive == 'H:' else r'\Device\TestVolume'
            return len(buffer.value) + 1

    drives = files._device_roots(Drives())
    assert {name: write for name, (_, write) in drives.items()} == {
        'C': True, 'D': True, 'F': False, 'G': True}


def test_directory_page_is_stable_across_mixed_entries_and_skips_private_data(volume):
    (volume / '子目录').mkdir()
    (volume / 'Alpha 1').mkdir()
    (volume / '.lanremote-tmp-abcd').write_bytes(b'partial')
    for i in range(files.PAGE_SIZE):
        (volume / f'{i:03}.txt').write_bytes(b'abcd')
    rows = []
    for offset in [0, files.PAGE_SIZE]:
        messages, _ = exchange(volume, dict(type='list', root='V', path=[], offset=offset))
        assert messages[-1] == dict(type='end', more=not offset)
        assert len(messages[1:-1]) == (2 if offset else files.PAGE_SIZE)
        rows.extend(messages[1:-1])
    assert rows[:2] == [dict(type='dir', name='Alpha 1'), dict(type='dir', name='子目录')]
    assert rows[2:] == [dict(type='file', name=f'{i:03}.txt', size=4)
                        for i in range(files.PAGE_SIZE)]


def test_nested_upload_renames_on_collision_and_downloads_on_demand(volume):
    path = ['资料 1', 'A 📷']
    folder = volume.joinpath(*path)
    folder.mkdir(parents=True)
    (folder / '照片.jpg').write_bytes(b'original')
    content = b'1' * files.CHUNK + b'end'
    messages, _ = exchange(volume, dict(type='upload', root='V', path=path,
                                        name='照片.jpg', size=-1), payload=content)
    assert messages[1:] == [dict(type='accept'), dict(type='saved', name='照片 (1).jpg')]
    assert (folder / '照片.jpg').read_bytes() == b'original'
    assert (folder / '照片 (1).jpg').read_bytes() == content
    messages, data = exchange(volume, dict(type='download', root='V', path=path, name='照片 (1).jpg'),
                              writable=False)
    assert messages[1:] == [dict(type='download', size=len(content)),
                            dict(type='finish', size=len(content), sha256=hashlib.sha256(content).hexdigest())]
    assert data == struct.pack('!I', files.CHUNK) + content[:-3] + struct.pack('!I', 3) + b'end' + bytes(4)


def test_transfer_v2_and_v1_share_storage_without_access_to_other_roots(volume, monkeypatch):
    monkeypatch.setattr(files, '_device_roots', lambda: pytest.fail('drive access'), raising=False)
    messages, _ = exchange(volume, dict(type='upload', root='transfer', path=[], name='空.txt', size=0),
                           scope='transfer')
    assert messages[-1] == dict(type='saved', name='空.txt')
    messages, _ = exchange(volume, dict(type='list', offset=0), codec='files-v1', scope='transfer')
    assert messages[1:] == [dict(type='file', name='空.txt', size=0), dict(type='end', more=False)]


@pytest.mark.parametrize('patch', [
    dict(root='V:'), dict(root='v'), dict(root='Z'), dict(root=['V']), dict(root='../V'),
    dict(path='.'), dict(path=None), dict(path=['.']), dict(path=['..']), dict(path=['/foo']),
    dict(path=['\\\\server\\share']), dict(path=['C:relative']), dict(path=['a\\b']),
    dict(path=['folder/file']), dict(path=['A:b']), dict(path=['PRN .txt']), dict(path=['lpt²']),
    dict(path=['trailing.']), dict(path=['trailing ']), dict(path=['.LANREMOTE-tmp-1']),
    dict(path=['x\0y']), dict(path=['\udc00']), dict(path=['📷' * 128]),
    dict(path=['a'] * 65), dict(path=['界' * 250] * 11),
    dict(offset=-1), dict(offset=True), dict(offset=2**31), dict(writable=True),
])
def test_bad_location_or_request_is_rejected_before_storage_access(volume, patch):
    request = dict(type='list', root='V', path=[], offset=0)
    request.update(patch)
    messages, _ = exchange(volume, request)
    assert messages[-1]['type'] == 'error'
    assert messages[-1]['message'] in ('invalid_request', 'invalid_path', 'root_unavailable')


@pytest.mark.parametrize('request_body', [
    dict(type='list', root='V', path=['Handy Data'], offset=0),
    dict(type='upload', root='V', path=['Handy Data'], name='new.key', size=0),
    dict(type='download', root='V', path=['Handy Data'], name='pairing.key'),
    dict(type='upload', root='V', path=[], name='../new.key', size=0),
    dict(type='download', root='V', path=[], name='one:alternate'),
    dict(type='upload', root='V', path=[], name='nul.txt', size=-1),
    dict(type='upload', root='V', path=[], name='new.key', size=False),
    dict(type='download', root='V', path=[], name='.lanremote-tmp-hidden'),
    dict(type='delete', root='V', path=[], name='linked'),
    dict(type='mkdir', root='V', path=[], name='new_folder'),
    dict(type='run', root='V', path=[], name='linked'),
    dict(type='roots', path=[]), dict(type='list', offset=0),
])
def test_scope_cannot_escape_to_identity_or_other_operations(volume, request_body):
    (volume / 'linked').write_bytes(b'test')
    messages, data = exchange(volume, request_body)
    assert [row['type'] for row in messages] == ['files', 'error']
    assert not data
    assert len(list((volume / 'Handy Data').iterdir())) == 1
    assert len(list(volume.iterdir())) == 2


def test_hard_links_are_neither_listed_nor_opened(volume):
    os.link(volume / 'Handy Data' / 'pairing.key', volume / 'linked')
    messages, _ = exchange(volume, dict(type='list', root='V', path=[], offset=0))
    assert messages[1:] == [dict(type='end', more=False)]
    messages, data = exchange(volume, dict(type='download', root='V', path=[], name='linked'))
    assert messages[-1]['type'] == 'error'
    assert not data


def test_directory_links_never_cross_the_volume_or_transfer_folder(volume):
    outside = volume.parent / 'outside'
    outside.mkdir()
    (outside / 'private').write_bytes(b'fixture')
    shared = volume / 'Handy Data' / 'Transfers'
    shared.mkdir()
    for root, base in [('V', volume), ('transfer', shared)]:
        link = base / 'link'
        if os.name == 'nt':
            import _winapi
            _winapi.CreateJunction(str(outside), str(link))
        else:
            link.symlink_to(outside, target_is_directory=True)
        try:
            messages, _ = exchange(volume, dict(type='list', root=root, path=[], offset=0))
            assert messages[1:] == [dict(type='end', more=False)]
            for op in [dict(type='list', offset=0), dict(type='download', name='private'),
                       dict(type='upload', name='new', size=0)]:
                messages, data = exchange(volume, dict(root=root, path=['link'], **op))
                assert [m['type'] for m in messages] == ['files', 'error']
                assert not data
            assert not (outside / 'new').exists()
        finally:
            if os.name == 'nt':
                link.rmdir()
            else:
                link.unlink()


@pytest.mark.skipif(os.name != 'nt', reason='Windows directory sharing flags')
def test_windows_holds_parent_directories_until_upload_completes(volume):
    parent = volume / 'parent'
    folder = parent / 'nested'
    folder.mkdir(parents=True)

    def rename_while_uploading(message):
        if message['type'] == 'accept':
            for entry in (folder, parent):
                with pytest.raises(PermissionError):
                    entry.rename(volume / 'moved')

    messages, _ = exchange(volume, dict(type='upload', root='V', path=['parent', 'nested'],
                                        name='ok', size=0), on_send=rename_while_uploading)
    assert messages[-1]['type'] == 'saved'
    parent.rename(volume / 'moved')
    assert (volume / 'moved' / 'nested' / 'ok').exists()


class Revoked(Exception):
    pass


@pytest.mark.parametrize('point', ['root', 'dir', 'download', 'accept'])
def test_revocation_stops_each_stream_before_the_next_response(volume, point, monkeypatch):
    (volume / 'empty').write_bytes(b'')
    (volume / 'folder').mkdir()
    requests = {
        'root': dict(type='roots'),
        'dir': dict(type='list', root='V', path=[], offset=0),
        'download': dict(type='download', root='V', path=[], name='empty'),
        'accept': dict(type='upload', root='V', path=[], name='new', size=0),
    }
    sent = []
    if point == 'root':
        monkeypatch.setattr(files, '_device_roots', lambda: pytest.fail('queried after revoke'))

    def check():
        if point in sent:
            raise Revoked()

    with pytest.raises(Revoked):
        exchange(volume, requests[point], authorize=check, check_active=check,
                 on_send=lambda m: sent.append(m['type']))
    assert sent == ['files', point]
    assert not list(volume.glob(files.TEMP_PREFIX + '*'))
    assert not (volume / 'new').exists()


@pytest.mark.parametrize('failure', ['truncated', 'oversize', 'corrupt', 'cancel', 'denied'])
def test_failed_upload_leaves_no_visible_or_temporary_data(volume, failure, monkeypatch):
    folder = volume / 'uploads'
    folder.mkdir()
    request = dict(type='upload', root='V', path=['uploads'], name='abc', size=4)
    if failure == 'truncated':
        with pytest.raises(asyncio.IncompleteReadError):
            exchange(volume, request, raw=struct.pack('!I', 4) + b'x')
    elif failure == 'cancel':
        def cancel(message):
            if message['type'] == 'accept':
                raise asyncio.CancelledError()
        with pytest.raises(asyncio.CancelledError):
            exchange(volume, request, on_send=cancel)
    else:
        if failure == 'denied':
            def denied(*args):
                raise PermissionError('sensitive path details')
            monkeypatch.setattr(files, '_check_space', denied)
        payload = b'oversized' if failure == 'oversize' else b'four'
        messages, _ = exchange(volume, request, payload=payload, digest='0' * 64)
        assert messages[-1]['type'] == 'error'
        assert 'sensitive' not in str(messages)
    assert not list(folder.iterdir())


def test_second_maximum_length_filename_gets_a_valid_unique_suffix(volume):
    name = ('📷' * 125 if os.name == 'nt' else 'a' * 250) + 'a.txt'
    long_root = type(volume)('\\\\?\\' + str(volume)) if os.name == 'nt' else volume
    (long_root / name).write_bytes(b'original')
    try:
        messages, _ = exchange(volume, dict(type='upload', root='V', path=[], name=name, size=3),
                               payload=b'new')
        saved = messages[-1]
        assert saved['type'] == 'saved'
        assert files._valid_name(saved['name']) and saved['name'].endswith(' (1).txt')
        assert (long_root / name).read_bytes() == b'original'
        assert (long_root / saved['name']).read_bytes() == b'new'
    finally:
        for item in long_root.iterdir():
            if item.is_file():
                item.unlink()


def test_read_only_listing_does_not_create_transfer_folder(volume):
    for codec in ['files-v1', 'files-v2']:
        request = dict(type='list', offset=0)
        if codec == 'files-v2':
            request.update(root='transfer', path=[])
        messages, _ = exchange(volume, request, writable=False, codec=codec)
        assert messages[-1] == dict(type='end', more=False)
        assert not (volume / 'Handy Data' / 'Transfers').exists()


def test_slow_filesystem_calls_never_run_on_desktop_event_loop(volume, monkeypatch):
    main = threading.get_ident()
    calls = []

    def observe(module, method):
        original = getattr(module, method)

        def run(*args, **kwargs):
            calls.append((method, threading.get_ident() == main))
            return original(*args, **kwargs)
        monkeypatch.setattr(module, method, run)

    for module, method in [(file_access, '_hold'), (files, '_page'), (files, '_open_download'),
                           (files, '_publish'), (files, 'transfer_folder')]:
        observe(module, method)
    for request in [dict(type='upload', name='test', size=0),
                    dict(type='list', offset=0), dict(type='download', name='test')]:
        messages, _ = exchange(volume, dict(request, root='transfer', path=[]))
        assert messages[-1]['type'] != 'error'
    assert not [name for name, blocks_desktop in calls if blocks_desktop]


def test_upload_never_publishes_a_replaced_temporary_file(volume):
    def substitute_at_commit():
        for temporary in volume.glob(files.TEMP_PREFIX + '*'):
            try:
                temporary.rename(volume / 'moved-by-fixture')
            except PermissionError:  # A Windows handle may already deny renaming.
                return
            temporary.write_bytes(b'local')

    request = dict(type='upload', root='V', path=[], name='published', size=5)
    messages, _ = exchange(volume, request, payload=b'valid', authorize=substitute_at_commit,
                           check_active=lambda: None)
    if messages[-1]['type'] == 'saved':
        assert (volume / 'published').read_bytes() == b'valid'
    else:
        assert not (volume / 'published').exists()
        assert next(volume.glob(files.TEMP_PREFIX + '*')).read_bytes() == b'local'


@pytest.mark.skipif(os.name != 'nt', reason='Windows handle sharing')
def test_windows_pending_payload_is_not_open_for_independent_writes(volume):
    def write_while_accepted(message):
        if message['type'] == 'accept':
            pending = next(volume.glob(files.TEMP_PREFIX + '*'))
            with pytest.raises(PermissionError):
                pending.write_bytes(b'local')

    request = dict(type='upload', root='V', path=[], name='published', size=5)
    messages, _ = exchange(volume, request, payload=b'valid', on_send=write_while_accepted)
    assert messages[-1]['type'] == 'saved'
    assert (volume / 'published').read_bytes() == b'valid'
