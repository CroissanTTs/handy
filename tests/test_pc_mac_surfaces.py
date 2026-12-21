"""A-043 • macOS state replacements against the Windows desktop and Tk shell.

Generated colors and in-memory input messages only. A real console, credentials,
display recording, or synthetic OS input are neither required nor exercised.
"""
from contextlib import contextmanager, nullcontext
from io import BytesIO
from queue import Queue
from threading import Thread
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PIL import Image

from tests.test_pc_viewer_pause import CAP, DRAG, KEY, PAUSE, PAUSED, RESUME, RESUMED
from tests.test_pc_viewer_tabs import session
from windows.office_adaptive import VIDEO_HEADER
from windows.pc_client import Channel, PeerError
from windows.pc_desktop import LatestInputQueue, ReceiverFeatures


def state(size):
    return dict(type='state', width=size[0], height=size[1], display=True,
                adapted=False, reason='disabled')


def surface(sequence, color, size):
    out = BytesIO()
    Image.new('RGB', size, color).save(out, 'JPEG', quality=95)
    body = out.getvalue()
    return VIDEO_HEADER.pack(1, 3, sequence, *size, 0, 0, 0, len(body)) + body


def fence(desk, number):
    token = f'0C0ADE00-0000-0000-0000-{number:012x}'
    ping = dict(type='ping', fence=token)
    lane = Channel(nullcontext())
    lane.duplex = lambda *args, **kwargs: iter([(b'J', ping)])
    desk._input_stream(lane, Mock(), Mock())
    assert desk._take_commands() == [dict(type='pong', fence=token)]
    assert desk._take_media() == []


@contextmanager
def renderer(desk):
    packets = desk._packets = Queue()
    worker = Thread(target=desk._decode, args=(packets, Mock()), daemon=True)
    worker.start()
    try:
        yield
    finally:
        packets.put(None)
        worker.join(3)
        assert not worker.is_alive()
        if desk.error:
            raise desk.error


def pause(desk, token):
    desk.set_foreground(False)
    assert desk._take_media() == [PAUSE]
    desk._display_paused(PAUSED)
    desk.send(KEY)
    assert not desk._take_commands() and not desk.frames.qsize()
    desk.set_foreground(True)
    assert desk._take_media() == [RESUME]
    # Apple fences its input channel before the resume receipt. A second
    # fence can arrive after replacement ACK. Neither is itself an ACK.
    fence(desk, token)
    desk._display_paused(RESUMED)
    assert desk.waiting_for_frame


def edge(code, down):
    return dict(type='key', code=code, down=down)


def text(value):
    return dict(type='text', text=value)


def split(desk, platform='macos', modern=True):
    caps = ['input', 'input-v1', 'reconfigure'] + ([CAP] if modern else [])
    desk.receiver = ReceiverFeatures(dict(platform=platform, codec='adaptive-v4', capabilities=caps))
    desk.ack_on_paint = desk.split_input = True
    desk.pause_supported = modern
    desk._media_commands = LatestInputQueue(256)


@pytest.mark.parametrize('size', [(80, 80), (128, 64)])
@pytest.mark.parametrize('pause_at', [2, 4])
def test_five_surfaces_keep_one_desktop_and_only_current_input(tmp_path, size, pause_at):
    _, view, _ = session(tmp_path)
    desk = view.desktop
    split(desk)
    with renderer(desk):
        for seq, rgb in enumerate([(230, 0, 0), (0, 230, 0), (230, 230, 0), (230, 0, 230), (0, 0, 230)], 1):
            geometry = size if seq == 5 else (80, 80)
            changed = seq in (2, 4, 5)
            prior = desk.input_generation
            if seq == pause_at:
                pause(desk, 100 + seq)
            if changed:
                desk._display_state(state(geometry))
                assert desk.waiting_for_frame
                revision = desk.input_generation
                desk._display_state(state(geometry))  # Duplicate receipt, no intervening data.
                assert desk.input_generation == revision
                assert not desk.send_actions([text('stale')], generation=prior)
                desk.send(DRAG)
                assert not desk._take_commands()
            else:
                desk.record_status(dict(type='status', width=80, height=80))
                assert desk.input_generation == prior
            desk._queue_picture(b'V', surface(seq, rgb, geometry))
            current, image, _ = desk.frames.get(timeout=3)
            assert current == seq and image.size == geometry
            assert all(abs(a-b) <= 3 for a, b in zip(image.getpixel((4, 4)), rgb))
            if changed:
                desk.send(text('before paint'))
                assert not desk.presented(seq - 1)
                assert not desk._take_commands() and not desk._take_media()
            assert desk.presented(current)
            assert desk._take_media() == [dict(type='ack', sequence=current)]
            if changed:
                fence(desk, seq)
            if seq == 2:
                actions = [DRAG, dict(DRAG, down=False), edge(9, True), edge(9, False), text('sample')]
                for event in actions:
                    desk.send(event)
                assert desk._take_commands() == actions
            if seq in (4, 5):
                value = text('again' if seq == 4 else 'desktop')
                assert desk.send_actions([value], generation=desk.input_generation)
                assert desk._take_commands() == [value]
        assert desk.metrics()['decoded_frames'] == 5 and not desk.peer.cancelled.is_set()


