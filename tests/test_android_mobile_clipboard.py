"""Run Android clipboard logic against private fakes only, with no app or device."""
from pathlib import Path
import os
import subprocess

import pytest

from tests.test_live_ime import CONTROL, ROOT, compile_java, java_tool


SOURCES = [CONTROL / name for name in ('MobileClipboard.java', 'MobileClipboardContent.java')]


def test_mobile_clipboard_sdk(tmp_path):
    home = os.environ.get('ANDROID_HOME') or os.environ.get('ANDROID_SDK_ROOT')
    if not home:
        pytest.skip("No Android SDK")
    for api in ('android-37.0', 'android-37', 'android-36', 'android-35'):
        jar = Path(home) / 'platforms' / api / 'android.jar'
        if jar.is_file():
            compile_java(tmp_path,SOURCES,['-cp',jar])
            return
    pytest.skip("No local Android 35+ SDK")


def mobile_clipboard_platform(tmp_path):
    """Fresh in-memory Android services for JVM unit and signed loopback tests."""
    fakes = {
        'os.Build': 'public class Build {public static class VERSION {public static int SDK_INT=37;}}',
        'os.Looper': '''public class Looper {
            private static final Looper MAIN=new Looper();public static boolean main=true;
            public static Looper getMainLooper(){return MAIN;}
            public static Looper myLooper(){return main?MAIN:null;}
        }''',
        'os.PersistableBundle': '''import java.util.*;public class PersistableBundle {
            private final Map<String,Object> values=new HashMap<>();
            public Set<String> keySet(){return values.keySet();}
            public void putBoolean(String key,boolean value){values.put(key,value);}
            public boolean getBoolean(String key){return getBoolean(key,false);}
            public boolean getBoolean(String key,boolean fallback){return (Boolean)values.getOrDefault(key,fallback);}
            public void putString(String key,String value){values.put(key,value);}
            public String getString(String key){return (String)values.get(key);}
        }''',
        'content.Context': 'public class Context {public static final String CLIPBOARD_SERVICE="clipboard";}',
        'app.Activity': '''import android.content.*;public class Activity extends Context {
            public ClipboardManager os=new ClipboardManager();
            public Runnable queued; public boolean destroyed,finishing,focused=true;
            public boolean hasWindowFocus(){return focused;}
            public void runOnUiThread(Runnable work){queued=work;}
            public Object getSystemService(String service){return os;}
            public boolean isFinishing(){return finishing;}public boolean isDestroyed(){return destroyed;}
        }''',
        'content.ClipDescription': '''import android.os.PersistableBundle;public class ClipDescription {
            public static final String MIMETYPE_TEXT_PLAIN="text/plain",MIMETYPE_TEXT_HTML="text/html",
                EXTRA_IS_SENSITIVE="android.content.extra.IS_SENSITIVE",
                EXTRA_IS_REMOTE_DEVICE="android.content.extra.IS_REMOTE_DEVICE";
            public String[] types; public long stamp;public PersistableBundle extras;
            public ClipDescription(String... types){this.types=types;}
            public PersistableBundle getExtras(){return extras;}
            public void setExtras(PersistableBundle extras){this.extras=extras;}
            public int getMimeTypeCount(){return types.length;}
            public String getMimeType(int i){return types[i];}
            public long getTimestamp(){return stamp;}
        }''',
        'content.ClipData': '''public class ClipData {
            public static class Item {
                public CharSequence text;public String html;public Object uri,intent,sender;public int bodyReads;
                public CharSequence getText(){bodyReads++;return text;} public String getHtmlText(){bodyReads++;return html;}
                public Object getUri(){return uri;} public Object getIntent(){return intent;}
                public Object getIntentSender(){return sender;}
            }
            public int count=1;public Item item=new Item();public ClipDescription description;
            public ClipDescription getDescription(){return description;} public int getItemCount(){return count;}
            public Item getItemAt(int i){return item;}
            public static ClipData newPlainText(String label,CharSequence text){
                ClipData d=new ClipData();d.description=new ClipDescription("text/plain");d.item.text=text;return d;
            }
            public static ClipData newHtmlText(String label,CharSequence text,String html){
                ClipData d=newPlainText(label,text);d.description=new ClipDescription("text/html","text/plain");
                d.item.html=html;return d;
            }
        }''',
        'content.ClipboardManager': '''public class ClipboardManager {
            public interface OnPrimaryClipChangedListener {void onPrimaryClipChanged();}
            public OnPrimaryClipChangedListener hook;public ClipData data;
            long clock=System.currentTimeMillis()+10000;
            public int reads,writes;public boolean denied,failWrite,failAdd,strip,skipCallback;
            public Runnable reading,afterWrite,describing;public ClipData override;
            public boolean silent,stripHtml;
            public void addPrimaryClipChangedListener(OnPrimaryClipChangedListener l){
                if(hook!=null)throw new AssertionError("double registration");
                hook=l;if(failAdd)throw new SecurityException("synthetic-secret");l.onPrimaryClipChanged();
            }
            public void removePrimaryClipChangedListener(OnPrimaryClipChangedListener l){if(hook==l)hook=null;}
            public ClipDescription getPrimaryClipDescription(){
                if(denied)throw new SecurityException("synthetic-secret");
                if(describing!=null)describing.run();
                return data==null?null:data.description;
            }
            public ClipData getPrimaryClip(){
                reads++;ClipData copy=data;if(reading!=null)reading.run();
                if(denied)throw new SecurityException("synthetic-secret");return override==null?copy:override;
            }
            public void copy(ClipData clip){
                data=clip;if(data!=null)data.description.stamp=++clock;
                if(!skipCallback)notifyChange();
            }
            public void setPrimaryClip(ClipData clip){
                if(failWrite)throw new SecurityException("synthetic-secret");
                if(silent)return;
                writes++;if(strip)clip.description.extras=null;
                if(stripHtml)clip=ClipData.newPlainText("os",clip.item.text);
                copy(clip);
                if(afterWrite!=null)afterWrite.run();
            }
            public void notifyChange(){if(hook!=null)hook.onPrimaryClipChanged();}
        }''',
        'text.Spanned': '''public interface Spanned extends CharSequence {
            <T> T[] getSpans(int a,int b,Class<T> kind);
        }''',
        'text.Html': '''public class Html {
            public static final int TO_HTML_PARAGRAPH_LINES_INDIVIDUAL=1;
            public static String toHtml(Spanned value,int flags){
                return "<p dir='ltr' style='margin-top:0; margin-bottom:0;'><b>"+value+"</b></p>";
            }
        }''',
        'text.style.CharacterStyle': 'public class CharacterStyle {}',
        'text.style.ImageSpan': 'public class ImageSpan extends CharacterStyle {}',
        'text.style.ParagraphStyle': 'public interface ParagraphStyle {}',
    }
    fakes['annotation.TargetApi'] = 'public @interface TargetApi {int value();}'
    files = []
    for name, source in fakes.items():
        package, _, simple = ('android.' + name).rpartition('.')
        filename = tmp_path / (simple + '.java')
        filename.write_text(f'package {package};\n{source}', encoding='utf8')
        files.append(filename)
    return [*SOURCES, *files]


def test_mobile_clipboard_offline(tmp_path):
    toast = tmp_path / 'Toast.java'
    toast.write_text('''package android.widget;
        public class Toast {
            public static final int LENGTH_SHORT=0;
            public static Toast makeText(android.content.Context c,String message,int length){
                if(message.contains("synthetic-secret"))throw new AssertionError("text leaked");
                return new Toast();
            }
            public void show(){}
        }''', encoding='utf8')
    compile_java(tmp_path,[*mobile_clipboard_platform(tmp_path), toast, CONTROL / 'LocalPaste.java',
                           CONTROL / 'Macro.java', CONTROL / 'PanelInput.java',
                           ROOT / 'tests/java/MobileClipboardTest.java'])
    subprocess.run([java_tool('java'), '-cp', tmp_path, 'com.limelight.control.MobileClipboardTest'],
                   cwd=ROOT, check=True, timeout=20)
