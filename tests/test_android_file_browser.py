"""Offline Android file-browser checks. No network, mounted volume, Android account or picker."""
import os
from pathlib import Path
import subprocess

import pytest

from tests.test_live_ime import CONTROL, ROOT, compile_java, java_tool


CORE = [CONTROL / (name + '.java') for name in ('OfficeAuth', 'FileTransfer', 'FileBrowser')]


def test_android_file_browser(tmp_path):
    compile_java(tmp_path, [*CORE, ROOT / 'tests/java/FileBrowserTest.java',
                            ROOT / 'tests/java/FileTransferTest.java'])
    for name in ('FileTransferTest', 'FileBrowserTest'):
        subprocess.run([java_tool('java'), '-cp', tmp_path, 'com.limelight.control.' + name],
                       cwd=ROOT, check=True, timeout=20)


def _stubs(tmp_path, classes):
    sources = []
    for key, content in classes.items():
        package, name = key.rsplit('.', 1)
        path = tmp_path / (name + '.java')
        path.write_text(f'package {package};\n{content}\n', encoding='utf-8')
        sources.append(path)
    return sources


def test_android_file_activity_sdk(tmp_path):
    home = os.environ.get('ANDROID_HOME') or os.environ.get('ANDROID_SDK_ROOT')
    if not home:
        pytest.skip('Android SDK unavailable')
    libs = ROOT / 'android/app/libs'
    bc = next(libs.glob('bcprov*.jar'), None)
    jars = (Path(home) / 'platforms' / platform / 'android.jar'
            for platform in ('android-37.0', 'android-37', 'android-36', 'android-35'))
    sdk = next((jar for jar in jars if jar.is_file()), None)
    if not sdk or not bc:
        pytest.skip('Need Android SDK and Bouncy Castle')
    stubs = _stubs(tmp_path, {
        'com.limelight.control.MouseActivity': '''class MouseActivity {
            static final String EXTRA_HOST="h", EXTRA_PC_NAME="n", EXTRA_SERVER_CERT="c";
        }''',
        'com.limelight.control.OfficeActivity': '''class OfficeActivity {
            static void onFilesResumed(android.app.Activity a){}
            static void onFilesStopped(android.app.Activity a, boolean b){}
        }''',
        'com.limelight.binding.PlatformBinding': '''public class PlatformBinding {
            public static com.limelight.nvstream.http.LimelightCryptoProvider getCryptoProvider(
                android.content.Context c){throw new AssertionError();}
        }''',
        'com.limelight.utils.UiHelper': '''public class UiHelper {
            public static void applyControlInsets(android.view.View v){}
        }''',
    })
    compile_java(tmp_path, [*CORE, *stubs, CONTROL / 'FileTransferActivity.java',
                            CONTROL / 'FileDocuments.java', CONTROL / 'PcIdentity.java',
                            CONTROL.parent / 'nvstream/http/LimelightCryptoProvider.java'],
                 ['-cp', os.pathsep.join(map(str, (sdk, bc)))])


def test_android_file_probe_sdk(tmp_path):
    home = os.environ.get('ANDROID_HOME') or os.environ.get('ANDROID_SDK_ROOT')
    if not home:
        pytest.skip('Android SDK unavailable')
    sdk = Path(home) / 'platforms/android-37.0/android.jar'
    if not sdk.is_file():
        pytest.skip('Need the probe Android SDK')
    compile_java(tmp_path, sorted((ROOT / 'tests/android').glob('Handy*.java')),
                 ['--release', '17', '-cp', sdk])


