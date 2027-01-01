"""CPU-only synthetic H.264 encode/decode; never capture a real desktop."""
import io
import random

import av
import pytest
from PIL import Image, ImageDraw

from windows.office_video import H264Encoder, _pack_rgb


@pytest.mark.parametrize('size', [(642,362),(1662,1080),(1920,1080),(1081,1931)])
def test_aligned_rgbx_preserves_every_encoder_plane_including_compact(size):
    image = Image.frombytes('RGB', size, random.Random(1743).randbytes(size[0]*size[1]*3))
    def convert(format):
        frame = av.VideoFrame(*size, format=format)
        _pack_rgb(image, frame)
        assert frame.to_image().tobytes() == image.tobytes()
        reform = av.video.reformatter.VideoReformatter()
        for w,h in (size, tuple(2*((side+1)//3) for side in size)):
            result = reform.reformat(frame, width=w, height=h, format='yuv420p',
                                     interpolation='BILINEAR', threads=2)
            for plane in result.planes:
                yield b''.join(memoryview(plane)[i*plane.line_size:i*plane.line_size+plane.width]
                               for i in range(plane.height))
    assert list(convert('rgb0')) == list(convert('rgb24'))


def test_rgbx_unsupported_conversion_retries_before_committing_one_picture():
    encoder=H264Encoder(640,360)
    class Legacy:
        def reformat(self, frame, **kwargs):
            assert frame.format.name == 'rgb0'
            raise ValueError('unsupported plane')
    try:
        encoder.converter=Legacy()
        picture=Image.new('RGB',(640,360),'#239988')
        data=encoder.encode(picture)
        assert data and encoder.index==1 and not encoder._pack
        assert encoder._rgb.format.name=='rgb24' and encoder._rgb.to_image().tobytes()==picture.tobytes()
        assert encoder.encode_repeat(picture) and encoder.index==2
    finally:
        encoder.close()


@pytest.mark.parametrize('size', [(2, 2), (322, 182), (640, 360), (1278, 720), (1920, 1080)])
def test_chunked_plane_and_reuse_preserve_every_rgb_row(size):
    frame = av.VideoFrame(*size, format='rgb24')
    for n in (0, 1):
        raw = random.Random(n).randbytes(3 * size[0] * size[1])
        _pack_rgb(Image.frombytes('RGB', size, raw), frame)
        plane = frame.planes[0]
        assert Image.frombytes('RGB', size, plane, 'raw', 'RGB', plane.line_size, 1).tobytes() == raw


def test_partial_rgb_write_restores_every_source_byte_and_stays_on_fallback(monkeypatch):
    from windows import office_video
    enc = H264Encoder(641, 361)
    ref = H264Encoder(641, 361)
    ref._pack = False
    decoders = [av.CodecContext.create('h264','r') for _ in range(2)]
    failures = []
    def incompatible(image, frame):
        failures.append(1)
        memoryview(frame.planes[0])[:50] = bytes(50)
        raise ValueError('Simulated unavailable raw encoder')
    try:
        for n, image in enumerate(clip(641, 361, 6)):
            if n == 2:
                assert enc._pack
                monkeypatch.setattr(office_video, '_pack_rgb', incompatible)
            # Slice-level VBV may choose different quantizers across worker
            # schedules. Compare the actual encoder input at byte precision,
            # then verify both resulting streams decode continuously.
            a, b = enc.encode(image), ref.encode(image)
            assert enc._rgb.to_image().tobytes() == ref._rgb.to_image().tobytes()
            assert enc._rgb.to_image().crop((0,0,641,361)).tobytes() == image.tobytes()
            for decoder, packet in zip(decoders, (a,b)):
                picture, = decoder.decode(av.Packet(packet))
                assert (picture.width,picture.height) == (642,362)
                r,g,b = picture.to_image().getpixel((n*3+40,60))
                assert r>190 and 135<g<210 and b<105
        assert not enc._pack and failures == [1]
    finally:
        enc.close()
        ref.close()
    assert enc._rgb is ref._rgb is None


def clip(width=321, height=181, count=45):
    for index in range(count):
        image = Image.new('RGB', (width, height), '#18344a')
        draw = ImageDraw.Draw(image)
        for x in range(0, width, 12):
            draw.line((x, 0, x, height), fill='#425a70')
        draw.rectangle((index * 3, 20, index * 3 + 90, 130), fill='#e9aa44')
        yield image


def test_cpu_annex_b_roundtrip_odd_padding_and_synthetic_byte_comparison():
    encoder = H264Encoder(321, 181)
    decoder = av.CodecContext.create('h264', 'r')
    encoded, jpeg_bytes, decoded = [], 0, []
    for image in clip():
        unit = encoder.encode(image)
        assert unit.startswith(b'\0\0\0\1')
        encoded.append(unit)
        decoded.extend(decoder.decode(av.Packet(unit)))
        stream = io.BytesIO()
        image.save(stream, 'JPEG', quality=85, subsampling=0)
        jpeg_bytes += len(stream.getvalue())
    encoder.close()
    assert len(decoded) == 45
    assert {(frame.width, frame.height) for frame in decoded} == {(322, 182)}
    assert len(b''.join(encoded)) < jpeg_bytes  # Synthetic clip only, no real-video claim.
    assert decoded[0].key_frame and not decoded[1].key_frame
    assert decoder.profile == 'Constrained Baseline'
    encoder.close()
    with pytest.raises(RuntimeError):
        encoder.encode(next(clip()))


@pytest.mark.parametrize('width,height', [(0, 10), (4097, 10), (4096, 4096)])
def test_reject_invalid_dimensions(width, height):
    with pytest.raises(ValueError):
        H264Encoder(width, height)


def test_reject_size_change_before_encode():
    encoder = H264Encoder(80, 80)
    try:
        with pytest.raises(ValueError):
            encoder.encode(Image.new('RGB', (81, 80)))
    finally:
        encoder.close()


def test_cpu_gop_emits_periodic_idr_with_repeat_headers():
    encoder = H264Encoder(80, 80, fps=5)
    decoder = av.CodecContext.create('h264', 'r')
    frames = []
    try:
        for index in range(12):
            unit = encoder.encode(Image.new('RGB', (80, 80), (index * 10, 20, 30)))
            frames.extend(decoder.decode(av.Packet(unit)))
            if index in (0, 10):
                # Periodic IDRs are independently decodable with in-band SPS/PPS.
                independent = av.CodecContext.create('h264', 'r').decode(av.Packet(unit))
                assert len(independent) == 1 and independent[0].key_frame
        assert [index for index, frame in enumerate(frames) if frame.key_frame] == [0, 10]
    finally:
        encoder.close()


@pytest.mark.parametrize('strategy,limit,sampling,expected', [
    ('auto', 4096, 60, 45), ('video', 4096, 60, 60),
    ('video', 4096, 48, 45), ('auto', 4096, 35, 30),
    ('auto', 2048, 60, 30), ('video', 512, 60, 30)])
def test_rate_control_only_accelerates_on_high_bandwidth_and_healthy_feedback(
        strategy, limit, sampling, expected):
    from windows.office_adaptive import AdaptiveEncoder, VIDEO_HEADER
    e = AdaptiveEncoder(enable_video=True)
    e.configure_strategy(strategy, limit)
    e.policy.fps, e.policy.quality = sampling, 92
    image = Image.new('RGB', (640, 360), (130, 34, 180))
    cursor = (0, 0, False)
    try:
        _, first = e._h264(image, cursor, 0)[0]
        assert first[1] == 3
        assert e.video_encoder.codec.framerate == e.video_fps == expected
        e.policy.fps = 30
        assert e._h264(image, cursor, .05)[0][1][1] == 2
        assert e.video_fps == expected
        _, next_packet = e._h264(image, cursor, 2.01)[0]
        assert next_packet[1] == (2 if expected == 30 else 3)
        assert e.video_fps == 30
        e.policy.drained(65536, .8)
        _, recovery = e._h264(image, cursor, 2.02)[0]
        assert recovery[1] == 3 and e.video_parameters[2] == 500000
        assert e.video_fps == 30
        picture, = av.CodecContext.create('h264', 'r').decode(av.Packet(recovery[VIDEO_HEADER.size:]))
        assert (picture.width, picture.height) == image.size
    finally:
        e.close()

@pytest.mark.parametrize('source,target', [((1920,1080),(1280,720)),((1081,1931),(720,1288))])
def test_scaled_video_conversion_fuses_resize_without_changing_native_canvas(source,target,monkeypatch):
    encoder=H264Encoder(*target,bitrate=2000000)
    decoder=av.CodecContext.create('h264','r')
    original=Image.Image.resize
    calls=[]
    def capture(self,*args,**kwargs):
        calls.append((self.size,args[0]))
        return original(self,*args,**kwargs)
    monkeypatch.setattr(Image.Image,'resize',capture)
    try:
        data=Image.new('RGB',source,'#c13070')
        ImageDraw.Draw(data).rectangle((source[0]//2,source[1]//2,*source), fill='#2266dd')
        expected=data.tobytes()
        for n in range(4):
            if n==2:
                class WithoutScale:
                    def reformat(self,*args,**kwargs):
                        raise TypeError("simulated older conversion library")
                encoder.converter=WithoutScale()
            compressed=encoder.encode_compact(data)
            decoded,=decoder.decode(av.Packet(compressed))
            assert (decoded.width,decoded.height)==target
            assert data.tobytes()==expected
            assert calls==[(source,target)]*max(0,n-1)
            for fraction in (.25,.75):
                color=decoded.to_image().getpixel(tuple(round(fraction*i) for i in target))
                before=data.getpixel(tuple(round(fraction*i) for i in source))
                assert max(abs(a-b) for a,b in zip(color,before))<=13
        with pytest.raises(ValueError):
            encoder.encode_compact(Image.new('RGB',(256,256),'black'))
    finally:
        encoder.close()

def test_mobile_auto_avc_cadence_uses_new_pictures_not_capture_ticks(monkeypatch):
    from windows.office_adaptive import AdaptiveEncoder
    encoder=AdaptiveEncoder(enable_video=True)
    encoder.mobile_tiles=True
    encoder.configure_strategy('auto',4096)
    encoder.policy.fps,encoder.policy.quality=60,92
    monkeypatch.setattr(H264Encoder,'encode',lambda *args:b'unit')
    desktop=Image.new('RGB',(640,360),'orange')
    try:
        for i in range(150):
            picture=encoder._h264(desktop,(0,0,False),i/30)[0][1]
            assert encoder.video_fps==30
            assert picture[1]==(3 if not i else 2), 'Stable 30 Hz must not reconfigure every two seconds'
        for i in range(180):
            encoder._h264(desktop,(0,0,False),5+i/60)
        assert encoder.video_fps==45, 'Keep more bandwidth for sustained high refresh'
        for i in range(120):
            encoder._h264(desktop,(0,0,False),8+i/30)
        assert encoder.video_fps==30
    finally:
        encoder.close()
