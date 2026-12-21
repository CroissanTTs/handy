package org.handy.fixture;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ApplicationInfo;
import android.os.Build;
import android.os.Bundle;
import android.os.SystemClock;
import android.util.Base64;
import android.view.View;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.security.cert.X509Certificate;

/** Only for a disposable emulator containing a freshly installed debug app.
 * This instrument is never included in Handy. All traffic goes to a loopback
 * fixture that has a synthetic desktop, no system inputs and no real files. */
public final class HandyAppProbe extends Instrumentation {
    private Bundle options;
    private final Bundle output = new Bundle();
    private Activity view;
    private static final String TARGET = "net.lanremote.control.debug";

    private static final String LOOPBACK = "127.0.0.1";

    // Only the test application carries these routines. No user pairing,
    // system certificate, screen capture, input sink or shared folder is used.
    private void pcFixture(Context ctx, boolean create) throws Exception {
        Class<?> type=Class.forName("com.limelight.control.PcIdentity");
        java.util.List<?> saved=(java.util.List<?>)call(type,"saved",new Class<?>[]{Context.class},ctx);
        if(create) {
            if(!saved.isEmpty())throw new IllegalStateException("Need a fresh emulator");
            byte[] der=Base64.decode(options.getString("hostTestPublic"),Base64.DEFAULT);
            X509Certificate pin=(X509Certificate)java.security.cert.CertificateFactory.getInstance("X.509")
                    .generateCertificate(new java.io.ByteArrayInputStream(der));
            Object peer=call(type,"beginPair",new Class<?>[]{Context.class,String.class},ctx,LOOPBACK);
            call(peer,"remember",new Class<?>[]{Context.class,X509Certificate.class},ctx,pin);
            output.putString("testPcPublic",(String)get(peer,"client"));
        } else {
            if(saved.size()!=1 || !LOOPBACK.equals(get(saved.get(0),"host")) ||
                    !options.getString("testPcPublic").equals(get(saved.get(0),"client")))
                throw new IllegalStateException("Wrong fixture identity");
            call(type,"forget",new Class<?>[]{Context.class,saved.get(0).getClass()},ctx,saved.get(0));
            output.putBoolean("removed",((java.util.List<?>)call(type,"saved",new Class<?>[]{Context.class},ctx)).isEmpty());
        }
    }

    @Override public void onCreate(Bundle bundle) {
        super.onCreate(bundle);
        options = bundle;
        start();
    }

    static Object get(Object instance,String name) throws Exception {
        Field field=instance.getClass().getDeclaredField(name);
        field.setAccessible(true);
        return field.get(instance);
    }
    static Object call(Object instance,String name,Class<?>[] types,Object... args) throws Exception {
        Method method=(instance instanceof Class ? (Class<?>) instance : instance.getClass()).getDeclaredMethod(name,types);
        method.setAccessible(true);
        return method.invoke(Modifier.isStatic(method.getModifiers()) ? null : instance,args);
    }
    static Object call(Object instance,String name) throws Exception {
        return call(instance,name,new Class<?>[0]);
    }
    private byte[] asset(String name) throws Exception {
        try(InputStream src=getContext().getAssets().open(name); ByteArrayOutputStream dest=new ByteArrayOutputStream()) {
            byte[] block=new byte[4096];
            int n;
            while((n=src.read(block))>0) dest.write(block,0,n);
            return dest.toByteArray();
        }
    }
    private void checkVault(Context context) throws Exception {
        // A newly, separately signed test APK must not have any credentials.
        java.security.KeyStore store=java.security.KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        String alias="Handy.Speech.v1";
        java.io.File file=new java.io.File(context.getNoBackupFilesDir(),"handy-speech-v1");
        if(store.containsAlias(alias)||file.exists())throw new IllegalStateException("Use a fresh fixture");
        Class<?> vault=Class.forName("com.limelight.control.SpeechVault");
        String[] addresses={"https://a.invalid/asr","wss://b.invalid/rt","https://c.invalid/edit"};
        String[] values={"fixture-a1","fixture-b2","fixture-c3","只做本机合成测试"};
        Class<?>[] read={Context.class,String[].class};
        try {
            call(vault,"save",new Class<?>[]{Context.class,String[].class,String[].class},context,addresses,values);
            if(!file.isFile()||!store.containsAlias(alias)||store.getKey(alias,null).getEncoded()!=null)
                throw new IllegalStateException("Key isolation");
            if(!java.util.Arrays.equals(values,(String[])call(vault,"load",read,context,addresses)))
                throw new IllegalStateException("Round trip");
            byte[] bytes=java.nio.file.Files.readAllBytes(file.toPath());
            String encoded=new String(bytes,java.nio.charset.StandardCharsets.UTF_8);
            for(String value:values)if(encoded.contains(value))throw new IllegalStateException("Cleartext");
            String[] changed=addresses.clone();
            changed[0]="https://replaced.invalid/asr";
            try {
                call(vault,"load",read,context,changed);
                throw new IllegalStateException("Origin mismatch");
            } catch(java.lang.reflect.InvocationTargetException expected) {
                if(!(expected.getCause() instanceof java.io.IOException))throw expected;
            }
            bytes[bytes.length-1]^=1;
            java.nio.file.Files.write(file.toPath(),bytes);
            try {
                call(vault,"load",read,context,addresses);
                throw new IllegalStateException("Authentication failure");
            } catch(java.lang.reflect.InvocationTargetException expected) {
                if(!(expected.getCause() instanceof java.io.IOException))throw expected;
            }
        } finally {
            call(vault,"clear",new Class<?>[]{Context.class},context);
        }
        if(file.exists()||store.containsAlias(alias))throw new IllegalStateException("Cleanup");
        output.putString("vault","verified");
    }

