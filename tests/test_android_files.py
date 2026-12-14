"""JVM file browser on loopback TLS with generated identities and a synthetic volume."""
import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import ssl
import struct
import subprocess
import threading

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from tests.test_office_server import identity, service, send as send_control
from tests.test_mobile_paste import active, fragment
from tests.test_pc_permissions import scoped
from windows import file_grants, file_transfer, pc_client, pc_pairing


JDK = Path('C:/Program Files/Java/jdk-21/bin')


@pytest.fixture(scope='module')
def java(tmp_path_factory):
    classes = tmp_path_factory.mktemp('files-jvm')
    source = Path('android/app/src/main/java/com/limelight/control')
    subprocess.run([JDK/'javac.exe', '-encoding', 'UTF-8', '-d', classes,
                    source/'OfficeAuth.java', source/'FileTransfer.java',
                    'tests/java/FileTransferTest.java'], check=True, timeout=30)
    return classes


def test_file_client_keeps_session_bound_phone_paste(java, service, tmp_path):
    receiver, _, _, captures, inputs, _, _ = service
    sock, nonce = active(service)
    with sock:
        subprocess.run([JDK/'java.exe', '-cp', java, 'com.limelight.control.FileTransferTest',
                        tmp_path, str(receiver.port), nonce], check=True, timeout=15)
        [content] = inputs[0].events
        assert content.unicode.decode('utf-16-le') == '手机🖋\r\n\t字\0'
        assert '<strong>手机🖋</strong>' in fragment(content.html)
        assert len(inputs) == len(captures) == 1
        assert '手机' not in (tmp_path / 'office.log').read_text('utf8')
        send_control(sock, dict(type='stop'))


def test_android_files_v2_through_paired_receiver_and_local_grant(java, service, tmp_path, monkeypatch):
    receiver, _, _, captures, inputs, _, _ = service
    volume = tmp_path / 'only-test-volume'
    folder = volume / '工作 区'
    folder.mkdir(parents=True)
    (folder / 'A 📸.txt').write_bytes(b'original')
    for index in range(64):
        (volume / str(index)).touch()
    monkeypatch.setattr(file_transfer, '_device_roots', lambda: {'V': (volume, True)})
    device, = file_grants.paired_devices(receiver)

    def run(scenario):
        subprocess.run([JDK/'java.exe', '-cp', java, 'com.limelight.control.FileTransferTest',
                        tmp_path, str(receiver.port), scenario], check=True, timeout=30)

    file_grants.authorize_device(receiver, device, writable=False)
    run('readOnly')
    file_grants.authorize_device(receiver, device, writable=True)
    run('browse')
    receiver.file_grants.revoke(device.cert)
    run('transferOnly')
    assert not captures and not inputs and not receiver._active and not receiver._collaborators
    assert (folder / 'A 📸.txt').read_bytes() == b'original'
    assert (folder / 'A 📸 (1).txt').stat().st_size == 65539
    assert '工作 区' not in (tmp_path / 'office.log').read_text('utf-8')


@pytest.mark.parametrize('revoke', [False, True])
def test_pc_and_mobile_use_independent_concurrent_grants(java, service, tmp_path, monkeypatch, revoke):
    receiver, _, _, captures, inputs, _, _ = service
    peer = scoped(service, pc_pairing.Access(view=False, files=True))
    phone, pc = sorted(file_grants.paired_devices(receiver), key=lambda item: isinstance(item.cert, bytes))
    for device in (phone, pc):
        file_grants.authorize_device(receiver, device, writable=True)
    volume = tmp_path / 'mock'
    folder = volume / '工作 区'
    folder.mkdir(parents=True)
    (folder / 'same.bin').write_bytes(b'original')
    source = peer.data / 'same.bin'
    source.write_bytes(b'P' * 65540)
    location = pc_client.Location('V', ('工作 区',))
    monkeypatch.setattr(file_transfer, '_device_roots', lambda: {'V': (volume, True)})
    # Synchronize inside the disk workers, after both channels received the payloads.
    commits = threading.Barrier(2, action=lambda: receiver.file_grants.revoke(phone.cert) if revoke else None)
    downloads = threading.Barrier(2)
    commit, open_source = file_transfer._commit_upload, file_transfer._open_download

    def overlap_commit(*args):
        commits.wait(10)
        return commit(*args)

    def overlap_read(*args, **kwargs):
        if kwargs.get('remote'):
            downloads.wait(10)
        return open_source(*args, **kwargs)

    monkeypatch.setattr(file_transfer, '_commit_upload', overlap_commit)
    monkeypatch.setattr(file_transfer, '_open_download', overlap_read)
    with ThreadPoolExecutor(1) as pool:
        android = pool.submit(subprocess.run, [JDK/'java.exe', '-cp', java, 'com.limelight.control.FileTransferTest',
                                               tmp_path, str(receiver.port), 'parallelRevoke' if revoke else 'parallel'],
                              check=True, timeout=30)
        saved = peer.upload(source, lambda *_: None, location=location)
        if not revoke:
            path = peer.download('same.bin', peer.data, lambda *_: None, location=location)
            assert Path(path).read_bytes() == b'original'
        android.result(timeout=35)
    assert not captures and not inputs
    assert (folder / 'same.bin').read_bytes() == b'original'
    assert (folder / saved).read_bytes() == b'P' * 65540
    expected = {b'original', b'P' * 65540}
    if not revoke:
        expected.add(b'M' * 65539)
    assert len(list(folder.iterdir())) == len(expected)
    assert {file.read_bytes() for file in folder.iterdir()} == expected


