"""CPU-only compact stream, Java parser, local TLS and native PNG recovery."""
import socket
import ssl
import struct

import av
import pytest
from PIL import Image

from tests.test_office_server import service, java_classes, send, receive, until, FakeCapture
from tests.test_office_session_v3 import configured, setup
from windows.office_adaptive import AdaptiveEncoder, SCALED_VIDEO_HEADER
from windows.office_server import _view_config, SPATIAL_ALPN, ProtocolError


def compact(**kwargs):
    base = configured(role='display', display=True, video=True, strategy='auto', video_scale='compact')
    return dict(base, **kwargs)


def test_compact_requires_negotiated_video_display():
    assert _view_config(compact(), True, spatial=True) == compact()
    with pytest.raises(ProtocolError):
        _view_config(compact(), True)
    for changes in (dict(video_scale=True), dict(video_scale='720p'), dict(display=False),
                    dict(strategy='office'), dict(video=False), dict(role='controller')):
        with pytest.raises(ProtocolError):
            _view_config(compact(**changes), True, spatial=True)


def test_compact_real_h264_native_coordinates_repair_and_parser(java_classes,tmp_path):
    encoder=AdaptiveEncoder(enable_video=True)
    encoder.configure_strategy('video',1024,True)
    image=Image.new('RGB',(1920,1080))
    cursor=(1919,1079,True)
    decoder=av.CodecContext.create('h264','r')
    try:
        assert encoder.encode(image,cursor,now=10)[0][0]==b'V'
        for i in range(2):
            image=Image.effect_noise(image.size,50).convert('RGB')
            [(kind,body)]=encoder.encode(image,cursor,now=11+i*.1)
            assert kind==b'H'
            assert encoder.video_parameters==(1280,720,500000)
            assert SCALED_VIDEO_HEADER.unpack_from(body)[:10]==(2,3-i,2+i,1920,1080,*cursor,1280,720)
            [decoded]=decoder.decode(av.Packet(body[SCALED_VIDEO_HEADER.size:]))
            assert (decoded.width,decoded.height)==(1280,720)
            packet=tmp_path/'compact.bin'
            packet.write_bytes(body)
            parsed=java_classes('com.limelight.control.OfficeVideoFrameTest','--compact',packet)
            assert parsed.strip()==f'1920:1080:1280:720:1919:1079:{str(i==0).lower()}'
        # A cheap stationary page must restore the complete original raster.
        image=Image.new('RGB',image.size,'#ddeeff')
        encoder.encode(image,cursor,now=12)
        encoder.encode(image,cursor,now=12.1)
        repair=encoder.encode(image,cursor,now=14.2)
        assert repair[0][0]==b'F' and repair[0][1][1]&1
        assert struct.unpack_from('!HH',repair[0][1],6)==image.size
        assert encoder.encode(image,cursor,now=15)==[]
    finally:
        encoder.close()


def test_negotiated_session_switches_without_resizing_desktop(service):
    receiver,_,auth,_,_,_,path=service
    setup(receiver)
    class Motion(FakeCapture):
        async def read(self):
            return Image.effect_noise((1280,720),45).convert('RGB'),(1279,719,True)
    receiver.capture_factory=Motion
    context=ssl.create_default_context(cafile=str(path/'credentials/cert.pem'))
    context.check_hostname=False
    context.set_alpn_protocols([SPATIAL_ALPN])
    with context.wrap_socket(socket.create_connection(('127.0.0.1',receiver.port),timeout=6),
                             server_hostname='localhost') as sock:
        assert sock.selected_alpn_protocol()==SPATIAL_ALPN
        auth(sock,{'codec':'adaptive-v3'})
        send(sock,compact(rate_kbps=4096))
        until(sock,'ready')
        def next_video(version):
            for _ in range(45):
                kind,body=receive(sock)
                if kind not in (b'V',b'F',b'H'):continue
                if body[1]&2:send(sock,dict(type='ack',sequence=struct.unpack_from('!I',body,2)[0]))
                if kind==b'H' and body[0]==version:
                    assert struct.unpack_from('!HHHH',body,6)==(1280,720,1279,719)
                    return body
            pytest.fail('no requested video')
        assert struct.unpack_from('!HH',next_video(2),15)==(854,480)
        native=compact(rate_kbps=4096)
        del native['video_scale']
        send(sock,native)
        assert next_video(1)[1]==3
