"""CPU libx264 only. This module never enumerates hardware or captures pixels."""
from fractions import Fraction
import os

import av
from PIL import Image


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
        frame = self.converter.reformat(av.VideoFrame.from_image(image), format='yuv420p',
                                        threads=self.workers)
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
