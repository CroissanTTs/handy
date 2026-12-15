"""Offline CPU inference. Only the private helper process loads the pinned runtime."""
import array
import base64
import ctypes as c
import hashlib
import os
from pathlib import Path
import stat
import sys
import tempfile

SAMPLE_RATE = 16000
MAX_SECONDS = 25
ASSETS = {
    'onnxruntime.dll': '756c938b0f2d14c45c7ad469c6429041d7e905ee6c6ad6049aa67ce937567e97',
    'sherpa-onnx-c-api.dll': '218740d80a0968ef7aafedf98726a0750bb93779e977646e71231ab8c0da7977',
    'base-decoder.int8.onnx': '9759d217388a01b3a4c7c15533201067b48ae819c4daafc8624e64b9409dc02d',
    'base-encoder.int8.onnx': '0b8fb1304b6109976038efff5ace81720e00386f3ff6b54ee8c75291ca0a1e11',
    'base-tokens.txt': 'b34b360dbb493e781e479794586d661700670d65564001f23024971d1f2fa126',
}


def installation():
    return (Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parents[1]) / 'voice'


def verify(folder):
    folder = Path(folder)
    for name, expected in ASSETS.items():
        path = folder / name
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or getattr(info,'st_file_attributes',0) & 0x400
                or info.st_size > 150_000_000):
            raise ValueError('语音组件无效')
        digest = hashlib.sha256()
        with path.open('rb') as f:
            for chunk in iter(lambda:f.read(1024*1024), b''):
                digest.update(chunk)
        if digest.hexdigest() != expected:
            raise ValueError('语音组件校验失败')


def _token_bytes(raw):
    """sherpa-onnx 1.13.2 drops incomplete UTF-8 before joining Whisper tokens."""
    try:
        text = raw.decode('utf-8')
        if '\0' not in text and not any(0xe000 <= ord(ch) < 0xe100 for ch in text):
            return raw
    except UnicodeDecodeError:
        pass
    # Escape the entire token, including naturally occurring marker characters.
    return ''.join(chr(0xe000 + byte) for byte in raw).encode('utf-8')


def _vocabulary(folder):
    # Verify the precise bytes being transformed, even after verify(folder).
    path = folder / 'base-tokens.txt'
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
        raise ValueError('语音组件无效')
    with path.open('rb') as stream:
        source = stream.read(1024 * 1024 + 1)
    if hashlib.sha256(source).hexdigest() != ASSETS[path.name]:
        raise ValueError('语音组件校验失败')
    result = bytearray()
    for index, line in enumerate(source.splitlines()):
        token, number = line.split()
        if number != str(index).encode('ascii'):
            raise ValueError('语音组件词表无效')
        if token != b'=':
            raw = base64.b64decode(token, validate=True)
            safe = _token_bytes(raw)
            if safe != raw:
                token = base64.b64encode(safe)
        result.extend(token + b' ' + number + b'\n')
    # Identical to apple_vocabulary for the locked multilingual base model.
    if hashlib.sha256(result).hexdigest() != 'c99f344caec505d16c7691993d5cfee88c69c9d488fd8bb15a6421f60857d4cb':
        raise ValueError('语音组件词表无效')
    return bytes(result)


def _restore_text(message):
    """Undo escapes exactly once. Decode the joined byte stream without dropping malformed bytes."""
    restored = bytearray()
    try:
        for ch in message.decode('utf-8'):
            if 0xe000 <= ord(ch) < 0xe100:
                restored.append(ord(ch) - 0xe000)
            else:
                restored.extend(ch.encode('utf-8'))
        text = restored.decode('utf-8').strip()
    except UnicodeDecodeError:
        raise ValueError('识别结果无效') from None
    if 0 in restored or not text or len(text.encode('utf-8')) > 16384:
        raise ValueError('识别结果无效')
    return text


# C ABI from sherpa-onnx v1.13.2, sherpa-onnx/c-api/c-api.h (Apache-2.0).
# Layout includes disabled model families, since the C struct passes them by value.
class _FeatureConfig(c.Structure):
    _fields_ = [
        ('sample_rate', c.c_int32),
        ('feature_dim', c.c_int32),
    ]


class _TransducerModelConfig(c.Structure):
    _fields_ = [
        ('encoder', c.c_char_p),
        ('decoder', c.c_char_p),
        ('joiner', c.c_char_p),
    ]


class _ParaformerModelConfig(c.Structure):
    _fields_ = [
        ('model', c.c_char_p),
    ]


class _NemoEncDecCtcModelConfig(c.Structure):
    _fields_ = [
        ('model', c.c_char_p),
    ]


class _WhisperModelConfig(c.Structure):
    _fields_ = [
        ('encoder', c.c_char_p),
        ('decoder', c.c_char_p),
        ('language', c.c_char_p),
        ('task', c.c_char_p),
        ('tail_paddings', c.c_int32),
        ('enable_token_timestamps', c.c_int32),
        ('enable_segment_timestamps', c.c_int32),
    ]


