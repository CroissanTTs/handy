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
                public int transforms;
                public void setTransform(android.graphics.Matrix m) {transforms++;}
                protected void onSizeChanged(int w,int h,int ow,int oh) {}
                public boolean post(Runnable r) {r.run();return true;}
                public final java.util.concurrent.ConcurrentLinkedQueue<Runnable> delayed=new java.util.concurrent.ConcurrentLinkedQueue<>();
                public boolean postDelayed(Runnable r,long ms) { delayed.add(r);return true; }
                public void tick() { int count=delayed.size();for(int i=0;i<count;i++)delayed.remove().run(); }
            }
            """);
        sources.put("android/os/Build.java","package android.os;public class Build {public static class VERSION{public static int SDK_INT=33;}}");
        sources.put("android/media/MediaFormat.java","""
            package android.media;
            public class MediaFormat {
                public static final String KEY_MAX_INPUT_SIZE="max-input-size",KEY_LOW_LATENCY="low-latency";
                boolean low,sps,pps;
                public static MediaFormat createVideoFormat(String s,int w,int h) {return new MediaFormat();}
                public void setInteger(String k,int v) {if(KEY_LOW_LATENCY.equals(k))low=v==1;}
                public void setByteBuffer(String k,java.nio.ByteBuffer b) {
                    if(b.remaining()<6 || b.getInt(0)!=1)throw new AssertionError("Codec parameter set needs an Annex B prefix");
                    if(k.equals("csd-0"))sps=(b.get(4)&31)==7;
                    if(k.equals("csd-1"))pps=(b.get(4)&31)==8;
                }
            }
            """);
        sources.put("android/media/MediaCodecInfo.java","""
            package android.media;
            public class MediaCodecInfo {
                public String getName(){return "test.software";}
                public boolean isEncoder(){return false;}
                public boolean isSoftwareOnly(){return true;}
                public String[] getSupportedTypes(){return new String[]{"video/avc"};}
                public CodecCapabilities getCapabilitiesForType(String type){return new CodecCapabilities();}
                public static class CodecCapabilities {
                    public static final String FEATURE_LowLatency="low-latency", FEATURE_AdaptivePlayback="adaptive-playback";
                    public boolean isFeatureSupported(String key){return !FEATURE_AdaptivePlayback.equals(key)||MediaCodec.adaptive;}
                }
            }
            """);
        sources.put("android/media/MediaCodecList.java","package android.media;public class MediaCodecList {public static int REGULAR_CODECS=0;public MediaCodecList(int k){}public MediaCodecInfo[] getCodecInfos(){return new MediaCodecInfo[]{new MediaCodecInfo()};}}");
        sources.put("android/media/MediaCodec.java","""
            package android.media;
            import java.nio.ByteBuffer;
            public class MediaCodec {
                public static final int BUFFER_FLAG_CODEC_CONFIG=2;
                public static volatile int live,created,renders;
                public static volatile long lastPts;
                public static volatile boolean failStart,adaptive;
                public static volatile boolean stallHardware;
                public static volatile boolean requireCsd,rejectLow,blockStart,insideStart;
                public static volatile long inputPts;
                public static volatile int hardwareStarted,softwareStarted,inline;
                public static volatile byte[] expectedInline;
                public static volatile boolean rejectInline;
                private ByteBuffer buffer;
                private boolean low;
                private boolean software;
                public String getName(){return software?"test.software":"test.hardware";}
                public MediaCodecInfo getCodecInfo(){return new MediaCodecInfo();}
                public static MediaCodec createByCodecName(String name){
                    MediaCodec decoder=createDecoderByType("video/avc");decoder.software=true;return decoder;
                }
                private long pts;private boolean ready;
                public static final class BufferInfo {public int flags;public long presentationTimeUs;}
                public static MediaCodec createDecoderByType(String type) {live++;created++;return new MediaCodec();}
                public void configure(MediaFormat f,android.view.Surface s,Object c,int flags) {
                    if(requireCsd && !(f.sps && f.pps)) throw new IllegalArgumentException("missing AVC decoder configuration");
                    low=f.low;
                }
                public void start() {
                    insideStart=true;
                    while(blockStart) java.util.concurrent.locks.LockSupport.parkNanos(5000000);
                    insideStart=false;
                    if(failStart || (rejectLow && low)) throw new IllegalStateException("synthetic decoder failure");
                    if(software)softwareStarted++;else hardwareStarted++;
                }
                public static volatile boolean noImmediateInput;
                public static volatile int queued;
                public int dequeueInputBuffer(long timeout) {return noImmediateInput && timeout==0 ? -1 : 0;}
                public ByteBuffer getInputBuffer(int index) {return buffer=ByteBuffer.allocate(1048576);}
                public void queueInputBuffer(int index,int offset,int size,long time,int flags) {
                    if(requireCsd && ((buffer.get(3)&31)==7 || (buffer.get(4)&31)==7)) {
                        if(!java.util.Arrays.equals(expectedInline,java.util.Arrays.copyOfRange(buffer.array(),offset,offset+size)))
                            throw new AssertionError("resubmit only the complete changed SPS, PPS and key frame");
                        inline++;
                        if(rejectInline)throw new IllegalStateException("unsupported adaptive playback change");
                    }
                    if(ready) throw new IllegalStateException("the pending sample must not be queued twice");
                    inputPts=pts=time;ready=true;queued++;
                }
                public int dequeueOutputBuffer(BufferInfo info,long timeout) {
                    if(stallHardware&&!software){java.util.concurrent.locks.LockSupport.parkNanos(timeout*1000);return -1;}
                    if(!ready) return -1;ready=false;info.presentationTimeUs=pts;info.flags=0;return 0;
                }
                public void releaseOutputBuffer(int index,boolean render) {if(render) {lastPts=pts;renders++;}}
                public static volatile boolean failAfterRelease;
                public void releaseOutputBuffer(int index,long timestampNs) {
                    lastPts=timestampNs/1000;renders++;
                    if(failAfterRelease)throw new IllegalStateException("late driver failure");
                }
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
                    volatile int retries;volatile String phase;
                    volatile int delays,lost;
                    public void onPresentationDelayed(){delays++;}
                    public void onSurfaceLost(){lost++;onCancelled();}
                    public void onSoftwareRetry(String value) {phase=value;retries++;}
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
                    OfficeVideoSurface.VideoWindow local=new OfficeVideoSurface.VideoWindow();
                    check(local.read(0).details().isEmpty(),"no synthetic zero samples");
                    local.add(0,1_000_000L,0,-1);
                    local.add(10,3_000_000L,0,2_000_000L);
                    check(!local.read(20).details().contains("等刷新"),"no refresh line without cadence wait");
                    local.add(20,2_000_000L,4_500_000L,4_000_000L);
                    String detail=local.read(20).details();
                    check(detail.contains("输入到取出平均 2.00 ms")&&detail.contains("纹理接收 2 帧 · 平均 3.00 ms")
                            &&detail.contains("最长 4.5 ms")&&detail.contains("被替换 1 帧")
                            &&!detail.contains("转色"),"separate valid samples and do not invent conversion timing");
                    check(local.read(1_000_000_010L).samples==1&&local.read(1_000_000_020L).details().isEmpty(),
                            "idle media expires without a timer");
                    for(int i=0;i<500;i++)local.add(i,i,0,i);
                    check(local.read(500).samples==128,"bounded local samples");
                    local.clear();check(local.read(500).details().isEmpty(),"generation reset");
                    OfficeVideoSurface view=new OfficeVideoSurface(new Context());Callback cb=new Callback();
                    view.submit(frame(1,true),cb);
                    check(MediaCodec.created==0,"submit without texture must be nonblocking and wait");
                    SurfaceTexture texture=new SurfaceTexture();view.onSurfaceTextureAvailable(texture,640,480);
                    waitFor(()->MediaCodec.renders==1);check(cb.rendered==0,"release-output must not ACK before latch");
                    // The display owner announces the same geometry for each
                    // incoming AU, including every frame of a 60 Hz stream.
                    for(int i=0;i<120;i++)view.fit(321,181,321,181);
                    check(view.transforms==1,"stable video geometry must not invalidate TextureView every frame");
                    view.fit(321,181,214,120);view.fit(321,181,214,120);
                    check(view.transforms==2,"a changed AVC raster needs a fresh transform");
                    view.fit(321,181);
                    view.onSurfaceTextureSizeChanged(texture,640,480);
                    check(view.transforms==4,"native geometry and a new texture size must reapply the transform");
                    // TextureView may call once with zero, then latch on RenderThread
                    // without a second listener invocation. This must not deadlock.
                    view.onSurfaceTextureUpdated(texture);view.tick();
                    check(view.displayedSurface(321,181)==null,"no H pixels before the first latch");
                    check(cb.rendered==0,"a zero timestamp cannot ACK a pending frame");
                    texture.timestamp=MediaCodec.lastPts*1000+500;
                    view.tick();
                    check(view.displayedSurface(321,181)!=null && view.displayedSurface(322,182)==null,
                            "only the exact logical raster may seed a Mac patch");
                    check(cb.rendered==1 && cb.sequence==1,"late RenderThread latch without a second callback");
                    view.tick();latch(view,texture);
                    check(cb.rendered==1,"a real callback racing a deferred timestamp check ACKs once");
                    view.submit(frame(2,false),cb);waitFor(()->MediaCodec.renders==2);
                    view.onSurfaceTextureUpdated(texture);check(cb.rendered==1,"stale texture timestamp cannot ACK next frame");
                    view.tick();check(cb.rendered==1,"old PTS is not a latch on deferred check");
                    texture.timestamp=MediaCodec.lastPts*1000;view.tick();waitFor(()->cb.rendered==2);
                    view.submit(frame(3,true),cb);waitFor(()->MediaCodec.renders==3);
                    check(MediaCodec.created==2 && MediaCodec.live==1 && Surface.live==1,"new segment recreates and frees codec/surface");
                    latch(view,texture);waitFor(()->cb.rendered==3);
                    view.pause();waitFor(()->MediaCodec.live==0);check(Surface.live==0,"pause releases worker-owned surface");
                    check(view.displayedSurface(321,181)==null,"a cancelled H no longer owns a readable surface");
                    // The old reader may reach submit only after pause has advanced the surface epoch.
                    int queuedBeforePause=MediaCodec.queued;
                    Callback retired=new Callback(){@Override public boolean cancelledBeforeSubmit(){return true;}};
                    view.submit(frame(4,true),retired);
                    check(retired.cancelled==1&&retired.failed==0&&retired.rendered==0&&MediaCodec.queued==queuedBeforePause,
                            "retired reset must never begin the next decoder segment");
                    view.submit(frame(4,false),cb);waitFor(()->cb.failed==1);
                    view.submit(frame(4,true),cb);waitFor(()->MediaCodec.renders==4);
                    view.onSurfaceTextureUpdated(texture);
                    view.onSurfaceTextureDestroyed(texture);view.tick();waitFor(()->MediaCodec.live==0);
                    latch(view,texture);check(cb.rendered==3,"destroyed texture cannot ACK cancelled output");
                    check(cb.cancelled==1,"surface destruction completes active ticket as cancellation");
                    check(cb.lost==1,"surface loss must be distinguished from an intentional pause");
                    SurfaceTexture replacement=new SurfaceTexture();view.onSurfaceTextureAvailable(replacement,640,480);
                    check(view.transforms==5,"a recreated texture needs its transform even at the old size");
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
                    // The decoder may accept one dependent input during the previous
                    // latch, but must not release its output or ACK it early.
                    int origin=MediaCodec.renders, firstInput=MediaCodec.queued;
                    OfficeVideoSurface pipeline=new OfficeVideoSurface(new Context());
                    SurfaceTexture screen=new SurfaceTexture();
                    Callback pc=new Callback();
                    pipeline.onSurfaceTextureAvailable(screen,640,480);
                    pipeline.submit(frame(1,true),pc);
                    waitFor(()->MediaCodec.renders==origin+1);latch(pipeline,screen);
                    pipeline.submit(frame(2,false),pc);
                    waitFor(()->MediaCodec.renders==origin+2);
                    pipeline.submit(frame(3,false),pc);
                    waitFor(()->MediaCodec.queued==firstInput+3||pc.failed!=0);
                    check(MediaCodec.queued==firstInput+3 && pc.failed==0,"prefeed exactly one sample while frame 2 awaits its latch");
                    check(MediaCodec.renders==origin+2 && pc.rendered==1,"prefeed is not a render or ACK");
                    latch(pipeline,screen);waitFor(()->MediaCodec.renders==origin+3);
                    check(pc.sequence==2&&MediaCodec.queued==firstInput+3,"no duplicate queue of a prefed frame");
                    latch(pipeline,screen);waitFor(()->pc.sequence==3);
                    pipeline.submit(frame(4,false),pc);
                    waitFor(()->MediaCodec.renders==origin+4);
                    MediaCodec.noImmediateInput=true;
                    pipeline.submit(frame(5,false),pc);
                    Thread.sleep(30);
                    check(MediaCodec.queued==firstInput+4,"no blocking wait to prefeed");
                    latch(pipeline,screen);waitFor(()->MediaCodec.renders==origin+5);
                    MediaCodec.noImmediateInput=false;
                    pipeline.submit(frame(6,true),pc);
                    Thread.sleep(30);
                    check(MediaCodec.queued==firstInput+5,"a reset never crosses a pending latch");
                    latch(pipeline,screen);waitFor(()->MediaCodec.renders==origin+6);
                    latch(pipeline,screen);
                    pipeline.submit(frame(7,false),pc);
                    waitFor(()->MediaCodec.renders==origin+7);
                    pipeline.submit(frame(8,false),pc);
                    waitFor(()->MediaCodec.queued==firstInput+8);
                    pipeline.pause();latch(pipeline,screen);
                    check(pc.cancelled==2&&pc.rendered==6&&pc.failed==0,"pause cancels both active and prefed samples exactly once");
                    pipeline.close();waitFor(()->MediaCodec.live==0&&Surface.live==0);
                    int initial=MediaCodec.renders;
                    MediaCodec.stallHardware=true;
                    OfficeVideoSurface recovery=new OfficeVideoSurface(new android.content.Context());
                    Callback retry=new Callback();
                    SurfaceTexture newTexture=new SurfaceTexture();
                    recovery.onSurfaceTextureAvailable(newTexture,640,480);
                    recovery.submit(frame(1,true),retry);
                    waitFor(()->MediaCodec.renders==initial+1);
                    check(retry.retries==1&&"等待解码输出".equals(retry.phase)&&retry.rendered==0,"retry same IDR without premature ACK");
                    latch(recovery,newTexture);waitFor(()->retry.rendered==1);
                    recovery.submit(frame(2,false),retry);waitFor(()->MediaCodec.renders==initial+2);
                    latch(recovery,newTexture);waitFor(()->retry.rendered==2);
                    check(retry.failed==0&&retry.sequence==2&&retry.retries==1,"software consumes dependent frame exactly once");
                    recovery.close();waitFor(()->MediaCodec.live==0&&Surface.live==0);
                    MediaCodec.stallHardware=false;
                    MediaCodec.requireCsd=true;MediaCodec.rejectLow=true;MediaCodec.adaptive=true;
                    int hw=MediaCodec.hardwareStarted,sw=MediaCodec.softwareStarted;
                    OfficeVideoSurface compatible=new OfficeVideoSurface(new Context());
                    Callback good=new Callback();SurfaceTexture codecTime=new SurfaceTexture();
                    compatible.onSurfaceTextureAvailable(codecTime,640,480);compatible.submit(frame(1,true),good);
                    waitFor(()->good.delays>0 || good.failed>0);
                    check(good.failed==0 && good.retries==0 && MediaCodec.hardwareStarted==hw+1 && MediaCodec.softwareStarted==sw,
                            "rejecting low-latency must keep hardware decoding with separate CSD");
                    codecTime.timestamp=MediaCodec.inputPts*1000;
                    compatible.onSurfaceTextureUpdated(codecTime);
                    check(good.rendered==1,"drivers reporting the exact input PTS must ACK a latched frame");
                    // Input may be queued before releaseOutputBuffer publishes
                    // the new texture timestamp. Emit the fake latch only
                    // after this exact output, just as a real Surface would.
                    int firstOutput=MediaCodec.renders;
                    compatible.submit(frame(2,false),good);
                    waitFor(()->MediaCodec.renders==firstOutput+1&&MediaCodec.inputPts==66666);
                    compatible.onSurfaceTextureUpdated(codecTime);
                    check(good.rendered==1,"a prior input PTS must not ACK the next frame");
                    codecTime.timestamp=MediaCodec.inputPts*1000;compatible.onSurfaceTextureUpdated(codecTime);
                    waitFor(()->good.rendered==2);
                    compatible.submit(frame(3,true),good);waitFor(()->MediaCodec.renders==firstOutput+2&&MediaCodec.inputPts==99999);
                    check(MediaCodec.hardwareStarted==hw+1,"compatible IDR on adaptive hardware should not recreate the decoder");
                    latch(compatible,codecTime);waitFor(()->good.rendered==3);
                    // A frame-rate change on the same AVC raster changes the SPS but not the PPS.
                    OfficeVideoFrame faster=frame(4,true);
                    faster.data[7]=42;MediaCodec.expectedInline=faster.data;
                    compatible.submit(faster,good);waitFor(()->MediaCodec.renders==firstOutput+3&&MediaCodec.inputPts==133332);
                    check(MediaCodec.hardwareStarted==hw+1&&MediaCodec.inline==1,"adaptive clock must not restart decoder");
                    latch(compatible,codecTime);waitFor(()->good.rendered==4);
                    MediaCodec.expectedInline=null;
                    OfficeVideoFrame again=frame(5,true);again.data[7]=42;
                    compatible.submit(again,good);waitFor(()->MediaCodec.renders==firstOutput+4&&MediaCodec.inputPts==166665);
                    check(MediaCodec.inline==1&&MediaCodec.hardwareStarted==hw+1,"new parameter sets retained");
                    latch(compatible,codecTime);waitFor(()->good.rendered==5);
                    OfficeVideoFrame changed=frame(6,true);
                    changed.data[changed.data.length-6]^=4;
                    compatible.submit(changed,good);waitFor(()->MediaCodec.renders==firstOutput+5&&MediaCodec.inputPts==199998);
                    check(MediaCodec.hardwareStarted==hw+2,"a changed PPS must be configured afresh");
                    latch(compatible,codecTime);waitFor(()->good.rendered==6);
                    OfficeVideoFrame denied=frame(7,true);denied.data[7]=42;denied.data[denied.data.length-6]^=4;
                    MediaCodec.rejectInline=true;MediaCodec.expectedInline=denied.data;
                    int rendered=MediaCodec.renders;
                    compatible.submit(denied,good);waitFor(()->MediaCodec.renders==rendered+1||good.failed>0);
                    check(MediaCodec.inline==2&&MediaCodec.hardwareStarted==hw+3&&good.failed==0&&good.retries==0&&good.rendered==6,
                            "driver rejection must retry this exact IDR via cold hardware startup before any ACK");
                    latch(compatible,codecTime);waitFor(()->good.rendered==7);
                    MediaCodec.expectedInline=null;MediaCodec.rejectInline=false;
                    OfficeVideoFrame regular=frame(8,true);regular.data[regular.data.length-6]^=4;
                    compatible.submit(regular,good);waitFor(()->MediaCodec.renders==rendered+2);
                    check(MediaCodec.inline==2&&MediaCodec.hardwareStarted==hw+4,"one failed adaptive switch disables further probes");
                    latch(compatible,codecTime);waitFor(()->good.rendered==8);
                    for(int[] bad:new int[][]{{8,321,181},{9,322,181},{9,321,182},{10,321,181}}) {
                        try { compatible.acceptCursor(bad[0],bad[1],bad[2]);throw new AssertionError("invalid F cursor accepted"); }
                        catch(java.io.IOException expected) {}
                    }
                    compatible.acceptCursor(9,321,181);
                    compatible.acceptCursor(10,321,181);
                    compatible.submit(frame(11,false),good);waitFor(()->MediaCodec.renders==rendered+3||good.failed>0);
                    check(good.failed==0&&good.rendered==8&&MediaCodec.hardwareStarted==hw+4,
                            "interleaved cursor F advances only wire order");
                    latch(compatible,codecTime);waitFor(()->good.rendered==9);
                    check(good.sequence==11,"delta after two cursor updates");
                    compatible.pause();
                    try { compatible.acceptCursor(12,321,181);throw new AssertionError("cursor resurrected paused decoder"); }
                    catch(java.io.IOException expected) {}
                    compatible.close();waitFor(()->MediaCodec.live==0 && Surface.live==0);
                    MediaCodec.adaptive=false;
                    MediaCodec.requireCsd=false;MediaCodec.rejectLow=false;
                    // A local cap can consume a superseded delta without rendering it.
                    // The codec still receives every reference before the latest frame.
                    OfficeVideoSurface capped=new OfficeVideoSurface(new Context());
                    SurfaceTexture cappedTexture=new SurfaceTexture();capped.onSurfaceTextureAvailable(cappedTexture,640,480);
                    java.util.ArrayList<Long> consumed=new java.util.ArrayList<>();
                    Callback limited=new Callback(){
                        public long presentationDelayNs(){return rendered==0?0:32_000_000L;}
                        public void onSuperseded(long seq){consumed.add(seq);}
                    };
                    int beforeCap=MediaCodec.renders;
                    capped.submit(frame(1,true),limited);waitFor(()->MediaCodec.renders==beforeCap+1);
                    // Queue both deltas while the first decoded frame awaits its latch.
                    capped.submit(frame(2,false),limited);capped.submit(frame(3,false),limited);
                    latch(capped,cappedTexture);waitFor(()->MediaCodec.renders==beforeCap+2);
                    check(consumed.equals(java.util.List.of(2L))&&limited.rendered==1&&limited.failed==0,
                            "superseded reference consumed without a false display receipt");
                    latch(capped,cappedTexture);waitFor(()->limited.rendered==2);
                    check(limited.sequence==3&&limited.cancelled==0&&limited.failed==0&&MediaCodec.renders==beforeCap+2,
                            "latest complete frame is the next and only displayed delta");
                    String cappedDetail=capped.videoDetails();
                    check(cappedDetail.contains("H.264  3 帧")&&cappedDetail.contains("纹理接收 2 帧")&&
                            cappedDetail.contains("被替换 1 帧"),"only latched frames contribute texture time");
                    capped.pause();
                    check(capped.videoDetails().isEmpty(),"old surface samples discarded");
                    capped.close();waitFor(()->MediaCodec.live==0&&Surface.live==0);
                    OfficeVideoSurface late=new OfficeVideoSurface(new Context());Callback outputError=new Callback();
                    late.onSurfaceTextureAvailable(new SurfaceTexture(),640,480);
                    int countBefore=MediaCodec.renders;
                    MediaCodec.failAfterRelease=true;
                    try {
                        late.submit(frame(1,true),outputError);waitFor(()->outputError.failed==1);
                        check(outputError.retries==0&&outputError.rendered==0&&MediaCodec.renders==countBefore+1,
                                "An output already offered to the surface must never be replayed by software");
                    } finally { MediaCodec.failAfterRelease=false;late.close(); }
                    waitFor(()->MediaCodec.live==0 && Surface.live==0);
                    OfficeVideoSurface stuck=new OfficeVideoSurface(new Context());
                    Callback stuckCallback=new Callback();MediaCodec.blockStart=true;
                    stuck.onSurfaceTextureAvailable(new SurfaceTexture(),640,480);
                    try {
                        stuck.submit(frame(1,true),stuckCallback);waitFor(()->MediaCodec.insideStart);
                        long end=System.nanoTime()+6000000000L;
                        while(stuckCallback.failed==0 && System.nanoTime()<end)Thread.sleep(10);
                        check(stuckCallback.failed==1 && stuckCallback.rendered==0 && MediaCodec.insideStart,
                                "a wedged native start must independently release the delivery permit");
                    } finally { stuck.close();MediaCodec.blockStart=false; }
                    waitFor(()->MediaCodec.live==0 && Surface.live==0);
                    check(stuckCallback.cancelled==0 && stuckCallback.failed==1,"late worker cleanup must not complete twice");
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
