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
