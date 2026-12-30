"""A mock local console, a real TLS viewer and a disposable sign-in -> desktop handoff."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import socket
import struct
import threading

import pytest

from tests.test_login_console import update
from tests.test_office_server import FakeCapture, FakeInput, service
from tests.test_pc_remote import approved, wait_for
from tests.test_office_session_v2 import setup_display
from windows.pc_client import Peer
from windows.login_console import _challenge_response
from windows.login_receiver import LoginReceiver
from windows.login_service import open_console, run_sign_in
from windows.login_system import AccessFiles, INSTALL, Installation, marker
from windows.office_server import OfficeReceiver
from windows.pc_desktop import Desktop, configuration


def read(peer, length):
    data = b''
    while len(data) < length:
        more = peer.recv(length-len(data))
        if not more:
            raise EOFError()
        data += more
    return data


def provider(peer, events):
    with peer:
        peer.settimeout(10)
        version = b'RFB 003.008\n'
        peer.sendall(version)
        assert read(peer,12) == version
        peer.sendall(b'\x01\x02')
        assert read(peer,1) == b'\x02'
        peer.sendall(bytes(range(16)))
        assert read(peer,16) == _challenge_response(b'testonly', bytes(range(16)))
        peer.sendall(bytes(4))
        assert read(peer,1) == b'\x01'
        peer.sendall(struct.pack('!HH16xI',128,96,0))
        assert read(peer,20) == struct.pack('!B3xBBBBHHHBBB3x',0,32,24,0,1,255,255,255,16,8,0)
        assert read(peer,12) == struct.pack('!BBHii',2,0,2,0,-223)
        assert read(peer,10) == struct.pack('!BBHHHH',3,0,0,0,128,96)
        # Only the green test pattern may be delivered, never server cut text.
        peer.sendall(struct.pack('!B3xI',3,4)+b'test'+update(0,0,128,96,b'\x23\xa8\x07\x00'*(128*96)))
        while True:
            try:
                typ = read(peer,1)[0]
                if typ == 3:
                    read(peer,9)
                    continue
                if typ == 4:
                    down, sym = struct.unpack('!B2xI',read(peer,7))
                    events.append(('key',down,sym))
                elif typ == 5:
                    events.append(('mouse',*struct.unpack('!BHH',read(peer,5))))
                else:
                    raise AssertionError('Unexpected provider operation')
            except (EOFError,ConnectionError):
                return


@pytest.mark.parametrize('split', [True,False])
@pytest.mark.parametrize('end', ['logon','disable'])
def test_console_bound_to_identity_then_port_is_available_again(service, split, end):
    old,*_,data=service
    peer=approved(service,clipboard=True)
    port,pin=old.port,old._host_hash
    old.stop()
    cfg=Installation(data,pin,'a'*32,'S-1-5-80-11-22-33-44-55',5900,INSTALL)
    acl=AccessFiles(lambda *_:None)
    acl.enable(cfg)
    guard,stop=threading.Event(),threading.Event()
    guard.set()
    events,hosts=[],[]
    def endpoint(*args):
        h=LoginReceiver(*args,host='127.0.0.1',port=port)
        hosts.append(h)
        return h
    client,server=socket.socketpair()
    with closing(client), closing(server), ThreadPoolExecutor(4) as jobs:
        client.settimeout(3)
        def open_local(current):
            return open_console(current, port=lambda:5900,connect=lambda n:client,key=lambda _:b'testonly')
        run=jobs.submit(run_sign_in,cfg,stop,guard.is_set,receiver=endpoint,opener=open_local)
        desk=Desktop(peer,ack_on_paint=True,split=split,device_hints=True)
        try:
            wait_for(lambda:hosts and hosts[0].listening)
            fake=jobs.submit(provider,server,events)
            connected=jobs.submit(desk.run,configuration(adapt=True))
            seq,picture,_=desk.frames.get(timeout=6)
            assert picture.size==(128,96) and picture.getpixel((60,60))[1]>146
            assert desk.receiver.login and desk.presented(seq)
            wait_for(lambda: not desk.waiting_for_frame)
            for down in (True,False):
                desk.send(dict(type='key',code=0x139,down=down))
                desk.send(dict(type='pointer_button',button=1,x=4095,y=4095,down=down))
            wait_for(lambda:('key',0,32) in events and ('mouse',1,127,95) in events)
            if end=='disable':
                marker(cfg).unlink()
            else:
                guard.clear()
            run.result(timeout=6)
            fake.result(timeout=4)
            assert not hosts[0].listening
            connected.exception(timeout=6)
        finally:
            stop.set()
            guard.clear()
            desk.cancel()
            client.close()
            server.close()
            run.result(timeout=6)
            acl.disable(cfg)
        # Reuse the same endpoint and saved pairing without a second pairing prompt.
        normal=OfficeReceiver(data,host='127.0.0.1',port=port,capture_factory=FakeCapture,input_factory=FakeInput)
        setup_display(normal)
        # Desktop.cancel permanently retires its transport. A new attempt uses the
        # persisted identity and pin, never the old transport or queued input.
        reconnect=Peer(peer.data,peer.address,peer.port)
        fresh=Desktop(reconnect,ack_on_paint=True,split=split)
        normal.start()
        try:
            reconnect.prepare(lambda _:None)
            again=jobs.submit(fresh.run,configuration())
            assert fresh.presented(fresh.frames.get(timeout=6)[0])
            assert not fresh.receiver.login and not normal.pc_pairs.reviews()
        finally:
            fresh.cancel()
            normal.stop()
            if 'again' in locals():
                again.exception(timeout=6)