@pytest.mark.parametrize("flush", [False, True], ids=["single-batch", "individual-edges"])
@pytest.mark.parametrize("clicks", [1, 2, 3], ids=["single", "double", "triple"])
def test_mac_click_series_preserves_positioned_pairs_without_extra_events(tmp_path, flush, clicks):
    _, view, _ = session(tmp_path)
    desk = view.desktop
    split(desk)
    with renderer(desk):
        desk._queue_picture(b'V', surface(1, 'green', (80, 80)))
        view.frame = desk.frames.get(timeout=3)
        view._last_presented = view.frame[1]
        assert desk.presented(1)
        desk._take_media()
        point = SimpleNamespace(x=16, y=38)
        actual = []
        for down in (True, False) * clicks:
            view.click(point, 1, down)
            if flush:
                actual.extend(desk._take_commands())
        actual.extend(desk._take_commands())
        assert actual == [DRAG, dict(DRAG, down=False)] * clicks
        assert not view.controls.buttons and not desk._held
        assert not desk._take_media()


def test_same_size_replacement_retires_old_shell_decoder_and_dispatched_input(tmp_path):
    _, view, _ = session(tmp_path)
    desk = view.desktop
    split(desk)
    with renderer(desk):
        desk._queue_picture(b'V', surface(1, 'green', (80, 80)))
        view.frame = desk.frames.get(timeout=3)
        view._last_presented = view.frame[1]
        assert desk.presented(1)
        desk._take_media()
        view.click(SimpleNamespace(x=16, y=38), 1, True)
        view.key(17, 0, True)
        assert desk._take_commands() == [DRAG, KEY]
        view.pending_move, view.win_next = (5, 6), True
        panel = view.actions_panel = Mock()
        desk.send(text('queued'))
        desk._queue_picture(b'V', surface(2, 'orange', (80, 80)))
        assert desk.frames.get(timeout=3)[0] == 2
        old = desk.input_generation
        desk._display_state(state((80, 80)))
        view.wait_for_display()
        assert desk.input_generation != old and not desk.presented(2)
        assert desk._take_commands() == [dict(KEY, down=False), dict(type='button', button=1, down=False)]
        assert not desk.send_actions([text('stale')], generation=old)
        assert not view.controls.keys and not view.controls.buttons
        assert view.pending_move is None and view.paint_ack is None and not view.win_next
        assert view.frame is view.photo is view.rendered is view._last_presented is None
        panel.stop.assert_called_once()
        assert not view.native.enabled and not desk._take_media()
        desk._queue_picture(b'V', surface(3, 'red', (80, 80)))
        assert desk.presented(desk.frames.get(timeout=3)[0])
        assert not desk.send_actions([text('still stale')], generation=old)
        assert not desk._take_commands()


@pytest.mark.parametrize('platform,modern', [('windows', True), ('macos', False)])
def test_other_peers_keep_existing_same_size_semantics(tmp_path, platform, modern):
    _, view, _ = session(tmp_path)
    desk = view.desktop
    split(desk, platform, modern)
    with renderer(desk):
        desk._queue_picture(b'V', surface(1, 'green', (80, 80)))
        assert desk.presented(desk.frames.get(timeout=3)[0])
        old = desk.input_generation
        desk._display_state(state((80, 80)))
        assert desk.input_generation == old and not desk.waiting_for_frame


