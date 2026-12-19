"""Position local IME windows and send only confirmed text from the focused canvas."""

import ctypes as c

from windows.office_input import validate_input

WM_IME_STARTCOMPOSITION = 0x010D
WM_IME_ENDCOMPOSITION = 0x010E
WM_IME_COMPOSITION = 0x010F
GCS_COMPSTR = 0x0008
GCS_RESULTSTR = 0x0800
WM_IME_NOTIFY = 0x0282
IMN_OPENCANDIDATE = 0x0005
IMN_CHANGECANDIDATE = 0x0003
CFS_POINT = 0x0002
CFS_EXCLUDE = 0x0080
_CHANGE_MASK = [0] * 36 + [255] * 220


def caret_hint(status):
    """Keep only bounded, integer geometry from the optional display metadata."""
    seq, w, h = status.get('sequence'), status.get('width'), status.get('height')
    caret = status.get('caret')
    if (status.get('type') != 'status' or status.get('role', 'display') != 'display'
            or type(seq) is not int or not 0 <= seq <= 0xffffffff
            or type(w) is not int or type(h) is not int or not (0 < w <= 4096 and 0 < h <= 4096)
            or type(caret) is not list or len(caret) != 3 or any(type(i) is not int for i in caret)):
        return None
    x, y, line = caret
    if 0 <= x < w and 0 < line <= 256 and 0 <= y <= h - line:
        return seq, (w, h), (x, y + line // 2), line
    return None


class CaretAnchor:
    """One location in a viewer's source frame. Hover never moves this point."""
    def __init__(self, point, size, *, sequence=None, previous_hint=None):
        self.point, self.size, self.height = point, size, None
        self.sequence, self._seen = sequence, previous_hint
        self.until = 0.
        self._blink = None

    def feedback(self, hint, sequence, size):
        """Require a fresh hint for the same image, after this click and already displayed."""
        if not hint or self._seen == hint or self.sequence is None or self.size != size:
            return False
        seq, source, point, height = hint
        ahead = (seq - self.sequence) & 0xffffffff
        age = (sequence - seq) & 0xffffffff
        if source != size or not 0 < ahead < 0x80000000 or age > 120:
            return False
        self.point, self.height, self.sequence, self._seen = point, height, seq, hint
        self._blink, self.until = None, 0.
        return True

    def edited(self, now):
        self.until, self._blink = now + 3., None

    def observe(self, previous, image, box, now):
        """Follow a blinking insertion bar in an already decoded small tile update."""
        if now >= self.until:
            self.until, self._blink = 0., None
            return False
        if (not box or previous is None or previous is image
                or previous.size != self.size or image.size != self.size):
            return False
        left, top, right, bottom = box
        # Never scan a full frame or a video. Skip scrolling and large updates.
        if (right - left) * (bottom - top) > 128 * 192:
            return False
        from PIL import ImageChops
        diff = ImageChops.difference(previous.crop(box), image.crop(box)).convert('L')
        changed = diff.point(_CHANGE_MASK).getbbox()
        if not changed:
            return False
        x, y, end, base = changed
        w, h = end - x, base - y
        if not (1 <= w <= 4 and max(8, w * 5) <= h <= 72):
            return False
        # A narrow glyph, speckles or two changed dots are not a solid caret.
        if diff.crop(changed).getextrema()[0] < 30:
            return False
        x, y = left + x, top + y + h // 2
        dx, dy = x - self.point[0], y - self.point[1]
        wrapped = dx < 0 and dy >= h
        if abs(dy) > max(48, 2 * h) or (not wrapped and abs(dx) > max(384, 16 * h)):
            return False
        # Require the same bar to toggle both ways. Keep geometry and direction
        # only, never an image, typed characters or the surrounding text.
        bright = sum(image.getpixel((x, y))) > sum(previous.getpixel((x, y)))
        last = self._blink
        self._blink = (x, y, h, bright, now)
        if (not last or last[:3] != (x, y, h) or last[3] == bright
                or not .15 <= now - last[4] <= 1.8):
            return False
        self.point, self.height = (x, y), h
        self._blink, self.until = None, 0.
        return True

    def location(self, rect):
        left, top, w, h = rect
        sx, sy = self.point
        sw, sh = self.size
        x = round(sx * (w - 1) / max(1, sw - 1))
        y = round(sy * (h - 1) / max(1, sh - 1))
        line = min(h, max(12, round(self.height * h / sh)) if self.height else 18)
        return left + min(w - 1, max(0, x)), top + min(h - line, max(0, y - line // 2)), line


class _Point(c.Structure):
    _fields_ = [('x', c.c_int32), ('y', c.c_int32)]


class _Rect(c.Structure):
    _fields_ = [(name, c.c_int32) for name in ('left', 'top', 'right', 'bottom')]


class _CompositionForm(c.Structure):
    _fields_ = [('dwStyle', c.c_uint32), ('ptCurrentPos', _Point), ('rcArea', _Rect)]


class _CandidateForm(c.Structure):
    _fields_ = [('dwIndex', c.c_uint32)] + _CompositionForm._fields_


class ImePlacement:
    """Place the system UI on our own HWNDs. Never retain a context or inspect a composition."""
    def __init__(self, canvas, user=None, imm=None):
        if user is None:
            user = c.WinDLL('user32')
            for fn in (user.ClientToScreen, user.ScreenToClient):
                fn.argtypes, fn.restype = [c.c_void_p, c.POINTER(_Point)], c.c_int
        if imm is None:
            imm = c.WinDLL('imm32')
            imm.ImmGetContext.argtypes, imm.ImmGetContext.restype = [c.c_void_p], c.c_void_p
            imm.ImmReleaseContext.argtypes = [c.c_void_p, c.c_void_p]
            imm.ImmSetCompositionWindow.argtypes = [c.c_void_p, c.POINTER(_CompositionForm)]
            imm.ImmGetCandidateWindow.argtypes = [c.c_void_p, c.c_uint32, c.POINTER(_CandidateForm)]
            imm.ImmSetCandidateWindow.argtypes = [c.c_void_p, c.POINTER(_CandidateForm)]
        self.canvas, self.user, self.imm = canvas, user, imm
        self.anchor = self._owner = None
        self._saved = {}
        self._busy = self._restore_pending = False

    def apply(self, hwnd, mask=1):
        if self.anchor is None or self._busy:
            return
        if self._owner not in (None, hwnd):
            self.restore()
        self._busy = True
        try:
            x, y, height = self.anchor
            point = _Point(x, y)
            if hwnd != self.canvas:
                if not self.user.ClientToScreen(self.canvas, c.byref(point)):
                    return
                if not self.user.ScreenToClient(hwnd, c.byref(point)):
                    return
            context = self.imm.ImmGetContext(hwnd)
            if not context:
                return
            try:
                self._owner = hwnd
                form = _CompositionForm(CFS_POINT, point)
                self.imm.ImmSetCompositionWindow(context, c.byref(form))
                line = _Rect(point.x, point.y, point.x + 1, point.y + height)
                for index in range(4):
                    if self._restore_pending:
                        break
                    if not (mask & (1 << index)):
                        continue
                    if index not in self._saved:
                        old = _CandidateForm(index)
                        if not self.imm.ImmGetCandidateWindow(context, index, c.byref(old)):
                            old = _CandidateForm(index)
                        self._saved[index] = old
                    candidate = _CandidateForm(index, CFS_EXCLUDE, point, line)
                    self.imm.ImmSetCandidateWindow(context, c.byref(candidate))
            finally:
                self.imm.ImmReleaseContext(hwnd, context)
        except OSError:
            # Some IMEs only use the Tk caret. Keep their normal composition path.
            pass
        finally:
            self._busy = False
            if self._restore_pending:
                self.restore()

    def restore(self):
        # IMM can dispatch a nested focus change while setting either form.
        if self._busy:
            self._restore_pending = True
            return
        self._restore_pending = False
        # Tk controls in the same thread may share a default IME context.
        hwnd, saved = self._owner, self._saved
        self._owner, self._saved = None, {}
        if not saved:
            return
        self._busy = True
        try:
            context = self.imm.ImmGetContext(hwnd)
            if context:
                try:
                    for old in saved.values():
                        self.imm.ImmSetCandidateWindow(context, c.byref(old))
                finally:
                    self.imm.ImmReleaseContext(hwnd, context)
        except OSError:
            pass
        finally:
            self._busy = self._restore_pending = False


class CompositionReader:
    """The window already owns the IME context. Never change or retain that context."""
    def __init__(self, api=None):
        if api is None:
            api = c.WinDLL('imm32')
            api.ImmGetContext.argtypes = [c.c_void_p]
            api.ImmGetContext.restype = c.c_void_p
            api.ImmReleaseContext.argtypes = [c.c_void_p, c.c_void_p]
            api.ImmReleaseContext.restype = c.c_int
            api.ImmGetCompositionStringW.argtypes = [c.c_void_p, c.c_uint32, c.c_void_p, c.c_uint32]
            api.ImmGetCompositionStringW.restype = c.c_int32
        self.api = api

    def __call__(self, hwnd):
        context = self.api.ImmGetContext(hwnd)
        if not context:
            raise OSError('输入法上下文不可用')
        try:
            read = self.api.ImmGetCompositionStringW
            length = read(context, GCS_RESULTSTR, None, 0)
            if not 0 <= length <= 32768 or length % 2:
                raise ValueError('输入法结果长度无效')
            if not length:
                return ''
            data = c.create_string_buffer(length)
            if read(context, GCS_RESULTSTR, data, length) != length:
                raise OSError('输入法结果已变化')
            return data.raw.decode('utf-16-le', errors='strict')
        finally:
            self.api.ImmReleaseContext(hwnd, context)


class CanvasComposition:
    """Ignore preedit and stale results. No character or composition history."""
    def __init__(self, read, send, notice):
        self.read, self.send, self.notice = read, send, notice
        self.owner = None
        self.generation = 0
        self.interrupted = False

    def reset(self):
        if self.owner is not None:
            self.interrupted = True
        self.owner = None
        self.generation += 1

    def process(self, hwnd, msg, flags):
        # Leave the actual composition and candidate UI with the normal window proc.
        if msg == WM_IME_STARTCOMPOSITION:
            self.generation += 1
            self.owner, self.interrupted = hwnd, False
        elif msg == WM_IME_ENDCOMPOSITION or (msg == WM_IME_COMPOSITION and not flags):
            if self.owner in (None, hwnd):
                self.owner, self.interrupted = None, False
                self.generation += 1
        elif msg == WM_IME_COMPOSITION:
            if self.interrupted or self.owner not in (None, hwnd):
                return bool(flags & GCS_RESULTSTR)
            if flags & GCS_COMPSTR:
                self.owner = hwnd
            if flags & GCS_RESULTSTR:
                generation = self.generation
                try:
                    text = self.read(hwnd)
                    if text and generation == self.generation:
                        self.send(validate_input(dict(type='text', text=text)))
                except (OSError, ValueError, UnicodeError):
                    if generation == self.generation:
                        self.notice('本次选词未发送，请在画面内重新输入')
                # Consume the result here. Never send a second copy via WM_IME_CHAR or WM_CHAR.
                return True
        return False
