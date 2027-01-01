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
        sources.put("android/graphics/Path.java", """
            package android.graphics; public class Path {
                public float x,y,left,top,right,bottom;public int curves,segments;public boolean straight;
                public void reset(){curves=segments=0;straight=false;}
                public static int starts;
                public void moveTo(float x,float y){starts++;this.x=left=right=x;this.y=top=bottom=y;}
                private void add(float a,float b){left=Math.min(left,a);top=Math.min(top,b);right=Math.max(right,a);bottom=Math.max(bottom,b);}
                public void quadTo(float a,float b,float c,float d){segments++;curves++;add(a,b);add(c,d);}
                public void lineTo(float a,float b){if(segments++==0)straight=true;add(a,b);}
                public void close(){}
            }
            """);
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
                public static int created;
                private Bitmap(int w,int h) { created++;width=w;height=h;pixels=new int[w*h];live++;peak=Math.max(peak,live); }
                public void setPixels(int[] data,int offset,int stride,int x,int y,int w,int h) {
                    check();
                    for(int i=0;i<h;i++)System.arraycopy(data,offset+i*stride,pixels,(y+i)*width+x,w);
                }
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
                public boolean accelerated;
                public boolean isHardwareAccelerated(){return accelerated;}
                public Canvas(Bitmap bitmap) { target=bitmap; }
                private Rect hole;
                private float dx,dy,sx=1,sy=1;
                public float openingLeft,openingTop,openingRight,openingBottom;
                private final java.util.ArrayDeque<Rect> clips=new java.util.ArrayDeque<>();
                private Rect clip;
                public int save() {
                    clips.push(clip==null?new Rect(0,0,Integer.MAX_VALUE,Integer.MAX_VALUE):clip);
                    return clips.size();
                }
                public boolean clipRect(int left,int top,int right,int bottom){clip=new Rect(left,top,right,bottom);return true;}
                public void restore() {
                    clip=clips.isEmpty()?null:clips.pop();
                    if(clips.isEmpty()){clip=null;hole=null;dx=dy=0;sx=sy=1;}
                }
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
                    if(clip!=null&&(x<clip.left||x>=clip.right||y<clip.top||y>=clip.bottom))return false;
                    return hole==null || x<hole.left || x>=hole.right || y<hole.top || y>=hole.bottom;
                }
                public void drawColor(int color) {
                    for(int y=0;y<target.getHeight();y++)for(int x=0;x<target.getWidth();x++)
                        if(visible(x,y)) target.pixels[y*target.getWidth()+x]=color;
                }
                public float cursorX,cursorY,cursorWidth,cursorHeight;public int curves;
                public boolean filtered;
                public int shapes;
                public void drawPath(Path path,Paint paint) {
                    if(shapes++%2==0){
                        cursorX=dx+path.x*sx;cursorY=dy+path.y*sy;curves=path.curves;
                        if(!path.straight||path.left!=path.x||path.top!=path.y)
                            throw new AssertionError("outer tip must start exactly at the hotspot with a straight edge");
                        cursorWidth=(path.right-path.x)*sx;cursorHeight=(path.bottom-path.y)*sy;
                    } else if(!path.straight||dx+path.x*sx<=cursorX||dy+path.y*sy<=cursorY)
                        throw new AssertionError("white core should follow tip inside the dark rim");
                }
                public int circles;
                public void drawCircle(float x,float y,float radius,Paint paint) {circles++;}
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
                public static final int LAYER_TYPE_NONE=0,LAYER_TYPE_SOFTWARE=1,IMPORTANT_FOR_ACCESSIBILITY_NO=2;
                public int w=4,h=2;
                public float sx=1,sy=1,tx,ty;
                public void setClickable(boolean b) {} public void setFocusable(boolean b) {}
                public void setImportantForAccessibility(int value) {}
                public void setScaleX(float v){sx=v;} public void setScaleY(float v){sy=v;}
                public void setTranslationX(float v){tx=v;} public void setTranslationY(float v){ty=v;}
                public void setPivotX(float v){} public void setPivotY(float v){}
                public View(Context context) {}
                public int background,invalidations;
                public void setBackgroundColor(int color) {background=color;} public int layer=-1;public void setLayerType(int type,Object paint){layer=type;}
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
                private final SimpleOnScaleGestureListener listener;
                private float x,y,ratio;
                public ScaleGestureDetector(Context context,SimpleOnScaleGestureListener listener) {this.listener=listener;}
                public static class SimpleOnScaleGestureListener {
                    public boolean onScaleBegin(ScaleGestureDetector detector) { return true; }
                    public boolean onScale(ScaleGestureDetector detector) { return false; }
                }
                public boolean begin(float x,float y){this.x=x;this.y=y;return listener.onScaleBegin(this);}
                public boolean move(float x,float y,float ratio){
                    this.x=x;this.y=y;this.ratio=ratio;
                    return listener.onScale(this);
                }
                public float getScaleFactor() { return ratio; } public float getFocusX() { return x; } public float getFocusY() { return y; }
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
                private static void pinchThroughLetterbox() {
                    // 1280x720 at 340dpi, after system insets and the compact toolbar.
                    DesktopViewport crop=new DesktopViewport();
                    crop.resize(1280,448,1920,1080);
                    check(crop.pixelAt(0,224)==-1&&crop.pixelAt(1279,224)==-1&&crop.pixelAt(Float.NaN,0)==-1,
                            "letterbox and invalid contacts do not control an edge");
                    for(int[] size:new int[][]{{1280,448},{1280,251},{760,461},{800,1220},{1366,1024}}) {
                        crop.resize(size[0],size[1],1920,1080);
                        for(int[] p:new int[][]{{0,0},{1,1},{417,311},{1267,512},{1919,1079}})
                            check(crop.pixelAt(crop.screenX(p[0]+.5f),crop.screenY(p[1]+.5f))==((p[1]<<16)|p[0]),
                                    "touch targets the same pixel after keyboard and orientation resize");
                    }
                    crop.resize(1280,448,1920,1080);
                    float x=crop.screenX(1080),y=crop.screenY(540);
                    crop.beginPinch();
                    crop.pinch(x,y,x,y+32,1.5f);
                    near(crop.screenX(960),640); // still narrower than the window
                    crop.pinch(x,y+32,x,y,2f/1.5f);
                    crop.pinch(x,y,x+19,y,1);
                    near(crop.screenX(1080),x+19);near(crop.screenY(540),y);
                    near(crop.factor(),2);
                    check(crop.pixelAt(crop.screenX(1080.5f),crop.screenY(540.5f))==((540<<16)|1080),
                            "touch must invert the zoom and pan transformation");
                    crop.beginPinch();
                    crop.pinch(x+19,y,x+19,y,.75f);
                    near(crop.screenX(960),640);near(crop.screenX(1080),714.6667f);
                    // A new pair uses the point currently under the fingers, even
                    // if the previous gesture finished against a forced centre.
                    float next=crop.screenX(840);
                    crop.beginPinch();
                    crop.pinch(next,y,next,y,4f/3);
                    near(crop.screenX(840),next);
                    crop.pinch(next,y,1210,y,1);near(crop.left(),0);
                    crop.pinch(1210,y,1200,y,1);near(crop.left(),-10);
                }
                private static void checkBounds(DesktopViewport crop,int w,int h,int dw,int dh) {
                    float fit=Math.min(w/(float)dw,h/(float)dh);
                    float sw=dw*crop.scale(),sh=dh*crop.scale();
                    near(crop.scale(),fit*crop.factor());
                    if(crop.factor()==1) {
                        check(crop.left()>=-.01f && crop.top()>=-.01f &&
                                crop.screenX(dw)<=w+.01f && crop.screenY(dh)<=h+.01f,
                                "all four desktop corners must fit");
                        near(crop.videoX(),0);near(crop.videoY(),0);
                    }
                    if(sw<=w)near(crop.left(),(w-sw)*.5f);
                    else check(crop.left()<=.01f && crop.screenX(dw)>=w-.01f,"horizontal pan bounds");
                    if(sh<=h)near(crop.top(),(h-sh)*.5f);
                    else check(crop.top()<=.01f && crop.screenY(dh)>=h-.01f,"vertical pan bounds");
                    // Fitted video, raw desktop pixels and cursor coordinates agree,
                    // including the last pixel and the exclusive far edge.
                    for(int x:new int[]{0,123,dw-1,dw})
                        near(crop.screenX(x),((w-dw*fit)*.5f+x*fit)*crop.factor()+crop.videoX());
                    for(int y:new int[]{0,234,dh-1,dh})
                        near(crop.screenY(y),((h-dh*fit)*.5f+y*fit)*crop.factor()+crop.videoY());
                }
                private static void viewportBounds() {
                    portraitWorkspace();
                    // Include 4:3, Mac Retina backing pixels, an odd-sized scaled
                    // desktop and very tall/wide sources. No device DPI assumed.
                    for(int[] src:new int[][]{{1920,1080},{1600,1200},{3024,1964},{3456,2234},
                            {1711,1113},{3840,1080},{1080,3840}}) {
                        int dw=src[0],dh=src[1];
                        DesktopViewport crop=new DesktopViewport();
                        for(int[] bounds:new int[][]{{360,800},{800,360},{1920,1080},{1515,627},
                                {1280,448},{1024,768},{768,1024},{2361,97},{97,2361}}) {
                            int w=bounds[0],h=bounds[1];
                            crop.resize(w,h,dw,dh);
                            checkBounds(crop,w,h,dw,dh);
                            for(float delta:new float[]{.001f,1.4f,2.5f,4,1.8f,.01f}) {
                                crop.beginPinch();
                                crop.pinch(w*.32f,h*.41f,w*.44f,h*.34f,delta);
                                checkBounds(crop,w,h,dw,dh);
                                for(int x:new int[]{0,dw-1})for(int y:new int[]{0,dh-1}) {
                                    crop.pan(x==0?-50000:50000,y==0?-50000:50000);
                                    checkBounds(crop,w,h,dw,dh);
                                    crop.reveal(x,y,42.5f);
                                    checkBounds(crop,w,h,dw,dh);
                                    check(crop.screenX(x)>=-.01f && crop.screenX(x)<w &&
                                            crop.screenY(y)>=-.01f && crop.screenY(y)<h,"all corners reachable");
                                }
                                float zoom=crop.factor();
                                crop.resize(h,w,dw,dh);near(crop.factor(),zoom);
                                checkBounds(crop,h,w,dw,dh);
                                crop.resize(w,h,dw,dh);near(crop.factor(),zoom);
                                checkBounds(crop,w,h,dw,dh);
                            }
                            near(crop.factor(),1);
                            check(!crop.pinch(100,100,100,100,Float.NaN) &&
                                    !crop.pinch(100,100,Float.NaN,100,2) &&
                                    !crop.pan(Float.POSITIVE_INFINITY,0),"ignore invalid gestures");
                            checkBounds(crop,w,h,dw,dh);
                        }
                    }
                }
                private static void portraitWorkspace() {
                    // Only spend space that would otherwise be letterboxed. The
                    // full desktop must fit, including the last row of odd sizes.
                    check(DesktopViewport.portrait(720,950,1920,1080,2.125f).rows==1,"short phone");
                    check(DesktopViewport.portrait(800,1120,3024,1964,1).rows==2,"tablet");
                    check(DesktopViewport.portrait(360,720,1080,1920,1)==null,"no room above controls");
                    check(DesktopViewport.portrait(800,710,1920,1080,1)==null,"landscape");
                    check(DesktopViewport.portrait(800,1120,0,0,1)==null,"pending first frame");
                    for(int[] src:new int[][]{{1920,1080},{1711,1113},{1600,1200},{3440,1440}}) {
                        for(float density:new float[]{1,1.25f,2.125f,2.75f}) {
                            int width=Math.round(380*density),room=Math.round(790*density);
                            DesktopViewport.Portrait plan=DesktopViewport.portrait(width,room,src[0],src[1],density);
                            check(plan!=null&&plan.rows==2,"portrait must retain both key rows");
                            check(plan.padHeight>=Math.round(84*density),"dedicated gesture space");
                            check(plan.mediaHeight+plan.meterHeight+plan.padHeight+plan.keysHeight+plan.dockHeight==room,
                                    "no overrun, overlap or missing space");
                            DesktopViewport crop=new DesktopViewport();
                            crop.resize(width,plan.mediaHeight,src[0],src[1]);
                            checkBounds(crop,width,plan.mediaHeight,src[0],src[1]);
                            near(crop.screenX(src[0]),width);
                            crop.beginPinch();
                            crop.pinch(width*.5f,plan.mediaHeight*.5f,width*.5f,plan.mediaHeight*.5f,2);
                            crop.resize(width,room,src[0],src[1]);
                            crop.resize(width,plan.mediaHeight,src[0],src[1]);
                            near(crop.factor(),2);
                            checkBounds(crop,width,plan.mediaHeight,src[0],src[1]);
                        }
                    }
                }
                private static void directPinch() throws Exception {
                    // With mouse input off, the platform detector drives the same
                    // local viewport over a synthetic, odd-sized Mac JPEG stream.
                    try(OfficeDesktopView screen=new OfficeDesktopView(new Context());
                            OfficeDesktopView.Decoder mac=new OfficeDesktopView.Decoder()) {
                        mac.enablePcVisuals();
                        screen.w=1280;screen.h=448;
                        apply(screen,mac,visual(1,1711,1113));
                        checkBounds(screen.viewport(),1280,448,1711,1113);
                        var gesture=(android.view.ScaleGestureDetector)field(screen,"scaleGesture");
                        float x=screen.screenX(945),y=screen.screenY(557);
                        check(gesture.begin(x,y) && gesture.move(x,y+32,1.5f) &&
                                gesture.move(x+19,y+13,4f/3),"accept local pinch with a moving centre");
                        near(screen.screenX(945),x+19);near(screen.screenY(557),y+13);
                        apply(screen,mac,visual(2,1711,1113));
                        near(screen.screenX(945),x+19);near(screen.screenY(557),y+13);
                        x=screen.screenX(821);y=screen.screenY(490);
                        check(gesture.begin(x,y) && gesture.move(x,y,1.25f),"new direct gesture");
                        near(screen.screenX(821),x);near(screen.screenY(490),y);
                        screen.w=448;screen.h=1280;
                        screen.onSizeChanged(448,1280,1280,448);
                        near(screen.viewport().factor(),2.5f);checkBounds(screen.viewport(),448,1280,1711,1113);
                        screen.fitToScreen();
                        near(screen.viewport().factor(),1);checkBounds(screen.viewport(),448,1280,1711,1113);
                    }
                    check(Bitmap.live==0,"release the synthetic JPEG desktop");
                }
                private static void viewport() throws Exception {
                    pinchThroughLetterbox();
                    viewportBounds();
                    directPinch();
                    Context context=new Context();
                    OfficeDesktopView screen=new OfficeDesktopView(context);
                    OfficeCursorOverlay cursor=new OfficeCursorOverlay(context,screen);
                    android.view.View video=new android.view.View(context);
                    screen.w=cursor.w=video.w=960; screen.h=cursor.h=video.h=600;
                    cursor.setVideoLayer(video);
                    cursor.setDesktop(1920,1080); // no bitmap needed for a video-first session
                    cursor.setPosition(600,440);cursor.setActive(true);
                    int stable=cursor.invalidations;
                    for(int i=0;i<120;i++){
                        cursor.setActive(true);cursor.setShown(true);
                        cursor.setPosition(600,440);cursor.setEdgeMarker(false);
                    }
                    check(cursor.invalidations==stable,"An unchanged cursor must not schedule a second traversal from frameReady");
                    cursor.setPosition(601,440);cursor.setShown(false);cursor.setEdgeMarker(true);cursor.setActive(false);
                    check(cursor.invalidations==stable+4,"Cursor changes must invalidate immediately");
                    cursor.setPosition(600,440);cursor.setShown(true);cursor.setEdgeMarker(false);cursor.setActive(true);
                    near(screen.screenX(600),300);near(screen.screenY(440),250);
                    screen.pinch(300,250,325,278,2);
                    near(screen.screenX(600),325);near(screen.screenY(440),278);
                    near(video.sx,2);near(video.sy,2);
                    near(video.tx+300*video.sx,325);near(video.ty+250*video.sy,278);
                    Canvas trace=new Canvas(null);
                    cursor.onDraw(trace);near(trace.cursorX,325.5f);near(trace.cursorY,278.5f);
                    check(trace.curves>=3&&trace.shapes==2,"sharp tip, curved shoulders and heel, with a high contrast rim");
                    float baseWidth=trace.cursorWidth,baseHeight=trace.cursorHeight;
                    check(baseWidth>10&&baseWidth<=13.25f&&baseHeight>13&&baseHeight<=16&&cursor.pointerSize()==1,"compact default size");
                    int stableSize=cursor.invalidations;
                    cursor.setPointerSize(1);
                    check(cursor.invalidations==stableSize,"same size is not a frame change");
                    for(int option:new int[]{0,2,-1,99,1}) {
                        cursor.setPointerSize(option);
                        cursor.onDraw(trace);
                        float factor=option==0?.8f:option==2?1.33f:1;
                        near(trace.cursorX,325.5f);near(trace.cursorY,278.5f);
                        near(trace.cursorWidth,baseWidth*factor);near(trace.cursorHeight,baseHeight*factor);
                        check(cursor.pointerSize()==(option==0||option==2?option:1),"unknown preference uses default");
                        near(video.sx,2);near(video.sy,2);
                    }
                    cursor.reading(true);
                    cursor.onDraw(trace);
                    near(trace.cursorX,video.tx+300.25f*video.sx);near(trace.cursorY,video.ty+250.25f*video.sy);
                    screen.pinch(200,210,200,210,1.3f);
                    cursor.onDraw(trace);
                    near(trace.cursorX,video.tx+300.25f*video.sx);near(trace.cursorY,video.ty+250.25f*video.sy);
                    cursor.reading(false);cursor.onDraw(trace);
                    near(trace.cursorX,325.5f);near(trace.cursorY,278.5f);near(video.sx,2);
                    screen.pinch(120,130,240,260,100);
                    near(video.sx,8);
                    screen.revealCursor(1919,1079);
                    check(screen.screenX(1919)<960 && screen.screenY(1079)<600,"moving pointer stays visible in crop");
                    screen.fitToScreen();near(video.sx,1);near(video.tx,0);near(video.ty,0);
                    near(screen.screenX(600),300);near(screen.screenY(440),250);
                    int oldPaths=android.graphics.Path.starts,oldDraws=screen.invalidations;
                    for(int i=0;i<240;i++) {
                        cursor.setPosition(600+i,440+i);
                        cursor.onDraw(trace);
                        near(trace.cursorX,screen.viewport().screenX(600.5f+i));
                        near(trace.cursorY,screen.viewport().screenY(440.5f+i));
                        check(screen.viewport().pixelAt(trace.cursorX,trace.cursorY)==(((440+i)<<16)|(600+i)),
                                "the tip must round-trip to the intended desktop pixel");
                        near(trace.cursorWidth,baseWidth);near(trace.cursorHeight,baseHeight);
                    }
                    check(android.graphics.Path.starts==oldPaths&&screen.invalidations==oldDraws,
                            "moving a stable pointer must reuse the paths and leave the desktop untouched");
                    cursor.setEdgeMarker(true);
                    Canvas viewer=new Canvas(null);
                    cursor.onDraw(viewer);
                    check(viewer.shapes==2&&viewer.circles==0,"same arrow on the view-only desktop");
                    cursor.setPosition(1919,1079);cursor.onDraw(viewer);
                    check(viewer.circles==2,"last column stays locatable for remote calibration");
                    cursor.setEdgeMarker(false);
                    screen.pinch(300,250,300,250,3);
                    cursor.setPosition(600,440);
                    cursor.setDesktop(1280,720);near(video.sx,1);near(video.tx,0);near(video.ty,0);
                    Canvas resized=new Canvas(null);cursor.onDraw(resized);
                    check(resized.shapes==0,"a new desktop cannot borrow old coordinates");
                    cursor.setPosition(600,440);cursor.onDraw(resized);
                    check(resized.shapes==2,"a matching numerical pixel is valid when explicitly reacquired");
                    near(resized.cursorX,screen.viewport().screenX(600.5f));near(resized.cursorY,screen.viewport().screenY(440.5f));
                    cursor.setPosition(1280,0);cursor.onDraw(resized);
                    check(resized.shapes==2,"invalid coordinates should not draw a pointer");
                    cursor.close();screen.close();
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
                private static void localizedComposition() throws Exception {
                    // Exercise edges that are not a multiple of the cache size,
                    // including the final pixel before and first pixel after a seam.
                    int w=781,h=547;
                    Bitmap source=Bitmap.createBitmap(w,h,Bitmap.Config.ARGB_8888);
                    Bitmap target=Bitmap.createBitmap(w,h,Bitmap.Config.ARGB_8888);
                    for(int i=0;i<w*h;i++)source.pixels[i]=0xff000000|i;
                    Canvas sink=new Canvas(target);
                    android.graphics.Paint paint=new android.graphics.Paint();
                    OfficeDesktopView.DisplayGrid grid=new OfficeDesktopView.DisplayGrid(w,h);
                    int all=grid.draw(sink,source,paint);
                    check(all>2 && Arrays.equals(target.pixels,source.pixels),"unaligned dimensions must retain every pixel");
                    check(grid.draw(sink,source,paint)==0,"an unchanged bitmap must not be uploaded a second time");
                    for(int x:new int[]{0,1,19,OfficeDesktopView.DisplayGrid.SIDE-1,OfficeDesktopView.DisplayGrid.SIDE,w-1}){
                        source.pixels[x]^=0x00ffffff;
                        grid.mark(x,0,1,1);
                        int count=grid.draw(sink,source,paint);
                        check(count==1&&count<all&&Arrays.equals(target.pixels,source.pixels),"only the touched native tile changes");
                    }
                    source.eraseColor(0xff80aacf);grid.mark(0,0,w,h);
                    check(grid.draw(sink,source,paint)==all && Arrays.equals(target.pixels,source.pixels),"full reset must invalidate the entire cache");
                    source.recycle();target.recycle();
                    // The hardware renderer owns submitted buffers until its
                    // display list retires. Drop its references in the fake.
                    for(Bitmap chunk:grid.chunks)chunk.recycle();
                    check(Bitmap.live==0,"no leaked intermediate snapshots");
                }
                private static void directComposition() throws Exception {
                    OfficeDesktopView view=new OfficeDesktopView(new Context());
                    check(view.layer==1,"older hosts must retain the compatibility layer");
                    android.os.Build.VERSION.SDK_INT=28;
                    view.setHighRefresh(true);view.setDesktopSize(4,2);
                    check(view.layer==1,"Android 9 keeps the compatibility layer");
                    android.os.Build.VERSION.SDK_INT=29;
                    view.setHighRefresh(true);
                    check(view.layer==0,"avoid rasterizing the whole 60 Hz viewport twice");
                    check(OfficeDesktopView.tiledScale(1,0,0) && OfficeDesktopView.tiledScale(1,30,50),
                            "pixel-aligned views benefit from sparse texture updates");
                    check(!OfficeDesktopView.tiledScale(.8333333f,3.125f,0) && !OfficeDesktopView.tiledScale(.5f,0,0),
                            "all filtered pixels use the original texture coordinates");
                    check(!OfficeDesktopView.tiledScale(1.1851852f,32.22f,0)&&!OfficeDesktopView.tiledScale(1,0,.5f)
                            && !OfficeDesktopView.tiledScale(3.125f,-114.5f,0),
                            "keep one nearest-neighbor origin for unfiltered magnification");
                    view.setDesktopSize(3840,2160);
                    check(view.layer==1,"large desktops use the proven compatibility path");
                    view.setDesktopSize(4,2);
                    OfficeDesktopView.Decoder decoder=new OfficeDesktopView.Decoder();
                    apply(view,decoder,visual(1));
                    Bitmap base=(Bitmap)field(view,"desktop");
                    Bitmap target=Bitmap.createBitmap(4,2,Bitmap.Config.ARGB_8888);
                    Canvas accelerated=new Canvas(target);accelerated.accelerated=true;
                    view.onDraw(accelerated);
                    check(Arrays.equals(target.pixels,base.pixels),"same full-resolution source on either canvas");
                    apply(view,decoder,frame(2,3,0,4,0xff00ff00));
                    check(!base.isRecycled(),"render thread may still reference the old JPEG on swap");
                    view.onDraw(accelerated);
                    Bitmap later=(Bitmap)field(view,"desktop");
                    view.setHighRefresh(false);
                    view.close();decoder.close();
                    check(!later.isRecycled()&&view.layer==1,"do not recycle a submitted texture on detach");
                    check(field(view,"desktop")==null,"drop our strong reference on close");
                    base.recycle();later.recycle();target.recycle();
                    check(Bitmap.live==0,"the fake render thread owns only actually submitted buffers");
                }
                private static OfficeFrame moves(int sequence,int width,int height,int... coords) throws Exception {
                    ByteBuffer packet=ByteBuffer.allocate(19+coords.length*2).put((byte)1).put((byte)2).putInt(sequence)
                        .putShort((short)width).putShort((short)height).putShort((short)0).putShort((short)0).put((byte)0)
                        .putShort((short)(coords.length/6)).putShort((short)0);
                    for(int n:coords)packet.putShort((short)n);
                    return OfficeFrame.parse(packet.array());
                }
                private static byte[] solid(int width,int color) {
                    byte[] data=new byte[width*64*3];
                    for(int i=0;i<data.length;i+=3) {
                        data[i]=(byte)(color>>16);data[i+1]=(byte)(color>>8);data[i+2]=(byte)color;
                    }
                    return data;
                }
                private static byte[] packedRow(int seq,int slots,int w,int color,byte[] basis) {
                    byte[] data=solid(w,color),buffer=new byte[data.length+128];
                    java.util.zip.Deflater compressor=new java.util.zip.Deflater(3);
                    int len;
                    try {
                        if(basis!=null)compressor.setDictionary(basis);
                        compressor.setInput(data);compressor.finish();len=compressor.deflate(buffer);
                        check(compressor.finished(),"incomplete generated row");
                    } finally {compressor.end();}
                    ByteBuffer row=ByteBuffer.allocate(19+(16+len)*slots).put((byte)1).put((byte)(seq==1?3:2))
                        .putInt(seq).putShort((short)(64*slots)).putShort((short)64)
                        .putShort((short)0).putShort((short)0).put((byte)0).putShort((short)0).putShort((short)slots);
                    for(int slot=1;slot<=slots;slot++)row.putShort((short)((slot-1)*64)).putShort((short)0)
                        .putShort((short)w).putShort((short)64).putInt(((basis==null?257:slot)<<16)|slot)
                        .putInt(len).put(buffer,0,len);
                    return row.array();
                }
                // Run this exact harness against both revisions. Numbers cover parser,
                // inflater and tile conversion with an array-backed JVM bitmap, not ART/GPU.
                public static void benchmark() throws Exception {
                    int slots=30,total=640,warm=160;
                    int a=0x186296,b=0x641920;
                    byte[][] packets={packedRow(1,slots,64,a,null),packedRow(2,slots,64,b,solid(64,a)),
                                      packedRow(3,slots,64,a,solid(64,b))};
                    long[] times=new long[total];
                    com.sun.management.ThreadMXBean meter=(com.sun.management.ThreadMXBean)
                        java.lang.management.ManagementFactory.getThreadMXBean();
                    long allocated=0;
                    int created=0;
                    try(OfficeDesktopView.Decoder decoder=new OfficeDesktopView.Decoder()) {
                        for(int i=0;i<warm+total;i++) {
                            if(i==warm) {allocated=meter.getCurrentThreadAllocatedBytes();created=Bitmap.created;}
                            byte[] data=packets[i==0?0:(i%2==1?1:2)];
                            ByteBuffer.wrap(data).putInt(2,i+1);
                            long start=System.nanoTime();
                            try(var batch=decoder.decode(OfficeFrame.parse(data,true),true)) {
                                check(batch.tiles.size()==slots,"missing benchmark tile");
                            }
                            if(i>=warm)times[i-warm]=System.nanoTime()-start;
                        }
                        allocated=meter.getCurrentThreadAllocatedBytes()-allocated;
                        created=Bitmap.created-created;
                    }
                    Arrays.sort(times);
                    System.out.println("tiles="+slots+" batches="+total+" median_us="+times[total/2]/1000+
                        " p95_us="+times[total*95/100]/1000+" allocated_bytes_per_batch="+allocated/total+
                        " created_bitmaps="+created);
                    check(Bitmap.live==0,"measured tiles leaked");
                }
                private static void movingPane() throws Exception {
                    int w=781,h=547;
                    OfficeDesktopView view=new OfficeDesktopView(new Context());
                    view.setHighRefresh(true);view.setDesktopSize(w,h);
                    OfficeDesktopView.Decoder decoder=new OfficeDesktopView.Decoder();
                    int tw=64,th=64;
                    ByteBuffer payload=ByteBuffer.allocate(65536).put((byte)1).put((byte)3).putInt(1);
                    for(int n:new int[]{w,h,0,0})payload.putShort((short)n);
                    payload.put((byte)0).putShort((short)0).putShort((short)(((w+63)/64)*((h+63)/64)));
                    int slot=1;
                    for(int y=0;y<h;y+=64)for(int x=0;x<w;x+=64){
                        int dw=Math.min(tw,w-x),dh=Math.min(th,h-y);
                        byte[] png=image("PNG",dw,dh,0xff003300);
                        for(int n:new int[]{x,y,dw,dh})payload.putShort((short)n);
                        payload.putInt(slot++).putInt(png.length).put(png);
                    }
                    apply(view,decoder,OfficeFrame.parse(Arrays.copyOf(payload.array(),payload.position())));
                    Bitmap desk=(Bitmap)field(view,"desktop");
                    for(int i=0;i<w*h;i++)desk.pixels[i]=0xff000000|i;
                    int[] old=desk.pixels.clone();
                    apply(view,decoder,moves(2,w,h,133,21,133,19,274,460));
                    Bitmap scratch=(Bitmap)field(view,"scrollSource");
                    check(scratch!=null&&scratch.getWidth()<=338&&scratch.getHeight()<=524,
                        "a scrolling pane must not allocate a whole desktop snapshot");
                    for(int y=0;y<h;y++)for(int x=0;x<w;x++)
                        check(desk.pixels[y*w+x]==old[(y+(x>=133&&x<407&&y>=19&&y<479?2:0))*w+x],
                            "overlap must read old pixels including edges");
                    apply(view,decoder,moves(3,w,h,130,20,130,24,275,459));
                    check(field(view,"scrollSource")==scratch,"reuse the same pane for adjacent scrolls");
                    old=desk.pixels.clone();
                    apply(view,decoder,moves(4,w,h,10,10,80,10,70,20,80,10,10,10,70,20));
                    check(desk.pixels[10*w+80]==old[10*w+10] && desk.pixels[10*w+10]==old[10*w+80],
                        "multiple moves read the same pre-frame snapshot");
                    check(scratch.isRecycled(),"drop small scroll buffer before a complete snapshot");
                    view.close();decoder.close();check(Bitmap.live==0,"drop all scroll buffers at close");
                }
                private static OfficeFrame tagged(byte type,byte[] payload) throws Exception {
                    byte[] packet=ByteBuffer.allocate(payload.length+1).put(type).put(payload).array();
                    OfficeFrame frame=OfficeFrame.parsePacket(packet,true,false);
                    Arrays.fill(packet,(byte)0);
                    return frame;
                }
                private static void reuseWhileQueued() throws Exception {
                    int a=0xff214366,b=0xff0ee972,c=0xff521853;
                    OfficeDesktopView view=new OfficeDesktopView(new Context());
                    OfficeDesktopView.Decoder decoder=new OfficeDesktopView.Decoder();
                    try {
                        try(var first=decoder.decode(tagged((byte)'F',packedRow(1,1,64,a,null)),true);
                            var second=decoder.decode(tagged((byte)'F',packedRow(2,1,64,b,solid(64,a))),true)) {
                            view.apply(first);
                            Bitmap bitmap=(Bitmap)field(view,"desktop");
                            check(bitmap.pixels[0]==a && bitmap.pixels[4095]==a,"queued frame changed under reader");
                            view.apply(second);
                            check(bitmap.pixels[0]==b && bitmap.pixels[4095]==b,"new frame lost pixels");
                        }
                        Object inflater=field(decoder,"inflater"),colors=field(decoder,"colors");
                        int before=Bitmap.created;
                        try(var third=decoder.decode(tagged((byte)'F',packedRow(3,1,64,c,solid(64,b))),true)) {
                            check(inflater==field(decoder,"inflater")&&colors==field(decoder,"colors"),
                                "decoder scratch was not reused");
                            view.apply(third);
                            check(Bitmap.created==before,"unique same-sized slot should reuse backing pixels");
                        }
                        try(var narrow=decoder.decode(tagged((byte)'F',packedRow(4,1,7,a,solid(64,c))),true)) {
                            view.apply(narrow);
                            Bitmap bitmap=(Bitmap)field(view,"desktop");
                            check(bitmap.pixels[0]==a&&bitmap.pixels[4038]==a&&bitmap.pixels[4039]==c,
                                  "edge width must not paint the previous scratch tail");
                        }
                        // Twice in one frame, a compressed replacement may write
                        // its own dictionary slot while an earlier tile is queued.
                        byte[] left=packedRow(5,1,7,b,solid(7,a)),right=packedRow(5,1,7,c,solid(7,b));
                        ByteBuffer pair=ByteBuffer.allocate(left.length+right.length-19).put(left);
                        pair.putShort(17,(short)2);
                        pair.put(right,19,right.length-19);pair.putShort(left.length,(short)7);
                        try(var same=decoder.decode(tagged((byte)'F',pair.array()),true)) {
                            view.apply(same);
                            Bitmap bitmap=(Bitmap)field(view,"desktop");
                            check(bitmap.pixels[0]==b&&bitmap.pixels[7]==c,"same-packet tile replacement changed earlier draw");
                        }
                        byte[] bad=packedRow(6,1,7,a,solid(7,b));
                        try {decoder.decode(tagged((byte)'F',bad),true);throw new AssertionError("wrong dictionary");}
                        catch(java.io.IOException expected) { }
                        decoder.resetForResume();
                        check(field(decoder,"inflater")==null&&field(decoder,"colors")==null&&field(decoder,"spare")==null,
                            "resume retained old pixel buffers");
                        try(var reset=decoder.decode(tagged((byte)'F',packedRow(1,1,64,a,null)),true)) {
                            view.apply(reset);
                        }
                        byte[] jpg=image("JPEG",64,64,b);
                        byte[] packet=ByteBuffer.allocate(19+jpg.length).put((byte)1).put((byte)3).putInt(2)
                            .putShort((short)64).putShort((short)64).putShort((short)0).putShort((short)0)
                            .put((byte)0).putInt(jpg.length).put(jpg).array();
                        OfficeFrame preview=tagged((byte)'V',packet);
                        check(Arrays.equals(preview.patches.get(0).png,jpg),"visual aliased packet storage");
                        apply(view,decoder,preview);
                        check(field(decoder,"inflater")==null,"visual retained old decompressor");
                    } finally { decoder.close(); decoder.close();view.close(); }
                    check(Bitmap.live==0,"tile reuse leaked cached/queued images");
                }
                public static void run() throws Exception {
                    reuseWhileQueued();
                    movingPane();localizedComposition();
                    directComposition();
                    viewport();
                    progressiveRecovery();
                    regionalRecovery();
                    videoOverlay();
                    OfficeDesktopView pc=new OfficeDesktopView(new Context());
                    OfficeDesktopView.Decoder mac=new OfficeDesktopView.Decoder();mac.enablePcVisuals();mac.enablePcVideoPatches(true);
                    check(!pc.stableBitmap(4,2),"no cursor fast path before the first picture");
                    apply(pc,mac,visual(1));
                    check(pc.stableBitmap(4,2)&&!pc.stableBitmap(5,2)&&!pc.stableBitmap(4,3),
                            "the bitmap must still match both remote dimensions");
                    pc.setContentVisible(false);check(!pc.stableBitmap(4,2),"hidden source");
                    pc.setContentVisible(true);pc.setCursorShown(true);
                    check(!pc.stableBitmap(4,2),"combined cursor needs a bitmap repaint");
                    pc.setCursorShown(false);
                    pc.afterDraw(()->{});
                    check(!pc.stableBitmap(4,2),"do not overtake an outstanding paint");
                    pc.w=4;pc.h=2;pc.onSizeChanged(4,2,0,0);
                    Bitmap presented=Bitmap.createBitmap(4,2,Bitmap.Config.ARGB_8888);
                    pc.onDraw(new Canvas(presented));presented.recycle();
                    check(pc.stableBitmap(4,2),"settled desktop can accept independent movement");
                    Bitmap base=(Bitmap)field(pc,"desktop");
                    apply(pc,mac,scrollAndPatch(2));
                    check(base.pixels[6]==0xffaabbcc&&base.pixels[7]!=0xffaabbcc,"Mac PNG dot modifies the JPEG in place");
                    apply(pc,mac,scrollAndPatch(3));
                    check(base.pixels[7]==0xffaabbcc&&base.pixels[6]==0xffaabbcc&&field(pc,"desktop")==base,
                            "Mac copy uses the previous JPEG/PNG composite before drawing the next dot");
                    check((Boolean)field(pc,"desktopJpeg"),"mixed Mac canvas is not a Windows lossless baseline");
                    mac.acceptVideo(4,4,2,true);
                    try (OfficeDesktopView.Batch handoff=mac.decode(scrollAndPatch(5),true)) {
                        check(handoff.needsVideoBase,"First non-reset Mac F needs the final H pixel canvas");
                        try {pc.apply(handoff);throw new AssertionError("Using the stale pre-H JPEG");}
                        catch(java.io.IOException expected) { }
                        Bitmap finalVideo=Bitmap.createBitmap(4,2,Bitmap.Config.ARGB_8888);
                        for(int i=0;i<8;i++)finalVideo.pixels[i]=0xff440000+i;
                        handoff.videoBase=finalVideo;
                        pc.apply(handoff);
                        check(handoff.videoBase==null&&field(pc,"desktop")==finalVideo&&base.isRecycled(),
                                "One owner for the transferred H pixels");
                        check(finalVideo.pixels[0]==0xff440000&&finalVideo.pixels[1]==0xff440000&&
                                finalVideo.pixels[6]==0xffaabbcc&&finalVideo.pixels[7]==0xff440006,
                                "Apply copy and patch against H pixels only");
                    }
                    apply(pc,mac,scrollAndPatch(6));
                    check(((Bitmap)field(pc,"desktop")).pixels[7]==0xffaabbcc,"Next copy uses the new composite");
                    mac.acceptVideo(7,4,2,true);
                    try (OfficeDesktopView.Batch cancelled=mac.decode(scrollAndPatch(8),true)) {
                        cancelled.videoBase=Bitmap.createBitmap(4,2,Bitmap.Config.ARGB_8888);
                    }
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
                    // A-043 replaces pixels without replacing the Activity or
                    // its viewport listener, including on identical geometry.
                    Runnable transform=()->{};
                    view.setTransformListener(transform);
                    view.afterDraw(() -> paints[0]++);
                    decoder.resetForResume();view.retireSource();
                    check(!view.hasBitmap()&&Bitmap.live==0&&field(view,"transformListener")==transform,
                            "replaced Mac source must keep layout and discard old pixels");
                    apply(view,decoder,frame(4,3,0,4,0xff90f000));
                    check(shown(view)[0]==0xff90f000&&paints[0]==2,"retired surface must not ACK or cover its replacement");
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
                if(args.length==1&&"--tile-benchmark".equals(args[0])) {
                    assertions.getMethod("benchmark").invoke(null);
                    return;
                }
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
