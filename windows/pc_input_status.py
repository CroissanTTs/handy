"""Session-only input totals for the PC receiver. No coordinates, keys or text."""
from collections import Counter
import threading


GROUPS = ('move', 'button', 'key', 'text', 'wheel')
LABELS = ('移动', '点击', '按键', '文字', '滚动')
KINDS = {**{name: name for name in GROUPS}, 'move_abs':'move', 'pointer_button':'button',
         'pointer_wheel':'wheel'}


class InputTotals:
    def __init__(self):
        self._lock = threading.Lock()
        self._queued, self._sent, self._failed = Counter(), Counter(), Counter()
        self._pad = None
        self._targets, self._hits = Counter(), Counter()

    def pad(self, bounds):
        """Only the geometry of Handy's own visible test area. Never store a pointer sample."""
        with self._lock:
            self._pad = bounds

    def targeted(self, x, y, button, down):
        with self._lock:
            if self._pad is not None and button in (1,3):
                left, top, right, bottom = self._pad
                if left <= x < right and top <= y < bottom:
                    self._targets[button,down] += 1

    def received(self, button, down):
        # Invoked by this widget's real Tk events, including physical clicks.
        if button in (1,3):
            with self._lock:
                self._hits[button,down] += 1

    def pad_snapshot(self):
        with self._lock:
            return tuple((self._targets[b,True], self._targets[b,False],
                          self._hits[b,True], self._hits[b,False]) for b in (1,3))

    def pad_label(self):
        return '       '.join(f'{label}  目标 {td}/{tu}   窗口 {hd}/{hu}'
                              for label,(td,tu,hd,hu) in zip(('左键','右键'),self.pad_snapshot()))

    def _record(self, dest, kind):
        group = KINDS.get(kind)
        if group:
            with self._lock:
                dest[group] += 1

    def queued(self, kind):
        self._record(self._queued, kind)

    def sent(self, kind):
        self._record(self._sent, kind)

    def failed(self, kind):
        self._record(self._failed, kind)

    def snapshot(self):
        with self._lock:
            return tuple((self._queued[name], self._sent[name], self._failed[name]) for name in GROUPS)

    def summary(self):
        rows = self.snapshot()
        return '   '.join(f'{label} {a}/{b}' for label, (a,b,_) in zip(LABELS,rows)) + (
            '   失败 ' + str(sum(item[2] for item in rows)))

    def hint(self):
        rows = self.snapshot()
        if any(item[2] for item in rows):
            return 'Windows 未接受部分操作。请先在普通空白文档中测试。'
        pad = self.pad_snapshot()
        if any(td > hd or tu > hu for td,tu,hd,hu in pad):
            return '已有操作指向测试区，窗口尚未收到完整点击。请保持测试区无遮挡。'
        if any(min(row) > 0 for row in pad):
            return '测试区收到了按下和松开。请再用普通空白文档核对点击与直接输入。'
        if not any(item[0] for item in rows):
            return '尚未收到键鼠操作。Mac 请用「显示与控制」。'
        if not any(item[0] for item in rows[1:]):
            return '已收到移动。请从远端在上方测试区各点一次左键和右键。'
        return '按下与松开分别计数。移动可合并，点击会定位，长文字可分段。'


class ObservedInput:
    """Only count accepted driver calls, without retaining event contents."""
    def __init__(self, target, totals):
        self.target, self.totals = target, totals

    def __getattr__(self, name):
        target = getattr(self.target, name)
        if name != 'button_at':
            return target

        def positioned(x, y, button, down, cancelled):
            self.totals.targeted(x, y, button, down)
            try:
                result = target(x, y, button, down, cancelled)
            except Exception:
                self.totals.failed('button')
                raise
            if result:
                self.totals.sent('button')
            return result
        return positioned

    def apply(self, event):
        kind = event['type']
        try:
            result = self.target.apply(event)
        except Exception:
            self.totals.failed(kind)
            raise
        self.totals.sent(kind)
        return result
