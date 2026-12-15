package org.handy.fixture;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.CancellationSignal;
import android.os.ParcelFileDescriptor;
import android.provider.DocumentsContract;
import android.provider.DocumentsContract.Document;
import android.provider.DocumentsProvider;

import java.io.File;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.Arrays;

/** Test APK only. Not registered with any system picker. The only permitted files are five
 * generated fixtures with fixed IDs under this APK's own disposable cache directory. */
public final class HandyFileProvider extends DocumentsProvider {
    static final String PACKAGE="org.handy.fixture", TARGET="net.lanremote.control.debug";
    static final String ROOT="fixture";
    static final Uri TREE=DocumentsContract.buildTreeDocumentUri(PACKAGE+".files",ROOT);
    static final String[] IDS={"localA","localB","old","copyA","copyB"};
    static final String[] NAMES={"本机 1.txt","本机 2.bin","00-原件.txt","00-原件 (1).txt","99-照片.bin"};
    static final String[] COLUMNS={Document.COLUMN_DOCUMENT_ID,Document.COLUMN_DISPLAY_NAME,
            Document.COLUMN_MIME_TYPE,Document.COLUMN_SIZE,Document.COLUMN_FLAGS};

    static Uri document(String id) { return DocumentsContract.buildDocumentUriUsingTree(TREE,id); }

    static byte[] bytes(int index) {
        if (index==1 || index==4) {
            byte[] result=new byte[index==1?65537:65539];
            Arrays.fill(result,(byte)(index==1?'B':'D'));
            return result;
        }
        String text=index==0?"来自手机 A\n":index==2?"KEEP":"第一份下载\n";
        return text.getBytes(StandardCharsets.UTF_8);
    }

    private static boolean isolated(Context context,String caller) {
        if (!Build.HARDWARE.startsWith("ranchu") || !PACKAGE.equals(context.getPackageName())
                || !TARGET.equals(caller)) return false;
        PackageManager manager=context.getPackageManager();
        try {
            return manager.checkSignatures(PACKAGE,TARGET)==PackageManager.SIGNATURE_MATCH &&
                    (manager.getApplicationInfo(TARGET,0).flags & ApplicationInfo.FLAG_DEBUGGABLE)!=0;
        } catch (PackageManager.NameNotFoundException missing) { return false; }
    }

    private static File file(Context context,int index) {
        return new File(new File(context.getCacheDir(),"handy-synthetic-saf"),IDS[index]);
    }

    /** A result grant is scoped to the calling activity. No broad or persistable storage access. */
    public static final class Grant extends Activity {
        @Override protected void onCreate(Bundle state) {
            super.onCreate(state);
            try {
                if (!isolated(this,getCallingPackage())) return;
                File dir=file(this,0).getParentFile();
                if (!dir.isDirectory() && !dir.mkdir()) return;
                for (int i=0;i<IDS.length;i++) {
                    File fixture=file(this,i);
                    if (i<3) Files.write(fixture.toPath(),bytes(i));
                    else Files.deleteIfExists(fixture.toPath());
                }
                setResult(RESULT_OK,new Intent().setData(TREE).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION |
                        Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_PREFIX_URI_PERMISSION));
            } catch (IOException ignored) { setResult(RESULT_CANCELED); }
            finally { finish(); }
        }
    }

    @Override public boolean onCreate() {
        return Build.HARDWARE.startsWith("ranchu") && PACKAGE.equals(getContext().getPackageName());
    }

    private void check() {
        if (!isolated(getContext(),getCallingPackage())) throw new SecurityException();
    }

    @Override public Cursor queryRoots(String[] projection) {
        return new MatrixCursor(projection==null?new String[]{DocumentsContract.Root.COLUMN_ROOT_ID}:projection);
    }

    @Override public boolean isChildDocument(String parent,String id) {
        return ROOT.equals(parent) && Arrays.asList(IDS).contains(id);
    }

    private int index(String id) throws FileNotFoundException {
        int index=Arrays.asList(IDS).indexOf(id);
        if (index<0 || !file(getContext(),index).isFile()) throw new FileNotFoundException();
        return index;
    }

    private void row(MatrixCursor cursor,int index) {
        boolean root=index<0;
        int flags=root?Document.FLAG_DIR_SUPPORTS_CREATE:index>=3?
                Document.FLAG_SUPPORTS_WRITE|Document.FLAG_SUPPORTS_DELETE:0;
        cursor.newRow().add(Document.COLUMN_DOCUMENT_ID,root?ROOT:IDS[index])
                .add(Document.COLUMN_DISPLAY_NAME,root?"本机模拟目录":NAMES[index])
                .add(Document.COLUMN_MIME_TYPE,root?Document.MIME_TYPE_DIR:"application/octet-stream")
                .add(Document.COLUMN_SIZE,root?0L:file(getContext(),index).length())
                .add(Document.COLUMN_FLAGS,flags);
    }

    @Override public Cursor queryDocument(String id,String[] projection) throws FileNotFoundException {
        check();
        MatrixCursor result=new MatrixCursor(projection==null?COLUMNS:projection);
        row(result,ROOT.equals(id)?-1:index(id));
        return result;
    }

    @Override public Cursor queryChildDocuments(String parent,String[] projection,String sort)
            throws FileNotFoundException {
        check();
        if (!ROOT.equals(parent)) throw new FileNotFoundException();
        MatrixCursor result=new MatrixCursor(projection==null?COLUMNS:projection);
        for (int i=0;i<IDS.length;i++) if (file(getContext(),i).isFile()) row(result,i);
        return result;
    }

    @Override public String createDocument(String parent,String type,String name) throws FileNotFoundException {
        check();
        int index=Arrays.asList(NAMES).indexOf(name);
        if (!ROOT.equals(parent) || index<3) throw new FileNotFoundException();
        try {
            if (file(getContext(),index).createNewFile()) return IDS[index];
        } catch (IOException ignored) {}
        throw new FileNotFoundException();
    }

    @Override public void deleteDocument(String id) throws FileNotFoundException {
        check();
        int index=index(id);
        if (index<3 || !file(getContext(),index).delete()) throw new FileNotFoundException();
    }

    @Override public ParcelFileDescriptor openDocument(String id,String mode,CancellationSignal signal)
            throws FileNotFoundException {
        check();
        int index=index(id);
        if (!"r".equals(mode) && (!"w".equals(mode) || index<3)) throw new FileNotFoundException();
        return ParcelFileDescriptor.open(file(getContext(),index),ParcelFileDescriptor.parseMode(mode));
    }
}
