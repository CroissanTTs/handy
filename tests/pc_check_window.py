"""HandyCheck. An idle-by-default, one-peer synthetic receiver for Mac clients."""
import asyncio
from collections import Counter
import ipaddress
import json
import math
from pathlib import Path
import sys
import tempfile
import time
import tkinter as tk

from tests.pc_check_firewall import SCRIPT, TemporaryRule, locked_script
from tests.pc_synthetic_host import Pattern, SyntheticReceiver


DURATION = 420
RANGE = ipaddress.IPv4Network('100.64.0.0/10')
BG, PANEL, INSET = '#0c1728', '#16263b', '#20364e'
LIGHT, MUTED, TEAL, AMBER = '#edf4fe', '#abc0d8', '#71e3c5', '#ffc575'
clock = time.perf_counter
WINDOW_NAME = 'Handy  /  Mac 连接测试'


def diagnostic_title(counts, *, active, pending=False):
    """Allow local observation without a screenshot, credentials or a log file."""
    state = '等待核对' if active and pending else ('测试中' if active else '已结束')
    parts = [WINDOW_NAME, state]
    for label, key in (('TCP', 'connections'), ('TLS', 'hello'), ('请求', 'requests'),
                       ('配对', 'paired'), ('帧', 'ack'), ('接收异常', 'accept_errors'),
                       ('来源不符', 'filtered'), ('ClientHello', 'client_hello'),
                       ('延长', 'tls_extended'), ('hello 已写', 'hello_written')):
        value = counts.get(key, 0)
        parts.append(f'{label} {value if type(value) is int and value >= 0 else 0}')
    return '  ·  '.join(parts)


def endpoints(bind, peer):
    if type(bind) is not str or type(peer) is not str:
        raise ValueError('请输入 Windows 和 Mac 各自的 Tailscale IPv4 地址。')
    try:
        ips = tuple(ipaddress.IPv4Address(item.strip()) for item in (bind, peer))
    except ValueError:
        raise ValueError('地址栏只填 IPv4，不要加端口、斜杠或网址前缀。') from None
    if not all(ip in RANGE for ip in ips) or ips[0] == ips[1]:
        raise ValueError('请填写两个不同的 Tailscale IPv4 地址，分别对应本机与 Mac。')
    return tuple(map(str, ips))


def defaults(folder):
    try:
        with (folder/'targets.json').open('rb') as stream:
            raw = stream.read(1025)
        if len(raw) <= 1024:
            values = json.loads(raw.decode('utf-8-sig'))
            if isinstance(values, dict) and set(values) == {'bind', 'peer'}:
                return endpoints(values['bind'], values['peer'])
    except (OSError, ValueError, RecursionError):
        pass
    return '', ''


def diagnose(counts, stage='', pending=False, *, active=False, rule_requested=False, rule=None):
    """No user-controlled error strings, input data, addresses or identifiers."""
    if pending:
        return '等待本机批准', '请核对两端安全码，逐组一致才允许。关闭窗口将停止测试。'
    if counts['ack']:
        return '画面已确认', '在 Mac 上移动指针或点击色块，查看测试图中的计数变化。'
    if counts['ready']:
        return '等待首帧确认', '已进入显示会话。请查看 Mac 的解码、显示或确认阶段提示。'
    if counts['paired']:
        return '已允许，等待显示会话', '若 Mac 提示继续，请确认进入「显示与控制」，保持原始分辨率。'
    if counts['denied']:
        return '配对未完成', '请求已拒绝或过期，请从 Mac 重新发起并核对两端安全码。'
    if counts['requests']:
        return '已收到身份请求', ('未完成认证，请检查是否使用临时测试身份。请勿替换正式绑定。'
                              if stage else '等待认证和配对。请留意本窗口的安全码。')
    if counts['hello_written']:
        return '加密握手成功，已写出 hello', '请在 Mac 确认「hello 核对通过」后，再发起临时配对。'
    if counts['hello']:
        return '加密握手成功，尚未确认写出 hello', '请核对 Mac 上的 hello 阶段。此时还没有发起配对。'
    if counts['client_hello']:
        return '已收到 ClientHello，未完成 TLS', '本次握手最多等 10 秒。若仍未完成，请核对 Mac 上的证书阶段。'
    if counts['connections']:
        return '收到 TCP，未完成 TLS', '普通 TCP 对照会停在这里。第二次对照完成后再查看 TLS 计数。'
    if counts['filtered']:
        return '已拒绝其他来源', '请核对右侧是否为 Mac 的 Tailscale 地址。仍然只接受指定的 Mac。'
    if counts['accept_errors']:
        return '接收时出现异常', '尚未确认连接来源。接收端会继续等待，无需重新启动。'
    if not active:
        return '尚未收到 TCP', '当前未监听。'
    if rule_requested:
        if rule is None:
            return '正在监听 · 临时放行未确认', '请查看上方的放行提示。仅凭零次到达无法判断证书是否有问题。'
        if not getattr(rule, 'enforced', False):
            return '正在监听 · 核实临时放行中', '请在 Windows 核对管理员提示，等放行确认后再从 Mac 连接。'
    title = '临时放行已确认' if rule_requested else '正在监听'
    return title + ' · 尚未收到 TCP', '点「开始两次对照」。若未收到证书且使用代理，网络允许时可试「为此地址优先直连」。'


