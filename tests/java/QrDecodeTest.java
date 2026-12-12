import com.google.zxing.*;
import com.limelight.control.QrDecoder;
import com.limelight.control.HostAddress;
import java.util.*;

public class QrDecodeTest {
    public static void main(String[] args) throws Exception {
        String payload = "lanremote://add?host=100.88.1.2&port=47989&fp=" + "ab".repeat(32);
        int side = 360;
        com.google.zxing.common.BitMatrix qr = new MultiFormatWriter().encode(payload, BarcodeFormat.QR_CODE, side, side);
        byte[] image = new byte[side * side];
        for (int y=0;y<side;y++) for (int x=0;x<side;x++) image[y*side+x]=(byte)(qr.get(x,y)?0:255);
        for (int turn=0;turn<4;turn++) {
            String decoded = QrDecoder.decode(image,side,side);
            if (!payload.equals(decoded)) throw new AssertionError("QR rotation " + turn);
            if (!HostAddress.parseQr(decoded).authority().equals("100.88.1.2:47989")) throw new AssertionError("address");
            byte[] rotated = new byte[image.length];
            for (int y=0;y<side;y++) for (int x=0;x<side;x++) rotated[x*side+(side-1-y)]=image[y*side+x];
            image=rotated;
        }
        if (QrDecoder.decode(new byte[360*360],360,360) != null) throw new AssertionError("blank frame");
        System.out.println("QrDecodeTest passed (four rotations)");
    }
}
