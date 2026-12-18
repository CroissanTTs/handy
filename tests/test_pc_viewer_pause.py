"""Scripted display packets and synthetic inputs. No OS display or physical controls."""
from contextlib import nullcontext
from io import BytesIO

from PIL import Image
import pytest

from windows.office_adaptive import VIDEO_HEADER
from windows.office_delta import HEADER, TileEncoder
from windows.pc_client import Channel, Peer, PeerError
from windows.pc_desktop import Desktop, configuration


CAP = 'display-pause-v1'
PAUSE = dict(type='display_pause', paused=True)
RESUME = dict(type='display_pause', paused=False)
PAUSED = dict(type='display_paused', paused=True)
RESUMED = dict(type='display_paused', paused=False)
STATE = dict(type='state', display=True, width=80, height=80)
PING = dict(type='ping')
PONG = dict(type='pong')
KEY = dict(type='key', code=17, down=True)
DRAG = dict(type='pointer_button', button=1, down=True, x=16, y=38)


def tiles(seq, color='navy'):
    encoder = TileEncoder()
    encoder.sequence = seq - 1
    raw, = encoder.encode(Image.new('RGB', (80, 80), color))
    return raw


def jpeg(seq):
    buffer = BytesIO()
    Image.new('RGB', (80, 80), 'orange').save(buffer, 'JPEG')
    data = buffer.getvalue()
    return VIDEO_HEADER.pack(1, 2, seq, 80, 80, 0, 0, 0, len(data)) + data


def display(tmp_path, script, *, features=('input', CAP), control=True, role='display'):
    """Replace only the TLS endpoint. Desktop owns dispatch, decode and paint ACKs."""
    peer = Peer(tmp_path, 'synthetic.invalid')
    desk = Desktop(peer, ack_on_paint=True, split=False)
    channel = Channel(nullcontext())
    channel.codec = 'adaptive-v3'
    channel.send = lambda config: None
    channel.receive = lambda *_: dict(type='ready', codec=channel.codec, platform='macos',
                                     tile=64, capabilities=list(features))
    channel.duplex = lambda take, *args, **kwargs: script(desk, take)
    peer.connect = lambda *args, **kwargs: channel
    desk.run(dict(configuration('office'), input=control, role=role))
    return desk


def test_channel_recognizes_only_strict_pause_receipts_in_desktop_streams():
    raw = Channel.encode(PAUSED)[4:]
    assert Channel.decode(raw, desktop_stream=True) == (b'J', PAUSED)
    with pytest.raises(PeerError):
        Channel.decode(raw)
    for value in (dict(PAUSED, paused=1), dict(PAUSED, paused='false'), dict(PAUSED, other=1),
                  dict(type='display_paused'), PAUSE):
        with pytest.raises(PeerError):
            Channel.decode(Channel.encode(value)[4:], desktop_stream=True)


@pytest.mark.parametrize('control', [True, False])
def test_release_then_pause_no_hidden_ack_and_resume_only_after_first_paint(tmp_path, control):
    def script(desk, take):
        yield b'J', STATE
        yield b'F', tiles(16)
        first, *_ = desk.frames.get(timeout=2)
        assert desk.presented(first)
        for event in (KEY, DRAG):
            desk.send(event)
        assert take() == [dict(type='ack', sequence=16)] + ([KEY, DRAG] if control else [])
        # A second frame was dequeued by Tk but has not yet been presented.
        yield b'F', tiles(17)
        old, *_ = desk.frames.get(timeout=2)
        desk.send(dict(type='text', text='stale'))
        assert desk.pause_supported
        desk.set_foreground(False)
        desk.set_foreground(False)
        releases = [dict(type='button', button=1, down=False), dict(KEY, down=False)]
        assert take() == (releases if control else []) + [PAUSE]
        assert not desk.presented(old)
        assert desk.preview == (None, None) and desk.frames.empty()
        delayed = tiles(18)
        yield b'F', delayed
        yield b'J', PAUSED
        yield b'J', PING
        assert desk.paused and desk.waiting_for_frame
        assert not desk.presented(18)
        desk.send(KEY)
        assert not desk.send_actions([dict(type='text', text='hidden')])
        assert take() == [PONG] and desk.frames.empty()
        stats = desk.metrics()
        assert stats['pause_inflight_bytes'] == len(delayed) + 5
        assert stats['pause_inflight_frames'] == 1 and stats['decoded_frames'] == 2
        desk.set_foreground(True)
        assert take() == [RESUME]
        yield b'J', RESUMED
        assert not desk.paused and desk.waiting_for_frame
        yield b'V', jpeg(19)
        seq, image, _ = desk.frames.get(timeout=2)
        assert seq == 19 and image.getpixel((0, 0))[0] > 245
        desk.send(KEY)
        assert not take() and not desk.presented(old)
        assert desk.presented(seq) and not desk.waiting_for_frame
        desk.send(KEY)
        assert take() == [dict(type='ack', sequence=19)] + ([KEY] if control else [])

    display(tmp_path, script, control=control)


