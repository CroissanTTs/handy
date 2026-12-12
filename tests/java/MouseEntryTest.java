import java.nio.file.*;
public class MouseEntryTest {
 static String read(String file)throws Exception{return Files.readString(Path.of("android/app/src/main/"+file));}
 static void check(boolean b,String why){if(!b)throw new AssertionError(why);}
 public static void main(String[] args)throws Exception{
  String a=read("java/com/limelight/control/MouseActivity.java"),s=read("java/com/limelight/utils/ServerHelper.java"),v=read("java/com/limelight/AppView.java"),g=read("java/com/limelight/grid/AppGridAdapter.java");
  check(a.contains("setControllerOnly(true)")&&a.contains("configureDesktop(1920,1080,false,false,false)"),"mouse only config");
  check(!a.contains("new OfficeDesktopView")&&!a.contains("new OfficeVideoSurface")&&!a.contains("startAutoDesktop"),"never allocate desktop renderer or route");
  check(s.contains("startMouse")&&s.contains("MouseActivity.class"),"direct mouse activity launch");
  check(v.contains("case DISPLAY_ONLY_ID:")&&v.contains("ServerHelper.startDisplayOnly(")&&s.contains("OfficeActivity.EXTRA_DISPLAY_ONLY"),"Desktop menu opens the local display-only session");
  check(v.contains("localMouse")&&v.contains("if (app.localMouse)")&&v.contains("if (selectedApp.localMouse)"),"tagged local tile cannot use remote menus");
  check(g.contains("if (!isBuiltIn(app)) loader.queueCacheLoad")&&g.contains("if (isBuiltIn(obj))")&&g.contains("return app.localMouse ||"),"local tile never requests remote art");
  check(read("AndroidManifest.xml").contains(".control.MouseActivity"),"activity declaration");
  System.out.println("MouseEntryTest passed");
 }
}
