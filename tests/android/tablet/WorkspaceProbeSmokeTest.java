package org.handy.fixture;

import android.app.Application;
import android.app.Instrumentation;
import android.content.Context;
import android.os.Bundle;
import com.limelight.control.LauncherIconUiTest;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;

import static org.junit.Assert.assertTrue;

/** Exercise the same detached views and real fixture assertions as the optional on-device probe.
 * No network, media native library, installed APK, system picker, or persistent device state. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk=34, application=Application.class, instrumentedPackages="com.limelight.nvstream.jni",
        shadows=LauncherIconUiTest.NoNativeAudio.class, qualifiers="zh-rCN-sw390dp-w390dp-h844dp-port-mdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class WorkspaceProbeSmokeTest {
    private void runOne(int width,int height,boolean shortcuts,float font) throws Exception {
        Bundle input=new Bundle(), output=new Bundle();
        input.putString("widthDp",Integer.toString(width));
        input.putString("heightDp",Integer.toString(height));
        input.putString("density","160");
        input.putString("fontScale",Float.toString(font));
        input.putString("shortcutKeys",Boolean.toString(shortcuts));
        Instrumentation offline=new Instrumentation(){
            @Override public Context getTargetContext(){return RuntimeEnvironment.getApplication();}
            @Override public void runOnMainSync(Runnable runner){runner.run();}
        };
        try {new HandyWorkspaceProbe(offline,input,output).run();}
        catch (Exception error){throw new AssertionError("Detached probe failed at "+output.getString("check"),error);}
        assertTrue(output.toString(),output.getBoolean(shortcuts?"buttons":"complete"));
    }

    @Test public void homePhone() throws Exception {runOne(390,844,false,1);}
    @Test public void homePhoneLandscape() throws Exception {runOne(844,390,false,1);}
    @Test public void homeNarrowLargeType() throws Exception {runOne(320,568,false,1.30f);}
    @Test public void homeTablet() throws Exception {runOne(1024,768,false,1);}
    @Test public void homeTabletPortrait() throws Exception {runOne(768,1024,false,1);}
    @Test public void pickerPhone() throws Exception {runOne(390,844,true,1);}
    @Test public void pickerLandscape() throws Exception {runOne(844,390,true,1);}
}
