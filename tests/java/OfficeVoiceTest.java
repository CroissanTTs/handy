package com.limelight.control;

import android.content.Context;
import java.util.ArrayList;
import java.util.List;

/** Recorded samples are never requested. An inert recognizer delivers late and out-of-order callbacks. */
public final class OfficeVoiceTest implements VoiceInput.View {
    private boolean focused=true;
    private VoiceInput.Phase phase;
    private String displayed;
    public boolean active(){return focused;}
    public void show(VoiceInput.Phase phase,String message){this.phase=phase;displayed=message;}
    private static void check(boolean value,String why){if(!value)throw new AssertionError(why);}
    public static void run() {
        List<String> sent=new ArrayList<>();
        PanelInput input=new PanelInput(new PanelInput.Sink(){
            public void key(int code,boolean down,int mods){throw new AssertionError("Voice cannot issue commands");}
            public void text(String value){sent.add(value);}
        });
        input.setReady(true);
        OfficeVoiceTest view=new OfficeVoiceTest();
        Context context=new Context();
        VoiceInput voice=new VoiceInput(input,view);
        voice.start(context);OfflineVoice first=OfflineVoice.current;
        check(!voice.confirm("early")&&sent.isEmpty(),"No send before a completed recording");
        first.listener.onReady();voice.stop();voice.stop();
        check(first.stops==1&&view.phase==VoiceInput.Phase.RECOGNIZING,"Stop should run recognition once");
        first.listener.onResult("测试");first.listener.onResult("late");
        check(view.phase==VoiceInput.Phase.PREVIEW&&"测试".equals(view.displayed)&&sent.isEmpty(),"Preview only, first valid callback wins");
        voice.start(context);OfflineVoice second=OfflineVoice.current;
        first.listener.onError("old error");check(view.phase==VoiceInput.Phase.STARTING,"Discard stale recorder errors");
        second.listener.onReady();second.listener.onResult("语音输入");
        check(view.phase==VoiceInput.Phase.PREVIEW&&sent.isEmpty(),"Automatic stop also requires confirmation");
        String edited="改后的内容 👋\r第二行\n第三行";
        check(voice.confirm(edited)&&!voice.confirm("第二次")&&sent.equals(List.of(edited)),
                "Confirmed voice text keeps line breaks and never enters the macro parser");
        voice=new VoiceInput(input,view);voice.start(context);OfflineVoice cancelled=OfflineVoice.current;
        cancelled.listener.onReady();voice.close();voice.close();cancelled.listener.onResult("late command");
        check(cancelled.cancels==1&&!voice.confirm("stale"),"Close must stop the microphone and ignore late results");
        voice=new VoiceInput(input,view);voice.start(context);OfflineVoice focus=OfflineVoice.current;
        focus.listener.onReady();view.focused=false;focus.listener.onResult("late");view.focused=true;
        check(!voice.confirm("must not cross a focus change"),"Loss of focus invalidates this session");
        voice=new VoiceInput(input,view);voice.start(context);OfflineVoice.current.listener.onError("未检测到语音");
        check(view.phase==VoiceInput.Phase.IDLE&&!voice.confirm("error"),"A recognition error cannot masquerade as a preview");
        voice.start(context);OfflineVoice.current.listener.onReady();OfflineVoice.current.listener.onResult("  ");
        check(view.phase==VoiceInput.Phase.IDLE&&!voice.confirm("empty"),"Empty result is not a preview");
        input.close();voice.close();check(sent.size()==1,"Only one confirmed voice transmission expected");
        System.out.println("OfficeVoiceTest passed: manual/automatic stop, preview, cancel, focus loss, stale callback and one confirmed send");
    }
}
