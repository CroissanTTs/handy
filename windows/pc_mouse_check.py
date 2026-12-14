"""Interactive Windows-only mouse check. Offline, local, explicit and never run on startup."""
import ctypes as c
from ctypes.wintypes import POINT, RECT
from contextlib import contextmanager
import os
import sys
import tkinter as tk

from windows.office_input import NativeInput, INPUT


# These are ordinary messages for the test application's own, otherwise inert label.
BUTTON_MESSAGES = {0x201:(1,True), 0x202:(1,False), 0x203:(1,True),
                   0x204:(3,True), 0x205:(3,False), 0x206:(3,True)}
EXPECTED = ((1,True),(1,False),(3,True),(3,False))
LABELS = ('窗口自身', '原位点击', '带坐标点击')
QUIET = '左键点这里开始    ·    自动测试左右键\n松开后，请保持鼠标不动 1 秒'
PHASES = ('待机','准备','检测中','完成','已取消','不可用')


def prepare(position, size, positioned):
    """Construct but do not submit the same native records as the Handy receiver."""
    values = []
    def collect(count, records, item_size):
        if count != 1 or item_size != c.sizeof(INPUT):
            raise ValueError('Unexpected test input shape')
        values.append(INPUT.from_buffer_copy(records[0]))
        return count
    model = NativeInput(send_input=collect, screen_size=lambda:size)
    for button, down in EXPECTED:
        if positioned:
            model.button_at(*position, button, down, lambda:False)
        else:
            model.button(button, down)
    return values


def button_result(received):
    """Keep right button feedback even if the left pair was missing."""
    events = tuple(received)
    if events == EXPECTED:
        return '左键通过     右键通过'
    def describe(button):
        items = [down for code,down in events if code == button]
        return '通过' if items == [True,False] else '不完整' if items else '未收到'
    if len(events) > 4 or (describe(1) == describe(3) == '通过'):
        return '顺序异常或收到重复事件'
    return f'左键{describe(1)}     右键{describe(3)}'


def verdict(rows):
    if rows[0] != (4,4):
        return '窗口检查未通过，未执行后续测试。'
    if any(sent != 4 for sent, _ in rows[1:]):
        return 'Windows 没能接受完整的点击，已停止后续测试。'
    old, new = (hits == 4 for _,hits in rows[1:])
    if old and new:
        return '两种本机点击都已送达。还需检查远程点击时的目标和焦点。'
    if old:
        return '只有原位点击送达。优先排查带坐标点击。'
    if new:
        return '只有带坐标点击送达。优先检查当前控制端的点击类型。'
    return '系统调用已返回，测试窗口没有收到完整点击。'


