"""Real embedded Windows picker, tabs and file controls. Synthetic loopback hosts only."""
import socket
import time
import tkinter as tk
from unittest.mock import patch

import pytest

from tests.pc_guest_window_smoke import workspace
from tests.test_pc_multi_windows import WIN, MAC, receiver
from tests.test_pc_viewer_pause_tls import Wire
from windows import pc_client, pc_pairing


def buttons(container):
    for child in container.winfo_children():
        if isinstance(child, tk.Button):
            yield child
        else:
            yield from buttons(child)


def run(*, seconds=15.3, capture=None):
    with workspace() as lab:
        home, hub, until = lab.app.home, lab.app.pc_hub, lab.until
        hosts = {address: lab.guards.enter_context(receiver(lab.data/address))
                 for address in (WIN, MAC)}
        monkey = lab.guards.enter_context(pytest.MonkeyPatch.context())
        wires = {address: Wire(service[0], monkey) for address, service in hosts.items()}
        # Wire deliberately blocks the input fence in the transport-only test.
        # Here run a normal host so the viewer can finish resuming after paint.
        for wire in wires.values():
            wire.allow_fence.set()
        create = socket.create_connection

        def target(endpoint, *args, **kwargs):
            address, port = endpoint
            assert port == pc_client.PORT and address in hosts
            return create(('127.0.0.1', hosts[address][0].port), *args, **kwargs)

        lab.guards.enter_context(patch.object(socket, 'create_connection', target))

        def tab(row, text):
            lab.root.update()
            matches = [b for b in buttons(row) if b['text'] == text]
            assert len(matches) == 1, (text, [b['text'] for b in buttons(row)])
            assert matches[0].winfo_ismapped()
            return matches[0]

        def connect(address, control):
            hub.add_address()
            hub.address.set(address)
            lab.root.update()
            hub.start('desktop', control=control)
            peer = hosts[address][0].pc_pairs
            until(lambda: peer.reviews() or hub.job is None)
            review, = peer.reviews()
            assert peer.decide(review['id'], True, access=pc_pairing.Access(control=control, files=True))
            until(lambda: address in hub.viewers)
            viewer = hub.viewers[address]
            until(lambda: viewer.frame and not viewer.desktop.waiting_for_frame)
            assert hub.current_viewer is viewer and viewer.interactive is control and viewer.pause_supported
            assert address not in viewer.window.title()
            home.prefs.update('host:' + viewer.job.peer.fingerprint, label='工作站')
            hub.refresh()
            return viewer

        left = connect(WIN, True)
        tab(left.tab_bar, '设备').invoke()
        until(lambda: left.desktop.paused and not left.window.winfo_ismapped())
        assert not hub.current_viewer and left.frame is None
        a = wires[WIN]
        since, frames, pongs = time.monotonic(), len(a.media), len(a.pongs)
        right = connect(MAC, False)
        assert right.foreground and not left.foreground
        x, y = hub.device_label(WIN), hub.device_label(MAC)
        assert x.startswith('工作站') and y.startswith('工作站') and x != y
        assert x in left.window.title() and y in right.window.title()
        if capture:
            capture(right.window, 'tabs')
        while time.monotonic() < since + seconds:
            lab.root.update()
            time.sleep(.01)
        elapsed = time.monotonic() - since
        assert len(a.media) == frames and not left.job.done.is_set()
        kept = a.pongs[pongs:]
        if seconds >= 15:
            assert set(kept) == {'adaptive-v4', 'input-v1'}
        tab(right.tab_bar, x).invoke()
        until(lambda: left.frame and right.desktop.paused and not left.desktop.waiting_for_frame)
        until(lambda: len(a.fences) == 1)
        assert a.fences == ['input-v1'] and not wires[MAC].fences
        assert hub.current_viewer is left and not right.window.winfo_ismapped()
        assert not hub.job and not hub.retries
        assert a.media[frames][2] == a.media[frames-1][2]+1
        assert all(sum(lane.startswith('adaptive-') for lane in wire.auth) == 1 for wire in wires.values())
        left.open_files()
        until(lambda: left.desktop.paused and home.files.active and home.files.active.page)
        page = home.files
        assert page.address == WIN and page.origin is left and page.active.address == WIN
        assert x in page.choose['text'] and WIN not in page.choose['text']
        assert hub.selected() == MAC
        if capture:
            capture(lab.root, 'files-return')
        page.return_to.invoke()
        until(lambda: left.frame and not left.desktop.waiting_for_frame)
        assert hub.current_viewer is left and page.active is None
        tab(left.tab_bar, '设备').invoke()
        until(lambda: left.desktop.paused)
        home.select_page('files')
        assert page.address is None and page.visible is page.picker
        page.browse_device(WIN)
        assert page.address == WIN and page.active.address == WIN and hub.selected() == MAC
        page.return_to.invoke()
        assert page.address is None and page.active is None
        page.browse_device(MAC)
        until(lambda: page.active and page.active.page)
        assert page.address == MAC and page.active is not hub.transfers[WIN]
        page.return_to.invoke()
        assert page.visible is page.picker and page.active is None
        home.select_page('devices')
        tab(hub.tab_row, x).invoke()
        until(lambda: left.frame and not left.desktop.waiting_for_frame)
        until(lambda: len(a.fences) == 3)
        assert a.fences == ['input-v1'] * 3 and not wires[MAC].fences
        tab(left.tab_bar, y).master.winfo_children()[0].invoke()
        until(lambda: right.closed)
        assert left.current() and left.foreground and hub.current_viewer is left
        assert list(hub.viewers) == [WIN] and not hub.retries
        assert hub.device_label(WIN) == x  # Same-name peer remains in the saved list.
        left.close()
        assert not hub.viewers and not hub.current_viewer
        assert all(not service[0].pc_pairs.reviews() for service in hosts.values())
        print('Tk A-B-A switch, duplicate titles, return and independent close OK',
              'pause_s', round(elapsed, 2), 'idle_media_bytes', 0, 'pongs', len(kept))


if __name__ == '__main__':
    run()
