import com.limelight.control.OfficeAuth;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.io.ByteArrayInputStream;
import java.security.*;
import java.security.cert.*;
import java.security.spec.PKCS8EncodedKeySpec;
import java.util.Base64;

public final class OfficeAuthTest {
    private static void reject(String host,String nonce) throws Exception {
        try { OfficeAuth.challenge(host,nonce); } catch(IllegalArgumentException expected) {return;}
        throw new AssertionError("invalid challenge accepted");
    }
    public static void main(String[] args) throws Exception {
        if(args.length==4) {
            CertificateFactory cf=CertificateFactory.getInstance("X.509");
            X509Certificate host=(X509Certificate)cf.generateCertificate(new ByteArrayInputStream(Files.readAllBytes(Path.of(args[0]))));
            X509Certificate client=(X509Certificate)cf.generateCertificate(new ByteArrayInputStream(Files.readAllBytes(Path.of(args[1]))));
            PrivateKey key=KeyFactory.getInstance("RSA").generatePrivate(new PKCS8EncodedKeySpec(Files.readAllBytes(Path.of(args[2]))));
            System.out.println(OfficeAuth.authJson(host,OfficeAuth.fingerprint(host),Files.readString(Path.of(args[3])).trim(),client,key)); return;
        }
        String host="a".repeat(64),nonce=Base64.getUrlEncoder().withoutPadding().encodeToString(new byte[32]);
        String challenge=new String(OfficeAuth.challenge(host,nonce),StandardCharsets.US_ASCII);
        if(!challenge.equals("LRO1\n"+host+"\n"+nonce)) throw new AssertionError("challenge changed");
        reject(host,nonce+"="); reject(host,nonce.substring(1)); reject(host.toUpperCase(),nonce); reject(host+"\n",nonce);
        reject(host,nonce.substring(0,42)+"B"); reject(host,"+"+nonce.substring(1)); reject(null,nonce);
        if(!OfficeAuth.parseMessage("{\"type\":\"keepalive\"}".getBytes(StandardCharsets.UTF_8)).get("type").equals("keepalive")) throw new AssertionError("JSON decode");
        for(String json:new String[]{"{\"type\":\"hello\",\"type\":\"ready\"}","{\"n\":01}","{\"n\":1.1}","{} trailing","{\"n\":[]}","{\"n\":\"\\uD800\"}","{\"n\":true,}","{\"n\":\"\\u００６１\"}"}) {
            try { OfficeAuth.parseMessage(json.getBytes(StandardCharsets.UTF_8)); throw new AssertionError("bad JSON accepted: "+json); }
            catch(java.io.IOException expected) {}
        }
        try { OfficeAuth.parseMessage(new byte[]{(byte)0xff}); throw new AssertionError("bad UTF-8 accepted"); } catch(java.io.IOException expected) {}
        KeyPairGenerator gen=KeyPairGenerator.getInstance("RSA"); gen.initialize(2048); KeyPair pair=gen.generateKeyPair();
        byte[] signature=OfficeAuth.sign(host,nonce,pair.getPrivate());
        Signature verifier=Signature.getInstance("SHA256withRSA");verifier.initVerify(pair.getPublic());verifier.update(OfficeAuth.challenge(host,nonce));
        if(!verifier.verify(signature)) throw new AssertionError("RSA signature");
        var side=java.util.Arrays.stream(OfficeAuth.class.getDeclaredMethods())
                .filter(m->m.getName().equals("inputChallenge")).findFirst()
                .orElseThrow(()->new AssertionError("Independent input requires a domain-separated challenge binding both nonces"));
        side.setAccessible(true);
        String inputNonce="b"+"A".repeat(42);
        byte[] bound=(byte[])side.invoke(null,host,inputNonce,nonce);
        if(!new String(bound,StandardCharsets.US_ASCII).equals("LRO1\n"+host+"\n"+inputNonce+"\ninput-v1\n"+nonce))
            throw new AssertionError("Input authentication must bind the host, side challenge, codec and live display");
        for(String session:new String[]{inputNonce,nonce+"=",nonce.substring(1),nonce.substring(0,42)+"B",null}) {
            try {side.invoke(null,host,inputNonce,session);throw new AssertionError("Invalid or reused session challenge accepted");}
            catch(java.lang.reflect.InvocationTargetException error){if(!(error.getCause() instanceof IllegalArgumentException))throw error;}
        }
        System.out.println("OfficeAuthTest passed: exact LRO1 RSA challenge and canonical host/nonce bounds");
    }
}
