import com.limelight.control.RtspDiagnostics;

public class RtspDiagnosticsTest {
    public static void main(String[] args) {
        String logs="I/moonlight-common-c(123): Rejecting partial encrypted RTSP message\n"+
            "I/moonlight-common-c(123): RTSP ANNOUNCE request failed: -1 rikey=TOP_SECRET\n"+
            "I/other(123): request=https://host/launch?rikey=SECRET\n";
        String result=RtspDiagnostics.filter(logs);
        if (!result.contains("Rejecting partial encrypted RTSP message") || !result.contains("RTSP ANNOUNCE request failed: -1"))
            throw new AssertionError("Native RTSP failure details lost");
        if (result.contains("SECRET") || result.contains("https") || result.contains("rikey"))
            throw new AssertionError("Raw log contents leaked");
        if (!RtspDiagnostics.filter("user password abc; payload dump").isEmpty()) throw new AssertionError("Non diagnostic log accepted");
        if (!RtspDiagnostics.filter("I/moonlight-common-c(2): RTSP OPTIONS request failed: -1").contains("OPTIONS"))
            throw new AssertionError("Handshake phase lost");
        System.out.println("RtspDiagnosticsTest passed");
    }
}