def test_rapid_switch_retains_only_latest_target_and_accepts_wrapped_multipart_reset(tmp_path):
    def script(desk, take):
        yield b'J', STATE
        yield b'F', tiles(0xffffffff)
        seq = desk.frames.get(timeout=2)[0]
        assert desk.presented(seq)
        take()
        for target in (False, True, False, True):
            desk.set_foreground(target)
        assert take() == [PAUSE]
        yield b'J', PAUSED
        assert take() == [RESUME]
        for target in (False, True, False):
            desk.set_foreground(target)
        assert not take()
        yield b'J', RESUMED
        assert take() == [PAUSE]
        yield b'J', PAUSED
        assert not take()
        desk.set_foreground(True)
        assert take() == [RESUME]
        yield b'J', RESUMED
        yield b'F', HEADER.pack(1, 1, 0, 80, 80, 1, 2, 1, 0, 0)
        yield b'J', PING
        assert take() == [PONG] and desk.waiting_for_frame and desk.frames.empty()
        reset = tiles(0, 'green')
        yield b'F', reset[:1] + bytes([2]) + reset[2:]
        seq, image, _ = desk.frames.get(timeout=2)
        assert seq == 0 and image.getpixel((10, 20)) == (0, 128, 0)
        assert desk.presented(seq)
        assert take() == [dict(type='ack', sequence=0)]

    display(tmp_path, script)


@pytest.mark.parametrize('reason', ['unsolicited', 'wrong', 'integer', 'old', 'early'])
def test_invalid_receipt_never_changes_pause_target(tmp_path, reason):
    def script(desk, take):
        if reason != 'early':
            yield b'J', STATE
        if reason != 'unsolicited':
            desk.set_foreground(False)
        assert take() == ([PAUSE] if reason in ('wrong', 'integer') else [])
        yield b'J', RESUMED if reason == 'wrong' else dict(PAUSED, paused=1) if reason == 'integer' else PAUSED
        pytest.fail('wrong receipt accepted')

    with pytest.raises(PeerError, match='暂停'):
        display(tmp_path, script, features=('input',) if reason == 'old' else ('input', CAP))


@pytest.mark.parametrize('kind,packet', [
    (b'F', HEADER.pack(1, 2, 6, 80, 80, 1, 2, 1, 0, 0)),  # Cursor delta.
    (b'F', HEADER.pack(1, 3, 6, 80, 80, 1, 2, 1, 0, 0)),  # Empty reset.
    (b'H', VIDEO_HEADER.pack(1, 2, 6, 80, 80, 0, 0, 0, 1) + b'?'),
    (b'V', jpeg(5)),  # Previously displayed.
    (b'V', jpeg(7)),  # Gap.
], ids=['cursor', 'empty-reset', 'predicted-avc', 'repeated', 'gap'])
def test_resume_must_start_with_new_independent_complete_picture(tmp_path, kind, packet):
    def script(desk, take):
        yield b'J', STATE
        yield b'F', tiles(5)
        assert desk.presented(desk.frames.get(timeout=2)[0])
        take()
        desk.set_foreground(False)
        assert take() == [PAUSE]
        yield b'J', PAUSED
        desk.set_foreground(True)
        assert take() == [RESUME]
        yield b'J', RESUMED
        yield kind, packet
        assert desk.peer.cancelled.wait(2)
        assert desk.waiting_for_frame and desk.frames.empty()

    with pytest.raises(PeerError, match='恢复'):
        display(tmp_path, script)


@pytest.mark.parametrize('role,features', [('display', ('input',)), ('control', ('input', CAP))])
def test_legacy_and_other_channels_never_send_display_pause(tmp_path, role, features):
    def script(desk, take):
        desk.send(PAUSE)
        assert not take()
        yield b'J', STATE
        assert not desk.pause_supported
        desk.set_foreground(False)
        yield b'F', tiles(1)
        yield b'J', PING
        assert take() == [PONG]
        desk.set_foreground(True)
        yield b'F', tiles(2)
        desk.send(KEY)
        assert desk.waiting_for_frame and desk.legacy_wait and desk.frames.empty() and not take()

    display(tmp_path, script, features=features, role=role)