    @Override public void onStart() {
        Context ctx=getTargetContext();
        int result=Activity.RESULT_CANCELED;
        try {
            if (!TARGET.equals(ctx.getPackageName()) || !Build.HARDWARE.startsWith("ranchu") ||
                    (ctx.getApplicationInfo().flags & ApplicationInfo.FLAG_DEBUGGABLE)==0 ||
                    !getContext().getPackageName().equals("org.handy.fixture"))
                throw new IllegalStateException("Wrong test target");
            String scenario=options.getString("fixture","media");
            if(scenario.equals("identity")) {
                Object provider=call(Class.forName("com.limelight.binding.PlatformBinding"),
                        "getCryptoProvider",new Class<?>[]{Context.class},ctx);
                X509Certificate cert=(X509Certificate)call(provider,"getClientCertificate");
                output.putString("testPublic",Base64.encodeToString(cert.getEncoded(),Base64.NO_WRAP));
            } else if (scenario.equals("pcIdentity") || scenario.equals("pcForget")) {
                pcFixture(ctx,scenario.equals("pcIdentity"));
            } else if (scenario.equals("sessions")) {
                new HandySessionsProbe(this,options,output).run();
            } else if (scenario.equals("guest")||scenario.equals("shortVisit")) {
                new HandyVisitProbe(this,output).run(scenario.equals("guest"));
            } else if (scenario.equals("mouseLayout")) {
                new HandyMouseLayoutProbe(this,options,output).run();
            } else if (scenario.equals("workspace")) {
                new HandyWorkspaceProbe(this,options,output).run();
            } else if (scenario.equals("homeLayout")) {
                new HandyHomeLayoutProbe(this,options,output).run();
            } else if (scenario.equals("files")) {
                new HandyFileProbe(this,options,output).run();
            } else if (scenario.equals("vault")) {
                checkVault(ctx);
            } else if (scenario.equals("speech")) {
                // Only the temporary test APK supplies this pack, never the user APK.
                Class<?> pack=Class.forName("com.limelight.control.WhisperPack");
                Class<?> progress=Class.forName(pack.getName()+"$Progress");
                java.io.File base=ctx.getNoBackupFilesDir();
                if((boolean)call(pack,"present",new Class<?>[]{java.io.File.class},base))
                    throw new IllegalStateException("Use a fresh emulator with no model");
                try(InputStream archive=getContext().getAssets().open("handy-model.zip")) {
                    Object listener=java.lang.reflect.Proxy.newProxyInstance(progress.getClassLoader(),
                        new Class<?>[]{progress},(proxy,method,arguments)->method.getName().equals("cancelled")?Boolean.FALSE:null);
                    call(pack,"install",new Class<?>[]{java.io.File.class,InputStream.class,progress},base,archive,listener);
                }
                if(!(boolean)call(pack,"installed",new Class<?>[]{java.io.File.class},base))
                    throw new IllegalStateException("Test pack failed to install");
                // Only PCM bundled with the separate fixture. Never request or open a microphone.
                for(String name:new String[]{"en","zh"}) {
                    ByteBuffer pcm=ByteBuffer.wrap(asset(name+".pcm")).order(ByteOrder.LITTLE_ENDIAN);
                    float[] data=new float[pcm.remaining()/2];
                    for(int i=0;i<data.length;i++) data[i]=pcm.getShort()/32768f;
                    long before=SystemClock.elapsedRealtime();
                    String text=(String)call(Class.forName("com.limelight.control.WhisperModel"),
                            "decode",new Class<?>[]{Context.class,float[].class},ctx,data);
                    output.putLong(name+"Ms",SystemClock.elapsedRealtime()-before);
                    output.putString(name+"Result", text.trim());
                }
                call(pack,"remove",new Class<?>[]{java.io.File.class},base);
                output.putBoolean("removed",!(boolean)call(pack,"present",new Class<?>[]{java.io.File.class},base));
            } else if(options.containsKey("testPcPublic")) {
                exercisePc(ctx);
            } else {
                exerciseView(ctx);
            }
            result=Activity.RESULT_OK;
        } catch(Throwable failure) {
            Throwable cause=failure;
            while(cause.getCause()!=null) cause=cause.getCause();
            output.putString("failure",cause.getClass().getSimpleName());
            for(StackTraceElement e:cause.getStackTrace()) {
                if(e.getClassName().startsWith("org.handy.")||e.getClassName().startsWith("com.limelight.")) {
                    output.putString("location",e.toString());break;
                }
            }
        } finally {
            if(view!=null) runOnMainSync(() -> view.finish());
            finish(result,output);
        }
    }
    // Exercise only the temporary identity and the synthetic Windows input
    // sink. The fixture never touches a physical input device or real host.
    private void text(Object link) throws Exception {
        call(link,"sendUtf8Text",new Class<?>[]{String.class},"Handy 端侧合成校验");
        output.putBoolean("submitted",true);
    }

    private long stepAt;
    private int step;

    private void changeTwice(Object session, String first, String second) throws Exception {
        Class<?> kind = get(view, "purpose").getClass();
        Object one = null, two = null;
        for (Object item : kind.getEnumConstants()) {
            String name = ((Enum<?>)item).name();
            if (name.equals(first)) one = item;
            if (name.equals(second)) two = item;
        }
        if(one==null||two==null)throw new IllegalStateException();
        call(view, "changePurpose", new Class<?>[]{kind}, one);
        call(view, "changePurpose", new Class<?>[]{kind}, two);
        if (get(view,"purpose")!=one || !(boolean)get(session,"awaitingState") ||
                (boolean)get(session,"controlsEnabled")) throw new AssertionError("Busy transition accepted");
    }