class LocalSurface:
    """Observe this process's own test widget only. No global event monitor."""
    def __init__(self, widget):
        self.hwnd = widget.winfo_id()
        self.top_widget = widget.winfo_toplevel().winfo_id()
        self.reason = ''
        self.user = u = c.WinDLL('user32', use_last_error=True)
        self.common = common = c.WinDLL('comctl32')
        self.received = []
        self.busy = self.captured = False
        hwnd, uint, size, result = c.c_void_p, c.c_uint, c.c_size_t, c.c_ssize_t
        def bind(name, args, output=c.c_int):
            func = getattr(u,name)
            func.argtypes,func.restype = args,output
        bind('GetWindowThreadProcessId',[hwnd,c.POINTER(c.c_ulong)],uint)
        bind('GetForegroundWindow',[],hwnd)
        bind('GetAncestor',[hwnd,uint],hwnd)
        bind('GetWindowRect',[hwnd,c.POINTER(RECT)])
        bind('GetCursorPos',[c.POINTER(POINT)])
        bind('GetSystemMetrics',[c.c_int])
        bind('GetAsyncKeyState',[c.c_int],c.c_short)
        bind('GetCapture',[],hwnd)
        bind('SetCapture',[hwnd],hwnd)
        bind('ReleaseCapture',[])
        bind('WindowFromPoint',[POINT],hwnd)
        bind('SetThreadDpiAwarenessContext',[hwnd],hwnd)
        args = [hwnd,uint,size,result]
        bind('SendMessageW',args,result)
        callback = c.WINFUNCTYPE(result,*args,size,size)
        common.SetWindowSubclass.argtypes = [hwnd,callback,size,size]
        common.RemoveWindowSubclass.argtypes = [hwnd,callback,size]
        common.DefSubclassProc.argtypes,common.DefSubclassProc.restype = args,result
        process = c.c_ulong()
        thread = u.GetWindowThreadProcessId(self.hwnd, c.byref(process))
        if process.value != os.getpid() or thread != c.WinDLL('kernel32').GetCurrentThreadId():
            raise OSError('Not our test widget')
        if not self.root:
            raise OSError('No containing test window')

        def handle(window, msg, wp, lp, ident, data):
            if self.busy and msg in BUTTON_MESSAGES:
                if len(self.received) < 5:
                    self.received.append(BUTTON_MESSAGES[msg])
                return 0
            if self.busy and msg == 0x7b:  # No context menu during the right-button check.
                return 0
            return common.DefSubclassProc(window,msg,wp,lp)
        self.callback = callback(handle)
        if not common.SetWindowSubclass(self.hwnd,self.callback,1,0):
            raise OSError('No local test widget')

    @property
    def root(self):
        # Tk may only create or replace its outer HWND during layout. Never
        # cache it and never use the foreground window as an identity source.
        owner = self.user.GetAncestor(self.hwnd,2)
        if owner and owner == self.user.GetAncestor(self.top_widget,2):
            return owner
        return None

    def close(self):
        self.finish()
        self.common.RemoveWindowSubclass(self.hwnd,self.callback,1)

    def finish(self):
        if self.captured and self.user.GetCapture() == self.hwnd:
            self.user.ReleaseCapture()
        self.captured = self.busy = False

    def matched(self):
        # Only an exact sequence can return four. Credit an intact right
        # pair even when the first two events did not arrive.
        if tuple(self.received) == EXPECTED:
            return 4
        if len(self.received) >= 4:
            return 0
        return sum(event in self.received for event in EXPECTED)

    def local_check(self):
        # Synchronous, private HWND only. No system input or pointer movement.
        self.busy = True
        try:
            self.received.clear()
            for msg in (0x201,0x202,0x204,0x205):
                self.user.SendMessageW(self.hwnd,msg,0,0)
            return 4, self.matched()
        finally:
            self.finish()

    @contextmanager
    def physical(self):
        old = self.user.SetThreadDpiAwarenessContext(c.c_void_p(-4))
        if not old:
            raise OSError('Unavailable pixel context')
        try:
            yield
        finally:
            self.user.SetThreadDpiAwarenessContext(old)

    def guard(self, captured):
        # No window titles, other program details or input history. Decide only
        # whether the pointer is safely inside the foreground test widget.
        user = self.user
        self.reason = ''
        root = self.root
        if not root:
            self.reason = '测试区所属窗口发生变化。'
            return None
        if user.GetForegroundWindow() != root:
            self.reason = '测试窗口不在最前面。'
            return None
        if user.GetCapture() != (self.hwnd if captured else None):
            self.reason = '鼠标仍被占用，未能独占测试区。'
            return None
        if any(user.GetAsyncKeyState(key) & 0x8000 for key in (1,2,4,5,6,16,17,18,91,92)):
            self.reason = '鼠标按键或键盘修饰键仍处于按下状态。'
            return None
        rect,pt = RECT(),POINT()
        if not user.GetWindowRect(self.hwnd, c.byref(rect)) or not user.GetCursorPos(c.byref(pt)):
            self.reason = '无法确认指针与测试区的位置。'
            return None
        if user.WindowFromPoint(pt) != self.hwnd:
            self.reason = '指针不在测试区内，或测试区被遮挡。'
            return None
        width,height = user.GetSystemMetrics(0),user.GetSystemMetrics(1)
        if not (1 <= width <= 4096 and 1 <= height <= 4096):
            self.reason = '当前主屏尺寸超出此工具的测试范围。'
            return None
        if not (0 <= pt.x < width and 0 <= pt.y < height):
            self.reason = '测试位置不在主屏幕。'
            return None
        if not (rect.left + 30 <= pt.x < rect.right - 30 and rect.top + 26 <= pt.y < rect.bottom - 26):
            self.reason = '指针太靠近测试区边缘。'
            return None
        return (pt.x,pt.y),(width,height)

    def run_phase(self, positioned):
        # This path is reachable only via a deliberate local button release.
        # Bound both downs and ups to one SendInput call. Never retry a failed click.
        self.received.clear()
        with self.physical():
            before = self.guard(False)
            if before is None:
                return None
            records = prepare(*before, positioned)
            native = NativeInput()
            self.busy = True
            self.user.SetCapture(self.hwnd)
            self.captured = self.user.GetCapture() == self.hwnd
            if not self.captured or self.guard(True) != before:
                if not self.reason:
                    self.reason = '鼠标未能锁定在测试区。' if not self.captured else '指针或屏幕位置发生了变化。'
                self.finish()
                return None
            count = native._send(len(records),(INPUT*len(records))(*records),c.sizeof(INPUT))
            if count in (1,3):
                # Only undo the single unmatched press, without attempting a new down.
                native.button(EXPECTED[count-1][0],False)
            return count


