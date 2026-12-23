"""Local-only checks. Tests use generated keystrokes, never an IME, device or clipboard."""
import os
from pathlib import Path
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]
CONTROL = ROOT / 'android/app/src/main/java/com/limelight/control'
CORE = [CONTROL / (name + '.java') for name in ('Macro', 'PanelInput', 'LiveIme')]
VIEW = [*CORE, CONTROL / 'PasteShortcut.java', CONTROL / 'LiveImeView.java']


def java_tool(name):
    suffix = '.exe' if os.name == 'nt' else ''
    for home in (os.environ.get('JAVA_HOME'), 'C:/Program Files/Java/jdk-21'):
        if home:
            candidate = Path(home) / 'bin' / (name + suffix)
            if candidate.is_file():
                return str(candidate)
    found = shutil.which(name)
    assert found is not None, f"JDK required for {name}"
    return found


def compile_java(classes, sources, extra=()):
    subprocess.run([java_tool('javac'), '-encoding', 'UTF-8', '-d', classes,
                    *extra, *sources], check=True, cwd=ROOT, timeout=40)


def test_live_ime(tmp_path):
    compile_java(tmp_path, [*CORE, ROOT / 'tests/java/LiveImeTest.java'])
    subprocess.run([java_tool('java'), '-cp', tmp_path, 'com.limelight.control.LiveImeTest'],
                   cwd=ROOT, check=True, timeout=20)


def test_typing_zoom(tmp_path):
    compile_java(tmp_path, [CONTROL / 'TypingZoom.java', ROOT / 'tests/java/TypingZoomTest.java'])
    subprocess.run([java_tool('java'), '-cp', tmp_path, 'com.limelight.control.TypingZoomTest'],
                   cwd=ROOT, check=True, timeout=20)


def test_live_ime_android_sdk(tmp_path):
    home = os.environ.get('ANDROID_HOME') or os.environ.get('ANDROID_SDK_ROOT')
    if not home:
        pytest.skip("Android SDK unavailable")
    platforms = Path(home) / 'platforms'
    for api in ('android-37.0', 'android-37', 'android-36', 'android-35'):
        jar = platforms / api / 'android.jar'
        if jar.is_file():
            compile_java(tmp_path, [*VIEW, CONTROL.parent / 'ui/HandyUi.java'], ['-cp', jar])
            return
    pytest.skip("No local Android 35+ SDK")


