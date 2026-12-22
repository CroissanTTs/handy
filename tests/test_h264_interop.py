"""CPU-generated synthetic Annex-B crosses the exact Android parser."""
from PIL import Image
from tests.test_office_server import java_classes
from windows.office_video import H264Encoder
from windows.office_adaptive import VIDEO_HEADER


def test_cpu_h264_native_odd_size_and_predictive_frames_parse_on_android(java_classes,tmp_path):
    encoder=H264Encoder(321,181)
    try:
        for index in range(4):
            image=Image.new('RGB',(321,181),(index*30,70,110))
            access=encoder.encode(image)
            packet=VIDEO_HEADER.pack(1,3 if index==0 else 2,index+10,321,181,7,9,True,len(access))+access
            path=tmp_path/('h264-'+str(index)+'.bin');path.write_bytes(packet)
            assert java_classes('com.limelight.control.OfficeVideoFrameTest',path).strip()==f'{index+10}:321:181:{str(index==0).lower()}'
    finally: encoder.close()


def test_mac91_odd_width_keeps_last_column_and_cursor_on_pc_and_android(java_classes, tmp_path):
    """Mac 91 edge marker geometry, generated locally by the CPU encoder."""
    from windows.pc_desktop import Decoder

    size = (1661, 1080)
    encoder = H264Encoder(*size, fps=60, bitrate=4_000_000)
    decoder = Decoder(source_platform='macos')
    paths, expected = [], []
    try:
        for i in range(8):
            gray = 28 + i * 28
            edge = 20 if i % 2 else 235
            image = Image.new('RGB', size, (gray,) * 3)
            image.paste((255-edge,) * 3, (0, 1079, 1660, 1080))
            image.paste((edge,) * 3, (1660, 0, 1661, 1080))
            data = encoder.encode(image)
            raw = VIDEO_HEADER.pack(1, 2 + (i == 0), i+1, *size, 1660, 1079, True, len(data)) + data
            path = tmp_path / f'edge-{i}.bin'
            path.write_bytes(raw)
            paths.append(path)
            expected.append(f'{i+1}:1661:1080:1660:1079:{str(i == 0).lower()}')

            seq, visible, cursor = decoder.decode(b'H', raw)
            assert seq == i+1 and cursor == (1660, 1079, True)
            assert visible.size == size
            assert decoder._native_frame.key_frame == (i == 0)
            coded = decoder._native_frame.to_image()
            assert coded.size == (1662, 1080)
            for y in range(1072, 1080):
                for x in range(1646, 1662):
                    target = edge if x >= 1660 else 255-edge if y == 1079 else gray
                    assert max(abs(c-target) for c in coded.getpixel((x, y))) <= 22, (i, x, y)
                    if x < 1661:
                        assert max(abs(c-target) for c in visible.getpixel((x, y))) <= 22, (i, x, y)
            for detail in (False, True):
                method = Image.Resampling.HAMMING if detail else Image.Resampling.BILINEAR
                preview = decoder.preview((831, 540), text_detail=detail)
                assert preview.tobytes() == visible.resize((831, 540), method).tobytes()
    finally:
        encoder.close()
    rows = java_classes('com.limelight.control.OfficeVideoFrameTest', '--edges', *paths)
    assert rows.splitlines() == expected