class _TdnnModelConfig(c.Structure):
    _fields_ = [
        ('model', c.c_char_p),
    ]


class _SenseVoiceModelConfig(c.Structure):
    _fields_ = [
        ('model', c.c_char_p),
        ('language', c.c_char_p),
        ('use_itn', c.c_int32),
    ]


class _MoonshineModelConfig(c.Structure):
    _fields_ = [
        ('preprocessor', c.c_char_p),
        ('encoder', c.c_char_p),
        ('uncached_decoder', c.c_char_p),
        ('cached_decoder', c.c_char_p),
        ('merged_decoder', c.c_char_p),
    ]


class _FireRedAsrModelConfig(c.Structure):
    _fields_ = [
        ('encoder', c.c_char_p),
        ('decoder', c.c_char_p),
    ]


class _DolphinModelConfig(c.Structure):
    _fields_ = [
        ('model', c.c_char_p),
    ]


class _ZipformerCtcModelConfig(c.Structure):
    _fields_ = [
        ('model', c.c_char_p),
    ]


class _CanaryModelConfig(c.Structure):
    _fields_ = [
        ('encoder', c.c_char_p),
        ('decoder', c.c_char_p),
        ('src_lang', c.c_char_p),
        ('tgt_lang', c.c_char_p),
        ('use_pnc', c.c_int32),
    ]


class _WenetCtcModelConfig(c.Structure):
    _fields_ = [
        ('model', c.c_char_p),
    ]


class _OmnilingualAsrCtcModelConfig(c.Structure):
    _fields_ = [
        ('model', c.c_char_p),
    ]


class _MedAsrCtcModelConfig(c.Structure):
    _fields_ = [
        ('model', c.c_char_p),
    ]


class _FunASRNanoModelConfig(c.Structure):
    _fields_ = [
        ('encoder_adaptor', c.c_char_p),
        ('llm', c.c_char_p),
        ('embedding', c.c_char_p),
        ('tokenizer', c.c_char_p),
        ('system_prompt', c.c_char_p),
        ('user_prompt', c.c_char_p),
        ('max_new_tokens', c.c_int32),
        ('temperature', c.c_float),
        ('top_p', c.c_float),
        ('seed', c.c_int32),
        ('language', c.c_char_p),
        ('itn', c.c_int32),
        ('hotwords', c.c_char_p),
    ]


class _FireRedAsrCtcModelConfig(c.Structure):
    _fields_ = [
        ('model', c.c_char_p),
    ]


class _Qwen3ASRModelConfig(c.Structure):
    _fields_ = [
        ('conv_frontend', c.c_char_p),
        ('encoder', c.c_char_p),
        ('decoder', c.c_char_p),
        ('tokenizer', c.c_char_p),
        ('max_total_len', c.c_int32),
        ('max_new_tokens', c.c_int32),
        ('temperature', c.c_float),
        ('top_p', c.c_float),
        ('seed', c.c_int32),
        ('hotwords', c.c_char_p),
    ]


class _CohereTranscribeModelConfig(c.Structure):
    _fields_ = [
        ('encoder', c.c_char_p),
        ('decoder', c.c_char_p),
        ('language', c.c_char_p),
        ('use_punct', c.c_int32),
        ('use_itn', c.c_int32),
    ]


class _ModelConfig(c.Structure):
    _fields_ = [
        ('transducer', _TransducerModelConfig),
        ('paraformer', _ParaformerModelConfig),
        ('nemo_ctc', _NemoEncDecCtcModelConfig),
        ('whisper', _WhisperModelConfig),
        ('tdnn', _TdnnModelConfig),
        ('tokens', c.c_char_p),
        ('num_threads', c.c_int32),
        ('debug', c.c_int32),
        ('provider', c.c_char_p),
        ('model_type', c.c_char_p),
        ('modeling_unit', c.c_char_p),
        ('bpe_vocab', c.c_char_p),
        ('telespeech_ctc', c.c_char_p),
        ('sense_voice', _SenseVoiceModelConfig),
        ('moonshine', _MoonshineModelConfig),
        ('fire_red_asr', _FireRedAsrModelConfig),
        ('dolphin', _DolphinModelConfig),
        ('zipformer_ctc', _ZipformerCtcModelConfig),
        ('canary', _CanaryModelConfig),
        ('wenet_ctc', _WenetCtcModelConfig),
        ('omnilingual', _OmnilingualAsrCtcModelConfig),
        ('medasr', _MedAsrCtcModelConfig),
        ('funasr_nano', _FunASRNanoModelConfig),
        ('fire_red_asr_ctc', _FireRedAsrCtcModelConfig),
        ('qwen3_asr', _Qwen3ASRModelConfig),
        ('cohere_transcribe', _CohereTranscribeModelConfig),
    ]


class _LMConfig(c.Structure):
    _fields_ = [
        ('model', c.c_char_p),
        ('scale', c.c_float),
    ]


