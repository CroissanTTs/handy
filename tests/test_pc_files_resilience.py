"""File transfer edge cases on test-only identities and private temp folders."""
import hashlib
import json
import struct
from unittest.mock import Mock

import pytest

from tests.test_office_server import service
from tests.test_pc_remote import approved
from windows.pc_client import Channel, Peer, PeerError


def test_empty_file_completes_both_progress_callbacks(service):
    peer = approved(service)
    file = peer.data/'测试 café 📄.txt'
    file.touch()
    progress = Mock()
    assert peer.upload(file, progress) == file.name
    progress.assert_called_once_with(file.name, 0, 0)
    progress.reset_mock()
    dest = peer.download(file.name, peer.data, progress)
    assert dest.read_bytes() == b'' and dest.name == '测试 café 📄 (1).txt'
    progress.assert_called_once_with(file.name, 0, 0)


def test_change_during_upload_cannot_commit_a_growing_file(service):
    peer = approved(service)
    file = peer.data/'growing.bin'
    file.write_bytes(b'x'*70000)
    def grow(name, count, total):
        if count == 65536:
            with file.open('ab') as out:
                out.write(b'y')
    with pytest.raises(PeerError, match='文件发生变化'):
        peer.upload(file, grow)
    assert not (service[-1]/'Transfers'/file.name).exists()


def test_untrusted_file_error_shows_only_a_localized_message():
    for reason in ('checksum', 'private-remote-path'):
        wire = b'J' + json.dumps(dict(type='error', code=-7, message=reason)).encode()
        with pytest.raises(PeerError) as error:
            Channel.decode(wire)
        assert reason not in str(error.value)
        assert ('校验' in str(error.value)) == (reason == 'checksum')


def test_download_requires_an_integer_final_size_and_discards_temp(tmp_path):
    peer = Peer(tmp_path, 'example.invalid')
    channel = Mock()
    channel.receive.side_effect = [dict(type='download', size=1),
                                   dict(type='finish', size=True, sha256=hashlib.sha256(b'x').hexdigest())]
    channel.exact.side_effect = [struct.pack('!I', 1), b'x', bytes(4)]
    with pytest.raises(PeerError, match='文件校验'):
        peer.read_file(channel, 'test.bin', tmp_path, Mock())
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('more', [True, 1, None])
def test_malformed_page_cannot_loop_forever(tmp_path, more):
    from unittest.mock import MagicMock
    peer = Peer(tmp_path, 'example.invalid')
    channel = MagicMock()
    peer.connect = Mock(return_value=channel)
    channel.receive.return_value = dict(type='end', more=more)
    with pytest.raises(PeerError, match='列表不完整'):
        peer.listing()
