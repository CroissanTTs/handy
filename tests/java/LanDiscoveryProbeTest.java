import com.limelight.discovery.LanDiscoveryProbe;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.Collections;
import java.util.Set;
import java.util.concurrent.atomic.AtomicReference;

public final class LanDiscoveryProbeTest {
    public static void main(String[] args) throws Exception {
        InetAddress localhost=InetAddress.getByName("127.0.0.1");
        Set<InetAddress> destinations=Collections.singleton(localhost);
        if(args.length>0) {
            try (DatagramSocket socket=new DatagramSocket()) {
                check(LanDiscoveryProbe.search(socket,destinations,Integer.parseInt(args[0]),350).equals(destinations),
                        "Java client must recognize the actual Windows responder");
            }
            return;
        }
        check(LanDiscoveryProbe.broadcast((Inet4Address)InetAddress.getByName("192.168.2.10"),23)
                .getHostAddress().equals("192.168.3.255"),"directed broadcast uses the actual link prefix");
        byte[] query="LANREMOTE/1 DISCOVER\0".getBytes(StandardCharsets.US_ASCII);
        byte[] reply="LANREMOTE/1 FOUND\0".getBytes(StandardCharsets.US_ASCII);
        AtomicReference<Throwable> serverFailure=new AtomicReference<>();
        try (DatagramSocket server=new DatagramSocket(0,localhost);
             DatagramSocket client=new DatagramSocket()) {
            server.setSoTimeout(1000);
            Thread responder=new Thread(()->{
                try {
                    // Lose the first packet to exercise the bounded retry.
                    DatagramPacket packet=new DatagramPacket(new byte[128],128);
                    server.receive(packet);
                    packet.setLength(128);
                    server.receive(packet);
                    check(packet.getLength()==query.length+16&&Arrays.equals(query,Arrays.copyOf(packet.getData(),query.length)),
                            "probe contains only the fixed token and random nonce");
                    byte[] answer=Arrays.copyOf(reply,reply.length+16);
                    System.arraycopy(packet.getData(),query.length,answer,reply.length,16);
                    answer[reply.length]^=1;
                    server.send(new DatagramPacket(answer,answer.length,packet.getSocketAddress()));
                    answer[reply.length]^=1;
                    server.send(new DatagramPacket(answer,answer.length,packet.getSocketAddress()));
                } catch (Throwable error) {serverFailure.set(error);}
            });
            responder.start();
            Set<InetAddress> found=LanDiscoveryProbe.search(client,destinations,server.getLocalPort(),450);
            responder.join(1200);
            if(serverFailure.get()!=null)throw new AssertionError(serverFailure.get());
            check(found.equals(destinations),"a matching reply learns only the unicast sender");
        }
        System.out.println("LanDiscoveryProbeTest passed: on-link prefix, loss recovery, nonce check and bounded results");
    }
    private static void check(boolean passed,String message) {
        if(!passed)throw new AssertionError(message);
    }
}
