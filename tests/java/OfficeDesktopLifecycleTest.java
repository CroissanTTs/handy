import java.nio.file.Files;
import java.nio.file.Path;
import java.net.URLClassLoader;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.Map;
import javax.tools.ToolProvider;

/** Runs the real renderer with synthetic pixels and small fake Android graphics APIs; no Android runtime. */
public final class OfficeDesktopLifecycleTest {
    public static void main(String[] args) throws Exception {
        Path scratch=Files.createTempDirectory("office-desktop-jvm-");
        scratch.toFile().deleteOnExit();
        Path classes=Files.createDirectory(scratch.resolve("classes"));
        classes.toFile().deleteOnExit();
        Map<String,String> sources=new LinkedHashMap<>();
        sources.put("android/content/Context.java", "package android.content; public class Context {}");
        sources.put("android/os/Build.java", "package android.os; public class Build { public static class VERSION {public static int SDK_INT=29;} }");
        sources.put("android/graphics/Color.java", "package android.graphics; public class Color { public static final int BLACK=0xff000000,WHITE=0xffffffff,TRANSPARENT=0; }");
        sources.put("android/graphics/Paint.java", """
            package android.graphics;
            public class Paint {
                public static final int ANTI_ALIAS_FLAG=1;
                public enum Style { FILL, STROKE }
                public Paint() {} public Paint(int flags) {}
                public boolean filtered;
                public void setFilterBitmap(boolean value) {filtered=value;} public void setStyle(Style value) {}
                public void setColor(int value) {} public void setStrokeWidth(float value) {}
            }
            """);
        sources.put("android/graphics/Path.java", "package android.graphics; public class Path { public float x,y; public void reset() {} public void moveTo(float x,float y) {this.x=x;this.y=y;} public void lineTo(float x,float y) {} public void close() {} }");
        sources.put("android/graphics/Rect.java", "package android.graphics; public class Rect { public final int left,top,right,bottom; public Rect(int l,int t,int r,int b) { left=l;top=t;right=r;bottom=b; } }");
        sources.put("android/graphics/Bitmap.java", """
            package android.graphics;
            import java.util.Arrays;
            public class Bitmap {
                public enum Config { ARGB_8888 }
                public static int live,peak;
                public final int[] pixels;
                private final int width,height;
                private boolean recycled;
                private Bitmap(int w,int h) { width=w;height=h;pixels=new int[w*h];live++;peak=Math.max(peak,live); }
                public static Bitmap createBitmap(int w,int h,Config config) { return new Bitmap(w,h); }
                public static Bitmap createBitmap(int[] data,int w,int h,Config config) {
                    Bitmap bitmap = new Bitmap(w,h); System.arraycopy(data,0,bitmap.pixels,0,data.length); return bitmap;
                }
                public int getWidth() { return width; } public int getHeight() { return height; }
                public void eraseColor(int color) { check();Arrays.fill(pixels,color); }
                public boolean isRecycled() { return recycled; }
                public void recycle() { check();recycled=true;live--; }
                public void check() { if(recycled) throw new AssertionError("used recycled bitmap"); }
                public Bitmap copy(Config config,boolean mutable) { check();Bitmap copy=new Bitmap(width,height);System.arraycopy(pixels,0,copy.pixels,0,pixels.length);return copy; }
            }
            """);
        sources.put("android/graphics/BitmapFactory.java", """
            package android.graphics;
            import java.io.ByteArrayInputStream;
            import java.awt.image.BufferedImage;
            import javax.imageio.ImageIO;
            public class BitmapFactory {
                public static class Options {
                    public boolean inJustDecodeBounds,inScaled;
                    public Bitmap.Config inPreferredConfig;
                    public int outWidth,outHeight;
                    public String outMimeType;
                }
                public static Bitmap decodeByteArray(byte[] bytes,int offset,int length,Options options) {
                    try {
                        BufferedImage image=ImageIO.read(new ByteArrayInputStream(bytes,offset,length));
                        if(image==null) return null;
                        options.outWidth=image.getWidth();options.outHeight=image.getHeight();
                        options.outMimeType=(bytes[offset]&255)==255 ? "image/jpeg" : "image/png";
                        if(options.inJustDecodeBounds) return null;
                        Bitmap bitmap=Bitmap.createBitmap(image.getWidth(),image.getHeight(),Bitmap.Config.ARGB_8888);
                        image.getRGB(0,0,image.getWidth(),image.getHeight(),bitmap.pixels,0,image.getWidth());
                        return bitmap;
                    } catch(java.io.IOException error) { return null; }
                }
            }
            """);
        sources.put("android/graphics/Canvas.java", """
            package android.graphics;
            public class Canvas {
                private final Bitmap target;
                public Canvas(Bitmap bitmap) { target=bitmap; }
                private Rect hole;
                private float dx,dy,sx=1,sy=1;
                public float openingLeft,openingTop,openingRight,openingBottom;
                public int save() { return 1; }
                public void restore() {hole=null;dx=dy=0;sx=sy=1;}
                public void translate(float x,float y) {dx+=x*sx;dy+=y*sy;}
                public void scale(float x,float y) {sx*=x;sy*=y;}
                public boolean clipOutRect(Rect rect) {
                    if(android.os.Build.VERSION.SDK_INT<26)throw new AssertionError("clipOutRect unavailable");
                    hole=rect;
                    openingLeft=rect.left*sx+dx;openingRight=rect.right*sx+dx;
                    openingTop=rect.top*sy+dy;openingBottom=rect.bottom*sy+dy;
                    return true;
                }
                private boolean visible(int x,int y) {
                    return hole==null || x<hole.left || x>=hole.right || y<hole.top || y>=hole.bottom;
                }
                public void drawColor(int color) {
                    for(int y=0;y<target.getHeight();y++)for(int x=0;x<target.getWidth();x++)
                        if(visible(x,y)) target.pixels[y*target.getWidth()+x]=color;
                }
                public float cursorX,cursorY;
                public boolean filtered;
                public void drawPath(Path path,Paint paint) {cursorX=path.x;cursorY=path.y;}
                public void drawCircle(float x,float y,float radius,Paint paint) {}
                public void drawBitmap(Bitmap source,float x,float y,Paint paint) {
                    filtered=paint.filtered;
                    drawBitmap(source,new Rect(0,0,source.getWidth(),source.getHeight()),new Rect((int)x,(int)y,(int)x+source.getWidth(),(int)y+source.getHeight()),paint);
                }
                public void drawBitmap(Bitmap source,Rect from,Rect to,Paint paint) {
                    source.check();target.check();
                    if(from.right-from.left!=to.right-to.left || from.bottom-from.top!=to.bottom-to.top)
                        throw new AssertionError("fixture does not scale pixels");
                    for(int y=0;y<to.bottom-to.top;y++) for(int x=0;x<to.right-to.left;x++)
                        if(visible(to.left+x,to.top+y))
                            target.pixels[(to.top+y)*target.getWidth()+to.left+x]=source.pixels[(from.top+y)*source.getWidth()+from.left+x];
                }
            }
            """);
        sources.put("android/view/View.java", """
            package android.view;
            import android.content.Context;
            import android.graphics.Canvas;
            public class View {
                public static final int LAYER_TYPE_SOFTWARE=1,IMPORTANT_FOR_ACCESSIBILITY_NO=2;
                public int w=4,h=2;
                public float sx=1,sy=1,tx,ty;
                public void setClickable(boolean b) {} public void setFocusable(boolean b) {}
                public void setImportantForAccessibility(int value) {}
                public void setScaleX(float v){sx=v;} public void setScaleY(float v){sy=v;}
                public void setTranslationX(float v){tx=v;} public void setTranslationY(float v){ty=v;}
                public void setPivotX(float v){} public void setPivotY(float v){}
                public View(Context context) {}
                public int background,invalidations;
                public void setBackgroundColor(int color) {background=color;} public void setLayerType(int type,Object paint) {}
                public void setContentDescription(String value) {} public void invalidate() {invalidations++;}
                public int getWidth() { return w; } public int getHeight() { return h; }
                protected void onSizeChanged(int w,int h,int oldw,int oldh) {}
                protected void onDraw(Canvas canvas) {}
                public boolean onTouchEvent(MotionEvent event) { return false; }
                public boolean performClick() { return true; }
                public Resources getResources() { return new Resources(); }
                public static class Resources { public Metrics getDisplayMetrics() { return new Metrics(); } }
                public static class Metrics { public float density=1; }
            }
            """);
        sources.put("android/view/MotionEvent.java", """
            package android.view;
            public class MotionEvent {
                public static final int ACTION_DOWN=0,ACTION_POINTER_DOWN=5,ACTION_POINTER_UP=6,ACTION_MOVE=2,ACTION_UP=1,ACTION_CANCEL=3;
                public int getActionMasked() { return 0; } public int getPointerId(int index) { return 0; }
                public int getActionIndex() { return 0; } public int getPointerCount() { return 1; }
                public int findPointerIndex(int pointer) { return 0; }
                public float getX() { return 0; } public float getY() { return 0; }
                public float getX(int index) { return 0; } public float getY(int index) { return 0; }
            }
            """);
        sources.put("android/view/ScaleGestureDetector.java", """
            package android.view;
            import android.content.Context;
            public class ScaleGestureDetector {
                public ScaleGestureDetector(Context context,SimpleOnScaleGestureListener listener) {}
                public static class SimpleOnScaleGestureListener { public boolean onScale(ScaleGestureDetector detector) { return false; } }
                public float getScaleFactor() { return 1; } public float getFocusX() { return 0; } public float getFocusY() { return 0; }
                public void onTouchEvent(MotionEvent event) {} public boolean isInProgress() { return false; }
            }
            """);
        sources.put("com/limelight/control/RendererLifecycleAssertions.java", """
            package com.limelight.control;
            import android.content.Context;
            import android.graphics.Bitmap;
            import android.graphics.Canvas;
            import java.awt.image.BufferedImage;
            import java.io.ByteArrayOutputStream;
            import java.nio.ByteBuffer;
            import java.util.Arrays;
            import javax.imageio.ImageIO;
            public final class RendererLifecycleAssertions {
                private static void check(boolean okay,String message) { if(!okay) throw new AssertionError(message); }
                private static Object field(Object object,String name) throws Exception {
                    java.lang.reflect.Field field=object.getClass().getDeclaredField(name);field.setAccessible(true);return field.get(object);
                }
                private static void near(float x,float y) {
                    check(Math.abs(x-y)<.01f,"unexpected crop coordinate "+x+" vs "+y);
                }
                private static void viewport() {
                    Context context=new Context();
                    OfficeDesktopView screen=new OfficeDesktopView(context);
                    OfficeCursorOverlay cursor=new OfficeCursorOverlay(context,screen);
                    android.view.View video=new android.view.View(context);
                    screen.w=cursor.w=video.w=960; screen.h=cursor.h=video.h=600;
                    cursor.setVideoLayer(video);
                    cursor.setDesktop(1920,1080); // no bitmap needed for a video-first session
                    cursor.setPosition(600,440);cursor.setActive(true);
                    near(screen.screenX(600),300);near(screen.screenY(440),250);
                    screen.pinch(300,250,325,278,2);
                    near(screen.screenX(600),325);near(screen.screenY(440),278);
                    near(video.sx,2);near(video.sy,2);
                    near(video.tx+300*video.sx,325);near(video.ty+250*video.sy,278);
                    Canvas trace=new Canvas(null);
                    cursor.onDraw(trace);near(trace.cursorX,325);near(trace.cursorY,278);
                    cursor.reading(true);
                    cursor.onDraw(trace);
                    near(trace.cursorX,video.tx+300*video.sx);near(trace.cursorY,video.ty+250*video.sy);
                    screen.pinch(200,210,200,210,1.3f);
                    cursor.onDraw(trace);
                    near(trace.cursorX,video.tx+300*video.sx);near(trace.cursorY,video.ty+250*video.sy);
                    cursor.reading(false);cursor.onDraw(trace);
                    near(trace.cursorX,325);near(trace.cursorY,278);near(video.sx,2);
                    screen.pinch(120,130,240,260,100);
                    near(video.sx,8);
                    screen.revealCursor(1919,1079);
                    check(screen.screenX(1919)<960 && screen.screenY(1079)<600,"moving pointer stays visible in crop");
                    screen.fitToScreen();near(video.sx,1);near(video.tx,0);near(video.ty,0);
                    near(screen.screenX(600),300);near(screen.screenY(440),250);
                    screen.pinch(300,250,300,250,3);
                    cursor.setDesktop(1280,720);near(video.sx,1);near(video.tx,0);near(video.ty,0);
                    cursor.close();screen.close();
                    for(int[] bounds:new int[][]{{360,800},{800,360},{1920,1080},{1515,627}}) {
                        DesktopViewport crop=new DesktopViewport();
                        int w=bounds[0],h=bounds[1];
                        crop.resize(w,h,1920,1080);
                        float fit=Math.min(w/1920f,h/1080f);
                        for(float delta:new float[]{0.001f,1.4f,2.5f,4,1.8f,.01f}) {
                            crop.pinch(w/2,h/2,w/2,h/2,delta);
                            for(int move:new int[]{10000,-10000}) {
                                crop.pan(move,-move);
                                float sw=1920*crop.scale(),sh=1080*crop.scale();
                                if(sw<=w)near(crop.left(),(w-sw)*.5f);
                                else check(crop.left()<=.01f && crop.left()+sw>=w-.01f,"horizontal pan bounds");
                                if(sh<=h)near(crop.top(),(h-sh)*.5f);
                                else check(crop.top()<=.01f && crop.top()+sh>=h-.01f,"vertical pan bounds");
                                near(crop.screenX(123),((w-1920*fit)*.5f+123*fit)*crop.factor()+crop.videoX());
                                near(crop.screenY(234),((h-1080*fit)*.5f+234*fit)*crop.factor()+crop.videoY());
                            }
                        }
                        near(crop.factor(),1);
                        crop.pinch(100,100,100,100,Float.NaN);near(crop.factor(),1);
                    }
                }
                private static byte[] image(String format,int width,int height,int color) throws Exception {
                    BufferedImage image=new BufferedImage(width,height,BufferedImage.TYPE_INT_RGB);
                    for(int y=0;y<height;y++) for(int x=0;x<width;x++) image.setRGB(x,y,color);
                    ByteArrayOutputStream bytes=new ByteArrayOutputStream();ImageIO.write(image,format,bytes);return bytes.toByteArray();
                }
                private static OfficeFrame visual(long sequence) throws Exception {
                    return visual(sequence,4,2);
                }
                private static OfficeFrame visual(long sequence,int width,int height) throws Exception {
                    byte[] image=image("JPEG",width,height,0xffcf20a0);
                    return OfficeFrame.parseVisual(ByteBuffer.allocate(19+image.length).put((byte)1).put((byte)3).putInt((int)sequence)
                        .putShort((short)width).putShort((short)height).putShort((short)0).putShort((short)0).put((byte)0).putInt(image.length).put(image).array());
                }
                private static OfficeFrame largeSingleReset(long sequence) throws Exception {
                    byte[] tile=image("PNG",64,64,0xff20cc50),bottom=image("PNG",64,32,0xff20cc50);
                    ByteArrayOutputStream bytes=new ByteArrayOutputStream();
                    java.io.DataOutputStream out=new java.io.DataOutputStream(bytes);
                    out.writeByte(1);out.writeByte(3);out.writeInt((int)sequence);out.writeShort(2560);out.writeShort(1440);
                    out.writeShort(0);out.writeShort(0);out.writeByte(0);out.writeShort(0);out.writeShort(920);
                    int index=0;
                    for(int y=0;y<1440;y+=64) for(int x=0;x<2560;x+=64) {
                        byte[] png=y==1408 ? bottom : tile;
                        out.writeShort(x);out.writeShort(y);out.writeShort(64);out.writeShort(Math.min(64,1440-y));
                        out.writeInt(index++%256+1);out.writeInt(png.length);out.write(png);
                    }
                    return OfficeFrame.parse(bytes.toByteArray());
                }
                private static OfficeFrame frame(long sequence,int flags,int x,int width,int color) throws Exception {
                    byte[] image=width==0 ? new byte[0] : image("PNG",width,2,color);
                    ByteBuffer bytes=ByteBuffer.allocate(19+(width==0 ? 0 : 16+image.length));
                    bytes.put((byte)1).put((byte)flags).putInt((int)sequence).putShort((short)4).putShort((short)2)
                        .putShort((short)1).putShort((short)1).put((byte)1).putShort((short)0).putShort((short)(width==0 ? 0 : 1));
                    if(width!=0) bytes.putShort((short)x).putShort((short)0).putShort((short)width).putShort((short)2).putInt(x+1).putInt(image.length).put(image);
                    return OfficeFrame.parse(bytes.array());
                }
                private static void apply(OfficeDesktopView view,OfficeDesktopView.Decoder decoder,OfficeFrame frame) throws Exception {
                    try(OfficeDesktopView.Batch batch=decoder.decode(frame)) { view.apply(batch); }
                }
                private static OfficeFrame repair(int sequence,int x,int w,boolean repeat,boolean copy,boolean reference) throws Exception {
                    byte[] tile=reference?new byte[0]:image("PNG",w,2,0xff738aaa);
                    ByteBuffer bytes=ByteBuffer.allocate(35+tile.length+(repeat?16:0)+(copy?12:0));
                    bytes.put((byte)1).put((byte)2).putInt(sequence).putShort((short)129).putShort((short)2)
                        .putShort((short)0).putShort((short)0).put((byte)0).putShort((short)(copy?1:0)).putShort((short)(repeat?2:1));
                    if(copy)for(int n:new int[]{0,0,1,0,2,1})bytes.putShort((short)n);
                    bytes.putShort((short)x).putShort((short)0).putShort((short)w).putShort((short)2).putInt(1).putInt(tile.length).put(tile);
                    if(repeat)bytes.putShort((short)64).putShort((short)0).putShort((short)64).putShort((short)2).putInt(1).putInt(0);
                    return OfficeFrame.parse(bytes.array());
                }
                private static void rejectRepair(OfficeDesktopView.Decoder decoder,OfficeFrame frame) throws Exception {
                    try(OfficeDesktopView.Batch ignored=decoder.decode(frame,true)) { throw new AssertionError("unsafe visual repair accepted"); }
                    catch(java.io.IOException expected) { }
                }
                private static OfficeFrame stripeBase(int seq) throws Exception {
                    byte[] left=image("PNG",64,2,0xff00cc55),right=image("PNG",1,2,0xff112233);
                    ByteBuffer b=ByteBuffer.allocate(19+48+left.length+right.length);
                    b.put((byte)1).put((byte)3).putInt(seq).putShort((short)129).putShort((short)2)
                        .putShort((short)0).putShort((short)0).put((byte)0).putShort((short)0).putShort((short)3);
                    int x=0;
                    for(byte[] bytes:new byte[][]{left,new byte[0],right}) {
                        b.putShort((short)x).putShort((short)0).putShort((short)(x==128?1:64)).putShort((short)2)
                            .putInt(x==128?2:1).putInt(bytes.length).put(bytes);
                        x+=64;
                    }
                    return OfficeFrame.parse(b.array());
                }
                private static OfficeFrame stripeVisual(int seq) throws Exception {
                    byte[] bytes=image("JPEG",64,2,0xffcc0077);
                    return OfficeFrame.parseVisual(ByteBuffer.allocate(27+bytes.length).put((byte)2).put((byte)3)
                        .putInt(seq).putShort((short)129).putShort((short)2).putShort((short)128).putShort((short)1)
                        .put((byte)1).putShort((short)64).putShort((short)0).putShort((short)64).putShort((short)2)
                        .putInt(bytes.length).put(bytes).array(),true);
                }
                private static OfficeFrame stripeCursor(int seq) throws Exception {
                    return OfficeFrame.parse(ByteBuffer.allocate(19).put((byte)1).put((byte)2).putInt(seq)
                        .putShort((short)129).putShort((short)2).putShort((short)20).putShort((short)1)
                        .put((byte)1).putInt(0).array());
                }
                private static void regionalRecovery() throws Exception {
                    OfficeDesktopView view=new OfficeDesktopView(new Context());
                    OfficeDesktopView.Decoder decoder=new OfficeDesktopView.Decoder();
                    view.w=129;view.h=2;
                    try {
                        apply(view,decoder,stripeBase(1));
                        Bitmap base=(Bitmap)field(view,"desktop");
                        int[] before=base.pixels.clone();
                        check(Bitmap.live==3,"lossless desktop and two cached tiles");
                        try(OfficeDesktopView.Batch b=decoder.decode(stripeVisual(2),true)) {
                            check(!b.exact && Bitmap.live==2,"regional visual must evict cached tiles and reuse desktop");
                            view.apply(b);
                        }
                        check(field(view,"desktop")==base && Bitmap.live==1 && (Boolean)field(view,"desktopJpeg"),
                                "one visible bitmap should own the patched image");
                        int preview=base.pixels[64];
                        check(preview!=before[64] && (preview&0xff000000)==0xff000000,"no JPEG pixels");
                        for(int i=0;i<base.pixels.length;++i)
                            check(base.pixels[i]==(i%129>=64 && i%129<128?preview:before[i]),"outside pixel changed at "+i);
                        apply(view,decoder,stripeCursor(3));
                        check(base.pixels[64]==preview && (Boolean)field(view,"desktopJpeg"),"cursor erased the preview");
                        try(OfficeDesktopView.Batch b=decoder.decode(repair(4,0,64,false,false,false),true)) {
                            view.apply(b);
                            check(!b.exact && base.pixels[0]==0xff738aaa && base.pixels[64]==preview,
                                    "outside changes must not repair the window");
                        }
                        try(OfficeDesktopView.Batch b=decoder.decode(repair(5,64,64,false,false,true),true)) {
                            view.apply(b);
                            check(b.exact && !(Boolean)field(view,"desktopJpeg"),"one tile should repair this window");
                            check(base.pixels[64]==0xff738aaa && base.pixels[128]==before[128],"regional repair missed edge");
                        }
                        apply(view,decoder,stripeVisual(6));
                        rejectRepair(decoder,repair(7,64,64,false,false,true)); // Stale cache must stay unreachable.
                    } finally {view.close();decoder.close();}
                    check(Bitmap.live==0,"regional cache lifecycle leaked bitmaps");
                }
                private static void window(OfficeDesktopView view,int x,int y,int w,int h) {
                    view.videoWindow(x,y,w,h);
                }
                private static void overlay(OfficeDesktopView.Decoder decoder,int seq,boolean reset) throws Exception {
                    decoder.acceptVideo(seq,129,2,reset,true);
                }
                private static void videoOverlay() throws Exception {
                    OfficeDesktopView view=new OfficeDesktopView(new Context());
                    OfficeDesktopView.Decoder decoder=new OfficeDesktopView.Decoder();
                    Bitmap output=Bitmap.createBitmap(129,2,Bitmap.Config.ARGB_8888);
                    view.w=129;view.h=2;
                    try {
                        apply(view,decoder,stripeBase(1));
                        Bitmap base=(Bitmap)field(view,"desktop");
                        int[] before=base.pixels.clone();
                        overlay(decoder,2,true);
                        check(Bitmap.live==2,"video clears tile cache only");
                        window(view,64,0,64,2);
                        check(view.background==0,"an opaque background would cover the video");
                        int paints=view.invalidations;
                        view.setContentVisible(true);
                        overlay(decoder,3,false);
                        window(view,64,0,64,2);
                        check(view.invalidations==paints,"same video window redrew static bitmap");
                        apply(view,decoder,stripeCursor(4));
                        final int[] completed={0};
                        view.afterDraw(()->completed[0]++);
                        output.eraseColor(0xff987654);
                        view.onDraw(new Canvas(output));
                        check(completed[0]==1,"visible window did not finish drawing");
                        for(int i=0;i<before.length;i++)
                            check(output.pixels[i]==(i%129>=64&&i%129<128?0xff987654:before[i]),
                                    "window overwrote the video or the exact desktop at "+i);
                        check(Arrays.equals(base.pixels,before),"video destroyed source pixels");
                        view.pinch(63,1,59,1,1.5f);
                        Canvas transformed=new Canvas(output);
                        view.onDraw(transformed);
                        near(transformed.openingLeft,view.screenX(64));near(transformed.openingRight,view.screenX(128));
                        near(transformed.openingTop,view.screenY(0));near(transformed.openingBottom,view.screenY(2));
                        view.fitToScreen();
                        window(view,0,0,0,0);
                        view.onDraw(new Canvas(output));
                        check(view.background==0xff000000 && Arrays.equals(output.pixels,before),"explicit cancellation left a hole");
                        window(view,64,0,64,2);
                        apply(view,decoder,stripeVisual(5));
                        check(view.background==0xff000000 && base.pixels[64]!=before[64] && base.pixels[0]==before[0],
                                "regional V must close the window and preserve other pixels");
                        apply(view,decoder,stripeBase(6));
                        overlay(decoder,7,true);
                        window(view,0,0,64,2);
                        apply(view,decoder,stripeBase(8));
                        check(view.background==0xff000000,"lossless reset left a transparent window");
                        overlay(decoder,9,true);
                        window(view,0,0,64,2);
                        apply(view,decoder,visual(10,129,2));
                        check(view.background==0xff000000,"full JPEG left a transparent window");
                        apply(view,decoder,stripeBase(11));
                        overlay(decoder,12,true);
                        window(view,0,0,64,2);
                        view.setContentVisible(false);
                        check(view.background==0xff000000,"hidden desktop leaked video");
                        view.setContentVisible(true);
                        window(view,64,0,64,2);
                        view.setDesktopSize(128,2);
                        check(view.background==0xff000000,"desktop resize leaked old video");
                        view.setDesktopSize(129,2);
                        android.os.Build.VERSION.SDK_INT=21;
                        window(view,64,0,64,2);
                        view.onDraw(new Canvas(output));
                        check(view.background==0xff000000,"legacy Android must stay opaque");
                        android.os.Build.VERSION.SDK_INT=29;
                        window(view,64,0,64,2);
                    } finally { android.os.Build.VERSION.SDK_INT=29; view.close();decoder.close();output.recycle(); }
                    check(view.background==0xff000000 && Bitmap.live==0,"closing leaked the window or a bitmap");
                }
                private static void checkRegion(int[] pixels,int[] base,int width,int x,int y,int w,int h,boolean hole) {
                    for(int i=0;i<base.length;i++) {
                        boolean inside=i%width>=x && i%width<x+w && i/width>=y && i/width<y+h;
                        if(inside?(hole && pixels[i]!=0):pixels[i]!=base[i])
                            throw new AssertionError("regional composite pixel mismatch at "+i);
                    }
                }
                public static void verifyWire(String path,boolean regions) throws Exception {
                    OfficeDesktopView view=new OfficeDesktopView(new Context());
                    OfficeDesktopView.Decoder decoder=new OfficeDesktopView.Decoder();
                    int packed=0, references=0, exact=0;
                    int overlays=0,previews=0,restored=0;
                    boolean repairing=false;
                    try (java.io.DataInputStream data=new java.io.DataInputStream(new java.io.BufferedInputStream(new java.io.FileInputStream(path)))) {
                        int count=data.readInt();
                        for(int i=0;i<count;i++) {
                            byte type=data.readByte();
                            byte[] payload=data.readNBytes(data.readInt());
                            if(type=='H' && regions) {
                                OfficeVideoFrame h=OfficeVideoFrame.parse(payload,true,true);
                                decoder.acceptVideo(h.sequence,h.width,h.height,h.reset,h.regionWidth>0);
                                view.videoWindow(h.regionX,h.regionY,h.regionWidth,h.regionHeight);
                                if(h.regionWidth>0) {
                                    Bitmap hidden=(Bitmap)field(view,"desktop");
                                    Bitmap composite=Bitmap.createBitmap(h.width,h.height,Bitmap.Config.ARGB_8888);
                                    try {
                                        check(view.background==0,"H must expose video");
                                        view.onDraw(new Canvas(composite));
                                        checkRegion(composite.pixels,hidden.pixels,h.width,h.regionX,h.regionY,
                                                h.regionWidth,h.regionHeight,true);
                                    } finally {composite.recycle();}
                                    overlays++;
                                }
                                check(!data.readBoolean(),"H cannot certify a complete lossless desktop");
                                continue;
                            }
                            check(type=='F' || type=='V',"unknown synthetic frame");
                            OfficeFrame frame=type=='V'?OfficeFrame.parseVisual(payload,regions):OfficeFrame.parse(payload,true);
                            view.w=frame.width;view.h=frame.height;
                            int[] before=frame.regional?((Bitmap)field(view,"desktop")).pixels.clone():null;
                            boolean extended=false;
                            for(OfficeFrame.Patch patch:frame.patches) {
                                if(patch.source!=0) {
                                    extended=true; packed++;
                                    if(patch.source!=257) {
                                        references++;
                                        try { patch.rgb(null); throw new AssertionError("missing dictionary accepted"); }
                                        catch(java.io.IOException expected) {}
                                    }
                                }
                            }
                            if(extended) try {
                                OfficeFrame.parse(payload);
                                throw new AssertionError("legacy client accepted extension");
                            } catch(java.io.IOException expected) {}
                            boolean complete;
                            try(OfficeDesktopView.Batch b=decoder.decode(frame,true)) {
                                view.apply(b);
                                complete=b.exact && frame.last;
                            }
                            if(frame.reset)repairing=frame.regional;
                            if(frame.regional) {
                                OfficeFrame.Patch patch=frame.patches.get(0);
                                check(view.background==0xff000000 && !complete,"V2 must close H before repair");
                                checkRegion(((Bitmap)field(view,"desktop")).pixels,before,frame.width,patch.x,patch.y,
                                        patch.width,patch.height,false);
                                previews++;
                            }
                            if (data.readBoolean()) {
                                check(complete,"sender marked an incomplete bitmap exact");
                                int[] colors=((Bitmap)field(view,"desktop")).pixels;
                                for (int n=0;n<colors.length;n++) {
                                    int expected=0xff000000|(data.readUnsignedByte()<<16)|(data.readUnsignedByte()<<8)|data.readUnsignedByte();
                                    if(colors[n]!=expected)throw new AssertionError("pixel mismatch at "+i+" / "+n);
                                }
                                exact++;
                                if(repairing) {restored++;repairing=false;}
                            }
                        }
                        check(data.read()==-1,"unexpected data after wire sequence");
                        if(regions)check(exact>=2 && overlays>0 && previews>0 && restored>0,"missing exact regional repair");
                        else check(exact>100 && references>100 && packed>256,"insufficient wire stress");
                    } finally { view.close(); decoder.close(); }
                    check(Bitmap.live==0,"wire test leaked tile references");
                }
                private static void progressiveRecovery() throws Exception {
                    OfficeDesktopView view=new OfficeDesktopView(new Context());
                    OfficeDesktopView.Decoder decoder=new OfficeDesktopView.Decoder();
                    decoder.acceptVideo(0,129,2,true);
                    apply(view,decoder,stripeCursor(1));
                    check(field(view,"desktop")==null && Bitmap.live==0,"cursor after H must not allocate a bitmap");
                    rejectRepair(decoder,repair(2,0,64,false,false,false));
                    apply(view,decoder,visual(2,129,2));
                    Bitmap preview=(Bitmap)field(view,"desktop");int edge=preview.pixels[128];
                    rejectRepair(decoder,repair(3,0,1,false,false,false));
                    rejectRepair(decoder,repair(3,1,64,false,false,false));
                    rejectRepair(decoder,repair(3,0,64,false,true,false));
                    try(OfficeDesktopView.Batch b=decoder.decode(repair(3,0,64,true,false,false),true)){view.apply(b);}
                    check(preview.pixels[0]==0xff738aaa && preview.pixels[64]==0xff738aaa && preview.pixels[128]==edge,
                            "v4 must apply a full repair tile and new-cache reference on the visible JPEG while retaining the unrepaired edge");
                    try(OfficeDesktopView.Batch b=decoder.decode(repair(4,0,64,false,false,true),true)){view.apply(b);}
                    rejectRepair(decoder,repair(5,0,64,false,true,false));
                    try(OfficeDesktopView.Batch b=decoder.decode(repair(5,128,1,false,false,false),true)){view.apply(b);}
                    check(preview.pixels[128]==0xff738aaa && !(Boolean)field(view,"desktopJpeg"),"v4 edge coverage must restore an exact base");
                    try(OfficeDesktopView.Batch b=decoder.decode(repair(6,1,1,false,true,false),true)){view.apply(b);}
                    apply(view,decoder,visual(7,129,2));
                    rejectRepair(decoder,repair(8,128,1,false,false,true));
                    view.close();decoder.close();
                    check(Bitmap.live==0,"v4 repair must release its new tile cache and preview");
                }
                private static OfficeFrame scrollAndPatch(long sequence) throws Exception {
                    byte[] dot=image("PNG",1,1,0xffaabbcc);
                    ByteBuffer frame=ByteBuffer.allocate(19+12+16+dot.length).put((byte)1).put((byte)2).putInt((int)sequence)
                            .putShort((short)4).putShort((short)2).putShort((short)0).putShort((short)0).put((byte)0)
                            .putShort((short)1).putShort((short)1);
                    for(int v:new int[]{0,0,1,0,3,2, 2,1,1,1})frame.putShort((short)v);
                    return OfficeFrame.parse(frame.putInt(5).putInt(dot.length).put(dot).array());
                }
                private static int[] shown(OfficeDesktopView view) {
                    Bitmap target=Bitmap.createBitmap(4,2,Bitmap.Config.ARGB_8888);
                    try { view.onDraw(new Canvas(target));return target.pixels.clone(); } finally { target.recycle(); }
                }
                public static void run() throws Exception {
                    viewport();
                    progressiveRecovery();
                    regionalRecovery();
                    videoOverlay();
                    OfficeDesktopView pc=new OfficeDesktopView(new Context());
                    OfficeDesktopView.Decoder mac=new OfficeDesktopView.Decoder();mac.enablePcVisuals();
                    apply(pc,mac,visual(1));
                    Bitmap base=(Bitmap)field(pc,"desktop");
                    apply(pc,mac,scrollAndPatch(2));
                    check(base.pixels[6]==0xffaabbcc&&base.pixels[7]!=0xffaabbcc,"Mac PNG dot modifies the JPEG in place");
                    apply(pc,mac,scrollAndPatch(3));
                    check(base.pixels[7]==0xffaabbcc&&base.pixels[6]==0xffaabbcc&&field(pc,"desktop")==base,
                            "Mac copy uses the previous JPEG/PNG composite before drawing the next dot");
                    check((Boolean)field(pc,"desktopJpeg"),"mixed Mac canvas is not a Windows lossless baseline");
                    pc.close();mac.close();check(Bitmap.live==0,"PC must release its JPEG, copy snapshot and tile cache");
                    OfficeDesktopView view=new OfficeDesktopView(new Context());
                    OfficeDesktopView.Decoder decoder=new OfficeDesktopView.Decoder();
                    apply(view,decoder,visual(7));
                    Bitmap original=(Bitmap)field(view,"desktop");int[] originalPixels=shown(view);
                    Bitmap output=Bitmap.createBitmap(4,2,Bitmap.Config.ARGB_8888);
                    try {
                        Canvas sampling=new Canvas(output);
                        view.onDraw(sampling);check(!sampling.filtered,"native pixels must not be blurred");
                        view.onSizeChanged(2,1,4,2);view.onDraw(sampling);
                        check(sampling.filtered,"shrunken desktop must sample neighboring pixels");
                        view.pinch(1,1,1,1,3);view.onDraw(sampling);
                        check(!sampling.filtered,"zoom must draw the source pixels directly");
                        view.fitToScreen();view.onSizeChanged(4,2,2,1);
                    } finally {output.recycle();}
                    check(Bitmap.live==1,"JPEG decoded tile must be released after its batch");
                    apply(view,decoder,frame(8,2,0,0,0));
                    check(Arrays.equals(shown(view),originalPixels),"cursor-only F must retain JPEG base");
                    view.pinch(2,1,2,1,2);
                    apply(view,decoder,frame(9,1,0,2,0xff2060ff));
                    check(Arrays.equals(shown(view),originalPixels),"JPEG must remain visible during first PNG reset batch");
                    check(field(view,"desktop")==original && !original.isRecycled(),"JPEG base retained until final PNG batch");
                    check(Bitmap.live==3,"only old desktop, staging canvas and one PNG cache tile may remain");
                    apply(view,decoder,frame(9,0,2,1,0xffff6030));
                    check(Arrays.equals(shown(view),originalPixels),"intermediate PNG reset batch must stay hidden");
                    apply(view,decoder,frame(9,2,3,1,0xff20cc50));
                    check(original.isRecycled(),"completed PNG reset must recycle JPEG desktop");
                    check(field(view,"desktop")!=original,"completed PNG reset must atomically swap canvases");
                    int[] finished=shown(view);
                    check(Arrays.equals(finished,new int[]{0xff2060ff,0xff2060ff,0xffff6030,0xff20cc50,0xff2060ff,0xff2060ff,0xffff6030,0xff20cc50}),"all PNG batches must appear together");
                    check(view.viewport().factor()==2f,"same-size staging swap must preserve zoom");
                    // Ordinary PNG resets retain the established incremental drawing semantics.
                    Bitmap lossless=(Bitmap)field(view,"desktop");
                    apply(view,decoder,frame(10,1,0,2,0xffffff00));
                    check(field(view,"desktop")==lossless && shown(view)[3]==0xff000000,"ordinary PNG reset must still draw directly");
                    apply(view,decoder,frame(10,2,2,2,0xff00ffff));
                    apply(view,decoder,visual(11));
                    Bitmap jpeg=(Bitmap)field(view,"desktop");
                    apply(view,decoder,frame(12,1,0,2,0xff2060ff));
                    view.close();view.close();decoder.close();decoder.close();
                    check(jpeg.isRecycled() && Bitmap.live==0,"close during staging must recycle both canvases and cached tiles exactly once");
                    // Single-batch recovery also swaps at completion without leaving staging allocated.
                    view=new OfficeDesktopView(new Context());decoder=new OfficeDesktopView.Decoder();
                    apply(view,decoder,visual(1));original=(Bitmap)field(view,"desktop");
                    apply(view,decoder,frame(2,3,0,4,0xff00ff00));
                    check(original.isRecycled() && shown(view)[3]==0xff00ff00,"single-batch recovery must finish the swap");
                    view.close();decoder.close();
                    check(Bitmap.live==0,"all synthetic bitmaps must be released");
                    view=new OfficeDesktopView(new Context());decoder=new OfficeDesktopView.Decoder();
                    apply(view,decoder,frame(1,1,0,2,0xff010203));
                    apply(view,decoder,frame(1,2,2,2,0xff040506));
                    apply(view,decoder,scrollAndPatch(2));
                    check(Arrays.equals(shown(view),new int[]{0xff010203,0xff010203,0xff010203,0xff040506,
                            0xff010203,0xff010203,0xffaabbcc,0xff040506}),"overlapping scroll must use the old canvas before a one-pixel dirty patch");
                    view.close();decoder.close();check(Bitmap.live==0,"scroll snapshot and small PNG patch must be released");
                    // A full 2560x1440 lossless reset may fit into one bounded packet; keep only two canvases.
                    Bitmap.peak=0;
                    view=new OfficeDesktopView(new Context());decoder=new OfficeDesktopView.Decoder();
                    apply(view,decoder,visual(1,2560,1440));original=(Bitmap)field(view,"desktop");
                    apply(view,decoder,largeSingleReset(2));
                    Bitmap restored=(Bitmap)field(view,"desktop");
                    check(original.isRecycled() && restored.getWidth()==2560 && restored.getHeight()==1440,"native-size one-batch recovery must swap and recycle");
                    check(restored.pixels[0]==0xff20cc50 && restored.pixels[restored.pixels.length-1]==0xff20cc50,"all 920 native PNG tiles must be assembled");
                    check(Bitmap.peak==922 && Bitmap.live==257,"one batch must own 920 tiles plus at most two canvases, retaining only 256 cache entries afterward");
                    view.close();decoder.close();
                    check(Bitmap.live==0,"native-size recovery must release both canvases and PNG cache");
                    view=new OfficeDesktopView(new Context());decoder=new OfficeDesktopView.Decoder();
                    apply(view,decoder,frame(1,3,0,4,0xff20cc50));
                    decoder.acceptVideo(2,4,2,true);
                    for(Object tile:(Object[])field(decoder,"cache")) check(tile==null,"video transition must release PNG tile cache");
                    final int[] paints={0};
                    view.afterDraw(() -> paints[0]++);
                    view.afterDraw(() -> paints[0]++);
                    check(paints[0]==0,"a queued repaint must not acknowledge before drawing");
                    view.setContentVisible(false);shown(view);
                    check(paints[0]==0,"hidden content must retain callbacks without false ACK");
                    view.setContentVisible(true);shown(view);shown(view);
                    check(paints[0]==2,"one actual paint must complete both callbacks exactly once without overwrite");
                    view.afterDraw(() -> paints[0]++);view.afterDraw(() -> paints[0]++);
                    view.close();decoder.close();
                    check(paints[0]==2,"close must discard both stale draw callbacks");
                    decoder=new OfficeDesktopView.Decoder();
                    apply(view,decoder,frame(3,3,0,4,0xff2060ff));
                    shown(view);check(paints[0]==2,"new content painted after cancellation must not fire either stale callback");
                    view.close();decoder.close();
                    check(Bitmap.live==0,"video transition must not retain PNG bitmaps");
                }
            }
            """);
        ArrayList<String> arguments=new ArrayList<>();
        arguments.addAll(java.util.List.of("-encoding","UTF-8","-d",classes.toString()));
        Path source=Path.of("android/app/src/main/java/com/limelight/control");
        for(String name:new String[]{"OfficeFrame.java","OfficeFrameOrder.java","OfficeDesktopView.java","OfficeVideoFrame.java",
                "OfficeCursorOverlay.java","DesktopViewport.java","TypingZoom.java"}) arguments.add(source.resolve(name).toString());
        for(Map.Entry<String,String> entry:sources.entrySet()) {
            Path file=scratch.resolve(entry.getKey());Files.createDirectories(file.getParent());
            Files.writeString(file,entry.getValue());file.toFile().deleteOnExit();arguments.add(file.toString());
        }
        if(ToolProvider.getSystemJavaCompiler().run(null,System.out,System.err,arguments.toArray(String[]::new))!=0)
            throw new AssertionError("real renderer/fake Android compilation failed");
        try(URLClassLoader loader=new URLClassLoader(new java.net.URL[]{classes.toUri().toURL()},ClassLoader.getPlatformClassLoader())) {
            try {
                Class<?> assertions=loader.loadClass("com.limelight.control.RendererLifecycleAssertions");
                assertions.getMethod("run").invoke(null);
                boolean regions=args.length==2 && "--regions".equals(args[0]);
                if(args.length>0) assertions.getMethod("verifyWire",String.class,boolean.class)
                        .invoke(null,args[regions?1:0],regions);
            }
            catch(java.lang.reflect.InvocationTargetException wrapped) {
                if(wrapped.getCause() instanceof Error) throw (Error)wrapped.getCause();
                if(wrapped.getCause() instanceof Exception) throw (Exception)wrapped.getCause();
                throw wrapped;
            }
        } finally {
            // Delete only the uniquely created temporary tree owned by this test.
            try(var paths=Files.walk(scratch)) {
                for(Path path:paths.sorted(java.util.Comparator.reverseOrder()).toList()) {
                    if(!path.toAbsolutePath().normalize().startsWith(scratch.toAbsolutePath().normalize()))
                        throw new AssertionError("temporary cleanup escaped its root");
                    Files.deleteIfExists(path);
                }
            }
        }
        System.out.println("OfficeDesktopLifecycleTest passed: regional H/V composition, retained JPEG, atomic PNG swap, zoom, bitmap ownership and close during staging");
    }
}
