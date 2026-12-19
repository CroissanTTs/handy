import com.limelight.nvstream.jni.Utf8Bridge;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;

public final class NativeUtf8BridgeTest {
    static { System.loadLibrary("lanremote-text"); }
    private static native byte[] captured();
    private static native int timing(int fakeDescriptor);
    public static void main(String[] args) {
        for (String text : new String[]{"中文与 English", "Emoji 😀 🚀", "𠮷野家", "a\u0000b", "line1\nline2"}) {
            Utf8Bridge.send(text);
            if (!Arrays.equals(text.getBytes(StandardCharsets.UTF_8), captured()))
                throw new AssertionError("Native bridge changed UTF-8 bytes for " + text);
        }
        if (timing(4)!=29999 || timing(6)!=120000) throw new AssertionError("TCP RTT not in microseconds");
        for(int invalid:new int[]{-1,1,2,3,5,7})
            if(timing(invalid)!=-1)throw new AssertionError("Invalid TCP sample accepted: "+invalid);
        System.out.println("NativeUtf8BridgeTest passed: UTF-8 roundtrip and simulated TCP_INFO samples");
    }
}