def failure_text(error):
    code = getattr(error, 'winerror', None) or getattr(error, 'errno', None)
    if code in (10048, 10013, 98, 48):
        return '无法使用 47993，可能已被占用。请勿与正式版接收服务同时运行。'
    if code in (10049, 99, 49):
        return '本机没有此地址，请核对 Windows 的 Tailscale 地址和在线状态。'
    return '无法启动测试，请检查本机地址、临时目录权限及程序文件。'


def connection_metrics(counts):
    return (f"身份请求 {counts.get('requests', 0)}   ·   接收异常 {counts.get('accept_errors', 0)}"
            f"   ·   来源不符 {counts.get('filtered', 0)}")


def metrics(summary):
    f, events = summary['frames'], summary['events']
    if not f.get('ack'):
        return connection_metrics(f)
    return (f"{f['ack']} 帧   ·   {summary['ack_fps']} 帧/秒   ·   确认中位 {summary['median_ack_ms']} ms"
            f"   ·   最大间隔 {summary['max_gap_ms']} ms   ·   模拟输入 {sum(events.values())} 次")


class CheckWindow:
    def __init__(self, root, initial=('', '')):
        self.root, self.server, self.folder, self.rule = root, None, None, None
        self.deadline = self.close_at = None
        self.last_caption = None
        self.next_caption = 0
        self.pending = None
        self.opt_in = tk.BooleanVar(root, value=False)
        self.rule_requested = False
        self.addresses = [tk.StringVar(root, value=value) for value in initial]
        root.title(WINDOW_NAME + '  ·  待机')
        root.configure(bg=BG)
        root.protocol('WM_DELETE_WINDOW', self.close)
        root.resizable(False, False)
        self.build()
        self.set_active(False)
        self.root.after(200, self.tick)

    def build(self):
        root = self.root
        scale = max(.8, min(1.65, root.winfo_fpixels('1i') / 96,
                            root.winfo_screenheight()/730, root.winfo_screenwidth()/800))

        def px(n):
            return round(n * scale)

        def font(n, bold=False):
            return ('Microsoft YaHei UI', -px(n), 'bold' if bold else 'normal')

        def box(parent, color=BG, **kw):
            return tk.Frame(parent, bg=color, bd=0, **kw)

        def label(parent, text, size=14, color=LIGHT, bold=False, **kw):
            return tk.Label(parent, text=text, font=font(size, bold), fg=color, bg=parent['bg'],
                            anchor='w', padx=0, pady=0, **kw)

        def button(parent, text, command, primary=False):
            return tk.Button(parent, text=text, font=font(14, True), command=command,
                             bg=TEAL if primary else INSET, fg=BG if primary else LIGHT,
                             activebackground='#a0f5df', activeforeground=BG,
                             disabledforeground='#5b7488', cursor='hand2', bd=0, relief='flat',
                             padx=px(18), pady=px(8), highlightthickness=0)

        main = box(root)
        main.pack(padx=px(26), pady=px(20))
        bar = box(main, width=px(676), height=px(38))
        bar.pack(fill='x')
        bar.pack_propagate(False)
        label(bar, 'Handy', 24, TEAL, True).pack(side='left')
        label(bar, ' /  Mac 连接测试  r4', 21, LIGHT, True).pack(side='left')
        self.timer = label(bar, '未启动', 15, MUTED, True)
        self.timer.pack(side='right')
        label(main, '只发送测试图，键鼠只作用于色块。不会共享桌面、文件或剪贴板。', 14, MUTED).pack(
            anchor='w', pady=(px(2), px(15)))
        addr = box(main, PANEL)
        addr.pack(fill='x')
        self.edits = []
        for i, title in enumerate(('Windows 本机地址  ·  在 Mac 上填这个', '允许连接的 Mac 地址')):
            field = box(addr, PANEL)
            field.pack(side='left', fill='x', expand=True, padx=px(15), pady=px(12))
            label(field, title, 13, MUTED).pack(anchor='w', pady=(0, px(5)))
            entry = tk.Entry(field, width=16, textvariable=self.addresses[i], bg=INSET, fg=LIGHT,
                             disabledbackground=INSET, disabledforeground=TEAL, insertbackground=LIGHT,
                             font=('Consolas', -px(19)), relief='flat', bd=px(6))
            entry.pack(fill='x')
            self.edits.append(entry)
        label(main, '两边均填 Tailscale IPv4，不加端口。监听就绪后，在 Mac 选择「对照 TCP 和 TLS」。',
              13, MUTED).pack(anchor='w', pady=(px(7), px(10)))
        actions = box(main)
        actions.pack(fill='x')
        self.start_btn = button(actions, '开始测试  ·  7 分钟', self.start, True)
        self.start_btn.pack(side='left')
        self.stop_btn = button(actions, '停止', self.stop)
        self.stop_btn.pack(side='left', padx=px(10))
        self.check = tk.Checkbutton(actions, text='仅本次放行指定 Mac（需管理员确认）',
                                    font=font(13), variable=self.opt_in, bg=BG, fg=LIGHT,
                                    disabledforeground=MUTED, selectcolor=INSET, activebackground=BG,
                                    activeforeground=TEAL, highlightthickness=0, bd=0)
        self.check.pack(side='right')
        self.rule_info = label(main, '默认不更改防火墙。仅使用 TCP 47993，请勿与正式版接收服务同时运行。', 13, MUTED)
        self.rule_info.pack(anchor='w', pady=(px(7), px(14)))
        strip = box(main)
        strip.pack(fill='x')
        self.cards = []
        for i, title in enumerate(('TCP 到达', 'TLS 成功', '配对批准', '画面确认')):
            strip.columnconfigure(i, weight=1, uniform='cards')
            card = box(strip, PANEL)
            card.grid(row=0, column=i, sticky='ew', padx=(px(8) if i else 0, 0))
            label(card, f'0{i+1}   {title}', 13, MUTED, True).pack(anchor='w', padx=px(13), pady=(px(10), 0))
            value = label(card, '—', 22, MUTED, True)
            value.pack(anchor='w', padx=px(13), pady=(px(1), px(9)))
            self.cards.append(value)
        detail = box(main, PANEL)
        detail.pack(fill='x', pady=(px(10), 0))
        self.head = label(detail, '尚未监听', 18, LIGHT, True)
        self.head.pack(anchor='w', padx=px(15), pady=(px(12), px(3)))
        self.hint = label(detail, '核对两台设备的地址，点击「开始测试」。本次使用临时身份，保留正式绑定。', 14, MUTED)
        self.hint.pack(anchor='w', padx=px(15))
        self.handshake = label(detail, '握手进度会显示在这里', 13, MUTED)
        self.handshake.pack(anchor='w', padx=px(15), pady=(px(7), 0))
        review = box(detail, PANEL)
        review.pack(fill='x', padx=px(15), pady=px(12))
        self.code = label(review, '安全码待核对', 18, MUTED, True)
        self.code.pack(side='left')
        self.yes = button(review, '核对一致，允许', lambda: self.decide(True), True)
        self.yes.pack(side='right')
        self.no = button(review, '拒绝', lambda: self.decide(False))
        self.no.pack(side='right', padx=px(10))
        self.show_review(None)
        self.stats = label(main, '停止或断开后，结果保留在此窗口。', 13, MUTED)
        self.stats.pack(anchor='w', pady=(px(11), 0))

    def update_caption(self, counts, active, pending):
        # Update changes to pairing/connection immediately. Avoid repainting the
        # Windows taskbar for every frame while a display session is running.
        signature = (active, pending, counts['connections'], counts['hello'],
                     counts['requests'], counts['paired'], bool(counts['ack']),
                     counts['accept_errors'], counts['filtered'], counts['client_hello'],
                     counts['tls_extended'], counts['hello_written'])
        now = clock()
        if self.last_caption == signature and now < self.next_caption:
            return
        title = diagnostic_title(counts, active=active, pending=pending)
        if title != self.root.title():
            self.root.title(title)
        self.last_caption = signature
        self.next_caption = now + 1

    def set_active(self, active):
        idle = not active and self.rule is None and self.close_at is None
        for widget in (self.start_btn, self.check, *self.edits):
            widget.configure(state='normal' if idle else 'disabled')
        self.start_btn.configure(bg=TEAL if idle else INSET)
        self.stop_btn.configure(state='normal' if active else 'disabled')

    def show_review(self, row):
        current = row['id'] if row else None
        if current != self.pending:
            self.pending = current
            self.review_after = clock() + .8
        enabled = row and clock() >= self.review_after
        self.yes.configure(state='normal' if enabled else 'disabled', bg=TEAL if enabled else INSET)
        self.no.configure(state='normal' if row else 'disabled')
        self.code.configure(text=row['check'] if row else '安全码待核对', fg=TEAL if row else MUTED)

    def decide(self, allow):
        if not self.server or not self.pending or clock() >= self.deadline:
            return
        if allow and clock() < self.review_after:
            return
        try:
            self.server.pc_pairs.decide(self.pending, allow, False)
        except OSError:
            self.stop('无法保存临时授权')
        self.show_review(None)

    def start(self):
        if self.server or self.rule or self.close_at is not None:
            return
        try:
            bind, peer = endpoints(*(address.get() for address in self.addresses))
        except ValueError as error:
            self.head.configure(text='请检查地址', fg=AMBER)
            self.hint.configure(text=str(error))
            return
        for var, value in zip(self.addresses, (bind, peer)):
            var.set(value)
        self.rule_requested = self.opt_in.get()
        self.opt_in.set(False)
        self.set_active(True)
        self.timer.configure(text='正在准备', fg=MUTED)
        self.rule_info.configure(text='正在准备监听…', fg=MUTED)
        self.stats.configure(text='等待连接')
        self.render(Counter(), '', False, active=False)
        self.root.title(WINDOW_NAME + '  ·  正在准备')
        try:
            self.folder = tempfile.TemporaryDirectory(prefix='handy-check-')
            self.server = SyntheticReceiver(self.folder.name, bind, peer)
            self.server.start()
        except Exception as error:
            self.stop('未能启动')
            self.root.title(WINDOW_NAME + '  ·  未能启动')
            self.rule_info.configure(text='本次未请求临时放行。', fg=MUTED)
            self.head.configure(text='未能启动', fg=AMBER)
            self.hint.configure(text=failure_text(error))
            return
        self.deadline = clock() + DURATION
        self.timer.configure(text='07:00', fg=TEAL)
        if self.rule_requested:
            self.rule_info.configure(text='等待管理员确认或核实临时规则…', fg=MUTED)
            try:
                self.rule = TemporaryRule(bind, peer)
            except (OSError, ValueError, AttributeError):
                self.rule_info.configure(text='未能请求临时放行。请检查工具完整性或停止测试。', fg=AMBER)
        else:
            self.rule_info.configure(text='本次未请求临时放行。', fg=MUTED)
        self.render(self.server.tally.copy(), '', False)

    def render(self, counts, stage, pending, *, active=True):
        self.update_caption(counts, active, pending)
        for widget, kind in zip(self.cards, ('connections', 'hello', 'paired', 'ack')):
            value = counts[kind]
            widget.configure(text=str(value), fg=TEAL if value else MUTED)
        title, hint = diagnose(counts, stage, pending, active=active,
                               rule_requested=self.rule_requested, rule=self.rule)
        self.head.configure(text=title, fg=TEAL if counts['ack'] else AMBER)
        self.hint.configure(text=hint)
        self.handshake.configure(
            text=f"收到 ClientHello {counts['client_hello']}   ·   等待超过 5 秒 {counts['tls_extended']}"
                 f"   ·   已写出 hello {counts['hello_written']}")

    def stop(self, reason='已停止'):
        self.show_review(None)
        if self.server:
            server, self.server = self.server, None
            server.stop()
            self.render(server.tally, server.last_stage, False, active=False)
            title, _ = diagnose(server.tally, server.last_stage)
            self.head.configure(text=reason + '  ·  ' + title)
            self.hint.configure(text='监听已结束。再次开始将创建新身份，请保留 Mac 上的正式绑定。')
            self.stats.configure(text=metrics(server.summary()))
        if self.folder:
            try:
                self.folder.cleanup()
                self.folder = None
            except OSError:
                self.stats.configure(text='临时目录清理失败，请关闭窗口后检查系统临时目录中的 handy-check- 文件夹。', fg=AMBER)
        self.timer.configure(text=reason, fg=MUTED)
        self.set_active(False)

    def close(self):
        if self.close_at is not None:
            return
        self.close_at = clock() + 10
        self.stop()
        if not self.rule:
            self.root.destroy()

    def tick(self):
        now = clock()
        if self.server:
            if now >= self.deadline:
                self.stop('时间到')
            elif self.server.done_at is not None:
                self.stop('已断开')
        if self.rule:
            done, text = self.rule.poll(self.server is not None)
            self.rule_info.configure(text=text, fg=AMBER if done and (self.server or '核查' in text) else MUTED)
            if done:
                self.rule = None
                self.set_active(self.server is not None)
        server = self.server
        if server:
            remaining = math.ceil(self.deadline - now)
            self.timer.configure(text=f'{remaining//60:02d}:{remaining%60:02d}')
            rows = server.pc_pairs.reviews()
            self.show_review(rows[0] if rows else None)
            counts = server.tally.copy()
            self.render(counts, server.last_stage, bool(rows))
            if server.first is not None:
                ms = max(0, round(1000*(server.first-server.active_at)))
                self.stats.configure(text=f'配置到首帧确认 {ms} ms   ·   已确认 {counts["ack"]} 帧   ·   断开后保留结果')
            else:
                prefix = ''
                if server.last_arrival:
                    age = max(0, int(now-server.last_arrival))
                    prefix = f'最近 TCP 到达在 {age} 秒前   ·   '
                self.stats.configure(text=prefix + connection_metrics(counts))
        if self.close_at is not None and (not self.rule or now >= self.close_at):
            self.root.destroy()
            return
        self.root.after(200, self.tick)