class MouseCheck:
    def __init__(self, root):
        self.root = root
        self.active = False
        self.armed = False
        self.timer = None
        self.rows = [(0,0)]*3
        self.results = [None]*3
        root.configure(bg='#0d1928',padx=24,pady=20)
        root.resizable(False,False)
        root.protocol('WM_DELETE_WINDOW',self.close)
        root.bind('<Escape>',lambda e:self.cancel())
        def line(text, size=15, color='#bcd1e3', bold=False):
            label = tk.Label(root,text=text,fg=color,bg='#0d1928',anchor='w',
                             font=('Microsoft YaHei UI',-size,'bold' if bold else 'normal'))
            label.pack(fill='x',pady=3)
            return label
        line('HANDY     /     WINDOWS     ·     本机自检  2',13,'#72dec7',True)
        line('Windows 能收到模拟的左右键吗？',24,'#f0f6fe',True)
        line('你只需点一次。程序会在色块内自动点两轮，每轮各点一次左键和右键。')
        line('无需连接 Mac。请在主屏幕操作，测试期间不要切换窗口。按 Esc 取消。',14,'#f1c773')
        self.pad = tk.Label(root,text=QUIET,font=('Microsoft YaHei UI',-18,'bold'),height=5,
                            width=48,bg='#6ce4c3',fg='#062d2b',cursor='hand2',takefocus=False)
        self.pad.pack(fill='x',pady=(15,13))
        self.pad.bind('<ButtonPress-1>',self.press)
        self.pad.bind('<ButtonRelease-1>',self.request)
        self.detail = line('先检查窗口本身，再比较原地点击和指定坐标点击。',16,'#eff7ff',True)
        self.meters = [line('',15) for _ in LABELS]
        self.note = line('测试仅在本机运行。不会启动共享，关闭窗口即清除结果。',14,'#8bdcca')
        root.update_idletasks()
        self.surface = LocalSurface(self.pad)
        self.show('待机')

    def show(self, state):
        assert state in PHASES
        counts = []
        for widget,label,(sent,hits),result in zip(self.meters,LABELS,self.rows,self.results):
            if result is None:
                result = '等待开始' if state == '待机' else '尚未执行'
                color = '#a0b8cd'
            else:
                color = '#82ebd1' if (sent,hits) == (4,4) else '#ffda86'
            widget.config(text=f'{label}      {result}',fg=color)
            counts.append(f'{sent}/{hits}')
        self.root.title('Handy Mouse Check 2  ·  ' + state + '  ·  ' + '  '.join(counts))

    def press(self,event):
        self.armed = not self.active and event.widget is self.pad
        return 'break'

    def request(self,event):
        if not self.armed or self.active or event.widget is not self.pad:
            return 'break'
        self.armed = False
        if not (30 <= event.x < self.pad.winfo_width()-30 and 26 <= event.y < self.pad.winfo_height()-26):
            self.note.config(text='请点色块中间，离边缘稍远一些。')
            return 'break'
        self.active = True
        self.rows = [(0,0)]*3
        self.results = [None]*3
        self.detail.config(text='准备中，请保持鼠标不动')
        self.pad.config(text='请保持不动…',bg='#ffda86')
        self.note.config(text='只测试这个色块。按 Esc 取消。')
        self.show('准备')
        self.timer = self.root.after(220,self.begin)
        return 'break'

    def begin(self):
        self.timer = None
        if not self.active:
            return
        self.rows[0] = self.surface.local_check()
        self.results[0] = '可以接收左右键消息' if self.rows[0] == (4,4) else '未收到完整消息'
        if self.rows[0] != (4,4):
            self.complete()
            return
        self.detail.config(text='正在核对输入与窗口的响应')
        self.show('检测中')
        self.phase(1)

    def phase(self, index):
        self.timer = None
        if not self.active:
            return
        try:
            sent = self.surface.run_phase(index==2)
            if sent is None:
                self.cancel(self.surface.reason)
                return
            self.rows[index] = (sent,0)
            self.results[index] = '等待窗口响应'
            self.pad.config(text=f'第 {index} 轮    ·    {LABELS[index]}\n正在测试左键和右键')
            self.show('检测中')
            self.timer = self.root.after(260, self.collect,index)
        except (OSError, ValueError, AttributeError, c.ArgumentError):
            self.cancel()
            self.show('不可用')
            self.detail.config(text='系统拒绝或不支持当前检查。请保留原有安全设置。')

    def collect(self,index):
        self.timer = None
        if not self.active:
            return
        self.surface.finish()
        sent = self.rows[index][0]
        self.rows[index] = (sent,self.surface.matched())
        self.results[index] = button_result(self.surface.received)
        if sent != 4:
            self.results[index] = f'系统仅接受 {sent} / 4 个事件'
        self.show('检测中')
        if index == 1 and sent==4:
            self.timer = self.root.after(80,self.phase,2)
        else:
            self.complete()

    def complete(self):
        self.active = self.armed = False
        self.surface.finish()
        self.show('完成')
        self.detail.config(text=verdict(self.rows))
        ok = self.rows == [(4,4)]*3
        self.pad.config(text='本机左右键通过\n可关闭窗口' if ok else '已完成，请查看下方结果',
                        bg='#6ce4c3' if ok else '#ffda86')
        self.note.config(text='结果仅适用于这个测试窗口。点击色块可重测，关闭窗口即清除。')

    def cancel(self,reason='已按 Esc。'):
        self.armed = self.active = False
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        self.surface.finish()
        for index,result in enumerate(self.results):
            if result == '等待窗口响应':
                self.results[index] = '已中止，未核对结果'
        self.pad.config(text=QUIET,bg='#6ce4c3')
        self.detail.config(text='已取消。' + reason)
        self.note.config(text='未执行的项目无法判断是否通过。')
        self.show('已取消')

    def close(self):
        self.cancel()
        self.surface.close()
        self.root.destroy()


def main():
    if sys.argv[1:] not in ([],['--self-test']):
        raise SystemExit(2)
    root = tk.Tk()
    root.withdraw()
    app = MouseCheck(root)
    if sys.argv[1:] == ['--self-test']:
        # Only a synchronous HWND routing test against our own hidden label.
        root.geometry('+60+60')
        root.update_idletasks()
        surface = app.surface
        if (root.winfo_viewable() or app.active or not surface.root or
                surface.root != surface.user.GetAncestor(root.winfo_id(),2) or
                surface.hwnd != app.pad.winfo_id() or surface.local_check() != (4,4)):
            raise RuntimeError('Hidden routing check failed')
        app.close()
        return
    root.update_idletasks()
    left = max(0,(root.winfo_screenwidth()-root.winfo_reqwidth())//2)
    top = max(0,(root.winfo_screenheight()-root.winfo_reqheight())//2)
    root.geometry(f'+{left}+{top}')
    root.deiconify()
    root.mainloop()


if __name__ == '__main__':
    main()