def test_receipt_during_partial_write_is_unsolicited(tmp_path, monkeypatch):
    from windows import pc_client
    desk = Desktop(Peer(tmp_path, 'synthetic.invalid'))
    desk.pause_supported = True
    desk._display_state(STATE)
    desk.set_foreground(False)

    class PartialRequest:
        def setblocking(self, blocking):
            assert not blocking

        def pending(self):
            return True

        def recv(self, _size):
            return Channel.encode(PAUSED)

        def send(self, data):
            assert data == Channel.encode(PAUSE)
            return 1  # No complete pause could have reached this sender.

    channel = Channel(PartialRequest())
    channel.codec = 'adaptive-v4'
    monkeypatch.setattr(pc_client.select, 'select', lambda read, write, _err, _timeout: (read, write, []))
    stream = channel.duplex(desk._take_commands, desk.peer.cancelled, desktop_stream=True)
    with pytest.raises(PeerError, match='暂停'):
        next(stream)


def test_pause_timeout_is_not_extended_by_pings_or_unsolicited_states(tmp_path, monkeypatch):
    from windows import pc_desktop
    from windows.pc_client import StreamLost
    desk = Desktop(Peer(tmp_path, 'synthetic.invalid'))
    desk.pause_supported = True
    now = [0.]
    monkeypatch.setattr(pc_desktop.time, 'monotonic', lambda: now[0])
    desk.set_foreground(False)
    assert not desk._take_commands()
    desk._display_state(STATE)
    assert desk._take_commands() == [PAUSE]
    now[0] += pc_desktop.STREAM_TIMEOUT + 1
    desk.send(PONG)
    desk._display_state(dict(STATE, width=200))
    with pytest.raises(StreamLost, match='暂停'):
        desk._take_commands()


def test_apple_split_does_not_assume_windows_pause_fence(tmp_path):
    def script(desk, take):
        desk.split_input = True
        yield b'J', STATE
        desk.set_foreground(False)
        assert take() == [PAUSE]
        yield b'J', PAUSED
        desk.set_foreground(True)
        assert take() == [RESUME]
        yield b'J', RESUMED
        yield b'F', tiles(1)
        assert desk.presented(desk.frames.get(timeout=2)[0])
        assert not desk.waiting_for_fence and not desk.waiting_for_frame
        desk.send(KEY)
        assert take() == [dict(type='ack', sequence=1), KEY]

    display(tmp_path, script)


def test_independent_avc_resume_after_abandoned_tile_fragment(tmp_path):
    from windows.office_video import H264Encoder
    encoder = H264Encoder(80, 80)
    try:
        data = encoder.encode(Image.new('RGB', (80, 80), 'red'))
    finally:
        encoder.close()

    def script(desk, take):
        yield b'J', STATE
        yield b'F', tiles(12)
        assert desk.presented(desk.frames.get(timeout=2)[0])
        take()
        desk.set_foreground(False)
        assert take() == [PAUSE]
        yield b'F', HEADER.pack(1, 1, 13, 80, 80, 1, 2, 1, 0, 0)
        yield b'J', PAUSED
        desk.set_foreground(True)
        assert take() == [RESUME]
        yield b'J', RESUMED
        yield b'H', VIDEO_HEADER.pack(1, 3, 14, 80, 80, 0, 0, 0, len(data)) + data
        seq, image, _ = desk.frames.get(timeout=2)
        assert seq == 14 and image.getpixel((5, 4))[0] > 245
        assert desk.waiting_for_frame and desk.presented(seq) and not desk.waiting_for_frame
        assert take() == [dict(type='ack', sequence=14)]

    display(tmp_path, script)


def test_failed_resume_video_cannot_authorize_a_replayed_jpeg(tmp_path):
    from tests.test_pc_remote import wait_for

    def script(desk, take):
        yield b'J', STATE
        yield b'V', jpeg(5)
        assert desk.presented(desk.frames.get(timeout=2)[0])
        take()
        desk.set_foreground(False)
        assert take() == [PAUSE]
        yield b'J', PAUSED
        desk.set_foreground(True)
        assert take() == [RESUME]
        yield b'J', RESUMED
        yield b'H', VIDEO_HEADER.pack(1, 3, 6, 80, 80, 0, 0, 0, 1) + b'?'
        wait_for(lambda: desk.commands.qsize())
        assert take() == [dict(type='video_error')] and desk.waiting_for_frame
        yield b'V', jpeg(5)
        pytest.fail('the pre-pause picture was accepted as a recovery frame')

    with pytest.raises(PeerError, match='恢复'):
        display(tmp_path, script)
