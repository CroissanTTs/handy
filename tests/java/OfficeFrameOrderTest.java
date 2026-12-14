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
    public static void main(String[] args) throws Exception {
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
        System.out.println("OfficeFrameOrderTest passed: mixed F/V resets, PC JPEG patches, lossy cursor-only batches, sequence boundaries and uint32 wrap");
    }
}
