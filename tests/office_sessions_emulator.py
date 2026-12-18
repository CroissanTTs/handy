"""Opt-in Handy AVD smoke. Two private hosts, generated pixels and fake input only."""
import argparse
import asyncio
from base64 import b64decode, b64encode
from contextlib import ExitStack, contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding

from tests.office_emulator_benchmark import Lab, OFFICE
from tests.test_office_server import service
from tests.test_office_session_v3 import setup
from windows import device_profiles


class Record:
    def __init__(self, fixture):
        host = self.host = fixture[0]
        self.auth, self.switches, self.frames, self.pings, self.acks = [], [], [], [], []
        self.boundaries = []
        incoming, outgoing = host._read, host._write

        async def read(reader, *args, **kwargs):
            packet = await incoming(reader, *args, **kwargs)
            if packet['type']=='auth':
                self.auth.append(packet['codec'])
            if packet['type']=='ack':
                self.acks.append(packet['sequence'])
            return packet

        async def write(writer, lock, kind, value, queued=None, **kwargs):
            def sent():
                now = time.perf_counter()
                if kind in (b'F', b'V', b'H'):
                    self.frames.append((now, int.from_bytes(value[2:6], 'big'), bool(value[1]&1), len(value)+5))
                elif kind == b'J' and value['type']=='display_paused':
                    # The reset packet may have the same wall-clock tick as the
                    # resume receipt. Index delivered packets in writer order.
                    self.boundaries.append(len(self.frames))
                    self.switches.append((now,value['paused']))
                elif kind == b'J' and value['type']=='ping':
                    self.pings.append((now,id(writer)))
                if queued is not None:
                    queued()
            return await outgoing(writer,lock,kind,value,queued=sent,**kwargs)

        host._read, host._write = read, write


async def exercise(lab, a, b, options):
    # All debug builds use one fixed port. Only new AVD sockets arriving
    # between the confirmed A and B pauses are routed to B. The A sockets
    # remain connected to A, including the TLS input heartbeat.
    async def copy(source, target):
        while chunk := await source.read(65536):
            target.write(chunk)
            await target.drain()

    async def forward(reader, writer):
        server = b if a.switches and not b.switches else a
        peer = None
        tasks = []
        try:
            source, peer = await asyncio.open_connection('127.0.0.1', server.host.port)
            tasks = [asyncio.create_task(copy(reader,peer)), asyncio.create_task(copy(source,writer))]
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for job in tasks:
                job.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
            writer.close()
            if peer:
                peer.close()

    async with await asyncio.start_server(forward,'127.0.0.1',0) as switch:
        port = switch.sockets[0].getsockname()[1]
        lab.execute('reverse','--no-rebind',OFFICE,'tcp:'+str(port))
        try:
            info = await asyncio.to_thread(lab.instrument,'sessions',**options)
            assert info.get('sessions') == 'true'
        finally:
            lab.execute('reverse','--remove',OFFICE)


def check(lab):
    der = b64decode(lab.instrument('identity')['testPublic'], validate=True)
    cert = x509.load_der_x509_certificate(der)
    user = dict(name='Handy AVD',enabled=True,cert=cert.public_bytes(Encoding.PEM).decode('ascii'))
    options = {}
    with ExitStack() as stack:
        root = Path(stack.enter_context(TemporaryDirectory()))
        stack.enter_context(patch.object(device_profiles,'_local','tower'))

        def endpoint(key):
            directory = root/key
            directory.mkdir()
            fixture = stack.enter_context(contextmanager(service.__wrapped__)(directory))
            assert fixture[0].host=='127.0.0.1'
            setup(fixture[0])
            (directory/'paired-state.json').write_text(json.dumps({'root':{'named_devices':[user]}}),encoding='utf8')
            options[key] = b64encode((directory/'host.der').read_bytes()).decode('ascii')
            return Record(fixture)

        a, b = endpoint('alpha'), endpoint('beta')
        assert options['alpha'] != options['beta']
        try:
            asyncio.run(exercise(lab, a, b, options))
        finally:
            for side in (a,b):
                print('test lanes',side.auth,'pause receipts',[v for _,v in side.switches],
                      'media packets',len(side.frames),'ACKs',len(side.acks))
        streams = lambda side:[codec for codec in side.auth if codec in ('adaptive-v3','adaptive-v4','input-v1')]
        assert streams(a)==['adaptive-v4','input-v1'] and streams(b)==['adaptive-v4']
        assert [v for _,v in a.switches]==[True,False,True] and [v for _,v in b.switches]==[True]
        start,end = [t for t,_ in a.switches[:2]]
        assert end-start>=15 and b.switches[0][0]<end
        before,after,closed = a.boundaries
        assert 0 < before == after < closed == len(a.frames)
        pings = [writer for t,writer in a.pings if start<t<end]
        assert len(set(pings))==2
        last, first = a.frames[before-1], a.frames[after]
        assert first[2] and first[1]==(last[1]+1)%2**32 and first[1] in a.acks
        assert b.boundaries == [len(b.frames)]
        print('Android UI A-B-A OK, paused',round(end-start,2),'s, 0 media bytes, heartbeats',len(pings),
              'resumed at',first[1],'and closed B separately')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--serial',required=True)
    parser.add_argument('--server-port',required=True,type=int)
    args = parser.parse_args()
    check(Lab(args.serial,args.server_port))
