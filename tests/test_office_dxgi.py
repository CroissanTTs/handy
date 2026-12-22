"""No real display, device, cursor, or active session is used here."""
import ctypes

import pytest
from PIL import Image

from windows import office_capture as capture
from windows import office_dxgi as dxgi


class FakeOutput:
    def __init__(self, result, masked=False):
        self.result, self.masked, self.closed = result, masked, 0

    def read(self):
        if isinstance(self.result, Exception):
            raise self.result
        return self.result

    def close(self):
        self.closed += 1


def test_fullscreen_loss_reopens_primary_without_replaying_cached_pixels(monkeypatch):
    old = FakeOutput(Image.new('RGB', (640, 480)))
    new = FakeOutput(Image.new('RGB', (1280, 720)), masked=True)
    outputs = iter([old, new])
    monkeypatch.setattr(capture, '_gdi', lambda: pytest.fail('wrong capture path'))
    events = []
    source = capture._DesktopSource(events.append, lambda: next(outputs))
    assert source.read() is old.result
    old.result = dxgi.CaptureError('acquire', -2005270490)  # DXGI_ERROR_ACCESS_LOST
    assert source.read() is new.result and old.closed == 1
    assert source.read() is new.result
    assert len(events) == 3 and 'restarting' in events[1] and 'masked=1' in events[2]
    source.close()
    source.close()
    assert new.closed == 1


def test_gdi_during_unsupported_mode_then_retry_with_bounded_backoff(monkeypatch):
    now = [0.]
    fallback = Image.new('RGB', (12, 10))
    new = FakeOutput(None)
    calls = []
    def factory():
        calls.append(1)
        if len(calls) < 3:
            raise dxgi.CaptureError('duplicate', 0x887A0004)
        return new
    monkeypatch.setattr(capture, '_gdi', lambda: fallback)
    source = capture._DesktopSource(None, factory, lambda: now[0])
    for now[0] in (0., .05, .4, .5, .9, 1.4):
        assert source.read() is fallback
    assert len(calls) == 2
    now[0] = 1.5
    assert source.read() is fallback and not new.closed
    new.result = Image.new('RGB', (8, 8))
    assert source.read() is new.result and len(calls) == 3
    source.close()


def test_mapped_bgra_padded_rows_copied_before_unmap():
    pixels = (ctypes.c_ubyte * 16)(1,2,3,255,0,0,0,0,4,5,6,255,0,0,0,0)
    mapped = dxgi._Mapped(ctypes.addressof(pixels), 8, 0)
    image = dxgi._pixels(mapped, (1,2))
    pixels[0] = 255
    assert image.tobytes() == bytes([3,2,1,6,5,4])
    mapped.pitch = 3
    with pytest.raises(dxgi.CaptureError):
        dxgi._pixels(mapped, (1,2))


def test_synthetic_mapped_cpu_phases_cover_idle_partial_and_full_motion(monkeypatch):
    from tests.pc_mapped_capture import measure

    monkeypatch.setattr(dxgi, '_call', lambda *args: pytest.fail('must not access a display'))
    rows = {name: (phases, p95) for name, phases, p95 in measure((641, 504), samples=2)}
    assert set(rows) == {'idle', 'duplicate', 'single', 'scroll-mobile', 'scroll-pc', 'repaint'}
    assert rows['idle'][0][0] == 0
    for name, (phases, p95) in rows.items():
        assert len(phases) == 5 and min(phases) >= 0
        assert p95 >= phases[-1]
        if not name.startswith('scroll-'):
            assert phases[3] == 0


def test_static_timeout_skips_readback_and_failed_copy_always_releases_frame(monkeypatch):
    device = object.__new__(dxgi.DesktopDuplication)
    device.duplication = object()
    device.previous = Image.new('RGB', (2,2))
    device.masked = False
    operations = []
    def call(obj, slot, result, signature, *args):
        operations.append(slot)
        if len(operations) == 1:
            return ctypes.c_int32(0x887A0027).value
        if slot == 8:
            args[1]._obj.present = 12
        return 0
    monkeypatch.setattr(dxgi, '_call', call)
    monkeypatch.setattr(dxgi, '_query', lambda obj, iid: None)
    monkeypatch.setattr(device, '_copy', lambda _: (_ for _ in ()).throw(dxgi.CaptureError('map')))
    assert device.read() is device.previous and operations == [8]
    with pytest.raises(dxgi.CaptureError, match='map'):
        device.read()
    assert operations == [8, 8, 14]
