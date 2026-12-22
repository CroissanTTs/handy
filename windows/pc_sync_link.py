"""A single foreground PC clipboard observer. Tk never waits for network I/O."""
import select
import ssl
import threading
import time

from windows import pc_pairing, pc_sync, pc_sync_native
from windows.desktop_release import desktop_available as available
from windows.pc_client import Peer, PeerError, StreamLost


REBIND_DELAY = .6


class Link:
    def __init__(self, desktop, lock, generation, session, *, last_active=None, recovery=False):
        self.desktop, self.lock = desktop, lock
        self.generation, self.session = generation, session
        source = desktop.peer
        self.peer = Peer(source.data, source.address, source.port)
        self.peer.expected_pin = source.fingerprint
        self.peer.expected_public_id = source.public_id
        self.board = pc_sync_native
        self.ready = threading.Event()
        self.failed = threading.Event()
        self.done = threading.Event()
        self.model = None
        self.retry_at = None
        self.recovery, self.unconfirmed = recovery, False
        self._startup = threading.Lock()
        self._last_active, self._early_press = last_active, None
        threading.Thread(target=self._run, name='Handy clipboard', daemon=True).start()

    def close(self):
        self.peer.cancel()
        self.retry_at = None

    def replacement(self):
        """Called only by the focused viewer. Keep no body, outstanding write or key."""
        if self.retry_at is None or not self.done.is_set() or time.monotonic() < self.retry_at:
            return None
        self.retry_at = None
        primary = self.desktop.peer
        if (self.desktop.sync_session(self.generation) != self.session
                or (primary.data, primary.address, primary.port, primary.fingerprint, primary.public_id)
                != (self.peer.data, self.peer.address, self.peer.port, self.peer.expected_pin,
                    self.peer.expected_public_id)):
            return None
        # A new copy made while disconnected needs an explicit paste. It never
        # goes on the wire just because the channel has become available.
        return Link(self.desktop, self.lock, self.generation, self.session,
                    last_active=self.model.number, recovery=True)

    def check(self):
        if (self.peer.cancelled.is_set() or self.done.is_set() or self.failed.is_set()
                or self.desktop.sync_session(self.generation) != self.session):
            raise PermissionError()

    def sequence(self):
        return self.board.sequence()

    def is_written(self, number):
        return self.board.is_written(number)

    def _trusted(self):
        self.check()
        primary = self.desktop.peer
        self.peer._check_binding((primary.address, primary.port), primary.fingerprint, primary.public_id)
        if not available():
            raise PermissionError()

    def _native(self, action, *args, authorize):
        def check():
            authorize()
            self._trusted()

        if not self.lock.acquire(blocking=False):
            raise PermissionError()
        try:
            check()
            return action(*args, authorize=check)
        finally:
            self.lock.release()

    def read(self, number, *, authorize):
        return self._native(self.board.read, number, authorize=authorize)

    def write(self, text, number, *, authorize):
        return self._native(self.board.write, text, number, authorize=authorize)

    def bookmark(self):
        """A focus handoff carries only a counter, never a clipboard object."""
        if self.ready.is_set() and not self.done.is_set() and not self.failed.is_set():
            try:
                self.check()
                return self.generation, self.session, self.sequence()
            except (OSError, ValueError):
                pass

    def _activate(self, welcome):
        model = pc_sync.Controller(self, self.check, welcome, last_active=self._last_active)
        with self._startup:
            if self._early_press is not None:
                model.paste(expected=self._early_press)
            self._last_active = self._early_press = None
            self.model = model
            self.ready.set()

    def _run(self):
        try:
            if self.recovery:
                self._trusted()  # Recheck pairing and the local desktop before dialing.
            else:
                self.check()
            with self.peer.connect(pc_pairing.CLIPBOARD_SYNC, session=self.session,
                                   traffic=self.desktop.traffic) as channel:
                welcome = channel.receive('sync_ready')
                if not available():
                    raise PermissionError()
                self._activate(welcome)
                sock = channel.sock
                sock.settimeout(pc_sync.TIMEOUT)
                while True:
                    self.check()
                    if not available():
                        raise PermissionError()
                    if sock.pending() or select.select([sock], [], [], .05)[0]:
                        channel.deadline = time.monotonic() + pc_sync.TIMEOUT
                        message = channel.receive('sync_change', 'sync_result')
                        try:
                            self._trusted()
                            self.model.receive(message)
                        finally:
                            del message
                        channel.deadline = None
                    outgoing = self.model.poll()
                    if outgoing:
                        try:
                            self.check()
                            channel.send(outgoing)
                        finally:
                            del outgoing
        except (OSError, ValueError, PeerError, RecursionError) as error:
            if not self.peer.cancelled.is_set():
                # Only an admitted channel can recover. Denials, malformed
                # replies and a second disconnect are final for this focus.
                if (not self.recovery and self.ready.is_set()
                        and isinstance(error, (StreamLost, ConnectionError, TimeoutError, ssl.SSLEOFError))):
                    self.retry_at = time.monotonic() + REBIND_DELAY
                with self._startup:
                    self.unconfirmed = self.model.retire() if self.model else self._early_press is not None
                    self._early_press = self._last_active = None
                    self.failed.set()
        finally:
            self.done.set()
            self.peer.cancel()

    def paste(self):
        if self.failed.is_set() or self.done.is_set():
            return True  # A new press operates only on the remote clipboard.
        try:
            if not self.ready.is_set():
                with self._startup:
                    if self.failed.is_set() or self.done.is_set():
                        return True
                    if not self.ready.is_set():
                        if self._last_active is None:
                            return True
                        number = self.sequence()
                        if number == self._last_active or self.is_written(number):
                            return True
                        self._early_press = number
                        return False
            return self.model.paste()
        except (OSError, ValueError):
            self.close()
            return False

    def cancel_paste(self):
        if not self.ready.is_set():
            with self._startup:
                self._early_press = None
        if self.ready.is_set():
            self.model.cancel_paste()

    def take_paste(self):
        """Return one cheap final queue guard, only for an acknowledged user press."""
        if not self.ready.is_set() or self.failed.is_set() or self.done.is_set():
            return
        try:
            revision = self.model.rev
            number = self.model.take_paste()
            if number is None:
                return
            self._trusted()
        except (OSError, ValueError, PeerError, RecursionError):
            self.failed.set()
            self.close()
            return

        def current():
            try:
                self.check()
                return self.model.rev == revision and self.sequence() == number
            except (OSError, ValueError):
                return False

        return current
