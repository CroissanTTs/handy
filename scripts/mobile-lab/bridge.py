"""Per-test, loopback-only forwarding. The application keeps TLS end to end."""
import asyncio
from contextlib import suppress
from time import monotonic

from measures import LinkClock

LOCAL = '127.0.0.1'


class Lane:
    def __init__(self, rtt, kbps):
        self.clock = LinkClock(rtt, kbps)
        self.delivered = []

    async def copy(self, source, dest):
        # Pipeline propagation; only reserve a few ms of future serialization
        # per stream. The shared clock has one budget for both TLS streams.
        queue = asyncio.Queue(maxsize=512)

        async def incoming():
            while data := await source.read(1440):
                due = self.clock.due(len(data), monotonic())
                await queue.put((due, data))
                wait = self.clock.free - monotonic() - .004
                if wait > 0:
                    await asyncio.sleep(wait)
            await queue.put(None)

        async def outgoing():
            while item := await queue.get():
                due, data = item
                wait = due - monotonic()
                if wait > 0:
                    await asyncio.sleep(wait)
                dest.write(data)
                await dest.drain()
                self.delivered.append((monotonic(), len(data)))
            dest.write_eof()

        await coupled(incoming(), outgoing())


async def coupled(*directions):
    tasks = [asyncio.create_task(direction) for direction in directions]
    try:
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


class Bridge:
    def __init__(self, port, rtt, kbps, *, suspension=False):
        if not 1024 < port < 65536:
            raise ValueError('invalid local test port')
        self.port = port
        self.rtt, self.kbps = rtt, kbps
        self.up = Lane(rtt, 0)
        self.down = Lane(rtt, kbps)
        self.tasks = set()
        self.writers = set()
        self.count = 0
        # The suspension case can reopen one final display/input pair after
        # the idle peer has released its previous session.
        self.connection_limit = 9 if suspension else 8
        self.failed = False

    async def __aenter__(self):
        self.server = await asyncio.start_server(self.pair, LOCAL, 0)
        self.local = self.server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *_):
        self.server.close()
        await self.server.wait_closed()
        self.interrupt()
        for task in tuple(self.tasks):
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)

    def interrupt(self):
        for stream in tuple(self.writers):
            stream.transport.abort()

    async def pair(self, client, out):
        self.count += 1
        if self.count > self.connection_limit:
            out.close()
            self.failed = True
            return
        task = asyncio.current_task()
        self.tasks.add(task)
        writers = [out]
        try:
            host, back = await asyncio.open_connection(LOCAL, self.port)
            writers.append(back)
            self.writers.update(writers)
            await coupled(self.up.copy(client, back), self.down.copy(host, out))
        except (ConnectionError, OSError):
            # Planned interruption of both streams in the reconnect test.
            pass
        except Exception:
            self.failed = True
            raise
        finally:
            self.writers.difference_update(writers)
            for writer in writers:
                writer.close()
                with suppress(ConnectionError, OSError):
                    await writer.wait_closed()
            self.tasks.discard(task)
