"""Per-connection input ownership over one serialized desktop input target."""
import math
import threading
import time

from windows.office_input import validate_input, key_identity


# The shortcut panel, Android VKs and physical keyboards can all hold the
# same modifier. Match its fixed Set 1 identity for ownership only. Ordinary
# letter keys depend on the active layout, so keep their original encoding.
_MODIFIER_SCAN = {
    16: 0x12A, 0xA0: 0x12A, 0xA1: 0x136,  # Shift
    17: 0x11D, 0xA2: 0x11D, 0xA3: 0x19D,  # Control
    18: 0x138, 0xA4: 0x138, 0xA5: 0x1B8,  # Alt
    0x5B: 0x1DB, 0x5C: 0x1DC,             # Windows
}


def validate_collaboration_input(command):
    if type(command) is not dict:
        raise ValueError('Invalid input')
    kind = command.get('type')
    if kind not in ('pointer_button', 'pointer_wheel'):
        return validate_input(command)
    action = 'button' if kind == 'pointer_button' else 'wheel'
    fields = {'type','x','y'} | ({'button','down'} if action == 'button' else {'vertical','horizontal'})
    if set(command) != fields:
        raise ValueError('Invalid atomic pointer')
    validate_input({'type':'move_abs','x':command['x'],'y':command['y']})
    validate_input(dict({k:v for k,v in command.items() if k not in ('x','y')}, type=action))
    return dict(command)


class SharedInputArbiter:
    def __init__(self, target):
        self.target = target
        self._lock = threading.RLock()
        self._keys, self._buttons = {}, {}
        self._drag_owner = self._pointer_owner = None
        self._drag_id = None

    @property
    def pointer_owner(self):
        # Status is a hint. The TLS event loop must never wait behind a slow
        # native input call. All input decisions still hold the shared lock.
        return self._pointer_owner

    def owner(self, token, *, smooth=False, clock=time.perf_counter, pc=False, observe=None):
        # Wrap only this owner's calls, never the shared driver used by other devices.
        target = observe(self.target) if observe is not None else self.target
        return _InputOwner(self, token, smooth, clock, pc, target)


