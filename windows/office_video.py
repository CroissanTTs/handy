"""CPU libx264 only. This module never enumerates hardware or captures pixels."""
from fractions import Fraction
import os

import av
from av.codec.context import Flags
from PIL import Image


def _pack_rgb(image, frame):
    """Pack an aligned RGB plane without a frame-sized Python byte string."""
    plane = frame.planes[0]
    stride = plane.line_size
    target = memoryview(plane)
    total = stride * image.height
    fmt = frame.format.name
    channels = 4 if fmt == 'rgb0' else 3
    if (image.mode != 'RGB' or fmt not in ('rgb24', 'rgb0')
            or image.size != (frame.width, frame.height)
            or stride < channels * image.width or len(target) != total):
        raise ValueError('Unexpected RGB layout')
    image.load()
    # Same raw encoder as Image.tobytes, without its list of chunks and
    # the subsequent multi-megabyte join. Pillow's raw encoder is optional.
    # Pillow already stores RGB in four-byte pixels. FFmpeg's rgb0 ignores
    # that fourth byte, avoiding a separate per-pixel 4 -> 3 shuffle.
    encoder = Image.core.raw_encoder('RGB', 'RGBX' if channels == 4 else 'RGB', stride, 1)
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
    def __init__(self, width, height, fps=30, bitrate=2000000, *, low_bandwidth=False,
                 rolling_refresh=False):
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
        # A four-second sweep leaves more bits for fine moving patterns.
        # Hard resets still start a new independently decodable stream.
        self.codec.gop_size = fps * (4 if rolling_refresh else 2)
        self.codec.max_b_frames = 0
        params = f'repeat-headers={0 if rolling_refresh else 1}:annexb=1:scenecut=0:threads={self.workers}'
        kbps = 500 if low_bandwidth else int(bitrate) // 1000
        buffer = 192 if low_bandwidth else max(60, kbps * 120 // 1000)
        initial = '0.85' if low_bandwidth else '0.90'
        if rolling_refresh:
            # An ordered mobile stream starts from an independent IDR on each
            # reset. During playback renew the picture in strips. A periodic
            # full IDR discards all the detail built up by the previous frames.
            params += ':intra-refresh=1'
            # x264 otherwise repeats SPS/PPS on each recovery point, which
            # has P slices. The wire format permits parameter sets only on
            # an IDR. Keep them out of band until the first access unit.
            self.codec.flags |= Flags.global_header
            # At 500 kbit/s the normal VBV holds only 7.5 kB. For 2560x1080
            # even a nearly solid grey IDR can exceed that. Reserve space for
            # the initial IDR based on the actual coded raster (24 bits per
            # 16x16 block). Keep both the rate cap and media budget intact.
            blocks = ((width + 15) // 16) * ((height + 15) // 16)
            floor = (24 * blocks + 999) // 1000
            if floor > 480:
                # At UHD even this allowance exceeds our burst. Give complex
                # areas of the first frame more weight within the same cap.
                params += ':aq-mode=2:qcomp=0.85'
            buffer = max(buffer, floor)
        # Leave headroom in the 64 KiB burst for headers and active captures.
        buffer = min(480, buffer)
        params += f':vbv-maxrate={kbps}:vbv-bufsize={buffer}:vbv-init={initial}'
        self.codec.options = {'preset': 'veryfast', 'tune': 'zerolatency', 'profile': 'baseline',
                              'x264-params': params}
        self.codec.open()
        self._headers = self.codec.extradata if rolling_refresh else b''
        if rolling_refresh and not self._headers:
            raise RuntimeError('Missing H.264 parameter sets')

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
        try:
            frame = self.converter.reformat(self._rgb, format='yuv420p', threads=self.workers)
        except (AttributeError, TypeError, ValueError, RuntimeError, av.FFmpegError):
            if self._rgb.format.name != 'rgb0':
                raise
            # No access unit has been submitted. Retry the conversion only.
            self._pack = False
            self._rgb = None
            self.converter = av.video.reformatter.VideoReformatter()
            self._load_rgb(image)
            frame = self.converter.reformat(self._rgb, format='yuv420p', threads=self.workers)
        return self._encode(frame)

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

    def encode_repeat(self, image):
        """Owner proved the last full-size source is identical, only its pointer moved."""
        if self._rgb is None or (self._rgb.width, self._rgb.height) != (self.coded_width, self.coded_height):
            return self.encode(image)
        if self.codec is None or image.size != (self.width, self.height):
            raise ValueError('Expected the active video raster')
        return self._encode(self.converter.reformat(self._rgb, format='yuv420p', threads=self.workers))

    def _load_rgb(self, image):
        if self._pack:
            try:
                if self._rgb is None or (self._rgb.width, self._rgb.height) != image.size:
                    self._rgb = av.VideoFrame(*image.size, format='rgb0')
                _pack_rgb(image, self._rgb)
                return
            except (AttributeError, TypeError, BufferError, RuntimeError, ValueError, OverflowError, av.FFmpegError):
                # Different Pillow/PyAV builds can change the raw interface.
                # Replace every visible row before reusing this frame.
                self._pack = False
                self._rgb = None
        if (self._rgb is None or (self._rgb.width, self._rgb.height) != image.size
                or self._rgb.format.name != 'rgb24'):
            self._rgb = av.VideoFrame(*image.size, format='rgb24')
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
        return self._headers + unit if self.index == 1 else unit

    def release_scratch(self):
        # Only an RGB staging plane. This is never a YUV reference or a
        # visible surface. _load_rgb fully repopulates it before encoding.
        self._rgb = None

    def close(self):
        # No pending pictures with zerolatency. Dropping the owning reference
        # releases the AVCodecContext on its single worker thread.
        self.codec = None
        self.converter = None
        self._rgb = None
