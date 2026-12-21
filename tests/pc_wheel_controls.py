"""A-052. Signed wheel replay to private Tk widgets and an optional test page.

No OS input, desktop capture or user profile. CLI accepts only the Apple
handy-scroll-target.html fixture. Browser inputs are CSS deltas. They are
not calibrated to Win32 wheel units or physical presentation times.
"""
import argparse
import ctypes
import json
from pathlib import Path
import tkinter as tk
from tkinter import ttk
from unittest.mock import patch

from tests.host_home_smoke import invisible
from windows.office_collaboration import SharedInputArbiter
from windows.office_input import NativeInput, OfficeInput
from windows.pc_ui import _PeerTable

TRACES = {
    'step': [120], 'fine': [10] * 12, 'return': [10] * 12 + [-10] * 12,
    'short': [10] * 5 + [-10] * 5,
}


class Probe:
    """Bind only the pure record builder. Never construct the system driver."""
    _mouse = staticmethod(NativeInput._mouse)
    wheel = NativeInput.wheel

    def __init__(self):
        self.deltas = []
        self.positions = []

    def _emit(self, records):
        record, = records
        assert record.type == 0 and record.mi.dwFlags == 0x0800
        self.deltas.append(ctypes.c_int32(record.mi.mouseData).value)

    def move_abs(self, x, y):
        self.positions.append((x, y))


def replay(values, positioned):
    probe = Probe()
    token = SharedInputArbiter(OfficeInput(native=probe)).owner('test')
    size = 0
    for delta in values:
        msg = dict(type='wheel', vertical=delta, horizontal=0)
        if positioned:
            msg.update(type='pointer_wheel', x=960, y=540)
        size += len(json.dumps(msg, separators=(',', ':')).encode()) + 5
        token.apply(msg)
    assert probe.positions == ([(960, 540)] * len(values) if positioned else [])
    assert probe.deltas == values
    return probe.deltas, size


def streams():
    for name, values in TRACES.items():
        for sign in (1, -1):
            source = [x * sign for x in values]
            relative, small = replay(source, False)
            located, large = replay(source, True)
            # Feed a widget only once per trace. Both owners produced exactly
            # the same signed data, including every sub-detent and reversal.
            assert relative == located
            yield f'{name}{sign:+}', located, [small, large]


def summary(positions):
    return dict(first=next((n for n, v in enumerate(positions) if v), None),
                extent=max(map(abs, positions)), final=positions[-1])


def quantized(deltas):
    residual = 0
    rows = [0]
    for delta in deltas:
        residual += delta
        whole = int(residual / 120)
        residual -= whole * 120
        rows.append(rows[-1] - whole)
    return summary(rows)


def local():
    with patch.object(tk.Tk, 'readprofile', lambda *_: None):
        root = tk.Tk()
    invisible(root)
    root.deiconify()
    try:
        for name, values, sizes in streams():
            row = dict(trace=name, messages=len(values), framed_bytes=sizes, whole=quantized(values))
            for kind in ('unmodified_tree', 'files', 'text'):
                if kind != 'text':
                    tree = _PeerTable if kind == 'files' else ttk.Treeview
                    view = tree(root, height=10, show='tree')
                    for i in range(500):
                        view.insert('', 'end', text=f'item {i}')
                else:
                    view = tk.Text(root, height=10, width=24, wrap='none')
                    view.insert('end', '\n'.join(f'line {i}' for i in range(500)))
                view.pack()
                root.update()
                view.yview_moveto(.5)
                root.update()
                start = view.yview()[0]
                positions = [0]
                for delta in values:
                    view.event_generate('<MouseWheel>', delta=delta, x=12, y=12)
                    root.update()
                    positions.append(round((view.yview()[0] - start)*500, 3))
                view.destroy()
                row[kind] = summary(positions)
            if root.tk.call('tk', 'windowingsystem') == 'win32':
                assert row['files'] == row['whole'], row
            print(json.dumps(row))
    finally:
        root.destroy()


def browser(path, channel):
    from playwright.sync_api import sync_playwright

    if not path.is_file() or path.name != 'handy-scroll-target.html':
        raise ValueError('Supply the offline Apple reference page')
    with sync_playwright() as pw:
        engine = pw.chromium.launch(headless=True, **({'channel': channel} if channel else {}))
        try:
            context = engine.new_context(offline=True, viewport=dict(width=1280, height=720))
            context.route('**/*', lambda route: route.continue_()
                          if route.request.url == path.as_uri() else route.abort())
            page = context.new_page()
            page.goto(path.as_uri())
            paper = page.locator('#paper')
            page.set_default_timeout(3000)
            paper.hover()
            page.evaluate("""() => {
                window.received = [];
                document.getElementById('paper').addEventListener('wheel',
                    event => received.push(event.deltaY), {passive:true});
            }""")
            for name, values, _ in streams():
                start = page.evaluate('() => { received.length=0; return center() }')
                offsets = [0]
                for i, delta in enumerate(values):
                    page.mouse.wheel(0, -delta)
                    page.wait_for_function('n => received.length === n', arg=i+1)
                    offsets.append(page.evaluate("""start => new Promise(resolve =>
                        requestAnimationFrame(() => requestAnimationFrame(() =>
                            resolve(document.getElementById('paper').scrollTop-start))))""", start))
                actual = page.evaluate('() => received.slice()')
                assert len(actual) == len(values)
                assert all(x*y < 0 for x, y in zip(actual, values))
                print(json.dumps(dict(trace=name, engine=engine.version,
                                      events=len(actual), css_px=summary(offsets))))
            context.close()
        finally:
            engine.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--page', type=Path)
    parser.add_argument('--channel', choices=('msedge', 'chrome'))
    args = parser.parse_args()
    local()
    if args.page:
        browser(args.page.resolve(), args.channel)
