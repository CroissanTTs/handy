"""PC microphone ingress. No speaker, file or default input fallback.

The receiver can only supply a locally approved, live Handy capture endpoint.
Its stream context must reserve one producer, copy each block without blocking,
supply zeros on underrun and clear its ring on exit. A registration change must
retire that endpoint object. No endpoint is supplied on unsigned Windows builds.
"""
import asyncio
import time

from windows import pc_mic_wire as wire, pc_pairing


async def receive(host, reader, writer, lock, cert, session, lease):
    split = host._split_sessions.get(session)
    endpoint = host._mic_endpoint
    if (not host.allow_microphone or host.login_only or not endpoint or not endpoint.available
            or split is None or split.cert != cert or split.microphone is not None
            or not split.announced.is_set() or not split.bound.is_set()
            or split.view.mic_endpoint is not endpoint or split.view.selected_visit_name
            or pc_pairing.MICROPHONE not in split.view.pc_ready.get('capabilities', ())
            or isinstance(lease, pc_pairing.TemporaryDesktop)
            or isinstance(split.view.pc_lease, pc_pairing.TemporaryDesktop)):
        raise PermissionError()
    view, worker, retired = split.view, split.worker, split.worker.retired

    def check():
        owner, release = host.pc_viewer, host._release_desktop
        if (split.microphone is not writer or host._split_sessions.get(session) is not split
                or host._mic_endpoint is not endpoint or not endpoint.available
                or not host.allow_microphone or host.login_only or host.pc_pairs.temporary_guest
                or owner is None or owner[0] != cert or owner[1] is not view.claim
                or not split.bound.is_set() or split.finished.is_set() or split.blocked
                or not split.ready.is_set() or view.worker is not worker or view.split is not split
                or retired.is_set() or worker.closed.is_set() or worker.failed.is_set() or not worker.ready.is_set()
                or not view.first_packet or not view.config['display'] or view.pause and view.pause.blocked
                or release and release.requested.is_set() or host.reviewing_files() or host.pc_pairs.reviews()
                or reader.at_eof() or reader.exception() is not None or writer.is_closing()):
            raise PermissionError()
        for grant in (lease, view.pc_lease):
            if (grant is None or grant.public != cert or not grant.access.control or not grant.access.view):
                raise PermissionError()
            grant.check()

    def refresh():
        lease.check(refresh=True)
        if not host._desktop_available():
            raise PermissionError()

    async def packet():
        header = await reader.readexactly(5)
        return wire.unpack_frame(header + await reader.readexactly(wire.body_size(header)))

    # Reserve on the one host event loop before any await. Never replace another owner.
    split.microphone = writer
    try:
        check()
        deadline = time.monotonic() + 1.
        while not view.first_ack:  # The paint ACK travels on a different socket.
            if time.monotonic() >= deadline:
                raise PermissionError()
            await asyncio.sleep(.01)
            check()
        decoder = await asyncio.to_thread(wire.Decoder)
        await asyncio.to_thread(refresh)
        check()
        clock = wire.Clock()
        with endpoint.stream() as submit:
            check()
            await asyncio.wait_for(host._write(writer, lock, b'J', {'type': 'mic_ready'}), 3)
            while True:
                check()
                pending = asyncio.create_task(packet())
                deadline = time.monotonic() + (3 if clock.last is None else wire.GAP)
                try:
                    while not pending.done():
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise TimeoutError()
                        await asyncio.wait((pending,), timeout=min(.04, remaining))
                        check()
                        if not pending.done():
                            await asyncio.to_thread(refresh)
                    number, data = pending.result()
                finally:
                    if not pending.done():
                        pending.cancel()
                    await asyncio.gather(pending, return_exceptions=True)
                received = time.monotonic()
                if clock.accept(number, received):
                    samples = await asyncio.to_thread(decoder, data)
                    await asyncio.to_thread(refresh)
                    check()
                    if time.monotonic() - received > wire.AGE:
                        raise TimeoutError()
                    submit(samples)
                    del samples
                del data
                check()
                writer.write(wire.ack(number))
                await asyncio.wait_for(writer.drain(), wire.GAP)
    finally:
        if split.microphone is writer:
            split.microphone = None
