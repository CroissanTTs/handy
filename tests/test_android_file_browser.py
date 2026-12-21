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


TITLE_STUBS = {
    'com.limelight.control.HandyDevices': '''class HandyDevices {
        HandyDevices(android.content.Context c){}
        static String key(java.security.cert.X509Certificate pin){return "host:ab12cd34";}
        String detected(String key){return "unknown";}
        String name(String id){throw new AssertionError();}
    }''',
    'com.limelight.control.DeviceNameBook': '''class DeviceNameBook {
        static String name(android.content.SharedPreferences prefs,String key){return "";}
        static String alias(android.content.SharedPreferences prefs,String key){return "";}
    }''',
}


def test_office_titles(tmp_path):
    stubs = _stubs(tmp_path, {
        **TITLE_STUBS,
        'android.content.Context': 'public class Context {}',
        'android.content.SharedPreferences': 'public interface SharedPreferences {}',
        'com.limelight.ui.HandyUi': '''public class HandyUi {
            public static android.content.SharedPreferences preferences(android.content.Context c){return null;}
        }''',
    })
    compile_java(tmp_path, [*stubs, CONTROL / 'OfficeTitles.java', ROOT / 'tests/java/OfficeTitlesTest.java'])
    subprocess.run([java_tool('java'), '-ea', '-cp', tmp_path, 'com.limelight.control.OfficeTitlesTest'],
                   cwd=ROOT, check=True, timeout=20)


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
        **TITLE_STUBS,
        'com.limelight.control.MouseActivity': '''class MouseActivity {
            static final String EXTRA_HOST="h", EXTRA_PC_NAME="n", EXTRA_SERVER_CERT="c";
        }''',
        'com.limelight.control.DeviceNames': '''class DeviceNames {
            static final class Session { void close() {} }
            static Session connected(android.content.Context c,String host,
                    java.security.cert.X509Certificate pin,String client){throw new AssertionError();}
        }''',
        'com.limelight.control.OfficeActivity': '''class OfficeActivity {
            static void onFilesResumed(android.app.Activity a){}
            static void onFilesStopped(android.app.Activity a, boolean b){}
        }''',
        'com.limelight.control.ConnectionScreen': '''class ConnectionScreen extends android.widget.FrameLayout {
            ConnectionScreen(android.app.Activity a, String computer, String mode, Runnable retry, Runnable back) {
                super(a);
            }
            void setTemporary(boolean value){}
            void progress(String heading,String detail){}
        }''',
        'com.limelight.binding.PlatformBinding': '''public class PlatformBinding {
            public static com.limelight.nvstream.http.LimelightCryptoProvider getCryptoProvider(
                android.content.Context c){throw new AssertionError();}
        }''',
        'com.limelight.control.FileGrantTest': '''
        import com.limelight.control.FileTransferActivity.GrantCheck;
        import static com.limelight.control.FileTransfer.Protocol.V2;
        import java.util.List;

        public class FileGrantTest {
            interface Operation { void run() throws FileTransfer.Problem; }

            static void reject(String expected,Operation operation) throws Exception {
                try { operation.run(); }
                catch (FileTransfer.Problem failure) {
                    assert expected.equals(failure.getMessage());
                    return;
                }
                throw new AssertionError("unexpected grant");
            }

            static FileTransfer.Page roots(FileTransfer.Location... entries) {
                FileTransfer.Page result=new FileTransfer.Page();
                for (var root:entries) result.files.add(new FileTransfer.Entry(root.label,0,true,root));
                return result;
            }

            public static void main(String[] args) throws Exception {
                var inbox=FileTransfer.Location.TRANSFER;
                var disk=new FileTransfer.Location("V","volume",true,List.of());
                var readOnly=new FileTransfer.Location("V","volume",false,List.of());
                var devices=roots(inbox,disk);
                var transfer=roots(inbox);
                for (String code:List.of("authorization","root_unavailable","grant_changed","read_only",
                        "checksum","file_changed","phone_storage")) {
                    var original=new FileTransfer.Problem(code);
                    var cleanup=new FileTransfer.Problem("cleanup_failed");
                    cleanup.initCause(original);
                    boolean revoked=List.of("authorization","root_unavailable","grant_changed","read_only").contains(code);
                    assert FileTransferActivity.invalidatesLocation(cleanup)==revoked;
                    assert FileTransferActivity.deniedAccess(cleanup)==code.equals("authorization");
                    assert FileTransferActivity.invalidatesLocation(original)==revoked;
                    String notice=FileTransferActivity.failure(cleanup,"fixture");
                    assert notice.contains("移除不完整的文件") && !notice.contains(code);
                    if (revoked) assert notice.contains(FileTransferActivity.failure(original,"fixture"));
                }
                var local=new FileTransfer.Problem("cleanup_failed");
                assert !FileTransferActivity.invalidatesLocation(local);
                local.initCause(new SecurityException("authorization"));
                assert !FileTransferActivity.invalidatesLocation(local);
                assert !FileTransferActivity.deniedAccess(local);
                assert !FileTransferActivity.failure(local,"fixture").contains("authorization");
                var tls=new FileTransfer.Problem("cleanup_failed");
                tls.initCause(new javax.net.ssl.SSLException("sensitive"));
                assert FileTransferActivity.invalidatesLocation(tls);
                assert !FileTransferActivity.deniedAccess(tls);
                String detail=FileTransferActivity.failure(tls,"fixture");
                assert detail.contains("安全连接失败") && detail.contains("本机目录") && !detail.contains("sensitive");
                var wrapped=new java.io.IOException("provider",new FileTransfer.Problem("authorization"));
                assert !FileTransferActivity.invalidatesLocation(wrapped);
                assert !FileTransferActivity.deniedAccess(wrapped);
                assert GrantCheck.soleTransfer(transfer,false)==inbox;
                assert GrantCheck.soleTransfer(transfer,true)==null;
                assert GrantCheck.soleTransfer(roots(disk),false)==null;
                var child=disk.child("inbox");
                for (String code:List.of("invalid_path","folder_unavailable")) {
                    var problem=new FileTransfer.Problem(code);
                    assert GrantCheck.lostFolder(child,readOnly.child("inbox"),problem);
                    assert !GrantCheck.lostFolder(disk,child,problem);
                    assert !GrantCheck.lostFolder(null,child,problem);
                }
                var selected=new FileBrowser.Selection();
                selected.toggle(inbox,new FileTransfer.Entry("kept.txt",5));
                selected.toggle(disk,new FileTransfer.Entry("revoked.txt",7));
                var restored=FileBrowser.Selection.restore(selected.save()).snapshot();

                try (var session=new FileTransfer()) {
                    session.protocol=V2;
                    session.writable=true;
                    session.device=false;
                    // Even when the first selection is still readable, V: must disappear.
                    var preflight=new GrantCheck(false,V2,true,true,devices);
                    reject("grant_changed",()->preflight.handshake(session));
                    assert preflight.invalid!=null;
                    reject("root_unavailable",()->GrantCheck.verifyDownloads(transfer,restored));

                    // Cancelling a browse between the changed greeting and the final list
                    // must not lose the evidence that the displayed roots were revoked.
                    var refresh=new GrantCheck(true,V2,true,true,devices);
                    refresh.handshake(session);
                    assert refresh.invalid!=null && !refresh.verified;
                    refresh.listed(transfer);
                    refresh.handshake(session);
                    assert refresh.verified && refresh.invalid!=null;
                    session.device=true;
                    reject("grant_changed",()->refresh.handshake(session));

                    // A removed disk or one that became read-only can leave the top-level
                    // greeting unchanged. Validate refreshed roots as well as greetings.
                    var missing=new GrantCheck(false,V2,true,true,devices);
                    missing.handshake(session);
                    reject("grant_changed",()->missing.listed(transfer));
                    var narrowed=new GrantCheck(false,V2,true,true,devices);
                    narrowed.handshake(session);
                    reject("grant_changed",()->narrowed.listed(roots(inbox,readOnly)));
                    var stable=new GrantCheck(false,V2,true,true,devices);
                    stable.handshake(session);
                    stable.listed(roots(disk,inbox));
                    assert stable.invalid==null && stable.verified;
                    session.writable=false;
                    reject("grant_changed",()->stable.handshake(session));

                    // No writable grant survives process death. The first handshake after
                    // the Android folder picker is the baseline, including for read-only.
                    var fresh=new GrantCheck(false,V2,false,false,roots());
                    fresh.handshake(session);
                    fresh.listed(roots(readOnly,inbox));
                    GrantCheck.verifyDownloads(roots(readOnly,inbox),restored);
                    fresh.handshake(session);
                    assert fresh.verified && fresh.invalid==null;
                    var known=new GrantCheck(false,V2,true,false,roots(readOnly));
                    known.handshake(session);
                    known.listed(roots(readOnly));
                    known.handshake(session);
                    assert known.invalid==null;
                    session.device=false;
                    reject("grant_changed",()->fresh.handshake(session));
                }
            }
        }''',
        'com.limelight.control.FileLayoutTest': '''public class FileLayoutTest {
            public static void main(String[] args) {
                var phone = new FileTransferActivity.Layout(412, 820, 1);
                assert !phone.shortWindow && !phone.stackActions && phone.railWidth == 0;
                var landscape = new FileTransferActivity.Layout(846, 352, 1);
                assert landscape.shortWindow && !landscape.stackActions && landscape.railWidth == 0;
                var tablet = new FileTransferActivity.Layout(800, 1190, 1);
                assert tablet.railWidth == 180 && !tablet.shortWindow;
                var large = new FileTransferActivity.Layout(800, 1190, 1.6f);
                assert large.railWidth == 0 && large.shortWindow;
                // On a short screen the header scrolls with the files. Only the title
                // and the optional 44dp pager reserve fixed space above/below them.
                for (int width:new int[]{300,320,510,602,735,736,800,1024})
                        for (int height:new int[]{240,251,260,276,319,320,352,419,420,519,520,820})
                        for (float scale:new float[]{1,1.25f,1.3f,1.6f,2}) {
                    var size=new FileTransferActivity.Layout(width,height,scale);
                    if (height<420 || scale>1.25f) assert size.shortWindow;
                    if (width<736 || height<520 || scale>1.25f) assert size.railWidth==0;
                    else assert size.railWidth>=168 && size.railWidth<=192;
                    if (size.available<322 && scale>=1f) assert size.stackActions;
                    if (size.stackActions && height<520) assert size.shortWindow;
                    if (size.shortWindow) assert height-48-1-44-8>=56;
                }
                for (int w=300; w<=1920; w+=25) for (int h : new int[]{260, 340, 620, 900}) {
                    var layout = new FileTransferActivity.Layout(w, h, 1);
                    assert layout.available + layout.railWidth + 2*layout.edge == w;
                    // V2 uses a 16 dp inset on both sides, even at 300 dp.
                    assert layout.edge >= 16;
                    assert layout.available == Math.min(w-layout.railWidth-32,
                            1000 + ((w-layout.railWidth)&1));
                    assert layout.available >= 268 && layout.available <= 1001;
                    if (h < 400) assert layout.shortWindow && layout.railWidth == 0;
                }
            }
        }''',
    })
    # This direct SDK compile has no Gradle-generated R. Derive IDs from
    # actual vectors so references to missing drawables fail at compile time.
    vectors = sorted((CONTROL.parents[3] / 'res/drawable').glob('handy*.xml'))
    assert vectors
    ids = ''.join(f'public static final int {v.stem}={i};' for i, v in enumerate(vectors, 1))
    stubs += _stubs(tmp_path, {'com.limelight.R':
        'public final class R {public static final class drawable {' + ids + '}}'})
    compile_java(tmp_path, [*CORE, *stubs, CONTROL / 'MobileIcons.java',
                            CONTROL / 'FileTransferActivity.java', CONTROL / 'OfficeTitles.java',
                            CONTROL.parent / 'ui/HandyUi.java',
                            CONTROL / 'FileDocuments.java', CONTROL / 'HostAddress.java', CONTROL / 'PcIdentity.java',
                            CONTROL.parent / 'nvstream/http/LimelightCryptoProvider.java'],
                 ['-cp', os.pathsep.join(map(str, (sdk, bc)))])
    for name in ('FileLayoutTest', 'FileGrantTest'):
        subprocess.run([java_tool('java'), '-ea', '-cp', os.pathsep.join(map(str, (tmp_path, sdk, bc))),
                        'com.limelight.control.' + name], check=True, cwd=ROOT, timeout=20)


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