def self_test(window):
    """Local, no listener, no network or UAC. Check the actual frozen imports."""
    root = window.root
    root.update_idletasks()
    if window.server or window.rule or window.opt_in.get() or str(window.yes['state']) != 'disabled':
        raise RuntimeError('Not idle')
    if getattr(sys, 'frozen', False):
        with locked_script(Path(sys._MEIPASS)/SCRIPT):
            pass
    window.render(Counter(accept_errors=1, filtered=2), '', False)
    if '接收异常 1' not in root.title() or '来源不符 2' not in root.title():
        raise RuntimeError('Missing pre-TLS counts')
    window.render(Counter(connections=1), 'tls', False)
    if '未完成 TLS' not in window.head['text']:
        raise RuntimeError('TCP-only indication missing')
    window.render(Counter(connections=2, client_hello=1, tls_extended=1), 'tls', False)
    if 'ClientHello 1' not in root.title() or '超过 5 秒 1' not in window.handshake['text']:
        raise RuntimeError('Missing handshake progress')
    window.render(Counter(connections=2, client_hello=1, hello=1, hello_written=1), 'auth', False)
    if 'hello 已写 1' not in root.title() or '已写出 hello 1' not in window.handshake['text']:
        raise RuntimeError('Missing hello write')
    window.render(Counter(connections=2, hello=2, paired=1, ready=1, ack=12), '', False)
    if window.cards[3]['text'] != '12' or '帧 12' not in root.title():
        raise RuntimeError('Missing video count')
    image, _ = asyncio.run(Pattern().read())
    if image.size != (1920, 1080) or image.getpixel((300, 600)) != (31, 155, 141):
        raise RuntimeError('Missing test pattern')
    from windows.office_video import H264Encoder
    encoder = H264Encoder(*image.size)
    try:
        if not encoder.encode(image):
            raise RuntimeError('No video output')
    finally:
        encoder.close()
    return {'idle': True, 'pattern': list(image.size), 'h264': True, 'tcp_only': True,
            'width': root.winfo_reqwidth(), 'height': root.winfo_reqheight()}


def main():
    checking = sys.argv[1:] == ['--self-test']
    if sys.argv[1:] and not checking:
        raise SystemExit(2)
    root = tk.Tk()
    root.withdraw()
    frozen = getattr(sys, 'frozen', False)
    initial = defaults(Path(sys.executable).parent) if frozen and not checking else ('', '')
    window = CheckWindow(root, initial)
    if checking:
        try:
            result = self_test(window)
            if sys.stdout:
                print(json.dumps(result), flush=True)
        except Exception:
            if sys.stderr:
                raise
            raise SystemExit(1) from None
        finally:
            root.destroy()
        return
    root.update_idletasks()
    root.deiconify()
    try:
        root.mainloop()
    finally:
        if window.server:
            window.stop()


if __name__ == '__main__':
    main()
