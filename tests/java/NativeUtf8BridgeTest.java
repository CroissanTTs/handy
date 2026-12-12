import com.limelight.nvstream.jni.Utf8Bridge;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;

public final class NativeUtf8BridgeTest {
    static { System.loadLibrary("lanremote-text"); }
    private static native byte[] captured();
    public static void main(String[] args) {
        for (String text : new String[]{"中文与 English", "Emoji 😀 🚀", "𠮷野家", "a\u0000b", "line1\nline2"}) {
            Utf8Bridge.send(text);
            if (!Arrays.equals(text.getBytes(StandardCharsets.UTF_8), captured()))
                throw new AssertionError("Native bridge changed UTF-8 bytes for " + text);
        }
        System.out.println("NativeUtf8BridgeTest passed: actual JNI roundtrip preserves standard UTF-8");
    }
}
