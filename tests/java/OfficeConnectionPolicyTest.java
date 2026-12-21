import java.nio.file.Files;
import java.nio.file.Path;
import java.net.URLClassLoader;
import java.util.ArrayList;
import java.util.Map;
import javax.tools.ToolProvider;

/** Compile the real connection with inert Android bindings. Only synthetic in-memory sessions are allowed. */
public final class OfficeConnectionPolicyTest {
    public static void main(String[] args) throws Exception {
        Path scratch = Files.createTempDirectory("office-connection-jvm-");
        try {
            Path classes = Files.createDirectory(scratch.resolve("classes"));
            Map<String,String> stubs = Map.of(
                "android/os/Build.java", "package android.os;public class Build { public static class VERSION { public static final int SDK_INT=33; } }",
                "android/content/Context.java", "package android.content; public class Context { public Context getApplicationContext() { return this; } }",
                "com/limelight/binding/PlatformBinding.java", "package com.limelight.binding; public class PlatformBinding { public static com.limelight.nvstream.http.LimelightCryptoProvider identity; public static com.limelight.nvstream.http.LimelightCryptoProvider getCryptoProvider(android.content.Context context) { if(identity==null)throw new AssertionError(\"Only synthetic identities are allowed\");return identity; } }"
            );
            ArrayList<String> compile = new ArrayList<>();
            compile.addAll(java.util.List.of("-encoding", "UTF-8", "-d", classes.toString()));
            for (var entry : stubs.entrySet()) {
                Path file = scratch.resolve(entry.getKey());
                Files.createDirectories(file.getParent());
                Files.writeString(file, entry.getValue());
                compile.add(file.toString());
            }
            Path source = Path.of("android/app/src/main/java/com/limelight");
            for (String file : new String[]{"control/OfficeConnection.java", "control/ChineseUi.java", "control/OfficePacketReader.java", "control/OfficeInputQueue.java",
                    "control/OfficeFrame.java", "control/OfficeVideoFrame.java", "control/OfficeAuth.java", "control/OfficeStatus.java", "control/RemoteInput.java", "control/FileTransfer.java", "control/MobileSyncLink.java",
                    "control/DesktopRelease.java", "control/DesktopPresence.java", "control/ConfirmedPaste.java", "control/RegionalKey.java",
                    "nvstream/input/KeyboardPacket.java", "nvstream/http/LimelightCryptoProvider.java"})
                compile.add(source.resolve(file).toString());
            compile.add("tests/java/OfficePacketReaderTest.java");
            compile.add(source.resolve("control/OfficeChannel.java").toString());
            compile.add("tests/java/OfficeChannelsTest.java");
            if (ToolProvider.getSystemJavaCompiler().run(null, System.out, System.err, compile.toArray(String[]::new)) != 0)
                throw new AssertionError("Connection policy compilation failed");
            try (URLClassLoader loader = new URLClassLoader(new java.net.URL[]{classes.toUri().toURL()}, ClassLoader.getPlatformClassLoader())) {
                var main = loader.loadClass("OfficePacketReaderTest").getMethod("main", String[].class);
                for (String mode : new String[]{"--connection-policy", "--writer-heartbeat", "--channels"}) {
                    try { main.invoke(null, (Object)new String[]{mode}); }
                    catch (java.lang.reflect.InvocationTargetException wrapped) {
                        if (wrapped.getCause() instanceof Error) throw (Error)wrapped.getCause();
                        if (wrapped.getCause() instanceof Exception) throw (Exception)wrapped.getCause();
                        throw wrapped;
                    }
                }
            }
        } finally {
            // Only the unique temporary tree owned by this test is removed.
            try (var paths = Files.walk(scratch)) {
                for (Path path : paths.sorted(java.util.Comparator.reverseOrder()).toList()) {
                    if (!path.toAbsolutePath().normalize().startsWith(scratch.toAbsolutePath().normalize()))
                        throw new AssertionError("Temporary cleanup escaped its root");
                    Files.deleteIfExists(path);
                }
            }
        }
        System.out.println("OfficeConnectionPolicyTest passed: exact legacy fallback, independent pong and interruptible queue");
    }
}
