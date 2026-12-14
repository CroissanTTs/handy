"""No external I/O. A fake microphone and a fake session own every input."""
from collections import deque
import ctypes as c
import threading

import pytest
from windows import pc_combo, voice_input, voice_engine


def test_named_sequences_save_locally_validate_before_commit_and_preserve_spaces(tmp_path):
    store = pc_combo.Favorites(tmp_path)
    previous = store.read()
    recipe='按键 CTRL+SHIFT+S\r\n等待 100\n文字  你好  𠮷'
    entries=store.change(previous,'工作',recipe)
    assert store.read()==entries and entries['工作']==recipe
    with pytest.raises(ValueError,match='另一窗口'):
        store.change(previous,'工作','key CTRL+A')
    with pytest.raises(ValueError):
        store.change(entries,'工作','key CTRL+A\nbad example')
    assert store.read()==entries
    a,b,d=pc_combo.compile_steps(recipe)
    assert [(e['code'],e['down']) for e in a.events]==[(17,True),(16,True),(83,True),(83,False),(16,False),(17,False)]
    assert b.delay==100 and d.events[0]['text']==' 你好  𠮷'
    assert pc_combo.compile_steps(recipe,mac=True)[0].events[0]['code']==91
    assert store.change(entries,'工作',None)==previous


@pytest.mark.parametrize('source',['','key CTRL+CTRL+A','key CTRL+WIN+META','key F13','key A+CTRL',
                                    'key A\nlaunch bad', 'text \0', 'wait 60000\nwait 1','wait -1',
                                    '文字 '+'🍉'*4097,'wait 1\n'*101,'wait １２３','KEY CTRL+'],ids=lambda value:value[:12])
def test_invalid_program_is_never_partially_run(source):
    with pytest.raises(ValueError):
        pc_combo.compile_steps(source)


def test_losing_ownership_or_pressing_stop_while_waiting_never_resumes():
    todo,events,notes=deque(),[],[]
    ready=[True]
    player=pc_combo.Player(lambda t,fn:todo.append((t,fn)),lambda:ready[0],
                           lambda batch:events.extend(batch) or True,notes.append)
    steps=pc_combo.compile_steps('按键 CTRL+S\nwait 200\ntext do not send')
    player.play(steps)
    assert len(events)==4
    todo.popleft()[1]()
    ms,callback=todo.popleft()
    assert ms==200
    ready[0]=False
    callback()
    ready[0]=True
    callback()
    assert not todo and not player.run and len(events)==4
    player.play(steps)
    player.cancel()
    player.play(pc_combo.compile_steps('text yes'))
    while todo:
        todo.popleft()[1]()
    assert [e['text'] for e in events if e['type']=='text']==['yes']


def test_mic_and_recognition_cancel_and_one_recording_only(tmp_path):
    pending=threading.Event()
    def capture(stop,cancel,ready):
        ready()
        pending.set()
        assert stop.wait(3)
        return bytes(6400)
    def no_recognition(*_):
        raise AssertionError('must not recognize dismissed recordings')
    first=voice_input.Dictation(folder=tmp_path, capture=capture,decode=no_recognition)
    first.start()
    assert pending.wait(3) and first.events.get(timeout=2)==('recording','')
    second=voice_input.Dictation(folder=tmp_path,capture=capture,decode=lambda *_:'本地草稿')
    with pytest.raises(ValueError):
        second.start()
    first.cancel()
    first.worker.join(3)
    assert not first.worker.is_alive() and first.events.empty()
    second.start()
    second.stop()
    second.worker.join(3)
    assert not second.worker.is_alive()
    assert [second.events.get(timeout=1) for _ in range(3)]==[
        ('recording',''),('recognizing',''),('draft','本地草稿')]
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('fail',['start','success','canceled'])
def test_winmm_releases_after_reset_without_real_mic(fail):
    calls=[]
    class Device:
        def waveInOpen(self,device,number,fmt,*_):
            device._obj.value=12
            assert fmt._obj.rate==16000 and fmt._obj.channels==1 and c.sizeof(fmt._obj)==18
            return 0
        def waveInPrepareHeader(self,*_):return 0
        def waveInAddBuffer(self,device,header,*_):
            assert device.value==12
            header._obj.used=2
            c.memmove(header._obj.data,b'\x12\x01',2)
            return 0
        def waveInStart(self,*_):return int(fail=='start')
        def waveInReset(self,*_):
            calls.append('reset')
            return 0
        def waveInUnprepareHeader(self,*_):calls.append('unprepare')
        def waveInClose(self,*_):calls.append('close')
    stop=threading.Event()
    cancel=threading.Event()
    def ready():
        if fail=='canceled':
            cancel.set()
        stop.set()
    if fail=='start':
        with pytest.raises(OSError):
            voice_input._capture(stop,cancel,ready,driver=Device())
    else:
        pcm=voice_input._capture(stop,cancel,ready,driver=Device())
        assert pcm==(b'' if fail=='canceled' else b'\x12\x01')
    assert calls==['reset','unprepare','close']


def test_runtime_ignores_damaged_model_and_empty_audio(tmp_path,monkeypatch):
    for name in voice_engine.ASSETS:
        (tmp_path/name).write_bytes(b'invalid')
    monkeypatch.setattr(voice_engine,'_api',lambda *_:pytest.fail('unverified library loaded'))
    with pytest.raises(ValueError,match='语音组件'):
        voice_engine.transcribe(tmp_path,b'\x00\x00\x44\x11'*4096)
    for pcm in [bytes(2),bytes(8000),bytes(8001),bytes(800002)]:
        with pytest.raises(ValueError):
            voice_engine.transcribe(tmp_path,pcm)
