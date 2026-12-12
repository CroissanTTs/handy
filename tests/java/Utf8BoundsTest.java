import com.limelight.nvstream.jni.Utf8Bridge;
import java.util.Collections;

public final class Utf8BoundsTest {
    private static void reject(Runnable action) {
        try { action.run(); } catch (IllegalArgumentException expected) { return; }
        throw new AssertionError("invalid text was accepted");
    }
    public static void main(String[] args) {
        reject(() -> Utf8Bridge.send(null));
        Utf8Bridge.send(String.join("", Collections.nCopies(4096, "😀")));
        reject(() -> Utf8Bridge.send(String.join("", Collections.nCopies(4097, "😀"))));
        reject(() -> Utf8Bridge.send(String.join("", Collections.nCopies(5462, "你"))));
        Utf8Bridge.send("");
        System.out.println("Utf8BoundsTest passed: 16 KiB counts standard UTF-8 bytes");
    }
}
