package com.limelight.control;
import java.io.IOException;
import java.nio.ByteBuffer;
public final class OfficeVideoLifecycleTest {
    private static OfficeVideoFrame frame(long seq,boolean reset,int width) throws Exception {
        byte[] data=reset?OfficeVideoFrameTest.au:new byte[]{0,0,1,0x41,1};
        return OfficeVideoFrame.parse(ByteBuffer.allocate(19+data.length).put((byte)1).put((byte)(reset?3:2))
            .putInt((int)seq).putShort((short)width).putShort((short)181).putShort((short)0).putShort((short)0)
            .put((byte)0).putInt(data.length).put(data).array());
    }
    private static void reject(OfficeVideoLifecycle state,OfficeVideoFrame frame) throws Exception {
        try { state.accept(frame); } catch(IOException expected) { return; }
        throw new AssertionError();
    }
    public static void main(String[] args) throws Exception {
        OfficeVideoLifecycle state=new OfficeVideoLifecycle();
        reject(state,frame(1,false,321));
        long epoch=state.accept(frame(0xffffffffL,true,321));
        state.accept(frame(0,false,321));
        reject(state,frame(2,false,321));
        reject(state,frame(1,false,322));
        state.pause();
        if(state.current(epoch)) throw new AssertionError();
        reject(state,frame(1,false,321));
        state.accept(frame(10,true,322));
        state.close();reject(state,frame(11,true,322));
        System.out.println("OfficeVideoLifecycleTest passed");
    }
}
