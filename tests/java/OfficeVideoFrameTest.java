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
    private static byte[] video(int version, int flags, int width, int height,
                                int x, int y, int w, int h, byte[] data) {
        boolean compact=version==2 || version==4;
        int header=19+(compact?4:0)+(version>=3?8:0);
        ByteBuffer bytes=ByteBuffer.allocate(header+data.length);
        bytes.put((byte)version).put((byte)flags).putInt(-1).putShort((short)width).putShort((short)height)
                .putShort((short)(width-1)).putShort((short)(height-1)).put((byte)1);
        if(compact) bytes.putShort((short)(2*((width+1)/3))).putShort((short)(2*((height+1)/3)));
        if(version>=3) bytes.putShort((short)x).putShort((short)y).putShort((short)w).putShort((short)h);
        return bytes.putInt(data.length).put(data).array();
    }
    private static void reject(byte[] packet, boolean spatial, boolean regions) throws Exception {
        try { OfficeVideoFrame.parse(packet,spatial,regions); }
        catch(IOException expected) { return; }
        throw new AssertionError("Unexpected video accepted with spatial="+spatial+" regions="+regions);
    }
    private static void regionHeaders() throws Exception {
        byte[] nativeAu=unit(1920,1080), compactAu=unit(1280,720);
        byte[] delta={0,0,1,0x41,1};
        for(int version=1;version<=4;version++) {
            boolean compact=version==2 || version==4, region=version>=3;
            byte[] sample=compact?compactAu:nativeAu;
            // Exactly half of the desktop. The bottom edge is not tile-aligned.
            byte[] valid=video(version,3,1920,1080,960,0,960,1080,sample);
            if(region) {
                reject(valid);
                try { OfficeVideoFrame.parse(valid,true);throw new AssertionError("Legacy region accepted"); }
                catch(IOException expected) { }
            }
            for(boolean spatial:new boolean[]{false,true}) for(boolean regions:new boolean[]{false,true}) {
                if((compact && !spatial) || (region && !regions)) {
                    reject(valid,spatial,regions);
                    continue;
                }
                OfficeVideoFrame f=OfficeVideoFrame.parse(valid,spatial,regions);
                if(f.sequence!=0xffffffffL || !f.reset || f.width!=1920 || f.height!=1080 ||
                        f.cursorX!=1919 || f.cursorY!=1079 || !f.cursorVisible ||
                        f.streamWidth!=(compact?1280:1920) || f.streamHeight!=(compact?720:1080) ||
                        f.regionX!=(region?960:0) || f.regionY!=0 ||
                        f.regionWidth!=(region?960:0) || f.regionHeight!=(region?1080:0) ||
                        !Arrays.equals(f.data,sample)) throw new AssertionError("Bad H"+version+" metadata");
            }
            // Cut just before every byte of both the header and the AVC payload.
            for(int n=0;n<valid.length;n++) reject(Arrays.copyOf(valid,n),true,true);
            reject(Arrays.copyOf(valid,valid.length+1),true,true);
            if(!region) continue;
            // Region coordinates always refer to the desktop, even outside the compact raster.
            OfficeVideoFrame edge=OfficeVideoFrame.parse(video(version,2,1365,769,1280,704,85,65,delta),true,true);
            if(edge.reset || edge.regionX!=1280 || edge.regionY!=704 || edge.regionWidth!=85 || edge.regionHeight!=65 ||
                    edge.streamWidth!=(compact?910:1365) || edge.streamHeight!=(compact?512:769))
                throw new AssertionError("Desktop edge was rescaled");
            OfficeVideoFrame corner=OfficeVideoFrame.parse(video(version,2,1920,1080,0,0,64,64,delta),true,true);
            if(corner.regionWidth!=64 || corner.cursorX!=1919) throw new AssertionError("Cursor clipped to region");
            for(int[] bad:new int[][]{{0,0,0,64},{0,0,64,0},{1,0,63,64},{0,1,64,63},
                    {0,0,65,64},{0,0,64,63},{1856,0,128,64},{0,1024,64,64},
                    {0,0,1024,1080},{0,0,1920,1080},{0,0,65535,65535},{65472,0,128,64}})
                reject(video(version,2,1920,1080,bad[0],bad[1],bad[2],bad[3],delta),true,true);
            reject(video(version,3,1920,1080,0,0,64,64,unit(64,64)),true,true); // SPS must match the raster.
            reject(video(version,3,1920,1080,0,0,64,64,compact?nativeAu:compactAu),true,true);
            reject(video(version,3,1920,1080,0,0,64,64,delta),true,true);
            byte[] invalid=valid.clone();invalid[14]=0;reject(invalid,true,true); // Hidden cursor must be zero.
            invalid=valid.clone();invalid[1]=7;reject(invalid,true,true);
            invalid=valid.clone();invalid[0]=5;reject(invalid,true,true);
            invalid=valid.clone();invalid[valid.length-sample.length-4]=(byte)0xff;reject(invalid,true,true);
            if(compact) {
                invalid=valid.clone();invalid[16]^=1;reject(invalid,true,true);
                reject(video(4,2,1280,719,0,0,64,64,delta),true,true);
            }
        }
        reject(null,true,true);
        reject(new byte[1048577],true,true);
    }
    private static void boundariesAndOwnership() throws Exception {
        // Exhaustively cover overlapping start codes, zero runs, emulation
        // prevention, and partial prefixes at both ends of a search window.
        for(int pattern=0;pattern<65536;pattern++) {
            byte[] bytes=new byte[8];
            for(int i=0;i<bytes.length;i++)bytes[i]=(byte)((pattern>>(2*i))&3);
            for(int offset=0;offset<=bytes.length;offset++) {
                int expected=bytes.length;
                for(int p=offset;p+2<bytes.length;p++)
                    if(bytes[p]==0&&bytes[p+1]==0&&(bytes[p+2]==1||
                            p+3<bytes.length&&bytes[p+2]==0&&bytes[p+3]==1)) {expected=p;break;}
                if(OfficeVideoFrame.nextPrefix(bytes,offset)!=expected)throw new AssertionError("missed AVC delimiter");
            }
        }
        byte[] payload=packet(3,au);
        byte[] envelope=ByteBuffer.allocate(payload.length+1).put((byte)'H').put(payload).array();
        OfficeVideoFrame parsed=OfficeVideoFrame.parsePacket(envelope,false,false);
        Arrays.fill(envelope,(byte)0);
        OfficeVideoFrame.DecoderInput split=parsed.decoderInput();
        if(!Arrays.equals(parsed.data,au)||!Arrays.equals(split.sample,new byte[]{0,0,1,0x65,1})
                ||!Arrays.equals(split.pps,new byte[]{0,0,0,1,0x68,1})||split.sps.length<5)
            throw new AssertionError("AVC sample aliased the envelope or lost start codes");
        byte[] wrong=ByteBuffer.allocate(payload.length+1).put((byte)'F').put(payload).array();
        for(byte[] bad:new byte[][]{null,{},wrong,{'H'},new byte[1048578]}) {
            try { OfficeVideoFrame.parsePacket(bad,true,true);throw new AssertionError("accepted bad packet"); }
            catch(IOException expected) { }
        }
    }
    public static void main(String[] args) throws Exception {
        if(args.length>1 && args[0].equals("--edges")) {
            for(int i=1;i<args.length;i++) {
                OfficeVideoFrame f=OfficeVideoFrame.parse(java.nio.file.Files.readAllBytes(java.nio.file.Path.of(args[i])));
                if(!f.cursorVisible || f.regionWidth!=0 || f.regionHeight!=0 ||
                        f.width!=f.streamWidth || f.height!=f.streamHeight) throw new AssertionError("Expected full desktop");
                System.out.println(f.sequence+":"+f.width+":"+f.height+":"+f.cursorX+":"+f.cursorY+":"+f.reset);
            }
            return;
        }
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
        boundariesAndOwnership();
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
        regionHeaders();
        System.out.println("OfficeVideoFrameTest passed");
    }
}
