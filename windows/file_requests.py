"""A paired peer can ask. Only an explicit decision on this PC may issue a new disk grant."""
import asyncio
from dataclasses import dataclass
import threading
import time

from windows import diagnostics, file_grants


@dataclass(frozen=True, eq=False)
class Review:
    label: str
    writable: bool
    expires: float


class Inbox:
    """One short local review. The Windows UI never waits on the TLS loop."""
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self._lock = threading.Lock()
        self._item = self._answer = None
        self._quiet = 0
        self._closed = False
        self.blocked = threading.Event()

    def current(self):
        with self._lock:
            item = self._item
            if item and self._answer is None and self.clock() < item.expires:
                return item
            return None

    def decide(self, item, decision, seconds):
        with self._lock:
            if (item is None or item is not self._item or self._answer is not None
                    or self.clock() >= item.expires or self._closed
                    or decision not in ('deny', 'read', 'write')
                    or (decision == 'write' and not item.writable)
                    or type(seconds) is not int or seconds not in (900, 1800, 3600)):
                return False
            self._answer = decision, seconds
            return True

    def cancel(self, *, stop=False):
        with self._lock:
            self._closed |= stop
            if self._item:
                self._answer = 'deny', 900

    def _post(self, label, writable):
        with self._lock:
            now = self.clock()
            if self._closed or self._item is not None or now < self._quiet:
                return None
            self._item = Review(label, writable, now + 60)
            self._answer = None
            self.blocked.set()
            return self._item

    def _finish(self, item, granted):
        with self._lock:
            if item is self._item:
                self._answer = self._item = None
                if not granted:
                    self._quiet = self.clock() + 5
                self.blocked.clear()

    async def ask(self, receiver, ticket, cert, lease, writable, reader, writer, send, authorize, watch_receipt):
        """Admit only a request that has already passed the normal file authorization."""
        async def receipt(result, write=False):
            await send(dict(type='access', result=result, writable=write))

        def disconnected():
            return reader.at_eof() or reader.exception() is not None or writer.is_closing()

        if lease is not None:
            live = receiver.pc_pairs.devices().get(cert.hex())
            if not live or not live['files'] or not lease.access.files:
                return await receipt('denied')
            name = live['name']
        else:
            name = diagnostics.authorized_client_name(receiver.data, cert)
        label = file_grants.Device(cert, name).label
        authorize()
        if ticket.scope == 'device' and (ticket.writable or not writable):
            return await receipt('granted', ticket.writable)
        item = self._post(label, writable)
        if item is None:
            return await receipt('busy')
        granted = False
        peer = None
        try:
            # The loop is the sole input queue producer. Release old buttons and
            # cancel pending input before displaying a local permission prompt.
            receiver.pause_for_file_review()
            peer = asyncio.create_task(reader.read(1))
            next_ping = 0
            while not disconnected() and not peer.done():
                now = self.clock()
                if now >= item.expires:
                    return await receipt('expired')
                with self._lock:
                    answer = self._answer
                if answer is not None:
                    choice, seconds = answer
                    if choice == 'deny':
                        return await receipt('denied')
                    authorize()
                    if disconnected() or peer.done():
                        return
                    write = choice == 'write'
                    with self._lock:
                        approved = (item is self._item and self._answer == answer and not self._closed
                                    and self.clock() < item.expires)
                        if approved:
                            try:
                                updated = receiver.file_grants.allow(
                                    cert, writable=write, seconds=seconds, lease=lease, label=label, review=ticket)
                                watch_receipt(updated)
                                granted = True
                            except PermissionError:
                                pass
                    return await receipt('granted' if granted else 'denied', granted and write)
                if now >= next_ping:
                    await send(dict(type='waiting'))
                    next_ping = now + 2
                # No payload or second operation may be queued behind a request.
                await asyncio.wait({peer}, timeout=.075)
        finally:
            self._finish(item, granted)
            if peer is not None:
                peer.cancel()
                await asyncio.gather(peer, return_exceptions=True)