def test_live_ime_connection(tmp_path):
    """Simulate the platform, a theme and a deliberately re-entrant keyboard hide."""
    platform = {
        'annotation.TargetApi': 'public @interface TargetApi {int value();}',
        'R': 'public class R {public static class id {public static final int paste=1,pasteAsPlainText=2;}}',
        'os.Build': 'public class Build {public static class VERSION { public static int SDK_INT=37; }}',
        'content.Context': '''public class Context {
            public static final String INPUT_METHOD_SERVICE="ime",CLIPBOARD_SERVICE="clipboard";
            public android.view.inputmethod.InputMethodManager ime=new android.view.inputmethod.InputMethodManager();
            public ClipboardManager clipboard=new ClipboardManager();
            public Object getSystemService(String name){return INPUT_METHOD_SERVICE.equals(name)?ime:clipboard;}
            public Context getDisplayMetrics(){return this;}
            public float density=1,scaledDensity=1;
        }''',
        'content.ClipboardManager': '''public class ClipboardManager {
            public int reads; public ClipData data; public ClipData getPrimaryClip(){reads++;return data;}
        }''',
        'content.ClipData': '''public class ClipData {
            public int count=1;public Object intent,uri,sender;
            public ClipDescription description=new ClipDescription();
            private String value; public ClipData(String value){this.value=value;}
            public int getItemCount(){return count;} public Item getItemAt(int n){return new Item();}
            public class Item {
                public String getText(){return value;}
                public Object getUri(){return uri;} public Object getIntent(){return intent;}
                public Object getIntentSender(){return sender;}
            }
            public ClipDescription getDescription(){return description;}
        }''',
        'content.ClipDescription': '''public class ClipDescription {
            public static final String MIMETYPE_TEXT_PLAIN="text/plain",MIMETYPE_TEXT_HTML="text/html";
            public String[] types={"text/plain"};
            public int getMimeTypeCount(){return types.length;}public String getMimeType(int i){return types[i];}
        }''',
        'graphics.Canvas': 'public class Canvas { public void drawText(String s,float x,float y,Paint p){} }',
        'graphics.Paint': 'public class Paint {public static final int ANTI_ALIAS_FLAG=1;}',
        'graphics.Rect': 'public class Rect {}',
        'text.Editable': '''public class Editable {
            String value="";public void clearSpans(){} public void clear(){value="";}
            public void replace(int a,int b,String text){value=value.substring(0,a)+text+value.substring(b);}
            public int length(){return value.length();}public String toString(){return value;}
        }''',
        'text.Selection': 'public class Selection {public static void setSelection(Editable m,int... indices){}}',
        'text.InputType': '''public class InputType {
            public static final int TYPE_CLASS_TEXT=1,TYPE_TEXT_FLAG_MULTI_LINE=2,TYPE_TEXT_FLAG_AUTO_CORRECT=4;
        }''',
        'text.TextPaint': '''public class TextPaint extends android.graphics.Paint {
            public TextPaint(int f){} public void setTextSize(float size){} public void setUnderlineText(boolean v){}
            public void setColor(int c){} public float ascent(){return 0;} public float descent(){return 0;}
        }''',
        'text.TextUtils': '''public class TextUtils {
            public enum TruncateAt{START}
            public static boolean isEmpty(CharSequence s){return s==null||s.length()==0;}
            public static String ellipsize(String text,TextPaint p,int w,TruncateAt at){return text;}
        }''',
        'view.KeyCharacterMap': '''public class KeyCharacterMap {
            public static final int COMBINING_ACCENT=0x80000000,COMBINING_ACCENT_MASK=0x7fffffff;
            public static int getDeadChar(int a,int c){return 0;}
        }''',
        'view.KeyEvent': '''public class KeyEvent {
            public static final int ACTION_UP=1,ACTION_DOWN=0,ACTION_MULTIPLE=2,KEYCODE_ENTER=66,
                KEYCODE_NUMPAD_ENTER=160,KEYCODE_TAB=61,KEYCODE_DEL=67,KEYCODE_FORWARD_DEL=112,
                KEYCODE_ESCAPE=111,KEYCODE_DPAD_LEFT=21,KEYCODE_DPAD_RIGHT=22,KEYCODE_DPAD_UP=19,
                KEYCODE_DPAD_DOWN=20,KEYCODE_MOVE_HOME=122,KEYCODE_MOVE_END=123,KEYCODE_PAGE_UP=92,
                KEYCODE_PAGE_DOWN=93,KEYCODE_SPACE=62,KEYCODE_F1=131,KEYCODE_F12=142,KEYCODE_A=29,
                KEYCODE_C=31,KEYCODE_X=52,KEYCODE_V=50,KEYCODE_Z=54,KEYCODE_0=7,KEYCODE_9=16,KEYCODE_PASTE=279,KEYCODE_BACK=4,
                META_CTRL_ON=4096,META_META_ON=65536,META_SHIFT_ON=1,META_ALT_ON=2;
            public int mods;public boolean canceled;
            int action,code,unicode,repeat;String text;static long clock;long time=++clock;
            public KeyEvent(int a,int c,int u,int r){action=a;code=c;unicode=u;repeat=r;}
            public KeyEvent(String s){action=ACTION_MULTIPLE;text=s;}
            public static boolean isModifierKey(int code){return false;}
            public int getAction(){return action;} public boolean isCanceled(){return canceled;}
            public int getKeyCode(){return code;} public int getUnicodeChar(){return unicode;}
            public int getRepeatCount(){return repeat;} public String getCharacters(){return text;}
            public long getDownTime(){return time;} public long getEventTime(){return time;}
            public int getDeviceId(){return 1;}
            public boolean hasModifiers(int mask){return mods==mask;}public boolean hasNoModifiers(){return mods==0;}
            public boolean isCtrlPressed(){return (mods&META_CTRL_ON)!=0;}public boolean isMetaPressed(){return (mods&META_META_ON)!=0;}
            public boolean isShiftPressed(){return (mods&META_SHIFT_ON)!=0;}public boolean isAltPressed(){return (mods&META_ALT_ON)!=0;}
        }''',
        'content.res.Configuration': 'public class Configuration {}',
        'view.WindowInsets': '''public class WindowInsets {
            public static class Type {public static int ime(){return 1;}}
            boolean shown;public WindowInsets(boolean show){shown=show;}public boolean isVisible(int i){return shown;}
        }''',
        'view.View': '''import android.content.Context;import android.view.inputmethod.*;
          public class View {
            public static final int IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS=8,VISIBLE=0;
            Context context;boolean focus,window=true;
            public View(Context c){context=c;} public Context getContext(){return context;}
            public Context getResources(){return context;}
            public void setFocusable(boolean b){} public void setFocusableInTouchMode(boolean b){}
            public void setClickable(boolean b){} public void setSaveEnabled(boolean b){}
            public void setImportantForAutofill(int v){} public void setContentDescription(String s){}
            public void setMinimumHeight(int h){} public boolean isAttachedToWindow(){return true;}
            public boolean isFocused(){return focus;} public boolean hasWindowFocus(){return window;}
            public boolean isShown(){return true;} public boolean isEnabled(){return true;}
            public boolean requestFocus(){focus=true;onFocusChanged(true,0,null);return true;}
            public void clearFocus(){focus=false;onFocusChanged(false,0,null);}
            public void post(Runnable action){action.run();} public Object getWindowToken(){return this;}
            private Runnable delayed;
            public boolean postDelayed(Runnable action,long ms){
                if(ms!=150||delayed!=null)throw new AssertionError("Expected one IME visibility check");
                delayed=action;return true;
            }
            public boolean removeCallbacks(Runnable action){
                if(action!=delayed)return false;
                delayed=null;return true;
            }
            public boolean flushImeCheck(){
                Runnable action=delayed;delayed=null;
                if(action==null)return false;
                action.run();return true;
            }
            protected void onConfigurationChanged(android.content.res.Configuration value){}
            public void invalidate(){} public boolean performClick(){return false;}
            protected void onMeasure(int a,int b){} protected void setMeasuredDimension(int w,int h){}
            public int getWidth(){return 300;} public int getHeight(){return 30;}
            public int getPaddingLeft(){return 0;} public int getPaddingRight(){return 0;}
            public int getSuggestedMinimumWidth(){return 0;} public int getSuggestedMinimumHeight(){return 0;}
            public int getDefaultSize(int size,int spec){return size;} public int resolveSize(int size,int spec){return size;}
            protected void onDraw(android.graphics.Canvas c){}
            protected void onFocusChanged(boolean f,int d,android.graphics.Rect r){}
            public void onWindowFocusChanged(boolean f){window=f;}
            protected void onVisibilityChanged(View v,int visible){} protected void onDetachedFromWindow(){}
            public WindowInsets onApplyWindowInsets(WindowInsets i){return i;}
            public boolean onCheckIsTextEditor(){return false;}
            public InputConnection onCreateInputConnection(EditorInfo i){return null;}
            public boolean onKeyPreIme(int c,KeyEvent e){return false;}
            public boolean onKeyDown(int c,KeyEvent e){return false;}
            public boolean onKeyUp(int c,KeyEvent e){return false;}
            public boolean onKeyMultiple(int c,int n,KeyEvent e){return false;}
        }''',
        'view.inputmethod.InputMethodManager': '''public class InputMethodManager {
            public static final int SHOW_IMPLICIT=1;public int updates;
            public BaseInputConnection old;
            public void showSoftInput(Object view,int flags){}
            public void hideSoftInputFromWindow(Object token,int flags){if(old!=null)old.finishComposingText();}
            public void restartInput(Object view){}
            public void updateSelection(Object view,int a,int b,int start,int end){updates++;}
            public void updateExtractedText(Object view,int token,ExtractedText t){}
        }''',
        'view.inputmethod.InputConnection': 'public interface InputConnection {}',
        'view.inputmethod.EditorInfo': '''public class EditorInfo {
            public static final int IME_ACTION_UNSPECIFIED=0,IME_ACTION_NONE=1,IME_ACTION_GO=2,IME_ACTION_SEARCH=3,
                IME_ACTION_SEND=4,IME_ACTION_NEXT=5,IME_ACTION_PREVIOUS=7,IME_ACTION_DONE=6,
                IME_FLAG_NO_ENTER_ACTION=16,IME_FLAG_NO_EXTRACT_UI=32,IME_FLAG_NO_FULLSCREEN=64,
                IME_FLAG_NO_PERSONALIZED_LEARNING=128;
            public int initialSelStart,initialSelEnd,inputType,imeOptions;
        }''',
        'view.inputmethod.ExtractedText': '''public class ExtractedText {
            public String text; public int partialStartOffset,partialEndOffset,selectionStart,selectionEnd;
        }''',
        'view.inputmethod.ExtractedTextRequest': 'public class ExtractedTextRequest {public int token;}',
        'view.inputmethod.TextAttribute': 'public class TextAttribute {}',
        'view.inputmethod.CompletionInfo': 'public class CompletionInfo {public String getText(){return null;}}',
        'view.inputmethod.CorrectionInfo': '''public class CorrectionInfo {
            public int getOffset(){return 0;} public String getOldText(){return null;} public String getNewText(){return null;}
        }''',
        'view.inputmethod.BaseInputConnection': '''import android.text.Editable;import android.view.*;
          public class BaseInputConnection implements InputConnection {
            public static final int GET_EXTRACTED_TEXT_MONITOR=1;
            private final Editable editable=new Editable();
            public BaseInputConnection(View v,boolean editor){}
            public Editable getEditable(){return editable;}
            public boolean beginBatchEdit(){return false;} public boolean endBatchEdit(){return false;}
            public boolean setComposingRegion(int a,int b){beginBatchEdit();endBatchEdit();return true;}
            public boolean setSelection(int a,int b){return false;}
            public ExtractedText getExtractedText(ExtractedTextRequest r,int f){return null;}
            public boolean setComposingText(CharSequence s,int n){return false;}
            public boolean finishComposingText(){return false;}
            public boolean commitText(CharSequence s,int n){return false;}
            public boolean commitCompletion(CompletionInfo value){return false;}
            public boolean commitCorrection(CorrectionInfo value){return false;}
            public boolean deleteSurroundingText(int a,int b){return false;}
            public boolean deleteSurroundingTextInCodePoints(int a,int b){return false;}
            public boolean sendKeyEvent(KeyEvent e){throw new AssertionError("redispatched");}
            public boolean performEditorAction(int a){return false;}
            public boolean performContextMenuAction(int a){return false;}
            public int frameworkCloses;
            public void closeConnection(){frameworkCloses++;finishComposingText();}
            public boolean replaceText(int a,int b,CharSequence s,int n,TextAttribute t){return false;}
        }''',
    }
    stubs = []
    for name, source in platform.items():
        package, _, simple = ('android.' + name).rpartition('.')
        target = tmp_path / (simple + '.java')
        target.write_text(f'package {package};\n{source}', encoding='utf-8')
        stubs.append(target)
    theme = tmp_path / 'HandyUi.java'
    theme.write_text('''package com.limelight.ui;
        public final class HandyUi {
            public final int accent = 0xffffb45c;
            public static HandyUi of(android.content.Context context) {return new HandyUi();}
        }
        ''', encoding='utf-8')
    compile_java(tmp_path, [*VIEW, *stubs, theme,
                            ROOT / 'tests/java/LiveImeViewTest.java'])
    subprocess.run([java_tool('java'), '-cp', tmp_path, 'com.limelight.control.LiveImeViewTest'],
                   cwd=ROOT, check=True, timeout=20)
