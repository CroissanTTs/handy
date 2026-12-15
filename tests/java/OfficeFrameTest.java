import com.limelight.control.OfficeFrame;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.awt.image.BufferedImage;
import javax.imageio.ImageIO;

public final class OfficeFrameTest {
    private static byte[] frame(int flags, int copies, int patches, byte[] tail) {
        return ByteBuffer.allocate(19+tail.length).order(ByteOrder.BIG_ENDIAN)
            .put((byte)1).put((byte)flags).putInt(-1).putShort((short)128).putShort((short)64)
            .putShort((short)127).putShort((short)63).put((byte)1)
            .putShort((short)copies).putShort((short)patches).put(tail).array();
    }
    private static void reject(byte[] bytes) throws Exception {
        try { OfficeFrame.parse(bytes); } catch (java.io.IOException expected) { return; }
        throw new AssertionError("malformed frame accepted");
    }
    private static OfficeFrame visual(byte[] bytes) throws Exception {
        return OfficeFrame.parseVisual(bytes);
    }
    private static void rejectVisual(byte[] bytes) throws Exception {
        try { visual(bytes); } catch (IOException expected) { return; }
        throw new AssertionError("malformed V frame accepted");
    }
    private static byte[] jpeg(int width,int height) throws Exception {
        BufferedImage image = new BufferedImage(width,height,BufferedImage.TYPE_INT_RGB);
        for (int y=0;y<height;y++) for (int x=0;x<width;x++) image.setRGB(x,y,(x*31<<16)^(y*37<<8)^(x+y));
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        if (!ImageIO.write(image,"JPEG",out)) throw new AssertionError("JDK JPEG writer missing");
        return out.toByteArray();
    }
    private static byte[] visualPayload(byte[] image,int width,int height) {
        return ByteBuffer.allocate(19+image.length).put((byte)1).put((byte)3).putInt(-1)
            .putShort((short)width).putShort((short)height).putShort((short)(width-1)).putShort((short)(height-1))
            .put((byte)1).putInt(image.length).put(image).array();
    }
    private static byte[] regionalPayload(byte[] image,int width,int height,int x,int y,int w,int h) {
        return ByteBuffer.allocate(27+image.length).put((byte)2).put((byte)3).putInt(-1)
            .putShort((short)width).putShort((short)height).putShort((short)(width-1)).putShort((short)(height-1))
            .put((byte)1).putShort((short)x).putShort((short)y).putShort((short)w).putShort((short)h)
            .putInt(image.length).put(image).array();
    }
    private static OfficeFrame negotiatedVisual(byte[] bytes) throws Exception {
        return OfficeFrame.parseVisual(bytes,true);
    }
    private static void rejectRegion(byte[] bytes) throws Exception {
        try { negotiatedVisual(bytes); } catch (IOException expected) { return; }
        throw new AssertionError("malformed regional V frame accepted");
    }
    private static void regionalTests() throws Exception {
        byte[] image=jpeg(64,64), half=regionalPayload(image,128,64,0,0,64,64);
        rejectVisual(half);
        OfficeFrame parsed=negotiatedVisual(half);
        if(!parsed.regional || !parsed.jpeg || !parsed.reset || !parsed.last || parsed.sequence!=0xffffffffL ||
                parsed.width!=128 || parsed.height!=64 || parsed.cursorX!=127 || parsed.cursorY!=63 ||
                !parsed.cursorVisible || parsed.patches.size()!=1 || !parsed.copies.isEmpty())
            throw new AssertionError("regional JPEG must retain desktop and cursor coordinates");
        for(int n=0;n<half.length;n++)rejectRegion(Arrays.copyOf(half,n));
        rejectRegion(Arrays.copyOf(half,half.length+1));
        rejectRegion(null);rejectRegion(new byte[OfficeFrame.MAX_BYTES+1]);
        for(int offset:new int[]{0,1,10,14,15,17,19,21,23,26,27,half.length-1}) {
            byte[] wrong=half.clone();wrong[offset]^=0x7f;rejectRegion(wrong);
        }
        // An edge tile may end at a non-64 boundary but must still start on the grid.
        byte[] edge=jpeg(73,9), wire=regionalPayload(edge,137,73,64,64,73,9);
        OfficeFrame.Patch p=negotiatedVisual(wire).patches.get(0);
        wire[27]=0;
        if(p.x!=64 || p.y!=64 || p.width!=73 || p.height!=9 || p.cacheId!=0 || p.source!=0 || !Arrays.equals(p.png,edge))
            throw new AssertionError("region coordinates or ownership lost");
        rejectRegion(regionalPayload(image,128,63,0,0,64,64));
        rejectRegion(regionalPayload(image,127,64,0,0,64,64));
        rejectRegion(regionalPayload(image,256,128,1,0,64,64));
        rejectRegion(regionalPayload(image,256,128,0,1,64,64));
        rejectRegion(regionalPayload(image,256,128,0,0,0,64));
        rejectRegion(regionalPayload(image,256,128,0,0,64,0));
        rejectRegion(regionalPayload(edge,138,73,64,64,73,9));
        rejectRegion(regionalPayload(edge,137,74,64,64,73,9));
        rejectRegion(regionalPayload(image,256,128,64,0,128,64));
        rejectRegion(regionalPayload(visualPayload(image,64,64),128,64,0,0,64,64));
        OfficeFrame all=negotiatedVisual(visualPayload(image,64,64));
        if(!all.jpeg || all.regional)throw new AssertionError("V1 compatibility lost");
    }
    private static byte[] withoutMarker(byte[] jpeg,int marker) throws Exception {
        ByteArrayOutputStream out=new ByteArrayOutputStream();out.write(jpeg,0,2);
        int p=2;
        while(p<jpeg.length) {
            int code=jpeg[p+1]&255;
            if(code==0xda) { out.write(jpeg,p,jpeg.length-p);break; }
            int length=((jpeg[p+2]&255)<<8)|(jpeg[p+3]&255);
            if(code!=marker) out.write(jpeg,p,length+2);
            p+=length+2;
        }
        return out.toByteArray();
    }
    private static byte[] progressiveJpeg() throws Exception {
        javax.imageio.ImageWriter writer=ImageIO.getImageWritersByFormatName("JPEG").next();
        ByteArrayOutputStream out=new ByteArrayOutputStream();
        try(javax.imageio.stream.MemoryCacheImageOutputStream stream=new javax.imageio.stream.MemoryCacheImageOutputStream(out)) {
            writer.setOutput(stream);
            javax.imageio.ImageWriteParam parameters=writer.getDefaultWriteParam();
            parameters.setProgressiveMode(javax.imageio.ImageWriteParam.MODE_DEFAULT);
            writer.write(null,new javax.imageio.IIOImage(new BufferedImage(128,72,BufferedImage.TYPE_INT_RGB),null,null),parameters);
        } finally { writer.dispose(); }
        return out.toByteArray();
    }
    private static void visualTests() throws Exception {
        byte[] image=jpeg(128,72), valid=visualPayload(image,128,72);
        OfficeFrame parsed=visual(valid);
        if (!parsed.jpeg || !parsed.reset || !parsed.last ||
                parsed.sequence!=0xffffffffL || parsed.width!=128 || parsed.height!=72 || parsed.cursorX!=127 ||
                parsed.cursorY!=71 || !parsed.cursorVisible || !parsed.copies.isEmpty() || parsed.patches.size()!=1)
            throw new AssertionError("V must be one native-size full reset frame");
        OfficeFrame.Patch patch=parsed.patches.get(0);
        if (patch.x!=0 || patch.y!=0 || patch.width!=128 || patch.height!=72 || patch.cacheId!=0 || !Arrays.equals(patch.png,image))
            throw new AssertionError("V patch must own JPEG bytes without a PNG cache entry");
        valid[19]=0;
        if (patch.png[0]!=(byte)255) throw new AssertionError("V payload must be owned");
        valid=visualPayload(image,128,72);
        for(int n=0;n<valid.length;n++) rejectVisual(Arrays.copyOf(valid,n));
        rejectVisual(null); rejectVisual(new byte[OfficeFrame.MAX_BYTES+1]);
        rejectVisual(visualPayload(image,127,72)); rejectVisual(visualPayload(image,128,73));
        rejectVisual(visualPayload(image,4097,72)); rejectVisual(visualPayload(image,128,2161));
        rejectVisual(visualPayload(new byte[0],128,72));
        rejectVisual(Arrays.copyOf(valid,valid.length+1));
        for(int flags=0;flags<8;flags++) if(flags!=3) { byte[] bad=valid.clone(); bad[1]=(byte)flags; rejectVisual(bad); }
        for(int offset:new int[]{0,14,15,18,19,20,valid.length-1}) {
            byte[] bad=valid.clone(); bad[offset]=(byte)(bad[offset]^0x7f); rejectVisual(bad);
        }
        byte[] bad=valid.clone(); bad[10]=0; bad[11]=(byte)128; rejectVisual(bad);
        bad=valid.clone(); bad[14]=0; bad[10]=(byte)255; bad[11]=(byte)255;
        if(visual(bad).cursorVisible) throw new AssertionError("hidden cursor");
        // Marker segment lengths must never advance beyond the bounded JPEG payload.
        bad=image.clone(); bad[4]=(byte)255; bad[5]=(byte)255; rejectVisual(visualPayload(bad,128,72));
        bad=image.clone(); bad[4]=0; bad[5]=1; rejectVisual(visualPayload(bad,128,72));
        rejectVisual(visualPayload(Arrays.copyOf(image,image.length+1),128,72));
        rejectVisual(visualPayload(new byte[]{(byte)255,(byte)216,(byte)255,(byte)217},128,72));
        rejectVisual(visualPayload(withoutMarker(image,0xdb),128,72));
        rejectVisual(visualPayload(withoutMarker(image,0xc4),128,72));
        if (!visual(visualPayload(progressiveJpeg(),128,72)).jpeg) throw new AssertionError("progressive JPEG");
        ByteArrayOutputStream maxImage=new ByteArrayOutputStream();
        ImageIO.write(new BufferedImage(4096,2160,BufferedImage.TYPE_INT_RGB),"JPEG",maxImage);
        if (visual(visualPayload(maxImage.toByteArray(),4096,2160)).patches.get(0).width!=4096)
            throw new AssertionError("maximum native desktop must not inherit PNG tile bounds");
        // Small compressed bytes advertising huge SOF dimensions are rejected before native decoding.
        for(int i=2;i<image.length-8;i++) if((image[i]&255)==255 && (image[i+1]&255)==192) {
            bad=image.clone(); bad[i+5]=0x7f; bad[i+6]=(byte)255;
            rejectVisual(visualPayload(bad,128,72)); break;
        }
    }
    private static String metadata(OfficeFrame f) {
        StringBuilder out=new StringBuilder("{\"sequence\":"+f.sequence+",\"width\":"+f.width+",\"height\":"+f.height+
            ",\"reset\":"+f.reset+",\"last\":"+f.last+",\"cursorX\":"+f.cursorX+",\"cursorY\":"+f.cursorY+
            ",\"cursorVisible\":"+f.cursorVisible+",\"copies\":[");
        for(int i=0;i<f.copies.size();i++) { OfficeFrame.Copy c=f.copies.get(i); if(i>0)out.append(',');
            out.append('[').append(c.sx).append(',').append(c.sy).append(',').append(c.dx).append(',').append(c.dy).append(',').append(c.width).append(',').append(c.height).append(']'); }
        out.append("],\"patches\":[");
        for(int i=0;i<f.patches.size();i++) { OfficeFrame.Patch p=f.patches.get(i); if(i>0)out.append(',');
            out.append('[').append(p.x).append(',').append(p.y).append(',').append(p.width).append(',').append(p.height).append(',').append(p.cacheId).append(',').append(p.png.length).append(']'); }
        return out.append("]}").toString();
    }
    public static void main(String[] args) throws Exception {
        if(args.length==2 && args[0].equals("--visual")) { System.out.println(metadata(OfficeFrame.parseVisual(Files.readAllBytes(Path.of(args[1]))))); return; }
        if(args.length==1) { System.out.println(metadata(OfficeFrame.parse(Files.readAllBytes(Path.of(args[0]))))); return; }
        byte[] valid=frame(3,0,0,new byte[0]); OfficeFrame parsed=OfficeFrame.parse(valid);
        if(parsed.sequence!=4294967295L || !parsed.reset || !parsed.last || parsed.width!=128 || parsed.jpeg) throw new AssertionError("unsigned header");
        for(int n=0;n<valid.length;n++) reject(Arrays.copyOf(valid,n));
        reject(frame(4,0,0,new byte[0])); reject(frame(0,33,0,new byte[0])); reject(frame(0,0,4097,new byte[0]));
        reject(frame(0,0,0,new byte[1])); reject(new byte[1048577]);
        byte[] bad=valid.clone(); bad[0]=2; reject(bad); bad=valid.clone(); bad[14]=2; reject(bad);
        bad=valid.clone(); bad[6]=0; bad[7]=0; reject(bad); bad=valid.clone(); bad[10]=0; bad[11]=(byte)128; reject(bad);
        byte[] copy=ByteBuffer.allocate(12).putShort((short)0).putShort((short)0).putShort((short)64).putShort((short)0).putShort((short)64).putShort((short)64).array();
        if(OfficeFrame.parse(frame(0,1,0,copy)).copies.size()!=1) throw new AssertionError("copy");
        copy[5]=65; reject(frame(0,1,0,copy));
        byte[] patch=ByteBuffer.allocate(16).putShort((short)0).putShort((short)0).putShort((short)64).putShort((short)64).putInt(256).putInt(0).array();
        if(OfficeFrame.parse(frame(0,0,1,patch)).patches.get(0).cacheId!=256) throw new AssertionError("cache id");
        patch[10]=1; patch[11]=1; reject(frame(0,0,1,patch));
        patch[10]=0;patch[11]=1;patch[15]=1; reject(frame(0,0,1,patch));
        visualTests();
        regionalTests();
        System.out.println("OfficeFrameTest passed: F/V metadata, negotiated regions, native JPEG bounds, malformed markers, truncation and exact packet consumption");
    }
}