@pytest.mark.parametrize('scenario', [
    'browse', 'legacy', 'denied', 'noFallback', 'readOnly', 'lateError',
    'unconfirmed', 'invalidReceipt', 'wrongReceipt', 'declinedFinish', 'badPage', 'badName',
    'pcBrowse', 'pcNoFallback', 'pcDenied', 'pcBadPin', 'pcReadOnly', 'pcStorageError',
])
def test_android_file_connections(java, tmp_path, monkeypatch, scenario):
    host_key, host = identity()
    client_key, client = identity()
    for name, cert in [('host', host), ('client', client)]:
        (tmp_path / (name + '.der')).write_bytes(cert.public_bytes(serialization.Encoding.DER))
    (tmp_path / 'client.pk8').write_bytes(client_key.private_bytes(
        serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    pc = scenario.startswith('pc')
    if pc:
        key = Ed25519PrivateKey.generate()
        (tmp_path / 'pc.pk8').write_bytes(key.private_bytes(
            serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        (tmp_path / 'pc.raw').write_bytes(key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw))
    (tmp_path / 'host.pem').write_bytes(host.public_bytes(serialization.Encoding.PEM))
    (tmp_path / 'private.pem').write_bytes(host_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(tmp_path / 'host.pem', tmp_path / 'private.pem')
    volume = tmp_path / 'volume'
    folder = volume / '工作 区'
    folder.mkdir(parents=True)
    (folder / 'A 📸.txt').write_bytes(b'original')
    for index in range(64):
        (volume / str(index)).touch()
    device_root = 'mac_fixture' if pc else 'V'
    monkeypatch.setattr(file_transfer, '_device_roots', lambda: {device_root: (volume, True)})
    codecs, requests, errors, connections = [], [], [], set()
    old = dict(type='error', code=-1, message='Invalid office request')

    async def peer(reader, writer):
        connections.add(asyncio.current_task())

        async def send(message):
            if pc and message['type'] == 'root':
                # A Mac can offer local volumes without selecting a legacy transfer folder.
                if message['id'] == 'transfer':
                    return
                message = dict(message, name='Mac 测试卷')
            raw = b'J' + json.dumps(message, ensure_ascii=False).encode()
            writer.write(struct.pack('!I', len(raw)) + raw)
            await writer.drain()

        async def receive():
            length, = struct.unpack('!I', await reader.readexactly(4))
            assert 2 <= length <= 32769
            raw = await reader.readexactly(length)
            assert raw[:1] == b'J'
            obj = json.loads(raw[1:])
            if obj['type'] not in ('auth', 'pc_auth'):
                requests.append(obj['type'])
            return obj

        try:
            nonce = base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip('=')
            fingerprint = host.fingerprint(hashes.SHA256()).hex()
            if scenario == 'pcBadPin':
                await send(dict(type='hello', host='0'*64, nonce=nonce))
                assert not await reader.read(1)
                return
            await send(dict(type='hello', host=fingerprint, nonce=nonce))
            auth = await receive()
            codec = auth['codec']
            codecs.append(codec)
            if pc:
                assert auth['type'] == 'pc_auth' and codec == 'files-v2'
                assert pc_pairing.verify(auth, fingerprint, nonce) == (tmp_path / 'pc.raw').read_bytes()
                if scenario == 'pcNoFallback':
                    return await send(old)
                if scenario == 'pcDenied':
                    return await send(dict(type='error', code=-2))
                if scenario == 'pcStorageError':
                    await send(dict(type='files', scope='transfer', writable=True))
                    assert (await receive())['type'] == 'list'
                    return await send(dict(type='error', code=-7))
                return await file_transfer.serve(tmp_path, reader, writer, receive, send, lambda: None,
                                                 codec=codec, scope='device', writable=scenario != 'pcReadOnly')
            assert codec in ('files-v1', 'files-v2')
            assert base64.urlsafe_b64decode(auth['cert'] + '==') == client.public_bytes(serialization.Encoding.DER)
            signed = 'LRO1\n' + fingerprint + '\n' + nonce
            if codec == 'files-v2':
                signed += '\nfiles-v2'
            client.public_key().verify(base64.urlsafe_b64decode(auth['signature'] + '=='),
                                       signed.encode(), padding.PKCS1v15(), hashes.SHA256())
            if scenario in ('legacy', 'noFallback') and codec == 'files-v2':
                return await send(old)
            if scenario == 'denied':
                return await send(dict(old, code=-2))
            if scenario in ('lateError', 'unconfirmed', 'invalidReceipt', 'wrongReceipt', 'declinedFinish',
                            'badPage', 'badName'):
                await send(dict(type='files', scope='transfer', writable=True))
                request = await receive()
                assert request['root'] == 'transfer' and request['path'] == []
                if scenario == 'lateError':
                    await send(old)
                elif scenario in ('unconfirmed', 'invalidReceipt', 'wrongReceipt', 'declinedFinish'):
                    await send(dict(type='accept'))
                    assert await reader.readexactly(4) == bytes(4)
                    assert (await receive())['type'] == 'finish'
                    if scenario == 'invalidReceipt':
                        await send(dict(type='saved', name='..'))
                    elif scenario == 'wrongReceipt':
                        await send(dict(type='accept'))
                    elif scenario == 'declinedFinish':
                        await send(dict(type='error', code=-7, message='checksum'))
                elif scenario == 'badName':
                    await send(dict(type='dir', name='..'))
                else:
                    await send(dict(type='end', more=True))
                return
            await file_transfer.serve(tmp_path, reader, writer, receive, send, lambda: None,
                                      codec=codec, scope='device', writable=scenario != 'readOnly')
        except asyncio.IncompleteReadError as error:
            if scenario not in ('readOnly', 'legacy', 'pcReadOnly') or error.partial:
                errors.append(error)
        except Exception as error:
            errors.append(error)
        finally:
            writer.close()
            connections.discard(asyncio.current_task())

    async def run():
        async with await asyncio.start_server(peer, '127.0.0.1', 0, ssl=context) as server:
            port = server.sockets[0].getsockname()[1]
            process = await asyncio.create_subprocess_exec(
                JDK/'java.exe', '-cp', java, 'com.limelight.control.FileTransferTest',
                tmp_path, str(port), scenario)
            try:
                code = await asyncio.wait_for(process.wait(), 30)
            finally:
                if process.returncode is None:
                    process.kill()
                    await process.wait()
            if connections:
                await asyncio.wait_for(asyncio.gather(*connections), 5)
            assert not errors
            assert code == 0

    asyncio.run(run())
    if scenario == 'pcBadPin':
        assert not codecs and not requests
    elif scenario == 'pcBrowse':
        assert codecs == ['files-v2'] * 4
        assert requests == ['roots', 'list', 'upload', 'finish', 'download']
        assert (folder / 'A 📸.txt').read_bytes() == b'original'
    elif scenario == 'browse':
        assert codecs == ['files-v2'] * 5
        assert requests == ['roots', 'list', 'list', 'upload', 'finish', 'download']
        assert (folder / 'A 📸.txt').read_bytes() == b'original'
    elif scenario == 'legacy':
        assert codecs == ['files-v2', 'files-v1', 'files-v1']
        assert requests == ['list']
    else:
        assert codecs == ['files-v2']
        if scenario in ('readOnly', 'denied', 'noFallback', 'pcReadOnly', 'pcDenied', 'pcNoFallback'):
            assert not requests
        if scenario in ('unconfirmed', 'invalidReceipt', 'wrongReceipt', 'declinedFinish'):
            assert requests == ['upload', 'finish']
