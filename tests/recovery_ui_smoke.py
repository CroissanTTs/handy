"""Opt-in Windows A-038 layout test. Only our transparent offscreen Tk widgets.

Uses generated pixels, temporary test identities and a fake job. Never starts a
network worker, registers native controls or reads a real desktop or clipboard.
Run python -m tests.recovery_ui_smoke from the source root on Windows.
"""
from contextlib import ExitStack
from pathlib import Path
import socket
import tempfile
import threading
import tkinter as tk
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image, ImageColor

from tests import host_home_smoke as surface
from tests.test_pc_multi_windows import WIN, picker
from tests.test_pc_viewer_pause import CAP, PAUSE, PAUSED, RESUME, RESUMED
from windows import host_ui, pc_pairing, pc_recovery, pc_ui, pc_viewer, visuals
from windows.pc_client import Peer
from windows.pc_desktop import Desktop, ReceiverFeatures, configuration


def fake_job(peer, _=None):
    return SimpleNamespace(peer=peer, note='正在连接', done=threading.Event(), resume=None,
                           retryable=False, error=None)


def inside(screen):
    child, parent = screen.stop, screen.shell
    left = child.winfo_rootx() - parent.winfo_rootx()
    top = child.winfo_rooty() - parent.winfo_rooty()
    assert child.winfo_ismapped() and child.winfo_width() >= 40
    assert 0 <= left and left + child.winfo_width() <= parent.winfo_width()
    assert 0 <= top and top + child.winfo_height() <= parent.winfo_height()


def frame(view, seq, size, color):
    desk = view.desktop
    desk._display_state(dict(display=True, width=size[0], height=size[1]))
    desk._pending[seq] = desk._started, 0
    desk.frames.put_nowait((seq, Image.new('RGB', size, color), (0, 0, False)))
    view.paint()
    view.window.update()
    assert desk._take_commands() == [dict(type='ack', sequence=seq)]


def generated_pixels(window, name, color):
    # render() checks opacity, offscreen coordinates and the process owning
    # the HWND before asking it to print only its own synthetic client area.
    surface.render(window, name)
    with Image.open(surface.OUT / (name + '.png')) as raster:
        rgb = ImageColor.getrgb(color)
        assert any(count > 1500 and value == rgb for count, value in (raster.getcolors(65536) or ())), name