    private void testSwitch(Object session,Object link,long now) throws Exception {
        if(step==0) {
            text(link);stepAt=now;step++;
        } else if(step==1 && now-stepAt>=1800) {
            call(link,"sendKeyboardInput",new Class<?>[]{short.class,byte.class,byte.class,byte.class},
                    (short)17,(byte)3,(byte)0,(byte)0);
            call(link,"sendMouseButtonDown",new Class<?>[]{byte.class},(byte)1);
            stepAt=now;step++;
        } else if(step==2 && now-stepAt>=800) {
            changeTwice(session,"MOUSE","DISPLAY");
            output.putBoolean("bounced",true);step++;
        } else if(step==3 && !(boolean)get(session,"display")) {
            output.putBoolean("paused",true);stepAt=now;step++;
        } else if(step==4 && now-stepAt>=1000) {
            text(link);stepAt=now;step++;
        } else if(step==5 && now-stepAt>=550) {
            changeTwice(session,"DISPLAY","MOUSE");step++;
        } else if(step==6 && (boolean)get(session,"display")) {
            stepAt=now;step++;
        } else if(step==7 && now-stepAt>=800) {
            text(link);output.putBoolean("switched",true);step++;
        }
    }
    // Use one monotonic clock on the same device. The only sampled pixel belongs to
    // this fixture's colored square on the synthetic server, after desktop.onDraw.
    private final StringBuilder echoUs = new StringBuilder();
    private long echoStart, nextClick, clickAtNs;
    private int completed;
    private boolean echoFailed;

    private static boolean matches(Object desktopView,int channel) throws Exception {
        android.graphics.Bitmap image = (android.graphics.Bitmap)get(desktopView,"desktop");
        if (image == null || image.isRecycled() || image.getWidth()!=1920 || image.getHeight()!=1080) return false;
        int color=image.getPixel(32,32);
        for(int c=0;c<3;c++) {
            int component=(color>>((2-c)*8))&255;
            if(c==channel ? component<180 : component>75)return false;
        }
        return true;
    }

    @SuppressWarnings("unchecked")
    private void echo(long now, int duration) throws Exception {
        if(echoFailed)throw new IllegalStateException("Cannot sample the synthetic draw");
        if(echoStart==0 || clickAtNs!=0 || now<nextClick || now-echoStart>duration-2500)return;
        final Object desktopView=get(view,"desktop");
        final int expected=completed%2;
        if(!matches(desktopView,completed==0 ? 2 : 1-expected))return;
        // See the next natural draw without forcing invalidate or changing rendering cadence.
        final java.util.List<Runnable> after=(java.util.List<Runnable>)get(desktopView,"drawComplete");
        after.add(new Runnable(){
            @Override public void run(){
                long end=SystemClock.elapsedRealtimeNanos();
                try {
                    if(!matches(desktopView,expected)){
                        after.add(this);
                        return;
                    }
                    if(echoUs.length()!=0)echoUs.append(',');
                    echoUs.append((end-clickAtNs)/1000);
                    clickAtNs=0;
                    completed++;
                } catch(Exception failed){
                    echoFailed=true;
                }
            }
        });
        int index=expected==0?1:3;
        // Drive the same local cursor as the touch pad. Its button method sends
        // the current position with each edge, including when hover is off.
        Object pointer=get(view,"pointer");
        int x=(int)call(pointer,"getX"), y=(int)call(pointer,"getY");
        call(pointer,"move",new Class<?>[]{int.class,int.class},32-x,32-y);
        if((int)call(pointer,"getX")!=32 || (int)call(pointer,"getY")!=32)
            throw new IllegalStateException("Cannot position the synthetic pointer");
        // Vary the phase relative to capture. Enqueue down and up as a single quick click.
        nextClick=now+334+(completed*37)%177;
        clickAtNs=SystemClock.elapsedRealtimeNanos();
        call(pointer,"button",new Class<?>[]{int.class,boolean.class},index,true);
        call(pointer,"button",new Class<?>[]{int.class,boolean.class},index,false);
    }

    // The test Activity is connected to its own generated loopback desktop.
    // Compare both hardware presentation paths inside that window only. No image
    // is kept, sent back to the test runner or taken from another window.
    private android.graphics.Bitmap sampleEditor(android.view.View area, Field gridDisabled, boolean direct)
            throws Exception {
        java.util.concurrent.CountDownLatch committed=new java.util.concurrent.CountDownLatch(1);
        android.graphics.Rect bounds=new android.graphics.Rect();
        runOnMainSync(()->{
            try {gridDisabled.setBoolean(area,direct);}
            catch(IllegalAccessException e) {throw new IllegalStateException(e);}
            int[] xy=new int[2];
            area.getLocationInWindow(xy);
            int w=area.getWidth(),h=area.getHeight();
            bounds.set(xy[0]+w/10,xy[1]+h/8,xy[0]+w*9/10,xy[1]+h*7/8);
            area.getViewTreeObserver().registerFrameCommitCallback(committed::countDown);
            area.invalidate();
        });
        if(!committed.await(4,java.util.concurrent.TimeUnit.SECONDS))throw new IllegalStateException("No committed editor");
        android.graphics.Bitmap sample=android.graphics.Bitmap.createBitmap(bounds.width(),bounds.height(),
                android.graphics.Bitmap.Config.ARGB_8888);
        java.util.concurrent.CountDownLatch copied=new java.util.concurrent.CountDownLatch(1);
        int[] code={-1};
        runOnMainSync(()->android.view.PixelCopy.request(view.getWindow(),bounds,sample,
                value->{code[0]=value;copied.countDown();},new android.os.Handler(android.os.Looper.getMainLooper())));
        if(!copied.await(4,java.util.concurrent.TimeUnit.SECONDS)||code[0]!=android.view.PixelCopy.SUCCESS)
            throw new IllegalStateException("Test window unavailable");
        return sample;
    }

