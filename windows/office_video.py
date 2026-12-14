"""CPU libx264 only. This module never enumerates hardware or captures pixels."""
from fractions import Fraction
import os

import av
from PIL import Image


def _pack_rgb(image, frame):
    """Pack directly into a reusable, aligned RGB plane in bounded chunks."""
    plane = frame.planes[0]
    stride = plane.line_size
    target = memoryview(plane)
    total = stride * image.height
    if (image.mode != 'RGB' or frame.format.name != 'rgb24'
            or image.size != (frame.width, frame.height)
            or stride < 3 * image.width or len(target) != total):
        raise ValueError('Unexpected RGB layout')
    image.load()
    # Same raw encoder as Image.tobytes, without its list of chunks and
    # the subsequent multi-megabyte join. Pillow's raw encoder is optional.
    encoder = Image.core.raw_encoder('RGB', 'RGB', stride, 1)
    encoder.setimage(image.im, (0, 0, *image.size))
    offset = 0
    while True:
        count, status, block = encoder.encode(256 * 1024)
        if count != len(block) or offset + count > total or status < 0 or (not status and not count):
            raise ValueError('Incomplete RGB block')
        target[offset:offset+count] = block
        offset += count
        if status:
            if status != 1 or offset != total:
                raise ValueError('Incomplete RGB frame')
            break


class H264Encoder:
    def __init__(self, width, height, fps=30, bitrate=2000000, *, low_bandwidth=False):
        if (type(width) is not int or type(height) is not int or
                not 0 < width <= 4096 or not 0 < height <= 4096 or width * height > 8847360):
            raise ValueError('Unsupported video dimensions')
        if type(fps) is not int or not 1 <= fps <= 60 or not 500000 <= bitrate <= 6000000:
            raise ValueError('Unsupported video parameters')
        self.width, self.height = width, height
        self.coded_width, self.coded_height = width + width % 2, height + height % 2
        self.index = 0
        self.codec = av.CodecContext.create('libx264', 'w')
        self.codec.width, self.codec.height = self.coded_width, self.coded_height
        self.codec.pix_fmt = 'yuv420p'
        self.codec.time_base = Fraction(1, fps)
        self.codec.framerate = Fraction(fps, 1)
        self.codec.bit_rate = int(bitrate)
        # Reuse swscale across pictures instead of starting an automatic
        # machine-wide worker pool for each RGB conversion.
        self.converter = av.video.reformatter.VideoReformatter()
        self._rgb = None
        self._pack = width * height >= 640 * 360
        self._fused_scale = True
        self.workers = 4 if width * height >= 1280 * 720 and (os.cpu_count() or 1) >= 8 else 2
        self.codec.thread_count = self.workers
        self.codec.gop_size = fps * 2
        self.codec.max_b_frames = 0
        self.codec.options = {'preset': 'veryfast', 'tune': 'zerolatency', 'profile': 'baseline',
                              'x264-params': f'repeat-headers=1:annexb=1:scenecut=0:threads={self.workers}'}
        if low_bandwidth:
            # A nominal average bitrate alone permits very large initial IDRs.
            # Bound bursts on the congested path without resizing the desktop.
            self.codec.options = {**self.codec.options, 'x264-params':
                self.codec.options['x264-params'] + ':vbv-maxrate=500:vbv-bufsize=192:vbv-init=0.85'}
        else:
            # A 2 s IDR can cost several hundred milliseconds at the average
            # bit rate. Keep one burst within MediaBudget's 64 KiB allowance,
            # reserving headroom for SPS/PPS, transport and active captures.
            kbps = int(bitrate) // 1000
            buffer = max(60, min(480, kbps * 120 // 1000))
            self.codec.options = {**self.codec.options, 'x264-params':
                self.codec.options['x264-params'] +
                f':vbv-maxrate={kbps}:vbv-bufsize={buffer}:vbv-init=0.90'}
        self.codec.open()

    def encode(self, image):
        if self.codec is None:
            raise RuntimeError('Video encoder closed')
        if image.size != (self.width, self.height):
            raise ValueError('Video dimensions changed')
        if image.mode != 'RGB':
            image = image.convert('RGB')
        if image.size != (self.coded_width, self.coded_height):
            padded = Image.new('RGB', (self.coded_width, self.coded_height))
            padded.paste(image, (0, 0))
            if self.width % 2:
                padded.paste(image.crop((self.width - 1, 0, self.width, self.height)), (self.width, 0))
            if self.height % 2:
                padded.paste(padded.crop((0, self.height - 1, self.coded_width, self.height)), (0, self.height))
            image = padded
        self._load_rgb(image)
        return self._encode(self.converter.reformat(self._rgb, format='yuv420p', threads=self.workers))

    def encode_compact(self, image):
        """Downsample only the negotiated AVC raster during RGB → YUV conversion."""
        if self.codec is None:
            raise RuntimeError('Video encoder closed')
        if (min(image.size) < 720 or max(image.size) > 4096 or image.width * image.height > 8847360
                or (self.width, self.height) != tuple(2*((side+1)//3) for side in image.size)):
            raise ValueError('Unexpected compact desktop dimensions')
        if self._fused_scale:
            try:
                self._load_rgb(image if image.mode == 'RGB' else image.convert('RGB'))
                frame = self.converter.reformat(self._rgb, width=self.width, height=self.height,
                                                format='yuv420p', interpolation='BILINEAR', threads=self.workers)
                if (frame.width, frame.height) != (self.width, self.height):
                    raise ValueError('Unsupported fused conversion')
            except (AttributeError, TypeError, ValueError, RuntimeError, av.FFmpegError):
                # No sample has been committed. Fall back once to the portable
                # conversion, never replay an AU after an encoder failure.
                self._fused_scale = False
                self.converter = av.video.reformatter.VideoReformatter()
            else:
                return self._encode(frame)
        return self.encode(image.resize((self.width, self.height), Image.Resampling.BILINEAR))

    def _load_rgb(self, image):
        if self._rgb is None or (self._rgb.width, self._rgb.height) != image.size:
            self._rgb = av.VideoFrame(*image.size, format='rgb24')
        if self._pack:
            try:
                _pack_rgb(image, self._rgb)
            except (AttributeError, TypeError, BufferError, RuntimeError, ValueError, OverflowError):
                # Different Pillow/PyAV builds can change the raw interface.
                # Replace every visible row before reusing this frame.
                self._pack = False
        if not self._pack:
            self._rgb.set_image(image)

    def _encode(self, frame):
        frame.pts = self.index
        self.index += 1
        packets = self.codec.encode(frame)
        # zerolatency/no B frames guarantees exactly one completed AU per input.
        if len(packets) != 1:
            raise RuntimeError('Unexpected delayed H.264 access unit')
        unit = bytes(packets[0])
        if not unit.startswith((b'\x00\x00\x00\x01', b'\x00\x00\x01')):
            raise RuntimeError('Encoder did not produce Annex B')
        return unit

    def close(self):
        # No pending pictures with zerolatency. Dropping the owning reference
        # releases the AVCodecContext on its single worker thread.
        self.codec = None
        self.converter = None
        self._rgb = None