def handoff(hub, root, receiver, color, suffix):
    """Drive the already authenticated callback without starting a transport."""
    attempt = hub.retries[WIN]
    if attempt.timer is not None:
        root.after_cancel(attempt.timer)
        attempt.timer = None
    plan = attempt.plan
    peer = Peer(hub.data, WIN, resume_pin=plan.fingerprint)
    peer.fingerprint, peer.public_id = plan.fingerprint, plan.public_id
    job = attempt.job = fake_job(peer)
    job.resume = plan
    desk = attempt.desktop = Desktop(peer, ack_on_paint=True)
    desk.receiver = receiver
    desk.pause_supported = desk.waiting_for_frame = True
    desk._display_state(dict(display=True, width=960, height=540))
    desk._pending[1] = desk._started, 0
    desk.frames.put_nowait((1, Image.new('RGB', (960, 540), '#4d3955'), (0, 0, False)))
    saved = attempt.screen.still
    hub.poll_retries()
    v = hub.viewers[WIN]
    v.window.deiconify()
    root.update()
    assert not hub.retries and attempt.screen.popup is None and job.recovery_picture is None
    assert v._recovery.still is saved and v._last_presented is None and v.frame is None
    inside(v._recovery)
    generated_pixels(v.window, 'handoff-' + suffix, color)
    event = SimpleNamespace(x=v.canvas.winfo_width() // 2, y=v.canvas.winfo_height() // 2, state=0)
    v.click(event, 1, True)
    assert not desk._take_commands() and not v.engaged and not desk.metrics()['presented_frames']
    v.paint()
    root.update()
    assert v._recovery is v._still is None and v.resume_wait and not desk.waiting_for_frame
    assert desk._take_commands() == [dict(type='ack', sequence=1)]
    generated_pixels(v.window, 'restored-' + suffix, '#4d3955')
    v.click(event, 1, True)
    v.click(event, 1, False)
    assert v.engaged and not v.resume_wait and not desk._take_commands()
    v.close()
    root.update()


def exercise(root, data, platform, suffix):
    hub = picker(data)
    hub.window = root
    hub.device_label = lambda _: '演示设备'
    hub.start('desktop')
    opening = hub._connecting
    root.update()
    inside(opening)
    assert '演示' not in opening.detail['text'] and WIN not in opening.detail['text']
    hub.job.peer.phase, hub.job.note = 'pair', '请在测试端核对演示码 DEMO'
    opening.show(*pc_recovery.opening_text(hub, hub.job))
    root.update()
    assert WIN in opening.detail['text'] and 'DEMO' in opening.detail['text']
    inside(opening)
    opening.stop.invoke()
    root.update()
    assert not hub._connecting and not hub.job and not hub.viewers

    peer = Peer(data, WIN)
    peer.fingerprint = 'a' * 64
    peer.public_id = pc_pairing.public_id(pc_pairing.identity(data))
    pc_pairing.write_map(peer.book, {WIN: peer.fingerprint})
    desk = Desktop(peer, ack_on_paint=True)
    desk.receiver = ReceiverFeatures(dict(platform=platform, capabilities=['input', CAP]))
    desk.pause_supported = True
    job = fake_job(peer)
    hub.open_viewer(desk, job, configuration())
    v = hub.viewers[WIN]
    v.window.geometry('900x580+30000+30000')
    v.window.deiconify()
    root.update()
    v.native.enabled = False
    v.native.shortcut_gate = None
    before, after = '#234868', '#326148'
    frame(v, 1, (960, 540), before)
    v.set_foreground(False)
    v.window.withdraw()
    root.update()
    assert v._still and v.frame is v.photo is None and desk._take_commands() == [PAUSE]
    desk._display_paused(PAUSED)
    v.set_foreground(True)
    v.window.deiconify()
    root.update()
    assert desk._take_commands() == [RESUME]
    desk._display_paused(RESUMED)
    screen = v._recovery
    assert screen.still and '暂不可操作' in screen.detail['text']
    for width, height in [(900, 580), (480, 270), (1024, 680)]:
        v.window.geometry(f'{width}x{height}+30000+30000')
        root.update()
        assert screen.photo is not None
        inside(screen)
        event = SimpleNamespace(x=v.canvas.winfo_width()//2, y=v.canvas.winfo_height()//2, state=0, delta=120)
        v.click(event, 1, True)
        v.click(event, 1, False)
        v.move(event)
        v.wheel(event)
        v.key(65, 0, True)
        v.commit(dict(type='text', text='synthetic'))
        v.chord((17, 86))
        assert not desk._take_commands() and not v.engaged and not v.native.enabled
        assert desk.metrics()['presented_frames'] == 1
    generated_pixels(v.window, 'static-' + suffix, before)
    frame(v, 2, (540, 960), after)
    assert screen.shell is screen.still is screen.photo is v._still is v._recovery is None
    assert desk.metrics()['presented_frames'] == 2 and not desk.waiting_for_frame
    generated_pixels(v.window, 'fresh-' + suffix, after)

    plan = v.reconnect_plan()
    v.close(plan=plan)
    retry = hub.retries[WIN].screen
    retry.popup.deiconify()
    root.update()
    inside(retry)
    assert retry.still and not hub.viewers
    generated_pixels(retry.popup, 'retry-' + suffix, after)
    if platform == 'macos':
        handoff(hub, root, desk.receiver, after, suffix)
    else:
        retry.stop.invoke()
    root.update()
    assert not hub.viewers and not hub.retries and retry.still is retry.photo is retry.popup is None


def run():
    out = surface.ROOT / '.cache/recovery72/render'
    out.mkdir(parents=True, exist_ok=True)
    with ExitStack() as guards:
        for target, key, value in (
                (surface, 'OUT', out), (tk.Tk, 'readprofile', lambda *_: None),
                (tk, 'Toplevel', surface.PrivateDialog), (tk.Misc, 'focus_set', lambda *_: None),
                (tk.Misc, 'focus_get', lambda *_: None),
                (tk.Misc, 'winfo_pointerxy', lambda *_: (0, 0)),
                (socket, 'create_connection', Mock(side_effect=AssertionError('no network'))),
                (pc_ui, 'launch', Mock(side_effect=AssertionError('no worker'))),
                (pc_ui, 'Job', fake_job), (pc_viewer, 'WindowMessages', Mock()),
                (pc_viewer.Viewer, 'poll', lambda *_: None), (pc_recovery, 'under_pressure', lambda: False)):
            guards.enter_context(patch.object(target, key, value))
        for scale, mode in ((1, 'dark'), (1.25, 'light'), (1.5, 'dark')):
            with tempfile.TemporaryDirectory(dir=out) as work:
                root = tk.Tk()
                surface.invisible(root)
                errors = []
                root.report_callback_exception = lambda _t, err, _tb: errors.append(err)
                root.tk.call('tk', 'scaling', scale * 4 / 3)
                try:
                    root.geometry('900x580+30000+30000')
                    root.deiconify()
                    visuals.set_mode(mode)
                    root.handy_theme = host_ui.Theme(root, scale)
                    root.update()
                    for platform in ('macos', 'windows'):
                        exercise(root, Path(work), platform, f'{platform}-{scale}')
                        assert not errors, errors
                finally:
                    root.destroy()
    print('6 synthetic targets x scaling checks passed, 18 paused layouts, '
          '3 handoffs, 3 cancellations, no stale input or ACK')


if __name__ == '__main__':
    run()
