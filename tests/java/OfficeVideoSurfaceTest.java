import java.nio.file.Files;
import java.nio.file.Path;
import java.net.URLClassLoader;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.Map;
import javax.tools.ToolProvider;

/** Runs the real decoder controller against fake codec/texture APIs, without Android or hardware. */
public final class OfficeVideoSurfaceTest {
    public static void main(String[] args) throws Exception {
        Path scratch=Files.createTempDirectory("office-video-jvm-");
        Path classes=Files.createDirectory(scratch.resolve("classes"));
        Map<String,String> sources=new LinkedHashMap<>();
        sources.put("android/content/Context.java","package android.content;public class Context {}");
        sources.put("android/util/AttributeSet.java","package android.util;public interface AttributeSet {}");
        sources.put("android/graphics/Matrix.java","package android.graphics;public class Matrix {public void setScale(float a,float b,float c,float d) {} public void postTranslate(float a,float b) {}}");
        sources.put("android/graphics/SurfaceTexture.java","package android.graphics;public class SurfaceTexture {public volatile long timestamp;public long getTimestamp() {return timestamp;}public void setDefaultBufferSize(int w,int h) {}}");
        sources.put("android/os/Looper.java","package android.os;public class Looper {static final Looper main=new Looper();public static Looper myLooper() {return Thread.currentThread().getName().equals(\"main\")?main:null;}public static Looper getMainLooper() {return main;}}");
        sources.put("android/os/SystemClock.java","package android.os;public class SystemClock {public static long elapsedRealtime() {return System.nanoTime()/1000000;}}");
        sources.put("android/view/Surface.java","package android.view;public class Surface {public static volatile int live;public final android.graphics.SurfaceTexture texture;public Surface(android.graphics.SurfaceTexture t) {texture=t;live++;}public void release() {live--;}}");
        sources.put("android/view/TextureView.java","""
            package android.view;
            public class TextureView {
                public interface SurfaceTextureListener {
                    void onSurfaceTextureAvailable(android.graphics.SurfaceTexture s,int w,int h);
                    void onSurfaceTextureSizeChanged(android.graphics.SurfaceTexture s,int w,int h);
                    boolean onSurfaceTextureDestroyed(android.graphics.SurfaceTexture s);
                    void onSurfaceTextureUpdated(android.graphics.SurfaceTexture s);
                }
                public TextureView(android.content.Context c,android.util.AttributeSet a) {}
                public void setOpaque(boolean b) {} public void setSurfaceTextureListener(SurfaceTextureListener l) {}
                public int getWidth() {return 640;}public int getHeight() {return 480;}
                public void setTransform(android.graphics.Matrix m) {}
                protected void onSizeChanged(int w,int h,int ow,int oh) {}
                public boolean post(Runnable r) {r.run();return true;}
            }
            """);
        sources.put("android/media/MediaFormat.java","package android.media;public class MediaFormat {public static final String KEY_MAX_INPUT_SIZE=\"max-input-size\";public static MediaFormat createVideoFormat(String s,int w,int h) {return new MediaFormat();}public void setInteger(String k,int v) {}}");
        sources.put("android/media/MediaCodec.java","""
            package android.media;
            import java.nio.ByteBuffer;
            public class MediaCodec {
                public static final int BUFFER_FLAG_CODEC_CONFIG=2;
                public static volatile int live,created,renders;
                public static volatile long lastPts;
                public static volatile boolean failStart;
                private long pts;private boolean ready;
                public static final class BufferInfo {public int flags;public long presentationTimeUs;}
                public static MediaCodec createDecoderByType(String type) {live++;created++;return new MediaCodec();}
                public void configure(MediaFormat f,android.view.Surface s,Object c,int flags) {}
                public void start() {if(failStart) throw new IllegalStateException("synthetic decoder failure");}
                public int dequeueInputBuffer(long timeout) {return 0;}
                public ByteBuffer getInputBuffer(int index) {return ByteBuffer.allocate(1048576);}
                public void queueInputBuffer(int index,int offset,int size,long time,int flags) {pts=time;ready=true;}
                public int dequeueOutputBuffer(BufferInfo info,long timeout) {
                    if(!ready) return -1;ready=false;info.presentationTimeUs=pts;info.flags=0;return 0;
                }
                public void releaseOutputBuffer(int index,boolean render) {if(render) {lastPts=pts;renders++;}}
                public void stop() {}public void release() {live--;}
            }
            """);
        sources.put("com/limelight/control/VideoSurfaceAssertions.java","""
            package com.limelight.control;
            import android.content.Context;
            import android.graphics.SurfaceTexture;
            import android.media.MediaCodec;
            import android.view.Surface;
            import java.nio.ByteBuffer;
            import java.util.function.BooleanSupplier;
            public class VideoSurfaceAssertions {
                static class Callback implements OfficeVideoSurface.Callback {
                    volatile int rendered,failed,cancelled;volatile long sequence;
                    public void onRendered(long value) {sequence=value;rendered++;}
                    public void onFailure() {failed++;}
                    public void onCancelled() {cancelled++;}
                }
                static OfficeVideoFrame frame(long seq,boolean reset) throws Exception {
                    byte[] data=reset?OfficeVideoFrameTest.au:new byte[]{0,0,1,0x41,1};
                    return OfficeVideoFrame.parse(ByteBuffer.allocate(19+data.length).put((byte)1).put((byte)(reset?3:2)).putInt((int)seq)
                        .putShort((short)321).putShort((short)181).putShort((short)0).putShort((short)0).put((byte)0).putInt(data.length).put(data).array());
                }
                static void check(boolean value,String detail) {if(!value) throw new AssertionError(detail);}
                static void waitFor(BooleanSupplier condition) throws Exception {
                    long end=System.nanoTime()+3000000000L;
                    while(!condition.getAsBoolean() && System.nanoTime()<end) Thread.sleep(5);
                    check(condition.getAsBoolean(),"bounded worker deadline");
                }
                static void latch(OfficeVideoSurface view,SurfaceTexture texture) {
                    texture.timestamp=MediaCodec.lastPts*1000;view.onSurfaceTextureUpdated(texture);
                }
                public static void run() throws Exception {
                    OfficeVideoSurface view=new OfficeVideoSurface(new Context());Callback cb=new Callback();
                    view.submit(frame(1,true),cb);
                    check(MediaCodec.created==0,"submit without texture must be nonblocking and wait");
                    SurfaceTexture texture=new SurfaceTexture();view.onSurfaceTextureAvailable(texture,640,480);
                    waitFor(()->MediaCodec.renders==1);check(cb.rendered==0,"release-output must not ACK before latch");
                    latch(view,texture);waitFor(()->cb.rendered==1);check(cb.sequence==1,"first ACK sequence");
                    view.submit(frame(2,false),cb);waitFor(()->MediaCodec.renders==2);
                    view.onSurfaceTextureUpdated(texture);check(cb.rendered==1,"stale texture timestamp cannot ACK next frame");
                    latch(view,texture);waitFor(()->cb.rendered==2);
                    view.submit(frame(3,true),cb);waitFor(()->MediaCodec.renders==3);
                    check(MediaCodec.created==2 && MediaCodec.live==1 && Surface.live==1,"new segment recreates and frees codec/surface");
                    latch(view,texture);waitFor(()->cb.rendered==3);
                    view.pause();waitFor(()->MediaCodec.live==0);check(Surface.live==0,"pause releases worker-owned surface");
                    view.submit(frame(4,false),cb);waitFor(()->cb.failed==1);
                    view.submit(frame(4,true),cb);waitFor(()->MediaCodec.renders==4);
                    view.onSurfaceTextureDestroyed(texture);waitFor(()->MediaCodec.live==0);
                    latch(view,texture);check(cb.rendered==3,"destroyed texture cannot ACK cancelled output");
                    check(cb.cancelled==1,"surface destruction completes active ticket as cancellation");
                    SurfaceTexture replacement=new SurfaceTexture();view.onSurfaceTextureAvailable(replacement,640,480);
                    view.submit(frame(5,true),cb);waitFor(()->MediaCodec.renders==5);latch(view,replacement);
                    waitFor(()->cb.rendered==4);check(cb.sequence==5,"cancelled ticket permits recreated segment to progress");
                    view.submit(frame(6,false),cb);waitFor(()->MediaCodec.renders==6);
                    view.close();view.close();waitFor(()->MediaCodec.live==0);
                    check(Surface.live==0 && cb.cancelled==2,"close completes active ticket exactly once");
                    OfficeVideoSurface missing=new OfficeVideoSurface(new Context());Callback unavailable=new Callback();
                    missing.submit(frame(1,true),unavailable);missing.submit(frame(2,false),unavailable);missing.submit(frame(3,false),unavailable);
                    waitFor(()->unavailable.failed==1 && unavailable.cancelled==2);missing.close();
                    check(MediaCodec.live==0 && unavailable.cancelled==2,"failed active request completes once and cancels each queued ticket");
                    MediaCodec.failStart=true;
                    OfficeVideoSurface broken=new OfficeVideoSurface(new Context());Callback failed=new Callback();
                    broken.onSurfaceTextureAvailable(new SurfaceTexture(),640,480);broken.submit(frame(1,true),failed);
                    waitFor(()->failed.failed==1 && MediaCodec.live==0 && Surface.live==0);broken.close();
                    MediaCodec.failStart=false;
                    OfficeVideoSurface bounded=new OfficeVideoSurface(new Context());Callback overflow=new Callback();
                    bounded.submit(frame(1,true),overflow);Thread.sleep(30);
                    for(int i=2;i<=5;i++) bounded.submit(frame(i,false),overflow);
                    Thread producer=new Thread(()->{try {bounded.submit(frame(6,false),overflow);} catch(Exception e) {throw new AssertionError(e);}},"synthetic-reader");
                    producer.start();Thread.sleep(50);
                    check(producer.isAlive() && overflow.failed==0,"reader applies queue backpressure without dropping references");
                    long cancelStart=System.nanoTime();bounded.pause();producer.join(500);
                    check(!producer.isAlive() && overflow.failed==0,"pause cancels blocked producer without failure callback");
                    check(overflow.cancelled==6,"pause completes active, queued and blocked-producer tickets exactly once");
                    check(System.nanoTime()-cancelStart<500000000L,"UI cancellation never joins producer");bounded.close();
                    check(MediaCodec.live==0 && Surface.live==0,"cancelled producer owns no leaked decoder");
                    check(overflow.cancelled==6,"repeated close cannot duplicate queued cancellations");
                }
            }
            """);
        ArrayList<String> arguments=new ArrayList<>(java.util.List.of("-encoding","UTF-8","-d",classes.toString()));
        Path source=Path.of("android/app/src/main/java/com/limelight/control");
        for(String name:new String[]{"OfficeVideoFrame.java","OfficeVideoLifecycle.java","OfficeVideoSurface.java"}) arguments.add(source.resolve(name).toString());
        arguments.add("tests/java/OfficeVideoFrameTest.java");
        for(Map.Entry<String,String> entry:sources.entrySet()) {
            Path file=scratch.resolve(entry.getKey());Files.createDirectories(file.getParent());Files.writeString(file,entry.getValue());arguments.add(file.toString());
        }
        try {
            if(ToolProvider.getSystemJavaCompiler().run(null,System.out,System.err,arguments.toArray(String[]::new))!=0) throw new AssertionError("fake Android compile failed");
            try(URLClassLoader loader=new URLClassLoader(new java.net.URL[]{classes.toUri().toURL()},ClassLoader.getPlatformClassLoader())) {
                try {loader.loadClass("com.limelight.control.VideoSurfaceAssertions").getMethod("run").invoke(null);}
                catch(java.lang.reflect.InvocationTargetException error) {throw new AssertionError(error.getCause());}
            }
        } finally {
            try(var paths=Files.walk(scratch)) {
                for(Path path:paths.sorted(java.util.Comparator.reverseOrder()).toList()) {
                    if(!path.toAbsolutePath().normalize().startsWith(scratch.toAbsolutePath().normalize())) throw new AssertionError("unsafe temporary path");
                    Files.deleteIfExists(path);
                }
            }
        }
        System.out.println("OfficeVideoSurfaceTest passed: rendered ACK, ordered references, reset, pause, destruction, timeout, failure and resource cleanup");
    }
}
