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
        if not any(item[0] for item in rows):
            return '尚未收到键鼠操作。Mac 请用「显示与控制」。'
        if not any(item[0] for item in rows[1:]):
            return '已收到移动。请在远程画面点击，再用发送框测试文字。'
        return '按下与松开分别计数。移动可合并，点击会定位，长文字可分段。'


class ObservedInput:
    """Only count accepted driver calls, without retaining event contents."""
    def __init__(self, target, totals):
        self.target, self.totals = target, totals

    def __getattr__(self, name):
        return getattr(self.target, name)

    def apply(self, event):
        kind = event['type']
        try:
            result = self.target.apply(event)
        except Exception:
            self.totals.failed(kind)
            raise
        self.totals.sent(kind)
        return result