class _HomophoneReplacerConfig(c.Structure):
    _fields_ = [
        ('dict_dir', c.c_char_p),
        ('lexicon', c.c_char_p),
        ('rule_fsts', c.c_char_p),
    ]


class _RecognizerConfig(c.Structure):
    _fields_ = [
        ('feat_config', _FeatureConfig),
        ('model_config', _ModelConfig),
        ('lm_config', _LMConfig),
        ('decoding_method', c.c_char_p),
        ('max_active_paths', c.c_int32),
        ('hotwords_file', c.c_char_p),
        ('hotwords_score', c.c_float),
        ('rule_fsts', c.c_char_p),
        ('rule_fars', c.c_char_p),
        ('blank_penalty', c.c_float),
        ('hr', _HomophoneReplacerConfig),
    ]


def _api(folder):
    if sys.platform != 'win32' or c.sizeof(c.c_void_p) != 8:
        raise ValueError('仅支持 64 位 Windows')
    # Load dependencies only from the distribution and the operating system.
    runtime = c.CDLL(str(folder / 'onnxruntime.dll'), winmode=0x900)
    lib = c.CDLL(str(folder / 'sherpa-onnx-c-api.dll'), winmode=0x900)
    lib._runtime = runtime
    ptr, ints, samples = c.c_void_p, c.c_int32, c.POINTER(c.c_float)
    signatures = {
        'CreateOfflineRecognizer': (ptr, c.POINTER(_RecognizerConfig)),
        'DestroyOfflineRecognizer': (None, ptr),
        'CreateOfflineStream': (ptr, ptr),
        'DestroyOfflineStream': (None, ptr),
        'AcceptWaveformOffline': (None, ptr, ints, samples, ints),
        'DecodeOfflineStream': (None, ptr, ptr),
        'GetOfflineStreamResult': (c.POINTER(c.c_char_p), ptr),  # text is field zero
        'DestroyOfflineRecognizerResult': (None, ptr),
    }
    for name, signature in signatures.items():
        f = getattr(lib, 'SherpaOnnx' + name)
        f.restype, f.argtypes = signature[0], list(signature[1:])
        setattr(lib, name, f)
    return lib


def transcribe(folder, pcm):
    """Process exactly one 16 kHz signed little-endian, mono utterance."""
    if not isinstance(pcm, bytes) or len(pcm) % 2 or not 6400 <= len(pcm) <= MAX_SECONDS * SAMPLE_RATE * 2:
        raise ValueError('请说一句完整的话')
    audio = array.array('h', pcm)
    if max(audio) - min(audio) < 160:
        raise ValueError('没有检测到语音')
    folder = Path(folder).resolve()
    verify(folder)
    table = _vocabulary(folder)
    api = _api(folder)
    config = _RecognizerConfig()
    config.feat_config = _FeatureConfig(SAMPLE_RATE, 80)
    model = config.model_config
    model.whisper.encoder = os.fsencode(folder / 'base-encoder.int8.onnx')
    model.whisper.decoder = os.fsencode(folder / 'base-decoder.int8.onnx')
    model.whisper.language = b''
    model.whisper.task = b'transcribe'
    model.whisper.tail_paddings = -1
    model.num_threads = 2
    model.provider, model.model_type = b'cpu', b'whisper'
    config.decoding_method = b'greedy_search'
    floats = array.array('f', (v/32768.0 for v in audio))
    buf = (c.c_float * len(audio)).from_buffer(floats)
    recognizer = None
    try:
        # The pinned runtime reads the table during construction. Remove it
        # before decoding, when cancelling may terminate this helper outright.
        with tempfile.TemporaryDirectory(prefix='handy-voice-') as work:
            tokens = Path(work) / 'base-tokens-utf8.txt'
            with tokens.open('xb') as output:
                output.write(table)
            model.tokens = os.fsencode(tokens)
            recognizer = api.CreateOfflineRecognizer(c.byref(config))
            if not recognizer:
                raise ValueError('无法初始化离线模型')
        stream = api.CreateOfflineStream(recognizer)
        if not stream:
            raise ValueError('无法初始化录音')
        try:
            api.AcceptWaveformOffline(stream, SAMPLE_RATE, buf, len(audio))
            api.DecodeOfflineStream(recognizer, stream)
            result = api.GetOfflineStreamResult(stream)
            if not result:
                raise ValueError('没有识别结果')
            try:
                return _restore_text(result[0] or b'')
            finally:
                api.DestroyOfflineRecognizerResult(result)
        finally:
            api.DestroyOfflineStream(stream)
    finally:
        if recognizer:
            api.DestroyOfflineRecognizer(recognizer)


def recognize_once(sender, folder, pcm, check=False):
    try:
        text = transcribe(folder, pcm)
        data = text.encode('utf8')
        sender.send_bytes(b'ok' if check else (data if len(data) <= 16384 else b''))
    except Exception:
        sender.send_bytes(b'')
    finally:
        sender.close()