    private void compareEditor() throws Exception {
        if(!TARGET.equals(view.getPackageName()) || !LOOPBACK.equals(view.getIntent().getStringExtra("Host"))
                || !view.getIntent().getBooleanExtra("DisplayOnly",false))
            throw new IllegalStateException("Need a dedicated synthetic viewer");
        android.view.View area=(android.view.View)get(view,"desktop");
        Field disabled=area.getClass().getDeclaredField("gridUnavailable");
        disabled.setAccessible(true);
        android.graphics.Bitmap source=(android.graphics.Bitmap)get(area,"desktop");
        if(disabled.getBoolean(area)||source==null||!area.isHardwareAccelerated())
            throw new IllegalStateException("No accelerated editor to compare");
        Object viewport=call(area,"viewport");
        float factor=(float)call(viewport,"scale");
        float originX=(float)call(viewport,"left")-area.getWidth()/10;
        float originY=(float)call(viewport,"top")-area.getHeight()/8;
        boolean tiledScale=(boolean)call(area.getClass(),"tiledScale",
                new Class<?>[]{float.class,float.class,float.class},factor,call(viewport,"left"),call(viewport,"top"));
        boolean grid=tiledScale&&get(area,"grid")!=null;
        if(!grid&&tiledScale)throw new IllegalStateException("Expected a tiled editor");
        output.putBoolean("usedGrid",grid);
        output.putBoolean("filtered",factor<1f);
        int generation=source.getGenerationId();
        android.graphics.Bitmap tiled=null,whole=null;
        try {
            tiled=sampleEditor(area,disabled,false);
            whole=sampleEditor(area,disabled,true);
            int w=tiled.getWidth(),h=tiled.getHeight();
            if(source!=get(area,"desktop") || source.getGenerationId()!=generation ||
                    whole.getWidth()!=w || whole.getHeight()!=h)
                throw new IllegalStateException("Editor changed during comparison");
            int[] x=new int[w],y=new int[w];
            boolean[] vertical=new boolean[w],horizontal=new boolean[h];
            for(int i=384;i<source.getWidth();i+=384) {
                int pos=Math.round(originX+factor*i);
                for(int col=Math.max(0,pos-2);col<Math.min(w,pos+2);col++)vertical[col]=true;
            }
            for(int i=384;i<source.getHeight();i+=384) {
                int pos=Math.round(originY+factor*i);
                for(int row=Math.max(0,pos-2);row<Math.min(h,pos+2);row++)horizontal[row]=true;
            }
            int bad=0,max=0,bright=0,edgeCount=0,edgeBad=0,edgeMax=0;
            for(int row=0;row<h;row++) {
                tiled.getPixels(x,0,w,0,row,w,1);whole.getPixels(y,0,w,0,row,w,1);
                for(int col=0;col<w;col++) {
                    boolean edge=horizontal[row]||vertical[col];
                    if(edge)edgeCount++;
                    if((y[col]&255)>120)bright++;
                    int a=x[col],b=y[col];
                    if(a==b)continue;
                    int diff=Math.max(Math.abs((a&255)-(b&255)),Math.max(
                            Math.abs(((a>>>8)&255)-((b>>>8)&255)),
                            Math.abs(((a>>>16)&255)-((b>>>16)&255))));
                    if(diff!=0)bad++;
                    if(edge) {if(diff!=0)edgeBad++;edgeMax=Math.max(edgeMax,diff);}
                    max=Math.max(diff,max);
                }
            }
            if(bright<100)throw new IllegalStateException("Editor has no foreground pixels");
            output.putInt("comparedPixels",w*h);
            output.putInt("differentPixels",bad);
            output.putInt("maxChannelError",max);
            output.putInt("edgePixels",edgeCount);
            output.putInt("edgeDifferent",edgeBad);
            output.putInt("edgeMax",edgeMax);
        } finally {
            if(tiled!=null)tiled.recycle();
            if(whole!=null)whole.recycle();
            runOnMainSync(()->{
                try {disabled.setBoolean(area,false);area.invalidate();}
                catch(IllegalAccessException e) {throw new IllegalStateException(e);}
            });
        }
    }

    /** Final check only: compare a synthetic reference without exporting any pixels.
     * Ignore the animated top bar and the live text insertion line. */
    private void exercisePc(Context ctx) throws Exception {
        boolean video="true".equals(options.getString("pcVideo"));
        boolean input="input".equals(options.getString("fixture"));
        if((!"media".equals(options.getString("fixture")) && !input) || (video && (input||Build.VERSION.SDK_INT<29)))
            throw new IllegalArgumentException("Wrong PC fixture or API");
        Class<?> type=Class.forName("com.limelight.control.PcIdentity");
        java.util.List<?> saved=(java.util.List<?>)call(type,"saved",new Class<?>[]{Context.class},ctx);
        if(saved.size()!=1 || !LOOPBACK.equals(get(saved.get(0),"host")) ||
                !options.getString("testPcPublic").equals(get(saved.get(0),"client")))
            throw new IllegalStateException("Expected exactly the temporary PC peer");
        SharedPreferences prefs=ctx.getSharedPreferences("pc_media",Context.MODE_PRIVATE);
        String strategy=prefs.getString("strategy",null);
        boolean hadRate=prefs.contains("rate_kbps");
        int previousRate=prefs.getInt("rate_kbps",1024);
        try {
            if(!prefs.edit().putString("strategy",video?"auto":"office")
                    .putInt("rate_kbps",Integer.parseInt(options.getString("rate","4096"))).commit())
                throw new IllegalStateException("Could not prepare PC policy");
            exerciseView(ctx);
        } finally {
            SharedPreferences.Editor edit=prefs.edit().putString("strategy",strategy);
            if(hadRate)edit.putInt("rate_kbps",previousRate);else edit.remove("rate_kbps");
            if(!edit.commit())throw new IllegalStateException("Could not restore PC policy");
        }
    }