def test_android_file_provider_failures(tmp_path):
    """In-memory adversarial provider cases that the AVD's ordinary document tree cannot expose."""
    platform = _stubs(tmp_path, {
        'android.net.Uri': '''public record Uri(String getScheme,String getAuthority,String tree,String id) {
            public Uri(String id){this("content","test","folder",id);}
        }''',
        'android.os.CancellationSignal': '''public class CancellationSignal {
            private boolean stop;
            public void cancel(){stop=true;}
            public void throwIfCanceled(){if(stop)throw new IllegalStateException("cancelled");}
        }''',
        'android.database.Cursor': '''public class Cursor implements AutoCloseable {
            String[] columns; Object[][] data; int row=-1;
            public Cursor(String[] columns,Object[]... rows){this.columns=columns;this.data=rows;}
            public boolean moveToFirst(){return (row=0)<data.length;}
            public boolean moveToNext(){return ++row<data.length;}
            public int getColumnIndex(String col){return java.util.Arrays.asList(columns).indexOf(col);}
            public int getColumnIndexOrThrow(String col){int i=getColumnIndex(col);if(i<0)throw new AssertionError();return i;}
            public boolean isNull(int i){return data[row][i]==null;}
            public int getInt(int i){return (int)data[row][i];}
            public long getLong(int i){return (long)data[row][i];}
            public String getString(int i){return (String)data[row][i];}
            public Cursor getExtras(){return this;}
            public boolean getBoolean(String key){return false;}
            public boolean containsKey(String key){return false;}
            public void close(){}
        }''',
        'android.content.ClipData': '''import android.net.Uri;
            public record ClipData(Uri... items) {
                public record Item(Uri getUri) {}
                public int getItemCount(){return items.length;}
                public Item getItemAt(int i){return new Item(items[i]);}
            }''',
        'android.content.Intent': '''public record Intent(android.net.Uri getData,ClipData getClipData){}''',
        'android.content.ContentResolver': '''import android.net.Uri; import java.io.*;
            public abstract class ContentResolver {
                public abstract android.database.Cursor query(Uri uri,String[] columns,String a,String[] b,String c,
                    android.os.CancellationSignal signal);
                public abstract Uri create(String name);
                public abstract boolean delete(Uri uri) throws IOException;
                public abstract InputStream openInputStream(Uri uri) throws IOException;
                public abstract OutputStream openOutputStream(Uri uri,String mode) throws IOException;
            }''',
        'android.provider.OpenableColumns': '''public interface OpenableColumns {
            String DISPLAY_NAME="name",SIZE="size";
        }''',
        'android.provider.DocumentsContract': '''import android.net.Uri; import android.content.ContentResolver;
            public class DocumentsContract {
                public static class Document {
                    public static final String COLUMN_MIME_TYPE="type",COLUMN_FLAGS="flags",COLUMN_DISPLAY_NAME="name",
                        COLUMN_DOCUMENT_ID="id",MIME_TYPE_DIR="dir";
                    public static final int FLAG_DIR_SUPPORTS_CREATE=1;
                }
                public static final String EXTRA_LOADING="loading",EXTRA_ERROR="error";
                public static String getTreeDocumentId(Uri uri){return uri.tree();}
                public static String getDocumentId(Uri uri){return uri.id();}
                public static Uri buildDocumentUriUsingTree(Uri tree,String id){return new Uri(id);}
                public static Uri buildChildDocumentsUriUsingTree(Uri tree,String id){return new Uri("children");}
                public static Uri createDocument(ContentResolver r,Uri parent,String mime,String name){return r.create(name);}
                public static boolean deleteDocument(ContentResolver r,Uri uri) throws java.io.IOException{return r.delete(uri);}
            }''',
        'android.webkit.MimeTypeMap': '''public class MimeTypeMap {
            public static MimeTypeMap getSingleton(){return new MimeTypeMap();}
            public String getMimeTypeFromExtension(String extension){return null;}
        }''',
    })
    compile_java(tmp_path, [*CORE, *platform, CONTROL / 'FileDocuments.java',
                            *(ROOT / 'tests/java' / name for name in
                              ('FileTransferTest.java', 'FileBrowserTest.java', 'FileDocumentsTest.java'))])
    subprocess.run([java_tool('java'), '-cp', tmp_path, 'com.limelight.control.FileDocumentsTest'],
                   cwd=ROOT, check=True, timeout=20)
