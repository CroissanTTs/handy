"""JVM OfficeConnection -> actual Python TLS endpoint with fake desktop, power and login pixels."""
from concurrent.futures import ThreadPoolExecutor
import asyncio
import subprocess
import threading

import pytest

from tests.test_android_pc import JDK, _visit_android, host, java
from tests.test_android_unattended import unattended
from tests.test_login_receiver import ImageSource
from tests.test_office_server import service
from tests.test_office_session_v2 import setup_display
from tests.test_pc_remote import wait_for
from tests.test_unattended import gate
from windows import pc_pairing
from windows.login_receiver import LoginReceiver


@pytest.mark.parametrize('family', ['rsa','split'])
@pytest.mark.parametrize('op', ['Restart','Login'])
def test_android_calls_a_real_handy_endpoint(service, unattended, family, op):
    receiver,*_,directory=service
    setup_display(receiver)
    if family=='split':
        host(directory, 'other')
        _visit_android(unattended,receiver,'saveSelection',name='Handy Android v2',
                       access=pc_pairing.Access(control=True,files=True,clipboard=True))
    gate_open=threading.Event()
    gate_open.set()
    countdown,state,power=gate()
    source=ImageSource()
    if op=='Login':
        receiver.stop()
        receiver=LoginReceiver(directory,receiver._host_hash,gate_open.is_set,lambda:source,
                               host='127.0.0.1',port=receiver.port)
        receiver.start()
    else:
        receiver.restart=countdown
        state.enabled=True
        # ACKs and actions are on separate TLS connections. Force a valid
        # action to overtake its display ACK, as can happen even on loopback.
        original_read=receiver._read
        async def reordered(reader):
            value=await original_read(reader)
            if value.get('type')=='ack':
                await asyncio.sleep(.18)
                assert not countdown.pending
            return value
        receiver._read=reordered
    with ThreadPoolExecutor(1) as pool:
        task=pool.submit(subprocess.run,[JDK/'java.exe','-Dtest.sdk=33','-cp',unattended,
                         'com.limelight.control.OfficeUnattendedTest',directory,str(receiver.port),family+op],
                         check=True,timeout=21)
        try:
            if op=='Login':
                wait_for(lambda:task.done() or len(source.events)>=7,seconds=8)
                if task.done():
                    task.result()
                assert sum(e['type']=='key' for e in source.events)==6
                assert all(e['type'] in ('key','move_abs','move') for e in source.events)
                gate_open.clear()
            else:
                wait_for(lambda:task.done() or countdown.pending,seconds=8)
                if task.done():
                    task.result()
                assert countdown.tick()==30
                state.now=30
                assert countdown.tick()=='sent' and power==[1]
        finally:
            receiver.stop()
        task.result(timeout=8)
        assert not receiver.pc_pairs.reviews()