    private void verifyEditor(String reference,boolean sawVideo,boolean inWindow) throws Exception {
        Object session=get(view,"session");
        boolean fallback=options.containsKey("fallbackSha");
        boolean pc="true".equals(options.getString("pcVideo"))&&options.containsKey("testPcPublic");
        boolean full=pc&&"true".equals(options.getString("fullEditor"));
        boolean localizedJpeg=fallback && inWindow;
        if((!fallback && !full && !sawVideo)||!reference.matches("[0-9a-f]{64}")||
                (boolean)get(session,"videoShowing")!=(inWindow && !fallback))
            throw new IllegalStateException("Missing video or fallback transition");
        if(inWindow && !((String)get(session,"lastSummary")).contains(localizedJpeg?"局部补清":"局部视频"))
            throw new IllegalStateException("Missing actual local display status");
        android.view.View desktop=(android.view.View)get(view,"desktop");
        android.graphics.Bitmap image=(android.graphics.Bitmap)get(desktop,"desktop");
        if(!desktop.isShown()||image==null||image.isRecycled()||image.getWidth()!=1920||image.getHeight()!=1080)
            throw new IllegalStateException("Missing native desktop");
        if(localizedJpeg) {
            if(get(desktop,"videoCutout")!=null || !(boolean)get(desktop,"regionalJpeg"))
                throw new IllegalStateException("Missing local JPEG fallback");
        } else if(inWindow) {
            // Draw only the synthetic bitmap layer into a private transparent buffer.
            // A video surface must be visible through the hole, not under a black background.
            android.graphics.Rect r=(android.graphics.Rect)get(desktop,"videoCutout");
            if(!new android.graphics.Rect(832,320,1536,768).equals(r))
                throw new IllegalStateException("Unexpected movie extent");
            android.graphics.Bitmap mask=android.graphics.Bitmap.createBitmap(desktop.getWidth(),desktop.getHeight(),
                    android.graphics.Bitmap.Config.ARGB_8888);
            try {
                desktop.draw(new android.graphics.Canvas(mask));
                int x=(int)(float)call(desktop,"screenX",new Class<?>[]{int.class},1100);
                int y=(int)(float)call(desktop,"screenY",new Class<?>[]{int.class},540);
                int left=(int)(float)call(desktop,"screenX",new Class<?>[]{int.class},720);
                if((mask.getPixel(x,y)>>>24)!=0 || (mask.getPixel(left,y)>>>24)!=255)
                    throw new IllegalStateException("Missing movie opening or still text");
            } finally {mask.recycle();}
        } else if((pc||options.containsKey("windowSha")) && (get(desktop,"videoCutout")!=null || (boolean)get(desktop,"desktopJpeg")))
            throw new IllegalStateException("Movie did not return to lossless pixels");
        java.security.MessageDigest hash=java.security.MessageDigest.getInstance("SHA-256");
        int checkedWidth=localizedJpeg?832:1920;
        int[] colors=new int[checkedWidth];
        byte[] row=new byte[checkedWidth*3];
        int rows=0;
        for(int y=full?0:68;y<1080;y++) {
            if(!full&&y>=544&&y<608)continue;
            image.getPixels(colors,0,checkedWidth,0,y,checkedWidth,1);
            int offset=0;
            for(int color:colors) {
                row[offset++]=(byte)(color>>16);
                row[offset++]=(byte)(color>>8);
                row[offset++]=(byte)color;
            }
            hash.update(row);
            rows++;
        }
        byte[] digest=hash.digest();
        for(int n=0;n<digest.length;n++)
            if((digest[n]&255)!=Integer.parseInt(reference.substring(n*2,n*2+2),16))
                throw new IllegalStateException("Inexact rendered editor");
        if(inWindow)output.putBoolean("windowVisible",true);
        else output.putInt("matchedPixels",1920*rows);
    }

    private static void checkSample(android.graphics.Bitmap bitmap,int x,int y,int r,int g,int b,int tolerance) {
        int c=bitmap.getPixel(x,y);
        if(Math.abs(((c>>16)&255)-r)>tolerance || Math.abs(((c>>8)&255)-g)>tolerance ||
                Math.abs((c&255)-b)>tolerance)
            throw new IllegalStateException("Unexpected synthetic Mac patch or AVC base");
    }

    /** Only in the signed synthetic replay. Simulate a lost surface after the second H1
     * has been displayed. Keep the actual decoder and texture alive. The next dependent
     * patch must reach the application's real readback failure handler. */
    private void observeMacReadback(Object session, boolean input) throws Exception {
        if (!options.containsKey("testPcPublic") || !"true".equals(options.getString("pcVideo")) ||
                input || (boolean)get(session,"controlsEnabled"))
            throw new IllegalStateException("Mac readback replay must remain display-only");
        if (!output.containsKey("baseUnavailable")) {
            java.util.concurrent.Semaphore slots=(java.util.concurrent.Semaphore)get(session,"slots");
            if (!(boolean)get(session,"videoShowing") || slots.availablePermits()!=2 ||
                    (long)get(session,"previousVideoSequence")!=3L) return;
            Object video=get(session,"video");
            synchronized(get(video,"monitor")) {
                Object latched=call(video,"displayedSurface",new Class<?>[]{int.class,int.class},321,181);
                if (latched==null) return;
                Field current=video.getClass().getDeclaredField("latchedSurface");
                current.setAccessible(true);
                current.set(video,null);
                output.putBoolean("baseUnavailable",true);
            }
        }
        if ((boolean)get(session,"pcRecovering") && (boolean)get(session,"needsIndependentImage")) {
            if ((long)get(session,"latestBitmapSequence")!=1L || (boolean)get(session,"videoAllowed"))
                throw new IllegalStateException("Dependent patch rendered before a fresh Mac base");
            output.putBoolean("baseWaiting",true);
        }
    }