class _InputOwner:
    _POINTER_INTERVAL = 1 / 120
    _MAX_STRIDE = 72  # physical pixels per update, including diagonal motion

    def __init__(self, arbiter, token, smooth, clock, pc, target):
        self.arbiter, self.token = arbiter, token
        self._target = target
        self._pressed = {}  # (kind, source code) -> shared identity, in press order
        self.cancelled = threading.Event()
        self._blocked_by = None
        self._read_cursor = getattr(target, 'cursor_position', None) if smooth else None
        self._positioned = getattr(target, 'button_at', None) if pc else None
        self._clock = clock
        self._goal = None
        self._position = self._last_pixel = None
        self._steps = 0
        self._next_tick = 0.0
        self._last_motion = float('-inf')

    @property
    def last_reason(self):
        blocked = self._blocked_by
        if blocked is not None and blocked is self.arbiter._drag_id:
            return 'pointer_busy'
        return None

    def _track(self, goal):
        current = self._read_cursor()
        if current is None or not all(0 <= axis <= 4095 for axis in current):
            self._goal = None
            return False
        if current == goal:
            self._goal = None
            return True
        now = self._clock()
        continuous = now - self._last_motion <= .040
        self._last_motion = now
        distance = math.dist(current, goal)
        # Small corrections are already filtered on the phone. Avoid another
        # settling delay before the user can see and click the final pixel.
        if distance <= 10:
            self._goal = None
            return False
        if self._goal is None or current != self._last_pixel:
            self._position = self._last_pixel = current
            self._next_tick = now + self._POINTER_INTERVAL
        elif self._goal == goal:
            return True
        self._goal = goal
        # Only the current goal survives. Large gaps need a longer path even
        # if TCP delivers several delayed samples back-to-back.
        self._steps = max(2 if continuous else 3, math.ceil(distance / self._MAX_STRIDE))
        return True

    def advance_pointer(self):
        """Run one due tick on the input worker. Return its next queue wait."""
        if self._goal is None:
            return .05
        with self.arbiter._lock:
            shared = self.arbiter
            if (self.cancelled.is_set() or shared._pointer_owner is not self.token
                    or shared._drag_owner not in (None, self)):
                self._goal = None
                return .05
            now = self._clock()
            if now + 1e-9 < self._next_tick:
                return self._next_tick - now
            if self._read_cursor() != self._last_pixel:
                # A physical mouse movement or changed display takes precedence.
                self._goal = None
                return .05
            # A late wake-up may finish a small adjustment, never collapse a
            # long movement into a single update or a burst of overdue ticks.
            due = 1
            if math.dist(self._position, self._goal) <= self._MAX_STRIDE:
                due = min(self._steps, 1 + int((now - self._next_tick + 1e-9) / self._POINTER_INTERVAL))
            self._position = tuple(current + (goal - current) * due / self._steps
                                   for current, goal in zip(self._position, self._goal))
            point = tuple(round(axis) for axis in self._position)
            if point != self._last_pixel:
                self._target.apply(dict(type='move_abs', x=point[0], y=point[1]))
                self._last_pixel = point
            self._steps -= due
            if self._steps == 0:
                self._goal = None
                return .05
            self._next_tick = max(self._next_tick + due * self._POINTER_INTERVAL,
                                  now + .8 * self._POINTER_INTERVAL)
            return self._next_tick - now

    def request_stop(self):
        # No lock: cancellation must interrupt a long text between chunks.
        self.cancelled.set()

    def paste(self, value, cancelled):
        with self.arbiter._lock:
            if self.arbiter._keys or self.arbiter._buttons or self.cancelled.is_set() or cancelled():
                return 'busy'
            return self._target.paste(value, lambda: self.cancelled.is_set() or cancelled())

    def output(self, value, authorize, cancelled):
        with self.arbiter._lock:
            if self.arbiter._keys or self.arbiter._buttons or self.cancelled.is_set() or cancelled():
                return 'busy'
            return self._target.output(value, authorize, lambda: self.cancelled.is_set() or cancelled())

    def _forget(self, press):
        """Remove only this connection's claim, including during failed cleanup."""
        shared = self.arbiter
        controls = shared._keys if press[0] == 'key' else shared._buttons
        identity = self._pressed.pop(press)
        first, count = controls[identity]
        if count > 1:
            controls[identity] = first, count - 1
        else:
            del controls[identity]
        if press[0] == 'button' and not shared._buttons:
            shared._drag_owner = shared._drag_id = None

    def _held(self, kind, code, down, point=None):
        press = kind, code
        if down == (press in self._pressed):
            return
        shared = self.arbiter
        controls = shared._keys if kind == 'key' else shared._buttons
        identity = _MODIFIER_SCAN.get(code, code) if kind == 'key' else code
        first, count = controls.get(identity, (code, 0))
        if (down and not count) or (not down and count == 1):
            # Pair the final up with the exact native code used by the first
            # down, even when that connection has already gone away.
            if point is not None:
                if not self._positioned(*point, first, down, self.cancelled.is_set):
                    return
            else:
                field = 'code' if kind == 'key' else 'button'
                self._target.apply({'type': kind, field: first, 'down': down})
        if down:
            if kind == 'button' and not shared._buttons:
                shared._drag_owner = self
                shared._drag_id = object()
            controls[identity] = first, count + 1
            self._pressed[press] = identity
        else:
            self._forget(press)

    def apply(self, command):
        command = validate_collaboration_input(command)
        kind = command['type']
        if kind == 'stop':
            return self.release_all()
        if kind == 'text':
            for offset in range(0, len(command['text']), 64):
                with self.arbiter._lock:
                    if self.cancelled.is_set():
                        break
                    self._target.apply({'type':'text','text':command['text'][offset:offset+64]})
            return
        with self.arbiter._lock:
            if self.cancelled.is_set():
                return
            shared = self.arbiter
            if (kind in ('button', 'pointer_button')
                    and command['down'] == (('button', command['button']) in self._pressed)):
                # A rejected down may be followed by an up after the other
                # drag ends. Ignore it before moving or taking the pointer.
                return
            pointer = kind in ('move','move_abs','button','wheel','pointer_button','pointer_wheel')
            if pointer and shared._drag_owner is not None and shared._drag_owner is not self:
                self._blocked_by = shared._drag_id
                return 'pointer_busy'
            if pointer:
                self._blocked_by = None
                shared._pointer_owner = self.token
                if kind == 'move_abs' and self._read_cursor is not None:
                    if self._track((command['x'], command['y'])):
                        return
                else:
                    self._goal = None
            if kind == 'pointer_button' and self._positioned is not None:
                return self._held('button', command['button'], command['down'], (command['x'],command['y']))
            if kind in ('pointer_button','pointer_wheel'):
                self._target.apply({'type':'move_abs','x':command['x'],'y':command['y']})
                # request_stop() can arrive while the native move is blocked.
                # Cleanup releases any previously held buttons without moving.
                if self.cancelled.is_set():
                    return
                kind = 'button' if kind == 'pointer_button' else 'wheel'
                command = dict({k:v for k,v in command.items() if k not in ('x','y')},type=kind)
            if kind in ('key','button'):
                self._held(kind, key_identity(command['code']) if kind == 'key' else command['button'],command['down'])
            else:
                self._target.apply(command)

    def release_all(self):
        error = None
        with self.arbiter._lock:
            self._goal = None
            self._blocked_by = None
            for kind, code in reversed(tuple(self._pressed)):
                try:
                    self._held(kind, code, False)
                except Exception as exc:
                    error = exc
                    self._forget((kind, code))
            if self.arbiter._pointer_owner is self.token:
                self.arbiter._pointer_owner = None
        if error is not None:
            raise error
        return True
