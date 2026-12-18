"""Session-only input totals for the PC receiver. No coordinates, keys or text."""
from collections import Counter
import threading
import time


GROUPS = ('move', 'button', 'key', 'text', 'wheel')
LABELS = ('移动', '点击', '按键', '文字', '滚动')
KINDS = {**{name: name for name in GROUPS}, 'move_abs':'move', 'pointer_button':'button',
         'pointer_wheel':'wheel'}


class InputTotals:
    def __init__(self, clock=time.monotonic, *, button_details=True):
        self.clock = clock
        self._button_details = button_details
        self._timing = self._released_at = self._next_picture = None
        self._pressed_at = {}
        self._lock = threading.Lock()
        self._queued, self._sent, self._failed = Counter(), Counter(), Counter()
        self._pad = None
        self._targets, self._hits = Counter(), Counter()
        self._positioned = self._in_place = 0

    def pad(self, bounds):
        """Only the geometry of Handy's own visible test area. Never store a pointer sample."""
        with self._lock:
            self._pad = bounds

    def targeted(self, x, y, button, down):
        if not self._button_details:
            return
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

    def pad_result(self):
        """Report only what this widget can establish. No application monitoring."""
        def status(td, tu, hd, hu):
            if td > hd or tu > hu:
                return '目标已到，等待响应'
            if hd > hu:
                return '按下'
            if hd and hu:
                return '已收到' if min(td,tu) else '窗口有响应'
            if hu:
                return '只收到松开'
            return '待点击'
        return '       '.join(f'{label}  {status(*row)}'
                              for label,row in zip(('左键','右键'),self.pad_snapshot()))

    def submitted_button(self, *, positioned, button, down, started):
        now = self.clock()
        with self._lock:
            self._sent['button'] += 1
            if not self._button_details:
                return
            if positioned:
                self._positioned += 1
            else:
                self._in_place += 1
            if button not in (1, 3):
                return
            if down:
                self._pressed_at[button] = now
                return
            pressed = self._pressed_at.pop(button, None)
            if pressed is None:
                return
            # Only the latest completed click. Timings are process-local and
            # unrelated to the foreground application, text, keys or coordinates.
            self._timing = (button, self._ms(now-pressed), self._ms(now-started), None)
            self._released_at = now
            self._next_picture = None

    @staticmethod
    def _ms(seconds):
        return min(99999, max(0, round(seconds * 1000)))

    def picture(self, sequence, capture_started):
        # Cursor-only packets and pictures already being captured when the
        # press ended do not qualify. A changed picture need not be a menu.
        with self._lock:
            if self._released_at is not None and self._next_picture is None:
                elapsed = capture_started - self._released_at
                if 0 <= elapsed <= 5:
                    self._next_picture = sequence
                elif elapsed > 5:
                    self._released_at = None

    def acknowledged(self, sequence):
        with self._lock:
            if self._next_picture is None or (sequence - self._next_picture) % (1 << 32) >= 1 << 31:
                return
            elapsed = self.clock() - self._released_at
            if 0 <= elapsed <= 5:
                self._timing = (*self._timing[:3], self._ms(elapsed))
            self._released_at = self._next_picture = None

    def timing(self):
        with self._lock:
            return self._timing

    def timing_label(self):
        sample = self.timing()
        if sample is None:
            return ''
        button, duration, submit, feedback = sample
        name = '右键' if button == 3 else '左键'
        after = '—' if feedback is None else f'{feedback} ms'
        return f'{name}按住 {duration} ms    松开提交 {submit} ms    松开至新画面确认 {after}'

    def button_forms(self):
        with self._lock:
            return self._positioned, self._in_place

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
            return '尚未收到键鼠操作。请在控制端选择「显示与控制」。'
        if not any(item[0] for item in rows[1:]):
            return '已收到移动。请从远端在上方测试区各点一次左键和右键。'
        located,plain = self.button_forms()
        if located and not any(td or tu for td,tu,_,_ in pad):
            return '已收到带坐标点击，位置在测试区外或测试区当时不可见。'
        if plain and not located:
            return '收到的是原位按键，没有附带坐标。可直接在远程画面里点绿色区域。'
        return '点击按按下和松开分别计数。提交成功不能证明目标应用已响应。'


class DesktopInputStatus:
    """One in-memory PC display session. No peer identifier or input payload."""
    def __init__(self, granted, split):
        self.granted, self.split = granted, split
        self.bound = self.closed = False
        self._totals = InputTotals(button_details=False)

    def observe(self, target):
        return ObservedInput(target, self._totals)

    def received(self, kind):
        self._totals.queued(kind)

    def counts(self):
        return tuple(map(sum, zip(*self._totals.snapshot())))

    def summary(self, paused=False):
        title = '上次电脑连接' if self.closed else '当前电脑连接'
        if not self.granted:
            return title + '  ·  本机未授权键鼠。可在「设备与权限」修改后重新连接。'
        if self.split is False:
            return title + '  ·  已授权键鼠，控制端选择仅显示。'
        if self.split and not self.bound:
            return title + '  ·  已授权键鼠，' + ('独立输入通道未连接。' if self.closed else '等待独立输入通道。')
        route = '键鼠随画面传输'
        if self.split:
            route = '曾连接独立输入通道' if self.closed else '独立输入通道已连接'
        received, sent, failed = self.counts()
        if paused and not self.closed:
            hint = '本机正在核对权限，远程输入已暂停。'
        elif failed:
            hint = '部分操作未能提交，请核对目标窗口权限。'
        elif not received:
            hint = '尚未收到键鼠操作。'
        else:
            hint = '操作可能合并或拆分，实际响应请在目标窗口确认。'
        return (f'{title}  ·  已授权键鼠  ·  {route}\n'
                f'收到 {received} 条  ·  系统提交 {sent} 次  ·  失败 {failed} 次    {hint}')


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
            started = self.totals.clock()
            try:
                result = target(x, y, button, down, cancelled)
            except Exception:
                self.totals.failed('button')
                raise
            if result:
                self.totals.submitted_button(positioned=True, button=button, down=down, started=started)
            return result
        return positioned

    def apply(self, event):
        kind = event['type']
        if kind == 'button':
            started = self.totals.clock()
        try:
            result = self.target.apply(event)
        except Exception:
            self.totals.failed(kind)
            raise
        if result is not False:
            if kind == 'button':
                self.totals.submitted_button(positioned=False, button=event['button'],
                                             down=event['down'], started=started)
            else:
                self.totals.sent(kind)
        return result
