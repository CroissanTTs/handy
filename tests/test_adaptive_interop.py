"""Synthetic Python JPEG/F packets accepted by the Android-independent Java parser."""
import json
from PIL import Image, ImageDraw

from tests.test_office_server import java_classes
from tests.test_office_delta import Decoder
from windows.office_adaptive import AdaptiveEncoder


def test_native_2560_desktop_visual_and_lossless_refinement_interoperate(java_classes, tmp_path):
    image = Image.new('RGB', (2560, 1080), '#172033')
    draw = ImageDraw.Draw(image)
    for row in range(40):
        draw.text((32, 12 + 25 * row), 'Synthetic AI output with repeating animation ' + str(row), fill='white')
        draw.rectangle((1100, 12 + 25 * row, 1600, 30 + 25 * row), fill=(row * 6, 120, 190))
    encoder = AdaptiveEncoder()
    kind, payload = encoder.encode(image, (123, 456, True), now=0)[0]
    assert kind == b'V' and len(payload) <= 1048576
    file = tmp_path / 'visual.bin'
    file.write_bytes(payload)
    metadata = json.loads(java_classes('OfficeFrameTest', '--visual', file))
    assert (metadata['width'], metadata['height']) == image.size
    assert metadata['reset'] and metadata['last'] and metadata['cursorVisible']
    assert metadata['patches'][0][:5] == [0, 0, 2560, 1080, 0]
    previous = metadata['sequence']
    packets = encoder.encode(image, (123, 456, True), now=.4)
    assert packets and packets[0][0] == b'F'
    for index, (kind, payload) in enumerate(packets):
        assert kind == b'F' and len(payload) <= 65536
        file = tmp_path / ('refine-' + str(index) + '.bin')
        file.write_bytes(payload)
        metadata = json.loads(java_classes('OfficeFrameTest', file))
        assert metadata['sequence'] == (previous + 1) & 0xffffffff
    restored = Decoder().apply([payload for _, payload in packets])
    assert restored.tobytes() == image.tobytes()
