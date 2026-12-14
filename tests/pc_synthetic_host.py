"""Manually approved, expiring Windows test-pattern receiver. No OS capture or input.

Run from the root with the project on PYTHONPATH. Pass --bind and --peer
explicitly. A temporary certificate means the client's test pin is temporary
too. Do not replace a trusted production entry with this test identity.
"""
import argparse
from collections import Counter, deque
from datetime import datetime, timedelta, timezone
import ipaddress
from pathlib import Path
import statistics
import struct
import tempfile
import threading
import time
import tkinter as tk

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from PIL import Image, ImageDraw, ImageFont, ImageChops

from windows.office_server import OfficeReceiver, ProtocolError


SIZE = 1920, 1080
clock = time.perf_counter


def identity():
    """The pattern receiver never loads a private identity from the real app."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    common = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Handy synthetic test')])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(common).issuer_name(common)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(minutes=20))
            .sign(key, hashes.SHA256()))
    return key, cert


def private_ip(value):
    ip = ipaddress.IPv4Address(value)
    if not any(ip in ipaddress.ip_network(cidr) for cidr in
               ('127.0.0.0/8', '100.64.0.0/10', '10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')):
        raise ValueError('An explicit LAN, virtual LAN or loopback address is required')
    return str(ip)


class Display:
    async def configure(self, width, height, enabled=False):
        return dict(width=SIZE[0], height=SIZE[1], adapted=False, reason='disabled')

    async def close(self):
        pass


class Pattern:
    def __init__(self):
        self.counts = Counter()
        self.pointer = (960, 540, True)
        self.started = None
        self.lock = threading.Lock()
        self.auto = False
        self.background = Image.new('RGB', SIZE, '#0a192c')
        draw = ImageDraw.Draw(self.background)
        heading = ImageFont.load_default(size=72)
        self.font = ImageFont.load_default(size=40)
        draw.text((106, 81), 'HANDY    /    WINDOWS', fill='#9be6cc', font=heading)
        draw.text((110, 200), 'Synthetic desktop    /    1920 x 1080', fill='#e8eefc', font=self.font)
        draw.text((110, 263), 'Click, drag, scroll or send a test key. No system input.', fill='#9fb9d4', font=self.font)
        for i, color in enumerate(('#1f9b8d', '#5274e1', '#ecab56', '#e56879')):
            x = 110 + i*430
            draw.rounded_rectangle((x, 396, x+405, 692), 35, fill=color)
            draw.text((x+36, 445), str(i+1), font=heading, fill='white')
        self.gradient = Image.new('RGB', (240, 135))
        self.gradient.putdata([((4*x+y)%256,(3*y+x)%256,(x+y)%256)
                               for y in range(135) for x in range(240)])

    def apply(self, event):
        # Count only event classes. Never print or persist the values.
        kind = event['type']
        with self.lock:
            self.counts[kind] += 1
            if kind in ('move_abs', 'move'):
                x, y, _ = self.pointer
                x, y = ((event['x'], event['y']) if kind == 'move_abs'
                        else (x+event['dx'], y+event['dy']))
                self.pointer = (min(1919, max(0, x)), min(1079, max(0, y)), True)

    def release_all(self):
        pass

    def cursor_position(self):
        with self.lock:
            return self.pointer[:2]

    async def read(self):
        now = clock()
        if self.started is None:
            self.started = now
        elapsed = now-self.started
        with self.lock:
            cursor = self.pointer
            counts = self.counts.copy()
        tick = int(elapsed*30)
        if self.auto and 6 <= elapsed % 18 < 10:
            image = ImageChops.offset(self.gradient, tick, tick//3).resize(SIZE, Image.Resampling.NEAREST)
        else:
            image = self.background.copy()
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((110, 765, 1808, 970), 28, fill='#10263e')
        draw.text((154, 799), f"Clicks {counts['button']//2}     Wheel {counts['wheel']}     "
                  f"Keys {counts['key']}     Text {counts['text']}     Time {elapsed:.1f}s",
                  fill='white', font=self.font)
        left = 145 + (tick % 94)*16
        draw.rounded_rectangle((left, 901, left+148, 931), 12, fill='#68eac4')
        image._handy_frozen = True
        return image, cursor

    def close(self):
        pass


class SyntheticReceiver(OfficeReceiver):
    pc_split = False  # This intentionally v3-only probe has no side-channel reader.

    def __init__(self, folder, bind, peer, port=47993):
        # A new private temporary directory only, never an existing host identity.
        data = Path(folder)
        if list(data.iterdir()):
            raise ValueError('This test requires an empty, private test folder')
        self.allowed_peer = private_ip(peer)
        key, cert = identity()
        credentials = data/'credentials'
        credentials.mkdir()
        (credentials/'cert.pem').write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        (credentials/'key.pem').write_bytes(key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        self.pattern = Pattern()
        self.tally = Counter()
        self.sent_at = {}
        self.acks = deque(maxlen=3600)
        self.first = None
        self.done_at = None
        self.active_at = None
        self.last_stage = ''
        self.last_arrival = 0
        super().__init__(data, host=private_ip(bind), port=port, capture_factory=lambda:self.pattern,
                         input_factory=lambda:self.pattern, display_factory=lambda _:Display(),
                         readonly_display_factory=lambda _:Display())
        self._tls_counts = self.tally

    async def _connection(self, raw):
        if self.done_at is not None:
            raw.close()
            return
        try:
            peer = raw.getpeername()[0]
        except OSError:
            # No reliable source identity. Keep this separate from an
            # accepted connection, and never deliver it to the TLS handler.
            raw.close()
            self.tally['accept_errors'] += 1
            return
        if peer != self.allowed_peer:
            raw.close()
            self.tally['filtered'] += 1
            return
        self.tally['connections'] += 1
        self.last_arrival = clock()
        await super()._connection(raw)

    async def _read(self, reader):
        message = await super()._read(reader)
        kind = message.get('type')
        if kind in ('auth', 'pc_auth'):
            if kind != 'pc_auth' or message.get('codec') not in ('pair', 'adaptive-v3'):
                raise ProtocolError('Test pattern only')
            self.tally['requests'] += 1
        if kind == 'config':
            if (message.get('role') != 'display' or message.get('display') is not True
                    or message.get('adapt') is not False):
                raise ProtocolError('Choose desktop with original resolution')
            self.pattern.auto = message.get('strategy') in ('auto', 'video')
            if self.active_at is None:
                self.active_at = clock()
                print('Client connected. Motion mode:',self.pattern.auto,'Rate:',message.get('rate_kbps') if type(message.get('rate_kbps')) is int else 0,flush=True)
        if kind == 'ack' and type(message.get('sequence')) is int:
            sent = self.sent_at.pop(message['sequence'],None)
            if sent is not None:
                now = clock()
                self.acks.append((now,(now-sent)*1000))
                self.tally['ack'] += 1
                if self.first is None:
                    self.first = now
                    print('First ACK from config ms', round(1000*(now-self.active_at)),flush=True)
        if kind == 'video_error':
            self.tally['fallback'] += 1
        return message

    async def _write(self, writer, lock, typ, value, *args, **kwargs):
        if typ == b'J':
            kind = value.get('type')
            if kind in ('hello', 'paired', 'denied', 'ready'):
                self.tally[kind] += 1
            if kind == 'ready':
                value = dict(value,capabilities=['input','h264'])
        elif typ in (b'V',b'F',b'H'):
            if value[1] & 2:
                self.tally[typ.decode()] += 1
                seq = struct.unpack_from('!I',value,2)[0]
                self.sent_at[seq] = clock()
                if len(self.sent_at)>128:
                    self.sent_at.pop(next(iter(self.sent_at)))
            self.tally['media_bytes'] += len(value)+5
        result = await super()._write(writer, lock, typ, value, *args, **kwargs)
        if typ == b'J' and value.get('type') == 'hello':
            self.tally['hello_written'] += 1
        return result

    def _log(self,event):
        # Only fixed stages, counters and timing, never the peer or contents.
        if event.startswith('listener_accept_retry '):
            self.tally['accept_errors'] += 1
        if event == 'session_closed':
            self.done_at = clock()
        if event.startswith(('session_failed','session_rejected')):
            self.tally['failed'] += 1
            self.last_stage = event.split(' stage=')[-1].split(' ')[0] if ' stage=' in event else 'failed'
            print('Receiver stage', self.last_stage, flush=True)

    def summary(self):
        acks = list(self.acks)
        n = len(acks)
        fps = round((n-1)/max(.001,acks[-1][0]-acks[0][0]),1) if n>1 else 0
        latency = round(statistics.median(a[1] for a in acks),1) if n else 0
        gap = max((round((b[0]-a[0])*1000) for a,b in zip(acks,acks[1:])),default=0)
        with self.pattern.lock:
            events = dict(self.pattern.counts)
        return dict(frames=dict(self.tally),ack_fps=fps,median_ack_ms=latency,max_gap_ms=gap,events=events)

def run_window(server):
    root = tk.Tk()
    root.title('Handy  ·  Windows 合成联调')
    root.configure(bg='#101e32')
    root.resizable(False, False)
    def label(text, size, fg='white'):
        item=tk.Label(root,text=text,fg=fg,bg='#101e32',font=('Microsoft YaHei UI',size))
        item.pack(padx=24,pady=7)
        return item
    label('Handy    /    仅测试图',19,'#72e3ca')
    label('仅生成色块及模拟输入，不共享桌面、文件或剪贴板。',11)
    label(f'Mac 连接地址    {server.host}    ·    桌面模式',11)
    note=label('等待 Mac 请求连接',12)
    check=label('—',23,'#81dec9')
    review=[None]
    deadline=clock()+420
    def decide(allow):
        item=review[0]
        if item and server.pc_pairs.decide(item,allow,False):
            note.configure(text='请在 Mac 确认并连接' if allow else '已拒绝')
        review[0]=None
        check.configure(text='—')
        for widget in (yes,no):widget.configure(state='disabled')
    actions=tk.Frame(root,bg='#101e32')
    actions.pack(pady=10)
    yes=tk.Button(actions,text='已核对安全码，允许此 Mac',state='disabled',command=lambda:decide(True),
                  bg='#7fdcc5',fg='#0d1c29',padx=12,pady=6)
    yes.pack(side='left',padx=6)
    no=tk.Button(actions,text='拒绝',state='disabled',command=lambda:decide(False),padx=12,pady=6)
    no.pack(side='left',padx=6)
    timer=label('',10,'#c3d2e6')
    tk.Button(root,text='停止测试并清除临时授权',padx=14,pady=7,command=root.destroy).pack(pady=14)
    def update():
        now=clock()
        if now>deadline or (server.done_at is not None and now-server.done_at>4):
            root.destroy()
            return
        rows=server.pc_pairs.reviews()
        pending=rows[0] if rows else None
        if pending and pending['id']!=review[0]:
            review[0]=pending['id']
            note.configure(text='请与这台 Mac 的待确认安全码逐组核对')
            check.configure(text=pending['check'])
            for widget in (yes,no):widget.configure(state='normal')
            print('Awaiting local manual approval',flush=True)
        elif not pending and review[0]:
            decide(False)
            note.configure(text='本次请求已结束')
        if server.first:
            note.configure(text='已连接，仅测试图' if not server.done_at else '已断开，正在结束测试')
            check.configure(text=f"已确认 {server.tally['ack']} 帧")
        timer.configure(text=f'剩余 {int(deadline-now)} 秒    ·    断开后自动结束')
        root.after(200,update)
    root.after(10,update)
    root.mainloop()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--bind',required=True,type=private_ip)
    parser.add_argument('--peer',required=True,type=private_ip)
    args=parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='handy-pattern-') as folder:
        server=SyntheticReceiver(folder,args.bind,args.peer)
        server.start()
        print('Synthetic listener ready for one specified peer',flush=True)
        try:
            run_window(server)
        finally:
            server.stop()
            print(server.summary(),flush=True)
    print('Temporary identity removed',flush=True)


if __name__=='__main__':
    main()
