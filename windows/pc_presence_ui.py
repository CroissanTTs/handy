"""A-057. One read-only directory probe at a time, owned by the Tk thread.

UI contract: docs/collaboration/handy-design-v2.md and handy-design-v2.html#v80.
The client knows the saved binding. Only the receiver can confirm desktop rights.
"""
from dataclasses import dataclass
from queue import SimpleQueue
import threading
import time

from windows import pc_client, pc_recovery, visuals
from windows.name_ui import verified_key


_COLORS = {
    'idle': ('#16734F', '#76CDA5'),
    'occupied': ('#935200', '#FFBD67'),
    'offline': ('#60636A', '#A4A6AF'),
    'unknown': ('#3F617D', '#9ABADA'),
    'warning': ('#A12C22', '#FF9287'),
}
_STATES = {
    'idle': ('空闲', 'idle'),
    'controlled': ('控制中', 'occupied'),
    'busy': ('忙碌', 'occupied'),
    'offline': ('离线', 'offline'),
    'unknown': ('状态未知', 'unknown'),
    'locked': ('访问受限', 'warning'),
    'restricted': ('权限受限', 'warning'),
    'unpaired': ('需核对配对', 'warning'),
    'identity_changed': ('身份已变化', 'warning'),
}
_LOCAL = {
    'checking': ('检测中', 'unknown'),
    'nearby': ('附近发现', 'unknown'),
    'new': ('待核对', 'unknown'),
    'connected': ('已连接', 'occupied'),
    'viewing': ('仅查看', 'occupied'),
    'guest': ('临时控制', 'occupied'),
    'guest_view': ('临时查看', 'occupied'),
    'paused': ('后台会话', 'occupied'),
    'legacy': ('兼容模式', 'occupied'),
    'recovering': ('正在重连', 'unknown'),
}


def badge(state):
    label, role = _LOCAL.get(state) or _STATES.get(state, _STATES['unknown'])
    return label, _COLORS[role][visuals.MODE == 'dark']


def eligible(address, pin, local):
    if not isinstance(address, str) or not verified_key(pin) or address in local:
        return False
    try:
        return pc_client.address_of(address) == address
    except pc_client.PeerError:
        return False


def _launch(task):
    threading.Thread(target=task, name='Handy desktop status', daemon=True).start()


@dataclass(repr=False)
class _Probe:
    peer: object
    pin: str
    revision: tuple
    cancelled: bool = False


class DirectoryPresence:
    """Samples are presentation hints. An admission must never consult them."""

    def __init__(self, data, *, clock=time.monotonic, launch=_launch):
        self.data, self.clock, self.launch = data, clock, launch
        self.results = SimpleQueue()
        self.active = self.closed = False
        self.running = self.revision = None
        self.cache = {}
        self.due = {}
        self.next_probe = 0

    def value(self, address, pin):
        sample = self.cache.get(address)
        if sample and sample[0] == pin and self.clock() - sample[2] < (120 if sample[1] == 'unknown' else 45):
            return sample[1]
        return 'checking'

    def _cancel(self):
        # Keep the slot occupied until even a slow cancelled worker has exited.
        probe = self.running
        if probe and not probe.cancelled:
            probe.cancelled = True
            probe.peer.cancel()

    def pause(self):
        self.active = False
        self._cancel()

    def close(self):
        self.closed = True
        self.pause()
        self.cache.clear()
        self.due.clear()

    def forget(self, address):
        self.cache.pop(address, None)
        self.due.pop(address, None)
        if self.running and self.running.peer.address == address:
            self._cancel()

    def step(self, known, visible, local, sessions, *, manual=False):
        """Return changed addresses only. None means the device list lost foreground."""
        if self.closed:
            return set()
        if visible is None:
            self.pause()
            stale = {ip for ip, (pin, _, _) in self.cache.items()
                     if known.get(ip) != pin or self.value(ip, pin) == 'checking'}
            for ip in stale:
                self.forget(ip)
            return stale
        now = self.clock()
        revision = pc_recovery.record_revision(self.data)
        changed = set()
        if self.revision != revision:
            changed.update(self.cache)
            self.cache.clear()
            self.due.clear()
            self._cancel()
            self.revision = revision
        if not self.active:
            self.active = True
            self.next_probe = now + .2
        # A live connection covers all aliases of the same pinned receiver.
        occupied = {known.get(ip) for ip in sessions if verified_key(known.get(ip))}
        targets = {}
        for address in visible:
            pin = known.get(address)
            if (address not in sessions and eligible(address, pin, local)
                    and pin not in occupied):
                targets[address] = pin
        for ip, (pin, _, _) in tuple(self.cache.items()):
            if (known.get(ip) != pin or ip in sessions or pin in occupied
                    or self.value(ip, pin) == 'checking'):
                self.forget(ip)
                changed.add(ip)
        probe = self.running
        if probe and targets.get(probe.peer.address) != probe.pin:
            self._cancel()
        if manual:
            self.due.clear()
        while not self.results.empty():
            finished, state, completed = self.results.get()
            if finished is not self.running:
                continue
            self.running = None
            self.next_probe = now + .12
            ip = finished.peer.address
            if (finished.cancelled or targets.get(ip) != finished.pin
                    or finished.revision != revision):
                continue
            if not isinstance(state, str) or state not in _STATES:
                state = 'unknown'
            # A blocked Tk event loop must not give an old result a new lease on freshness.
            if now - completed >= (120 if state == 'unknown' else 45):
                continue
            self.cache[ip] = finished.pin, state, completed
            self.due[ip] = completed + (120 if state == 'unknown' else 20)
            changed.add(ip)

        if revision is None:
            # No persistent local identity or no pairing book. Do not create either.
            for ip, pin in targets.items():
                if self.value(ip, pin) != 'unpaired':
                    self.cache[ip] = pin, 'unpaired', now
                    changed.add(ip)
            return changed
        if self.running or now < self.next_probe:
            return changed
        # Oldest first avoids starving later entries on long or slow lists.
        ip = min(targets, key=lambda ip: self.due.get(ip, 0), default=None)
        if ip is None or self.due.get(ip, 0) > now:
            return changed
        peer = pc_client.Peer(self.data, ip)
        probe = self.running = _Probe(peer, targets[ip], revision)
        results, clock = self.results, self.clock

        def check():
            try:
                result = 'unknown' if probe.cancelled else peer.desktop_status(probe.pin)
            except Exception:
                result = 'unknown'
            results.put((probe, result, clock()))

        self.launch(check)
        return changed