    private void checkMacPatch() throws Exception {
        Object session=get(view,"session");
        View desktop=(View)get(view,"desktop");
        android.graphics.Bitmap bitmap=(android.graphics.Bitmap)get(desktop,"desktop");
        if(!desktop.isShown() || bitmap==null || bitmap.isRecycled() ||
                bitmap.getWidth()!=321 || bitmap.getHeight()!=181 || (boolean)get(session,"videoShowing"))
            throw new IllegalStateException("Missing odd-sized Mac composition");
        output.putString("check","png");
        checkSample(bitmap,17,17,132,29,232,0);
        boolean readback="readback".equals(options.getString("macPatch"));
        if(readback) {
            if(!output.getBoolean("baseUnavailable") || !output.getBoolean("baseWaiting") ||
                    (boolean)get(session,"pcRecovering") || (boolean)get(session,"needsIndependentImage") ||
                    (boolean)get(session,"controlsEnabled"))
                throw new IllegalStateException("Missing an independent Mac readback recovery");
            // This location was red in the dependent in-flight F1. It must be from the new JPEG.
            checkSample(bitmap,271,78,40,190,84,5);
            output.putBoolean("baseRecovered",true);
        }
        if(readback || "recovery".equals(options.getString("macPatch"))) {
            output.putString("check","jpegRecovery");
            checkSample(bitmap,110,76,40,190,84,5);
            checkSample(bitmap,206,76,40,190,84,5);
        } else {
            // pc-v3-video.json packet 5. AVC may vary slightly across decoders.
            output.putString("check","predicted");
            checkSample(bitmap,110,76,241,158,73,14);
            output.putString("check","copied");
            checkSample(bitmap,206,76,241,158,73,14);
            output.putString("check","untouched");
            checkSample(bitmap,289,30,30,169,139,14);
            checkSample(bitmap,160,169,190,64,81,14);
        }
        output.putBoolean("macPatch",true);
    }

    /** Device-side samples only. The application writes this ring in the render callback,
     * before queueing the ACK. Never mix System.nanoTime with the host's wall clock. */
    private static final class PresentationSamples {
        private final ByteBuffer samples;
        private final long duration;
        private long[] ring;
        private long firstNs, tailNs, sampledAt;
        private int tailSlot=-1, polls;

        PresentationSamples(int windowMs) {
            duration=windowMs*1_000_000L;
            samples=ByteBuffer.allocate((windowMs/1000+1)*240*Long.BYTES);
        }

        void sample(Object connection,boolean force) throws Exception {
            if(!force && polls>0 && System.nanoTime()-sampledAt<220_000_000L)return;
            long[] current=(long[])get(connection,"presentedNs");
            if(ring!=null && current!=ring)throw new IllegalStateException("PC session replaced");
            ring=current;
            int count,at;
            long[] copy;
            synchronized(current) {
                count=(int)get(connection,"presentedCount");
                at=(int)get(connection,"presentedAt");
                copy=current.clone();
                sampledAt=System.nanoTime();
            }
            if(count<=0 || count>copy.length || at<0 || at>=copy.length ||
                    (count<copy.length && at!=count))
                throw new IllegalStateException("Invalid presentation history");
            // The first snapshot must precede the first wrap. Every later
            // snapshot must still contain our previous tail in the same slot.
            if(tailSlot<0 ? count==copy.length : copy[tailSlot]!=tailNs)
                throw new IllegalStateException("Presentation ring overrun");
            int index=tailSlot<0?0:(tailSlot+1)%copy.length;
            while(index!=at) {
                long ns=copy[index];
                if(tailSlot<0)firstNs=ns;
                else if(ns<=tailNs)throw new IllegalStateException("Unordered presentation callback");
                if(ns-firstNs<duration)samples.putLong(ns-firstNs);
                tailNs=ns;
                tailSlot=index;
                index=(index+1)%copy.length;
            }
            polls++;
        }

        void finish(Object connection,Bundle result) throws Exception {
            sample(connection,true);
            if(sampledAt-firstNs<duration || samples.position()==0)
                throw new IllegalStateException("Incomplete device window");
            result.putInt("devicePolls",polls);
            result.putInt("deviceCount",samples.position()/Long.BYTES);
            result.putString("deviceNs", Base64.encodeToString(samples.array(),0,samples.position(),Base64.NO_WRAP));
        }
    }

