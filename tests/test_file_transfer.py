"""End-to-end file sessions over the existing paired TLS receiver."""
import hashlib
import os
from pathlib import Path
import struct
import subprocess

import pytest

from tests.test_office_server import service, send, receive


def connection(service):
    _, connect, auth, *_ = service
    sock = connect()
    auth(sock, {'codec': 'files-v1'})
    assert receive(sock) == (b'J', {'type': 'files'})
    return sock


def begin_upload(sock, name, size=-1):
    send(sock, dict(type='upload', name=name, size=size))
    assert receive(sock)[1]['type'] == 'accept'


def finish_upload(sock, content, digest=None):
    if content:
        sock.sendall(struct.pack('!I', len(content)) + content)
    sock.sendall(bytes(4))
    send(sock, dict(type='finish', size=len(content), sha256=digest or hashlib.sha256(content).hexdigest()))
    return receive(sock)[1]


def test_two_writers_publish_distinct_files_without_capture_or_overwrite(service):
    receiver, _, _, captures, inputs, _, base = service
    with connection(service) as a, connection(service) as b:
        begin_upload(a, '欢迎.txt', 3)
        begin_upload(b, '欢迎.txt')
        assert finish_upload(a, b'one') == {'type':'saved', 'name':'欢迎.txt'}
        assert finish_upload(b, b'two') == {'type':'saved', 'name':'欢迎 (1).txt'}
    folder = base / 'Transfers'
    assert (folder / '欢迎.txt').read_bytes() == b'one'
    assert (folder / '欢迎 (1).txt').read_bytes() == b'two'
    assert not captures and not inputs and not receiver._active and not receiver._collaborators
    assert '欢迎' not in (base / 'office.log').read_text()


def test_incomplete_or_corrupt_data_never_becomes_downloadable(service):
    base = service[-1]
    with connection(service) as sock:
        begin_upload(sock, 'partial.dat')
        sock.sendall(struct.pack('!I', 42) + b'partial')
    with connection(service) as sock:
        begin_upload(sock, 'broken.txt', 3)
        assert finish_upload(sock, b'bad', '0'*64)['type'] == 'error'
    with connection(service) as sock:
        begin_upload(sock, 'short.txt', 99)
        assert finish_upload(sock, b'few')['type'] == 'error'
    assert not list((base/'Transfers').iterdir())


def test_files_only_accept_flat_regular_names_and_current_pairing(service):
    _, connect, auth, _, _, paired, base = service
    for name in ['../credentials/key.pem', r'..\credentials\key.pem', 'c:foo', 'NUL.txt',
                 'CON ', 'subfolder/file', 'a.txt:stream', '.lanremote-tmp-abc', 'trailing.']:
        with connection(service) as sock:
            send(sock, dict(type='upload', name=name, size=0))
            assert receive(sock)[1]['type'] == 'error'
    folder = base / 'Transfers'
    (folder/'directory').mkdir()
    os.link(base/'credentials/key.pem', folder/'linked')
    for name in ['linked', 'directory', '../credentials/key.pem']:
        with connection(service) as sock:
            send(sock, dict(type='download', name=name))
            assert receive(sock)[1]['type'] == 'error'
    with connection(service) as sock:
        send(sock, dict(type='list', offset=0))
        assert receive(sock)[1] == {'type':'end', 'more':False}
    with connection(service) as sock:
        begin_upload(sock, 'revoked.bin')
        paired(False)
        assert finish_upload(sock, b'private')['type'] == 'error'
    assert not (folder/'revoked.bin').exists()
    with connect() as sock:
        auth(sock, {'codec':'files-v1'})
        assert receive(sock)[1]['code'] == -2


def test_android_protocol_upload_list_download_binary_and_empty(service, tmp_path):
    receiver = service[0]
    jdk = Path('C:/Program Files/Java/jdk-21/bin')
    source = Path('android/app/src/main/java/com/limelight/control')
    classes = tmp_path / 'java-files'
    classes.mkdir()
    subprocess.run([jdk/'javac.exe', '-encoding', 'UTF-8', '-d', classes,
                    source/'OfficeAuth.java', source/'FileTransfer.java',
                    'tests/java/FileTransferTest.java'], check=True, timeout=30)
    subprocess.run([jdk/'java.exe', '-cp', classes, 'com.limelight.control.FileTransferTest',
                    tmp_path, str(receiver.port)], check=True, timeout=35)