def test_previous_tiles_cannot_repair_a_same_size_replacement(tmp_path):
    from windows.office_delta import HEADER
    _, view, _ = session(tmp_path)
    desk = view.desktop
    split(desk)
    with pytest.raises(PeerError, match='独立首帧'):
        with renderer(desk):
            desk._queue_picture(b'V', surface(1, 'green', (80, 80)))
            assert desk.presented(desk.frames.get(timeout=3)[0])
            desk._display_state(state((80, 80)))
            desk._queue_picture(b'F', HEADER.pack(1, 2, 2, 80, 80, 0, 0, 0, 0, 0))


def test_previous_sequence_rejected_and_wrap_accepted(tmp_path):
    _, view, _ = session(tmp_path)
    desk = view.desktop
    split(desk)
    with renderer(desk):
        old = surface(0xffffffff, 'green', (80, 80))
        desk._queue_picture(b'V', old)
        assert desk.presented(desk.frames.get(timeout=3)[0])
        desk._display_state(state((80, 80)))
        with pytest.raises(PeerError, match='序号'):
            desk._queue_picture(b'V', old)
        desk._queue_picture(b'V', surface(0, 'red', (80, 80)))
        assert desk.presented(desk.frames.get(timeout=3)[0])


def test_background_between_state_and_next_poll_cannot_save_old_image(tmp_path, monkeypatch):
    _, view, _ = session(tmp_path)
    desk = view.desktop
    split(desk)
    monkeypatch.setattr('windows.pc_recovery.Still.remember', lambda shell: shell._last_presented)
    with renderer(desk):
        desk._queue_picture(b'V', surface(1, 'red', (80, 80)))
        seq, view._last_presented, _ = desk.frames.get(timeout=3)
        assert desk.presented(seq)
        desk._display_state(state((80, 80)))
        view.set_foreground(False)
        assert view._last_presented is view._still is None


def test_viewer_never_opens_an_input_channel_on_replacement(tmp_path):
    from tests.test_pc_viewer_pause import display

    def script(desk, take):
        for seq in (1, 2):
            yield b'J', state((80, 80))
            yield b'V', surface(seq, 'grey', (80, 80))
            assert desk.presented(desk.frames.get(timeout=3)[0])
            assert not desk.split_input and not desk.receiver.supports('input')
            desk.send(DRAG)
            assert not desk.send_actions([text('denied')])
            assert take() == [dict(type='ack', sequence=seq)]

    display(tmp_path, script, control=False)


def replay_mac_covers(folder):
    """Use the same fixed Apple image hashes as the Android loopback probe."""
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from tests.office_input_probe import cover_frames
    from tests.test_pc_viewer_pause import display

    samples = cover_frames(folder)
    assert len(samples) == 9
    for control in (False, True):
        completed = []

        def script(desk, take):
            for seq, (width, height, jpeg) in enumerate(samples, 1):
                last = desk.input_generation
                yield b'J', state((width, height))
                assert desk.waiting_for_frame
                if seq > 1:
                    assert last != desk.input_generation
                    assert not desk.send_actions([text('stale')], generation=last)
                    assert not desk.presented(seq-1)
                desk.send(DRAG)
                assert not take()
                yield b'V', VIDEO_HEADER.pack(1, 3, seq, width, height, 0, 0, 0, len(jpeg)) + jpeg
                current, image, _ = desk.frames.get(timeout=3)
                assert current == seq and image.size == (width, height)
                with Image.open(BytesIO(jpeg)) as reference:
                    assert image.convert('RGB').tobytes() == reference.convert('RGB').tobytes()
                assert desk.presented(seq)
                assert take() == [dict(type='ack', sequence=seq)]
                completed.append(seq)

        with TemporaryDirectory(prefix="handy-mac-covers-") as private:
            display(Path(private), script, control=control)
        assert completed == list(range(1, 10))
        print(f"control={control}, 9 exact decodes/ACKs, 8 replacements, no stale input")


if __name__ == '__main__':
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=replay_mac_covers.__doc__)
    parser.add_argument('--mac-covers', required=True, type=Path)
    replay_mac_covers(parser.parse_args().mac_covers)
