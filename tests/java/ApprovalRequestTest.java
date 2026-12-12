import com.limelight.control.ApprovalRequest;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.*;
import java.security.spec.*;
import java.util.Base64;
import javax.crypto.Cipher;
import javax.crypto.spec.OAEPParameterSpec;
import javax.crypto.spec.PSource;

public class ApprovalRequestTest {
    public static void main(String[] args) throws Exception {
        if (args.length == 1) {
            PublicKey key = KeyFactory.getInstance("RSA").generatePublic(new X509EncodedKeySpec(Files.readAllBytes(Path.of(args[0]))));
            System.out.println(ApprovalRequest.create(key, "我的安卓", 1000).deviceName);
            return;
        }
        KeyPairGenerator generator = KeyPairGenerator.getInstance("RSA"); generator.initialize(2048);
        java.util.Map<String, String> saved = new java.util.HashMap<>();
        saved.put("uuid:computer-1", "ab".repeat(32));
        if (!ApprovalRequest.requiredFingerprint("computer-1", "10.1.1.1:47989", saved).equals("ab".repeat(32)))
            throw new AssertionError("QR fingerprint must survive a changed active address");
        saved.put("10.1.1.1:47989", "cd".repeat(32));
        try { ApprovalRequest.requiredFingerprint("computer-1", "10.1.1.1:47989", saved); throw new AssertionError("Conflicting identities accepted"); }
        catch (java.security.GeneralSecurityException expected) {}
        KeyPair key = generator.generateKeyPair();
        ApprovalRequest a = ApprovalRequest.create(key.getPublic(), "Android", 1000);
        ApprovalRequest b = ApprovalRequest.create(key.getPublic(), "Android", 1000);
        if (a.nonce.equals(b.nonce) || a.deviceName.equals(b.deviceName)) throw new AssertionError("Requests must be fresh");
        String[] parts = a.deviceName.split("\\.");
        Cipher cipher = Cipher.getInstance("RSA/ECB/OAEPPadding");
        cipher.init(Cipher.DECRYPT_MODE, key.getPrivate(), new OAEPParameterSpec("SHA-256", "MGF1", MGF1ParameterSpec.SHA256, PSource.PSpecified.DEFAULT));
        String plaintext = new String(cipher.doFinal(Base64.getUrlDecoder().decode(parts[2])), StandardCharsets.US_ASCII);
        if (!plaintext.startsWith("LR1|1180|" + a.nonce + "|" + a.pin + "|")) throw new AssertionError("Wrong binding or OAEP parameters");
        if (!a.pin.matches("[0-9]{4}")) throw new AssertionError("Internal PIN format");
        if (!ApprovalRequest.fingerprint(key.getPublic().getEncoded()).matches("[a-f0-9]{64}")) throw new AssertionError("Fingerprint");
        System.out.println("ApprovalRequestTest passed");
    }
}