    private void exerciseView(Context ctx) throws Exception {
        boolean feedback = "true".equals(options.getString("echo", "false"));
        boolean switching = "true".equals(options.getString("switching", "false"));
        int mode=Integer.parseInt(options.getString("mode","0"));
        boolean only=options.getString("readonly","false").equals("true");
        int window=Integer.parseInt(options.getString("windowMs","8500"));
        if(window<1000 || window>120000)throw new IllegalArgumentException();
        int rate=Integer.parseInt(options.getString("rate","4096"));
        if(rate!=256 && rate!=512 && rate!=1024 && rate!=2048 && rate!=4096)throw new IllegalArgumentException();
        if(mode<0 || mode>4)throw new IllegalArgumentException();
        if(!options.containsKey("testPcPublic"))ctx.getSharedPreferences("office_policy",Context.MODE_PRIVATE).edit()
                .putString("strategy", mode==4 ? "office" : "auto")
                .putInt("rate_kbps",rate).putInt("scale_mode",mode%4).commit();
        String pointer=options.getString("typingPointer","");
        if(!pointer.isEmpty()) {
            if(!"input".equals(options.getString("fixture"))||only||
                    !("mouse".equals(pointer)||"direct".equals(pointer)))throw new IllegalArgumentException();
            ctx.getSharedPreferences("remote_panel",Context.MODE_PRIVATE).edit()
                    .putBoolean("full_mouse_office",true).putBoolean("desktop_touch","direct".equals(pointer)).commit();
        }
        boolean scroll="scroll".equals(options.getString("fixture"));
        if(scroll||"input".equals(options.getString("fixture"))) {
            // Exercise the default routing for touch and a one-notch gesture,
            // then compare the same Windows receiver with explicit fine input.
            int modeForTrace=scroll&&!"first".equals(options.getString("pattern"))?1:0;
            ctx.getSharedPreferences("remote_panel",Context.MODE_PRIVATE).edit()
                    .putInt("desktop_scroll_mode",modeForTrace).commit();
        }
        int limit=Integer.parseInt(options.getString("refresh","0"));
        if(scroll) {
            if(only || mode!=0 || (limit!=0&&limit!=30&&limit!=60))throw new IllegalArgumentException();
            byte[] der=Base64.decode(options.getString("hostTestPublic"),Base64.DEFAULT);
            StringBuilder id=new StringBuilder("desktop/host:");
            for(byte b:java.security.MessageDigest.getInstance("SHA-256").digest(der))
                id.append(String.format(java.util.Locale.ROOT,"%02x",b&255));
            ctx.getSharedPreferences("handy_picture_v1",Context.MODE_PRIVATE).edit()
                    .putString(id.toString(),"auto|0|"+limit+"|4096|0").commit();
        }
        Intent i=new Intent();
        i.setClassName(TARGET,"com.limelight.control.OfficeActivity");
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        i.putExtra("Host",LOOPBACK);
        if(options.containsKey("testPcPublic"))
            i.putExtra("com.limelight.control.PcClient",options.getString("testPcPublic"));
        i.putExtra("PcName","Handy Synthetic");
        i.putExtra("ServerCert",Base64.decode(options.getString("hostTestPublic"),Base64.DEFAULT));
        i.putExtra("DisplayOnly",only);
        long before=SystemClock.elapsedRealtime();
        view=startActivitySync(i);
        output.putString("activity",view.getClass().getSimpleName());
        if ("true".equals(options.getString("macCovers"))) {
            if (!"media".equals(options.getString("fixture")) || !options.containsKey("testPcPublic"))
                throw new IllegalArgumentException("Expected an isolated PC fixture");
            new HandyInputProbe(this,view,output).macCovers(only);
            return;
        }
        if(scroll) {
            new HandyInputProbe(this,view,output).scroll(options.getString("pattern"),limit,
                    Long.parseLong(options.getString("target")));
            return;
        }
        if ("rotation".equals(options.getString("fixture"))) {
            new HandyInputProbe(this, view, output).rotationOnly(only);
            return;
        }
        if("input".equals(options.getString("fixture"))) {
            new HandyInputProbe(this,view,output).run(Boolean.parseBoolean(options.getString("rotate","false")),
                    options.containsKey("testPcPublic"),pointer,Boolean.parseBoolean(options.getString("typingStored","false")));
            return;
        }
        final boolean[] state={false,false,false};
        PresentationSamples presentations="true".equals(options.getString("measurePcCallbacks")) &&
                options.containsKey("testPcPublic") && "true".equals(options.getString("pcVideo"))
                ?new PresentationSamples(window):null;
        Object[] observedLink={null};
        long start=-1;
        long[] inputAt={0};
        StringBuilder displays=new StringBuilder();
        long[] tick={0};
        // Several delta packets can be retired in one draw. Count each Android
        // draw traversal with pending pixel work once, even if two ACKs follow.
        long[] drawn={0,0,0};
        long[] cadence=new long[6];
        android.view.View[] observed={null};
        android.view.ViewTreeObserver.OnDrawListener[] draws={null};
        while(SystemClock.elapsedRealtime()-before<window+20000) {
            runOnMainSync(()->{
                try {
                    if(view.isFinishing()||view.isDestroyed()) { state[2]=true;return; }
                    Object session=get(view,"session");
                    if(session==null) return;
                    if((boolean)get(session,"closed")) { state[2]=true;return; }
                    boolean shown=(boolean)get(session,"firstRendered");
                    if(!shown)return;
                    if(!state[0]) {
                        state[0]=true;
                        long shownAt=SystemClock.elapsedRealtime();
                        output.putLong("firstMs",shownAt-before);
                        Object firstLink=get(session,"connection");
                        output.putBoolean("highRefresh",(boolean)get(firstLink,"highRefresh"));
                        output.putInt("screenHz",Math.round(view.getWindowManager().getDefaultDisplay().getRefreshRate()));
                        android.view.View bitmap=(android.view.View)get(view,"desktop");
                        java.util.List<?> pending=(java.util.List<?>)get(bitmap,"drawComplete");
                        if("true".equals(options.getString("softwareBitmap","false")))
                            call(bitmap,"setHighRefresh",new Class<?>[]{boolean.class},false);
                        if("true".equals(options.getString("wholeBitmap","false"))) {
                            Field disabled=bitmap.getClass().getDeclaredField("gridUnavailable");
                            disabled.setAccessible(true);
                            disabled.setBoolean(bitmap,true);
                            bitmap.invalidate();
                        }
                        output.putBoolean("directBitmap",bitmap.isHardwareAccelerated() &&
                                bitmap.getLayerType()==android.view.View.LAYER_TYPE_NONE);
                        if("true".equals(options.getString("immersive","false"))) {
                            android.widget.Button focus=(android.widget.Button)get(get(view,"toolbarScroll"),"focus");
                            if(!focus.isShown()||!"全屏".contentEquals(focus.getText())||!focus.performClick())
                                throw new IllegalStateException("Unable to switch synthetic viewer to full screen");
                        }
                        observed[0]=bitmap;
                        draws[0]=()->{
                            long now=SystemClock.elapsedRealtime();
                            if(now<shownAt+2000||now>=shownAt+window||!bitmap.isShown())return;
                            cadence[0]++;
                            if(pending.isEmpty())return;
                            long frameTime=System.nanoTime();
                            if(cadence[1]!=0) {
                                long gap=frameTime-cadence[1];
                                cadence[gap<24000000L?2:gap<42000000L?3:4]++;
                                cadence[5]=Math.max(cadence[5],gap);
                            }
                            cadence[1]=frameTime;
                            drawn[0]++;
                            drawn[1]+=pending.size();
                            drawn[2]=Math.max(drawn[2],pending.size());
                        };
                        bitmap.getViewTreeObserver().addOnDrawListener(draws[0]);
                        if(feedback) {
                            // The split input link may finish binding seconds after the picture.
                            // Stop initiating clicks relative to the same epoch as the test clock.
                            echoStart=shownAt;
                            nextClick=shownAt+2300;
                        }
                    }
                    Object link=get(session,"connection");
                    observedLink[0]=link;
                    boolean input=(boolean)call(link,"isInputChannelReady");
                    output.putBoolean("v4",(boolean)call(link,"isVersion4"));
                    output.putBoolean("side",input);
                    output.putBoolean("spatial",(boolean)call(link,"supportsCompact"));
                    output.putBoolean("enabled",(boolean)get(session,"videoAllowed"));
                    if ("readback".equals(options.getString("macPatch"))) observeMacReadback(session,input);
                    long now=SystemClock.elapsedRealtime();
                    if(now>=tick[0]){
                        tick[0]=now+950;
                        if(get(observed[0],"grid")!=null && !(boolean)get(observed[0],"gridUnavailable")) {
                            Object vp=call(observed[0],"viewport");
                            if((boolean)call(observed[0].getClass(),"tiledScale",
                                    new Class<?>[]{float.class,float.class,float.class},call(vp,"scale"),call(vp,"left"),call(vp,"top")))
                                output.putBoolean("tiledBitmap",true);
                        }
                        if(displays.length()!=0)displays.append(" | ");
                        displays.append((String)call(link,"deliverySummary"));
                    }
                    if(options.containsKey("fallbackSha")) {
                        if(!output.containsKey("fallbackIssued") && now-before-output.getLong("firstMs")>=1200) {
                            output.putBoolean("fallbackIssued",true);
                            call(session,"videoFailure",new Class<?>[]{String.class},"合成解码回退");
                        }
                        if((boolean)get(session,"regionalShowing") && !output.containsKey("windowVisible"))
                            verifyEditor(options.getString("fallbackSha"),false,true);
                    }
                    if((boolean)get(session,"videoShowing")) {
                        if(!state[1]) output.putLong("videoMs",SystemClock.elapsedRealtime()-before);
                        state[1]=true;
                        if(options.containsKey("windowSha") && !output.containsKey("windowVisible"))
                            verifyEditor(options.getString("windowSha"),true,true);
                        String detail=(String)call(get(view,"videoLayer"),"detail");
                        output.putString("detail",detail);
                        if(detail.endsWith(" · 神经网络超分")) output.putBoolean("sawNeural",true);
                        if(detail.contains(" · GPU 空间超分")&&!detail.contains("普通缩放")) output.putBoolean("sawSpatial",true);
                    }
                    if(input&&!only&&(boolean)get(session,"controlsEnabled")) {
                        if(feedback)echo(now,window);
                        else if(switching) testSwitch(session,link,now);
                        else if(!output.containsKey("submitted") || (window>9000 && now-inputAt[0]>=1800)) {
                            inputAt[0]=now;
                            text(link);
                        }
                    }
                } catch(Exception e) {
                    output.putString("probeError",e.getClass().getSimpleName()+" "+e.getMessage());
                    state[2]=true;
                }
            });
            if(state[2])break;
            if(presentations!=null && observedLink[0]!=null) {
                output.putString("stage","samplePresentation");
                presentations.sample(observedLink[0],false);
            }
            if(state[0]&&start<0)start=SystemClock.elapsedRealtime();
            if(start>0 && SystemClock.elapsedRealtime()-start>window){
                if(!feedback)break;
                // Let a final in-flight echo drain without injecting another click.
                // Never count an unfinished echo as an application disconnect.
                final boolean[] waiting={false};
                runOnMainSync(()->waiting[0]=clickAtNs!=0);
                if(!waiting[0]||SystemClock.elapsedRealtime()-start>window+6000)break;
            }
            SystemClock.sleep(feedback?45:130);
        }
        if(presentations!=null && observedLink[0]!=null && !state[2]) {
            output.putString("stage","finishPresentation");
            presentations.finish(observedLink[0],output);
        }
        runOnMainSync(()->{
            if(observed[0]!=null && draws[0]!=null && observed[0].getViewTreeObserver().isAlive())
                observed[0].getViewTreeObserver().removeOnDrawListener(draws[0]);
            output.putLong("bitmapDraws",drawn[0]);
            output.putLong("bitmapFrames",drawn[1]);
            output.putLong("largestBatch",drawn[2]);
            output.putLong("allDraws",cadence[0]);
            output.putLong("fastIntervals",cadence[2]);
            output.putLong("midIntervals",cadence[3]);
            output.putLong("slowIntervals",cadence[4]);
            output.putLong("maxIntervalMs",cadence[5]/1000000L);
        });
        if(feedback)runOnMainSync(()->{
            output.putString("echoUs",echoUs.toString());
            output.putBoolean("echoPending",clickAtNs!=0);
            output.putBoolean("echoFailed",echoFailed);
            output.putLong("echoDrainMs",Math.max(0,SystemClock.elapsedRealtime()-echoStart-window));
        });
        if(options.containsKey("editorSha")||options.containsKey("windowSha")||options.containsKey("macPatch")) {
            if(state[2])throw new IllegalStateException(output.getString("probeError","Interrupted benchmark"));
            output.putString("stage","verifyEditor");
            java.util.concurrent.atomic.AtomicReference<Exception> problem=new java.util.concurrent.atomic.AtomicReference<>();
            runOnMainSync(()->{
                try {
                    if(options.containsKey("macPatch"))checkMacPatch();
                    else verifyEditor(options.getString("editorSha",options.getString("windowSha")),state[1],false);
                }
                catch(Exception failure){problem.set(failure);}
            });
            if(problem.get()!=null)throw problem.get();
        }
        if("true".equals(options.getString("compareEditor","false"))) {
            output.putString("stage","compareEditor");
            compareEditor();
        }
        output.putString("meter",displays.toString());
        output.putBoolean("shown",state[0]);
        output.putBoolean("sawVideo",state[1]);
        output.putBoolean("endedEarly",state[2]);
    }
}
