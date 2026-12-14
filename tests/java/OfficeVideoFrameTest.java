package com.limelight.control;

import java.io.IOException;
import java.nio.ByteBuffer;
import java.util.Arrays;

/** Pure Java parser boundaries. No decoder, device, network, or hardware access. */
public final class OfficeVideoFrameTest {
    static byte[] au = unit(322,182);
    private static String ue(int value) {String bits=Integer.toBinaryString(value+1);return "0".repeat(bits.length()-1)+bits;}
    static byte[] unit(int width,int height) {
        int w=(width+15)/16,h=(height+15)/16;
        String bits="010000101100000000011110"+ue(0)+ue(0)+ue(2)+ue(1)+"0"+ue(w-1)+ue(h-1)+"111"+
            ue(0)+ue((w*16-width)/2)+ue(0)+ue((h*16-height)/2)+"01";
        bits+="0".repeat((8-bits.length()%8)%8);
        java.io.ByteArrayOutputStream bytes=new java.io.ByteArrayOutputStream();
        bytes.writeBytes(new byte[]{0,0,0,1,0x67});
        int zeros=0;
        for(int i=0;i<bits.length();i+=8) {
            int value=Integer.parseInt(bits.substring(i,i+8),2);
            if(zeros>=2 && value<=3) {bytes.write(3);zeros=0;}
            bytes.write(value);zeros=value==0?zeros+1:0;
        }
        bytes.writeBytes(new byte[]{0,0,1,0x68,1,0,0,1,0x65,1});return bytes.toByteArray();
    }
    static byte[] packet(int flags, byte[] data) {
        return ByteBuffer.allocate(19+data.length).put((byte)1).put((byte)flags).putInt(-1)
            .putShort((short)321).putShort((short)181).putShort((short)320).putShort((short)180)
            .put((byte)1).putInt(data.length).put(data).array();
    }
    static void reject(byte[] data) throws Exception {
        try { OfficeVideoFrame.parse(data); } catch(IOException expected) { return; }
        throw new AssertionError("invalid H264 accepted");
    }
    public static void main(String[] args) throws Exception {
        if(args.length==2 && args[0].equals("--compact")) {
            byte[] packet=java.nio.file.Files.readAllBytes(java.nio.file.Path.of(args[1]));
            reject(packet); // No ALPN capability.
            OfficeVideoFrame f=OfficeVideoFrame.parse(packet,true);
            System.out.println(f.width+":"+f.height+":"+f.streamWidth+":"+f.streamHeight+":"+f.cursorX+":"+f.cursorY+":"+f.reset);
            for(int index:new int[]{15,17,19}) {
                byte[] bad=packet.clone();
                bad[index]^=1;
                try { OfficeVideoFrame.parse(bad,true);throw new AssertionError("Bad compact header accepted"); }
                catch(IOException expected) { }
            }
            return;
        }
        if(args.length==1) {
            OfficeVideoFrame parsed=OfficeVideoFrame.parse(java.nio.file.Files.readAllBytes(java.nio.file.Path.of(args[0])));
            System.out.println(parsed.sequence+":"+parsed.width+":"+parsed.height+":"+parsed.reset);return;
        }
        OfficeVideoFrame frame = OfficeVideoFrame.parse(packet(3,au));
        if(frame.sequence!=0xffffffffL || frame.width!=321 || frame.height!=181 || !frame.reset || !frame.cursorVisible)
            throw new AssertionError();
        if(OfficeVideoFrame.parse(packet(2,new byte[]{0,0,1,0x41,1})).reset) throw new AssertionError();
        reject(packet(3,new byte[]{0,0,1,0x65,1})); // Missing SPS/PPS.
        reject(packet(3,new byte[]{0,0,1,0x67,1,1,1,0,0,1,0x68,1})); // No picture.
        reject(packet(1,au));
        reject(packet(2,new byte[]{0,0,1}));
        reject(packet(2,new byte[]{0,0,1,(byte)0xc1,1}));
        reject(packet(2,new byte[]{0,0,1,0x41,1,0,0,1}));
        reject(packet(3,new byte[]{0,0,1,0x65,1,0,0,1,0x67,0x42,0,0x1e,0,0,1,0x68,1}));
        reject(packet(2,new byte[]{0,0,1,0x05,1}));
        byte[] mixed=Arrays.copyOf(au,au.length+5);
        System.arraycopy(new byte[]{0,0,1,0x41,1},0,mixed,au.length,5);reject(packet(3,mixed));
        reject(packet(2,new byte[]{7,0,0,1,0x41,1}));
        reject(Arrays.copyOf(packet(3,au),20));
        byte[] invalid=packet(3,au);invalid[10]=1;invalid[11]=66;reject(invalid); // cursor beyond width.
        invalid=packet(3,au);invalid[14]=2;reject(invalid);
        invalid=packet(3,au);invalid[6]=0;invalid[7]=0;reject(invalid);
        invalid=packet(3,au);invalid[15]=1;reject(invalid); // length overflow/bounds.
        reject(new byte[1048577]);
        reject(packet(3,unit(80,80))); // SPS cropped dimensions disagree with header.
        reject(packet(3,unit(4096,4096))); // Allocation would exceed pixel budget.
        invalid=packet(3,au);invalid[24]=100;reject(invalid); // Unsupported high profile.
        reject(packet(3,new byte[]{0,0,1,0x67,66,(byte)192,30,0,0,1,0x68,1,0,0,1,0x65,1}));
        System.out.println("OfficeVideoFrameTest passed");
    }
}
