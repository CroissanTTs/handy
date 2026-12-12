import com.limelight.control.DiagnosticEnvelope;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.*;

public class DiagnosticEnvelopeTest {
    static void check(boolean ok, String why) { if (!ok) throw new AssertionError(why); }
    static String field(String body, String name) {
        String prefix = "\"" + name + "\":\"";
        int start = body.indexOf(prefix) + prefix.length();
        return body.substring(start, body.indexOf('"', start));
    }
    public static void main(String[] args) throws Exception {
        if (args.length == 4) {
            byte[] hostDer = java.nio.file.Files.readAllBytes(java.nio.file.Path.of(args[0]));
            byte[] clientDer = java.nio.file.Files.readAllBytes(java.nio.file.Path.of(args[1]));
            PrivateKey key = KeyFactory.getInstance("RSA").generatePrivate(new java.security.spec.PKCS8EncodedKeySpec(
                    java.nio.file.Files.readAllBytes(java.nio.file.Path.of(args[2]))));
            String payloadJson = java.nio.file.Files.readString(java.nio.file.Path.of(args[3]), StandardCharsets.UTF_8);
            System.out.write(DiagnosticEnvelope.encodePayload(DiagnosticEnvelope.fingerprint(hostDer), clientDer, key, payloadJson));
            return;
        }
        KeyPairGenerator gen = KeyPairGenerator.getInstance("RSA"); gen.initialize(2048);
        KeyPair pair = gen.generateKeyPair();
        byte[] cert = new byte[900]; Arrays.fill(cert, (byte) 0xfb);
        String host = DiagnosticEnvelope.fingerprint("host A".getBytes(StandardCharsets.UTF_8));
        DiagnosticEnvelope.Event event = new DiagnosticEnvelope.Event(UUID.randomUUID().toString(), UUID.randomUUID().toString(),
                123L, "stage_failed", "RTSP\u0000\u007f\u0085", -1, "failed\n\tquoted \" x\\y", "1080p60", "active=vpn; available=wifi,vpn");
        String wire = new String(DiagnosticEnvelope.encode(host, cert, pair.getPrivate(), event), StandardCharsets.UTF_8);
        check(wire.startsWith("{\"v\":1,\"host\":\"" + host), "wire fields/version");
        check(!field(wire, "cert").contains("="), "certificate padding forbidden");
        check(Arrays.equals(cert, Base64.getUrlDecoder().decode(field(wire, "cert"))), "certificate DER unchanged");
        String payload = field(wire, "payload");
        String json = new String(Base64.getUrlDecoder().decode(payload), StandardCharsets.UTF_8);
        check(json.contains("\"stage\":\"RTSP\"") && json.contains("failed\\n\\tquoted \\\" x\\\\y"), "controls removed, JSON escaped");
        Signature verifier = Signature.getInstance("SHA256withRSA"); verifier.initVerify(pair.getPublic());
        verifier.update(("LRD1\n" + host + "\n" + payload).getBytes(StandardCharsets.US_ASCII));
        check(verifier.verify(Base64.getUrlDecoder().decode(field(wire, "signature"))), "RSA signature verifies");
        verifier.initVerify(pair.getPublic()); verifier.update(("LRD1\n" + "0".repeat(64) + "\n" + payload).getBytes(StandardCharsets.US_ASCII));
        check(!verifier.verify(Base64.getUrlDecoder().decode(field(wire, "signature"))), "signature bound to host");
        verifier.initVerify(pair.getPublic()); verifier.update(("LRD1\n" + host + "\n" + payload + "A").getBytes(StandardCharsets.US_ASCII));
        check(!verifier.verify(Base64.getUrlDecoder().decode(field(wire, "signature"))), "signature bound to payload");
        DiagnosticEnvelope.Event huge = new DiagnosticEnvelope.Event(event.id, event.session, 123L, "terminated", "S".repeat(500), 3,
                "汉😀\"\\\n".repeat(4000), "P".repeat(500), "N".repeat(500));
        byte[] limited = DiagnosticEnvelope.encode(host, cert, pair.getPrivate(), huge);
        check(limited.length <= 16384, "envelope <=16KiB");
        check(Base64.getUrlDecoder().decode(field(new String(limited, StandardCharsets.UTF_8), "payload")).length <= 10240, "payload <=10KiB");
        check(huge.stage.length() == 160 && huge.profile.length() == 160 && huge.network.length() == 160 && huge.message.codePointCount(0, huge.message.length()) <= 4096, "field caps");
        DiagnosticEnvelope.Event privateText = new DiagnosticEnvelope.Event(event.id, event.session, 1, "started", "", null,
                "https://host/launch?rikey=SECRET&pin=1234 macro=PRIVATE text=INPUT", "", "");
        check(!privateText.message.contains("SECRET") && !privateText.message.contains("1234") && !privateText.message.contains("PRIVATE") && !privateText.message.contains("INPUT"), "privacy filtering");
        try { DiagnosticEnvelope.encode("NOT A PIN", cert, pair.getPrivate(), event); throw new AssertionError("invalid host accepted"); } catch (IllegalArgumentException expected) {}
        try { DiagnosticEnvelope.encode(host, new byte[20000], pair.getPrivate(), event); throw new AssertionError("oversized certificate accepted"); } catch (IllegalArgumentException expected) {}
        try { new DiagnosticEnvelope.Event(event.id, event.session, 0, "started", "", null, "", "", ""); throw new AssertionError("zero time accepted"); } catch (IllegalArgumentException expected) {}
        System.out.println("DiagnosticEnvelopeTest passed");
    }
}
