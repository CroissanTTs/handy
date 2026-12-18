package com.limelight.control;

import java.io.IOException;
import java.nio.ByteBuffer;
import java.io.ByteArrayOutputStream;
import java.awt.image.BufferedImage;
import javax.imageio.ImageIO;

/** No Android runtime, capture, networking, or input injection. */
public final class OfficeFrameOrderTest {
    private static OfficeFrame frame(long sequence, int flags, int width, int height, boolean copies) throws IOException {
        ByteBuffer bytes = ByteBuffer.allocate(19 + (copies ? 12 : 0));
        bytes.put((byte)1).put((byte)flags).putInt((int)sequence).putShort((short)width).putShort((short)height)
                .putShort((short)0).putShort((short)0).put((byte)0).putShort((short)(copies ? 1 : 0)).putShort((short)0);
        if (copies) bytes.putShort((short)0).putShort((short)0).putShort((short)0).putShort((short)0).putShort((short)1).putShort((short)1);
        return OfficeFrame.parse(bytes.array());
    }
    private static void check(boolean condition) { if (!condition) throw new AssertionError(); }
    private static OfficeFrame patchFrame(long sequence,int flags) throws IOException {
        return OfficeFrame.parse(ByteBuffer.allocate(35).put((byte)1).put((byte)flags).putInt((int)sequence)
                .putShort((short)64).putShort((short)64).putShort((short)0).putShort((short)0).put((byte)0)
                .putShort((short)0).putShort((short)1).putShort((short)0).putShort((short)0)
                .putShort((short)1).putShort((short)1).putInt(1).putInt(0).array());
    }
    private static OfficeFrame visual(long sequence) throws IOException {
        ByteArrayOutputStream image = new ByteArrayOutputStream();
        if (!ImageIO.write(new BufferedImage(64,64,BufferedImage.TYPE_INT_RGB),"JPEG",image))
            throw new AssertionError("JDK JPEG writer missing");
        byte[] jpeg=image.toByteArray();
        return OfficeFrame.parseVisual(ByteBuffer.allocate(19+jpeg.length).put((byte)1).put((byte)3)
                .putInt((int)sequence).putShort((short)64).putShort((short)64).putShort((short)0)
                .putShort((short)0).put((byte)0).putInt(jpeg.length).put(jpeg).array());
    }
    private static void reject(OfficeFrameOrder order, OfficeFrame frame) throws Exception {
        try { order.accept(frame); } catch (IOException expected) { return; }
        throw new AssertionError("invalid sequence accepted");
    }
    private static OfficeFrame region(int seq) throws IOException {return region(seq,64,128);}
    private static OfficeFrame region(int seq,int x,int w) throws IOException {
        ByteArrayOutputStream bytes=new ByteArrayOutputStream();
        ImageIO.write(new BufferedImage(w,65,BufferedImage.TYPE_INT_RGB),"JPEG",bytes);
        return OfficeFrame.parseVisual(ByteBuffer.allocate(27+bytes.size()).put((byte)2).put((byte)3)
                .putInt(seq).putShort((short)257).putShort((short)129).putShort((short)0).putShort((short)0)
                .put((byte)0).putShort((short)x).putShort((short)64).putShort((short)w).putShort((short)65)
                .putInt(bytes.size()).put(bytes.toByteArray()).array(),true);
    }
    private static OfficeFrame tile(int seq,int x,int y) throws IOException {
        return OfficeFrame.parse(ByteBuffer.allocate(35).put((byte)1).put((byte)2).putInt(seq)
                .putShort((short)257).putShort((short)129).putShort((short)0).putShort((short)0).put((byte)0)
                .putShort((short)0).putShort((short)1).putShort((short)x).putShort((short)y)
                .putShort((short)Math.min(64,257-x)).putShort((short)Math.min(64,129-y)).putInt(1).putInt(0).array());
    }
    private static void regionalRepair() throws Exception {
        OfficeFrameOrder order=new OfficeFrameOrder();
        reject(order,region(1)); // No bitmap to preserve.
        order.accept(frame(1,3,256,129,false));
        reject(order,region(2)); // Even reset must not mix desktop sizes.
        order.accept(frame(2,1,257,129,false));
        reject(order,region(3)); // Incomplete lossless sequence.
        order.accept(frame(2,2,257,129,false));
        check(order.accept(region(3),true) && !order.exact());
        reject(order,region(4));
        reject(order,tile(4,64,64)); // No progressive negotiation.
        reject(order,frame(4,2,257,129,true));
        order.accept(frame(4,2,257,129,false)); // Cursor cannot erase regional debt.
        check(order.accept(tile(5,256,0),true) && !order.exact()); // Changes outside still apply.
        check(order.accept(tile(6,64,64),true) && !order.exact());
        check(order.accept(tile(7,128,64),true) && !order.exact());
        check(order.accept(tile(8,64,128),true) && !order.exact());
        check(order.accept(tile(9,64,64),true) && !order.exact()); // Duplicates do not fill holes.
        reject(order,region(10));
        check(order.accept(tile(10,128,128),true) && order.exact());
        check(order.accept(frame(11,2,257,129,true))); // Copies become safe again.
        check(order.accept(region(12),true));
        check(order.accept(frame(13,3,257,129,false)) && order.exact());
        order.acceptVideo(14,257,129,true);
        reject(order,region(15));
        order.accept(frame(15,2,257,129,false));
        reject(order,region(16));
    }
    private static void overlay(OfficeFrameOrder order,int seq,boolean reset) throws IOException {
        order.acceptVideo(seq,257,129,reset,true);
    }
    private static void rejectOverlay(OfficeFrameOrder order,int seq,boolean reset) throws Exception {
        try { overlay(order,seq,reset); } catch(IOException expected) { return; }
        throw new AssertionError("video region accepted without matching exact desktop or decoder state");
    }
    private static void regionalVideo() throws Exception {
        OfficeFrameOrder order=new OfficeFrameOrder();
        rejectOverlay(order,1,true);
        order.accept(frame(1,3,257,128,false));
        rejectOverlay(order,2,true);
        order.accept(frame(2,3,257,129,false));
        rejectOverlay(order,3,false);
        overlay(order,3,true);
        check(!order.exact());
        reject(order,tile(4,0,0));
        check(order.accept(frame(4,2,257,129,false),true) && !order.exact());
        overlay(order,5,false);
        overlay(order,6,true);
        check(order.accept(region(7),true) && !order.exact());
        rejectOverlay(order,8,true);
        order.accept(tile(8,64,64),true);
        rejectOverlay(order,9,true);
        order.accept(frame(9,3,257,129,false));
        overlay(order,10,true);
        // The same decoder can extend the overlay into a full picture mid-GOP.
        order.acceptVideo(11,257,129,false);
        rejectOverlay(order,12,true);
        rejectOverlay(order,12,false);
        reject(order,region(12));
        order.accept(frame(12,3,257,129,false));
        overlay(order,13,true);
        check(order.accept(frame(14,3,257,129,false)) && order.exact());
        rejectOverlay(order,15,false);
    }
    public static void main(String[] args) throws Exception {
        OfficeFrameOrder jpeg=new OfficeFrameOrder();
        jpeg.accept(frame(1,3,257,129,false));
        check(jpeg.accept(region(2),true));
        check(jpeg.accept(region(3),true) && !jpeg.exact());
        check(jpeg.accept(tile(4,64,64),true) && !jpeg.exact());
        try {jpeg.accept(region(5,128,128),true);throw new AssertionError("Discarded unfinished JPEG tiles");}
        catch(IOException expected){}
        check(jpeg.accept(region(5,0,192),true) && !jpeg.exact());
        for(int i=0;i<6;i++) {
            jpeg.accept(tile(6+i,(i%3)*64,64+i/3*64),true);
            check(jpeg.exact()==(i==5));
        }
        regionalRepair();
        regionalVideo();
        OfficeFrameOrder videoOrder = new OfficeFrameOrder();
        try { videoOrder.acceptVideo(1,64,64,false); throw new AssertionError("First H needs reset"); }
        catch(IOException expected) { }
        videoOrder.acceptVideo(0xffffffffL,64,64,true);
        check(videoOrder.accept(frame(0,2,64,64,false)));
        videoOrder.acceptVideo(1,64,64,false);
        reject(videoOrder,patchFrame(2,2));
        check(videoOrder.accept(frame(2,3,64,64,false)));
        try { videoOrder.acceptVideo(3,64,64,false); throw new AssertionError("H after PNG needs reset"); }
        catch(IOException expected) { }
        videoOrder.acceptVideo(3,64,64,true);
        try { videoOrder.acceptVideo(5,64,64,false); throw new AssertionError("H cannot skip sequences"); }
        catch(IOException expected) { }
        reject(new OfficeFrameOrder(), frame(1, 2, 64, 64, false));
        OfficeFrameOrder order = new OfficeFrameOrder();
        check(order.accept(frame(42, 1, 64, 64, false)));
        check(!order.accept(frame(42, 0, 64, 64, false)));
        reject(order, frame(42, 1, 64, 64, false));
        reject(order, frame(42, 0, 64, 64, true));
        reject(order, frame(43, 2, 64, 64, false));
        reject(order, frame(42, 0, 128, 64, false));
        check(!order.accept(frame(42, 2, 64, 64, false)));
        reject(order, frame(42, 2, 64, 64, false));
        reject(order, frame(44, 2, 64, 64, false));
        reject(order, frame(43, 2, 128, 64, false));
        check(order.accept(frame(43, 0, 64, 64, true)));
        check(!order.accept(frame(43, 2, 64, 64, false)));
        check(order.accept(frame(44, 3, 128, 64, false)));
        check(order.accept(frame(45, 2, 128, 64, false))); // Cursor-only sequence needs no reset.
        order = new OfficeFrameOrder();
        check(order.accept(frame(0xffffffffL, 3, 64, 64, false)));
        check(order.accept(frame(0, 2, 64, 64, false)));
        order = new OfficeFrameOrder();
        check(order.accept(visual(0xffffffffL)));
        reject(order, frame(0, 2, 64, 64, true));
        reject(order, frame(0, 3, 64, 64, true)); // Reset must repaint lossless pixels, not copy a lossy base.
        reject(order, patchFrame(0, 2));
        check(order.accept(frame(0, 2, 64, 64, false))); // Cursor-only F preserves the JPEG pixels through uint32 wrap.
        reject(order, patchFrame(1, 2)); // Cursor updates must not mark the base lossless.
        reject(order, frame(1, 2, 64, 64, true));
        reject(order, frame(1, 2, 128, 64, false));
        check(order.accept(frame(1, 0, 64, 64, false)));
        reject(order, patchFrame(1, 2)); // Even a later batch cannot patch the lossy base.
        check(!order.accept(frame(1, 2, 64, 64, false)));
        reject(order, patchFrame(2, 2));
        check(order.accept(visual(2)));
        check(order.accept(frame(3, 1, 64, 64, false)));
        reject(order, visual(3)); // V cannot replace an unfinished PNG batch.
        check(!order.accept(patchFrame(3, 2))); // A reset allows subsequent lossless patch batches.
        check(order.accept(frame(4, 2, 64, 64, true)));
        check(order.accept(visual(5)));
        reject(order, visual(5));
        reject(order, visual(7));
        check(order.accept(frame(6, 3, 64, 64, false)));
        check(order.accept(patchFrame(7, 2)));
        order = new OfficeFrameOrder();
        order.enablePcVisuals();
        check(order.accept(visual(1)));
        check(order.accept(patchFrame(2, 2)) && !order.exact());
        check(order.accept(frame(3, 2, 64, 64, true)) && !order.exact());
        order.acceptVideo(4,64,64,true);
        reject(order,patchFrame(5,2)); // The H surface still cannot be used as a JPEG canvas.
        check(order.accept(visual(5)));
        check(order.accept(patchFrame(6, 2)));
        // Windows sends exact, aligned repair tiles even when leaving low-rate H1.
        OfficeFrameOrder pcTiles=new OfficeFrameOrder();
        pcTiles.enablePcVideoPatches(false);
        pcTiles.acceptVideo(1,257,129,true);
        check(pcTiles.accept(frame(2,2,257,129,false),true));
        pcTiles.acceptVideo(3,257,129,false); // Windows pointer-only F preserves video prediction.
        reject(pcTiles,frame(4,2,257,129,true));
        reject(pcTiles,tile(4,0,0)); // Non-negotiated repair is still an error.
        for(int k=0;k<15;k++) {
            OfficeFrame repair=tile(4+k,64*(k%5),64*(k/5));
            check(pcTiles.needsVideoBase(repair)==(k==0));
            check(pcTiles.accept(repair,true)&&pcTiles.exact()==(k==14));
        }
        check(pcTiles.accept(frame(19,2,257,129,true),true)&&pcTiles.exact());
        OfficeFrameOrder mac = new OfficeFrameOrder();
        mac.enablePcVisuals();mac.enablePcVideoPatches(true);
        mac.acceptVideo(1,64,64,true);
        check(mac.accept(frame(2,2,64,64,false),true)); // The pointer doesn't replace the visible H.
        try { mac.acceptVideo(3,64,64,false); throw new AssertionError("Mac F must break H prediction"); }
        catch(IOException expected) { }
        reject(mac,frame(3,2,64,65,true));
        check(mac.needsVideoBase(frame(3,2,64,64,true)));
        check(mac.accept(frame(3,2,64,64,true),true)&&!mac.exact());
        check(!mac.needsVideoBase(patchFrame(4,2)));
        check(mac.accept(patchFrame(4,2),true)&&!mac.exact());
        mac.acceptVideo(5,64,64,true);
        check(!mac.needsVideoBase(visual(6))&&!mac.needsVideoBase(frame(6,3,64,64,false)));
        check(mac.needsVideoBase(patchFrame(6,2)));
        check(mac.accept(patchFrame(6,2),true)&&!mac.exact());
        mac.acceptVideo(7,64,64,true);
        check(mac.accept(frame(8,3,64,64,false),true)&&mac.exact());
        try { mac.enablePcVideoPatches(true); throw new AssertionError("Cannot change a live canvas"); }
        catch(IllegalStateException expected) { }
        // The connection verifies wire continuity, including dropped sequences.
        // The decoder must forget references while retaining its PC policy.
        mac.acceptVideo(9,64,64,true);
        mac.resetForResume();
        check(!mac.needsVideoBase(patchFrame(10,2)));
        try {mac.enablePcVisuals();throw new AssertionError("Resume allowed changing PC source policy");}
        catch(IllegalStateException expected) {}
        try {mac.acceptVideo(10,64,64,false);throw new AssertionError("Pre-pause GOP survived");}
        catch(IOException expected) {}
        reject(mac,frame(10,2,64,64,true));
        check(mac.accept(visual(13))&&mac.accept(patchFrame(14,2),true));
        mac.acceptVideo(15,64,64,true);
        check(mac.needsVideoBase(patchFrame(16,2)));
        jpeg.resetForResume();
        reject(jpeg,region(13));
        check(jpeg.accept(frame(15,1,257,129,false)));
        jpeg.resetForResume();
        reject(jpeg,frame(15,2,257,129,false));
        check(jpeg.accept(frame(16,3,257,129,false))&&jpeg.exact());
        System.out.println("OfficeFrameOrderTest passed: mixed F/V resets, regional H/V baselines and tile recovery, PC JPEG patches, cursor-only batches, sequence boundaries and uint32 wrap");
    }
}
