import com.limelight.control.OfficePacketReader;
import java.io.EOFException;
import java.io.InputStream;
import java.io.IOException;
import java.net.SocketTimeoutException;
import java.nio.ByteBuffer;
import java.util.Arrays;

/** Deterministic synthetic reads: never sleeps or connects to a socket. */
public final class OfficePacketReaderTest {
    private static final class Clock implements OfficePacketReader.Clock {
        long millis;
        public long nanoTime() { return millis * 1000000L; }
    }
    private static final class Chunks extends InputStream implements OfficePacketReader.TimeoutSetter {
        final Clock clock;
        final byte[] bytes;
        final long[] delays;
        final int chunk;
        int at, reads, timeout, maxTimeout;
        Chunks(Clock clock, byte[] bytes, int chunk, long... delays) {
            this.clock=clock;this.bytes=bytes;this.chunk=chunk;this.delays=delays;
        }
        public void setTimeoutMillis(int value) { timeout=value;maxTimeout=Math.max(maxTimeout,value); }
        public int read() throws IOException { byte[] one=new byte[1];return read(one,0,1)<0?-1:one[0]&255; }
        public int read(byte[] target,int offset,int length) throws IOException {
            long delay=delays.length==0?0:delays[Math.min(reads,delays.length-1)];reads++;
            if(delay>=timeout) { clock.millis+=timeout;throw new SocketTimeoutException("synthetic timeout"); }
            clock.millis+=delay;
            if(at==bytes.length)return -1;
            int count=Math.min(Math.min(chunk,length),bytes.length-at);
            System.arraycopy(bytes,at,target,offset,count);at+=count;return count;
        }
    }
    private static byte[] packet(char type,int count) {
        byte[] result=new byte[count+5];ByteBuffer.wrap(result).putInt(count+1).put((byte)type);return result;
    }
    private static OfficePacketReader reader(Chunks stream) { return new OfficePacketReader(stream,stream,stream.clock); }
    private interface Operation { void run() throws Exception; }
    private static void rejects(Class<? extends Exception> type,Operation operation) throws Exception {
        try { operation.run(); } catch(Exception expected) {
            if(type.isInstance(expected))return;
            throw new AssertionError("Expected "+type.getSimpleName()+", got "+expected.getClass().getSimpleName(),expected);
        }
        throw new AssertionError("Expected "+type.getSimpleName());
    }
    /** Optional direct-JVM connection checks; the default reader suite has no Android dependency. */
    private static void connectionPolicy() throws Exception {
        Class<?> connection=Class.forName("com.limelight.control.OfficeConnection");
        java.lang.reflect.Method retry=connection.getDeclaredMethod("shouldRetryLegacy",boolean.class,String.class,int.class,String.class);
        retry.setAccessible(true);
        if(!Boolean.TRUE.equals(retry.invoke(null,true,"auth",-1,"Invalid office request")))throw new AssertionError("Legacy capability rejection must permit one fallback");
        Object[][] rejected={
            {false,"auth",-1,"Invalid office request"},
            {true,"frame",-1,"Invalid office request"},
            {true,"connect",-1,"Invalid office request"},
            {true,"tls",-1,"Invalid office request"},
            {true,"auth",-2,"Invalid office request"},
            {true,"auth",-1,"Invalid office request "},
            {true,"auth",-1,"Certificate mismatch"},
            {true,"auth",-1,null}
        };
        for(Object[] values:rejected)if(Boolean.TRUE.equals(retry.invoke(null,values)))throw new AssertionError("Unrelated failure must never weaken negotiation");
        java.lang.reflect.Method auth=connection.getDeclaredMethod("authForCodec",String.class,boolean.class);
        auth.setAccessible(true);
        String legacy="{\"type\":\"auth\",\"cert\":\"abc\",\"signature\":\"def\"}";
        if(!legacy.equals(auth.invoke(null,legacy,false)))throw new AssertionError("Legacy auth must be byte-for-byte unchanged");
        String adaptive=(String)auth.invoke(null,legacy,true);
        if(!adaptive.equals(legacy.substring(0,legacy.length()-1)+",\"codec\":\"adaptive-v1\"}"))throw new AssertionError("Adaptive auth must retain identity and add scalar codec");
        version2Policy(connection,legacy);
        clientQueuePolicy(connection);
        version3Policy(connection,legacy);
        splitPolicy(connection,legacy);
        System.out.println("OfficePacketReaderTest connection policy passed: exact bounded retry and legacy/adaptive auth preservation");
    }
    private static void splitPolicy(Class<?> connection,String legacy) throws Exception {
        var retry=connection.getDeclaredMethod("shouldRetryVersion",int.class,String.class,int.class,String.class);retry.setAccessible(true);
        if(!Boolean.TRUE.equals(retry.invoke(null,4,"auth",-1,"Invalid office request")))
            throw new AssertionError("Only an old host's exact v4 refusal may retry v3");
        for(Object[] args:new Object[][]{{4,"input",-1,"Invalid office request"},{4,"auth",-2,"Invalid office request"},
                {4,"auth",-1,"Invalid office request "},{4,"frame",-1,"Invalid office request"},{5,"auth",-1,"Invalid office request"}})
            if(Boolean.TRUE.equals(retry.invoke(null,args)))throw new AssertionError("Unexpected split-channel downgrade");
        var auth=connection.getDeclaredMethod("authForVersion",String.class,int.class);auth.setAccessible(true);
        if(!auth.invoke(null,legacy,4).equals(legacy.substring(0,legacy.length()-1)+",\"codec\":\"adaptive-v4\"}"))
            throw new AssertionError("V4 must preserve the main identity challenge");
        var ready=connection.getDeclaredMethod("validateReady",java.util.Map.class,int.class);ready.setAccessible(true);
        var parse=Class.forName("com.limelight.control.OfficeAuth").getDeclaredMethod("parseMessage",byte[].class);
        String json="{\"type\":\"ready\",\"width\":800,\"height\":400,\"fps_limit\":60,\"tile\":64,\"codec\":\"adaptive-v4\"}";
        ready.invoke(null,parse.invoke(null,(Object)json.getBytes(java.nio.charset.StandardCharsets.UTF_8)),4);
        for(String bad:new String[]{json.replace("v4","v3"),json.replace("adaptive-v4","png-tiles"),json.replace("}",",\"input\":true}")}) {
            try {ready.invoke(null,parse.invoke(null,(Object)bad.getBytes(java.nio.charset.StandardCharsets.UTF_8)),4);throw new AssertionError("Ambiguous v4 ready accepted");}
            catch(java.lang.reflect.InvocationTargetException expected) {if(!(expected.getCause() instanceof IOException))throw expected;}
        }
    }
    private static void version3Policy(Class<?> connection,String legacy) throws Exception {
        var auth=connection.getDeclaredMethod("authForVersion",String.class,int.class);auth.setAccessible(true);
        if(!auth.invoke(null,legacy,3).equals(legacy.substring(0,legacy.length()-1)+",\"codec\":\"adaptive-v3\"}"))throw new AssertionError("V3 auth missing");
        Class<?> context=Class.forName("android.content.Context"),listenerType=Class.forName("com.limelight.control.OfficeConnection$Listener");
        Object listener=java.lang.reflect.Proxy.newProxyInstance(listenerType.getClassLoader(),new Class<?>[]{listenerType},(proxy,method,args)->null);
        Object client=connection.getConstructor(context,String.class,java.security.cert.X509Certificate.class,listenerType).newInstance(context.getConstructor().newInstance(),"fake.invalid",new FakeCertificate(),listener);
        var queueField=connection.getDeclaredField("inputs");queueField.setAccessible(true);
        @SuppressWarnings("unchecked") var queue=(java.util.Queue<byte[]>)queueField.get(client);
        var config=connection.getDeclaredMethod("configForVersion",int.class);config.setAccessible(true);
        for(int version:new int[]{2,3}) {
            String first=(String)config.invoke(client,version);
            if(!first.contains("\"display\":true")||!first.contains("\"adapt\":false")||first.contains("video_scale"))
                throw new AssertionError("Initial config must preserve the current PC desktop and full-size stream");
        }
        connection.getMethod("setControllerOnly",boolean.class).invoke(client,true);
        connection.getMethod("configurePolicy",String.class,int.class).invoke(client,"office",512);
        connection.getMethod("configureDesktop",int.class,int.class,boolean.class,boolean.class,boolean.class).invoke(client,1080,1920,true,true,true);
        String v3=(String)config.invoke(client,3);
        if(!v3.contains("\"role\":\"controller\"")||!v3.contains("\"display\":false")||!v3.contains("\"adapt\":false")||!v3.contains("\"rate_kbps\":512"))throw new AssertionError("Controller must never request a display or mode lease");
        if(((String)config.invoke(client,2)).contains("strategy"))throw new AssertionError("V2 config shape changed");
        var scale=connection.getMethod("configurePolicy",String.class,int.class,boolean.class);
        scale.invoke(client,"auto",1024,true);
        var negotiated=connection.getDeclaredField("spatial");negotiated.setAccessible(true);
        negotiated.set(client,true);
        if(config.invoke(client,3).toString().contains("video_scale"))throw new AssertionError("controller scaling");
        connection.getMethod("setControllerOnly",boolean.class).invoke(client,false);
        if(!config.invoke(client,3).toString().contains("\"video_scale\":\"compact\"") ||
                config.invoke(client,2).toString().contains("video_scale"))throw new AssertionError("compact negotiation");
        connection.getMethod("configureDesktop",int.class,int.class,boolean.class,boolean.class,boolean.class).invoke(client,1920,1080,true,false,true);
        String compactCurrent=config.invoke(client,3).toString();
        if(!compactCurrent.contains("\"video_scale\":\"compact\"") || !compactCurrent.contains("\"adapt\":false"))
            throw new AssertionError("Compact video must not switch the actual desktop mode");
        negotiated.set(client,false);
        if(config.invoke(client,3).toString().contains("video_scale"))throw new AssertionError("old host config");
        connection.getMethod("setControllerOnly",boolean.class).invoke(client,true);
        scale.invoke(client,"office",512,false);
        for(String field:new String[]{"version2","version3","authenticatedVersion2","inputReady"}) {var f=connection.getDeclaredField(field);f.setAccessible(true);f.set(client,true);}
        connection.getMethod("sendMouseAbsolute",int.class,int.class).invoke(client,123,456);queue.clear();
        connection.getMethod("sendMouseButtonDown",byte.class).invoke(client,(byte)1);
        connection.getMethod("sendMouseHighResScroll",short.class).invoke(client,(short)120);
        String button=new String(queue.remove(),java.nio.charset.StandardCharsets.UTF_8),wheel=new String(queue.remove(),java.nio.charset.StandardCharsets.UTF_8);
        if(!button.equals("{\"type\":\"pointer_button\",\"x\":123,\"y\":456,\"button\":1,\"down\":true}")||!wheel.equals("{\"type\":\"pointer_wheel\",\"x\":123,\"y\":456,\"vertical\":120,\"horizontal\":0}"))throw new AssertionError("V3 pointer actions must atomically carry position");
        var currentButton=connection.getMethod("sendMouseButtonAtCursor",byte.class,boolean.class);
        for(boolean down:new boolean[]{true,false}) {
            currentButton.invoke(client,(byte)3,down);
            String packet=new String(queue.remove(),java.nio.charset.StandardCharsets.UTF_8);
            if(!packet.equals("{\"type\":\"button\",\"button\":3,\"down\":"+down+"}")||!queue.isEmpty())
                throw new AssertionError("Sensor click must not overwrite the screen position with cached coordinates");
        }
        for(int i=0;i<1000;i++)connection.getMethod("sendMouseAbsolute",int.class,int.class).invoke(client,i,i);
        if(queue.size()!=1||!new String(queue.remove(),java.nio.charset.StandardCharsets.UTF_8).contains("\"x\":999"))throw new AssertionError("Unsent movement must coalesce to newest physical point");
        connection.getMethod("sendMouseAbsoluteTarget",int.class,int.class).invoke(client,720,450);
        connection.getMethod("sendMouseAbsoluteTarget",int.class,int.class).invoke(client,0,0);
        if(queue.size()!=2)throw new AssertionError("Calibration markers must not coalesce");
        String marker=new String(queue.remove(),java.nio.charset.StandardCharsets.UTF_8);
        if(!marker.equals("{\"type\":\"pointer_wheel\",\"x\":720,\"y\":450,\"vertical\":0,\"horizontal\":0}"))throw new AssertionError("Target must use reliable physical position with no scrolling");
        queue.clear();
        var started=connection.getDeclaredField("started");started.setAccessible(true);((java.util.concurrent.atomic.AtomicBoolean)started.get(client)).set(true);
        try {connection.getMethod("setControllerOnly",boolean.class).invoke(client,false);throw new AssertionError("Role changed after start");}
        catch(java.lang.reflect.InvocationTargetException expected) {if(!(expected.getCause() instanceof IllegalStateException))throw expected;}
        System.out.println("OfficePacketReaderTest V3 passed: role isolation, policy and atomic pointer actions");
    }
    public static java.security.cert.X509Certificate fixtureCertificate(){return new FakeCertificate();}
    @SuppressWarnings("deprecation")
    private static final class FakeCertificate extends java.security.cert.X509Certificate {
        public void checkValidity() { } public void checkValidity(java.util.Date date) { }
        public int getVersion() {return 3;} public java.math.BigInteger getSerialNumber() {return java.math.BigInteger.ONE;}
        public java.security.Principal getIssuerDN() {return ()->"fake";} public java.security.Principal getSubjectDN() {return ()->"fake";}
        public java.util.Date getNotBefore() {return new java.util.Date(0);} public java.util.Date getNotAfter() {return new java.util.Date(0);}
        public byte[] getTBSCertificate() {return new byte[0];} public byte[] getSignature() {return new byte[0];}
        public String getSigAlgName() {return "fake";} public String getSigAlgOID() {return "0.0";} public byte[] getSigAlgParams() {return null;}
        public boolean[] getIssuerUniqueID() {return null;} public boolean[] getSubjectUniqueID() {return null;} public boolean[] getKeyUsage() {return null;}
        public int getBasicConstraints() {return -1;} public byte[] getEncoded() {return new byte[]{1,2,3};}
        public void verify(java.security.PublicKey key) {throw new AssertionError("No real identity operation allowed");}
        public void verify(java.security.PublicKey key,String provider) {throw new AssertionError("No real identity operation allowed");}
        public String toString() {return "inert certificate";} public java.security.PublicKey getPublicKey() {return null;}
        public boolean hasUnsupportedCriticalExtension() {return false;} public java.util.Set<String> getCriticalExtensionOIDs() {return null;}
        public java.util.Set<String> getNonCriticalExtensionOIDs() {return null;} public byte[] getExtensionValue(String oid) {return null;}
    }
    private static void clientQueuePolicy(Class<?> connection) throws Exception {
        Class<?> context=Class.forName("android.content.Context"),listenerType=Class.forName("com.limelight.control.OfficeConnection$Listener");
        Object listener=java.lang.reflect.Proxy.newProxyInstance(listenerType.getClassLoader(),new Class<?>[]{listenerType},(proxy,method,args)->null);
        Object client=connection.getConstructor(context,String.class,java.security.cert.X509Certificate.class,listenerType)
                .newInstance(context.getConstructor().newInstance(),"fake.invalid",new FakeCertificate(),listener);
        var queueField=connection.getDeclaredField("inputs");queueField.setAccessible(true);
        @SuppressWarnings("unchecked") var queue=(java.util.Queue<byte[]>)queueField.get(client);
        var config=connection.getMethod("configureDesktop",int.class,int.class,boolean.class,boolean.class,boolean.class);
        var absolute=connection.getMethod("sendMouseAbsolute",int.class,int.class);
        var videoError=connection.getMethod("reportVideoError");
        config.invoke(client,1080,1920,false,false,false);absolute.invoke(client,1,2);videoError.invoke(client);
        if(!queue.isEmpty())throw new AssertionError("Before authentication no new messages are queued");
        var v2=connection.getDeclaredField("version2");v2.setAccessible(true);v2.set(client,true);
        var authenticated=connection.getDeclaredField("authenticatedVersion2");authenticated.setAccessible(true);authenticated.set(client,true);
        config.invoke(client,1080,1920,false,false,false);config.invoke(client,1080,1920,false,false,false);
        if(queue.size()!=1)throw new AssertionError("Authenticated config bypasses input readiness and deduplicates");
        String queued=new String(queue.remove(),java.nio.charset.StandardCharsets.UTF_8);
        if(!queued.contains("\"display\":false"))throw new AssertionError("Latest stored config retained");
        absolute.invoke(client,4095,0);if(!queue.isEmpty())throw new AssertionError("Absolute movement requires input readiness");
        videoError.invoke(client);if(!new String(queue.remove(),java.nio.charset.StandardCharsets.UTF_8).equals("{\"type\":\"video_error\"}"))throw new AssertionError("Video failure bypasses rendering readiness");
        var parse=Class.forName("com.limelight.control.OfficeAuth").getDeclaredMethod("parseMessage",byte[].class);parse.setAccessible(true);
        var state=connection.getDeclaredMethod("acceptState",java.util.Map.class);state.setAccessible(true);
        String text="{\"type\":\"state\",\"width\":1080,\"height\":1920,\"display\":false,\"adapted\":false,\"reason\":\"disabled\"}";
        state.invoke(client,parse.invoke(null,(Object)text.getBytes(java.nio.charset.StandardCharsets.UTF_8)));
        absolute.invoke(client,4095,0);if(!new String(queue.remove(),java.nio.charset.StandardCharsets.UTF_8).equals("{\"type\":\"move_abs\",\"x\":4095,\"y\":0}"))throw new AssertionError("Pure control accepts strict absolute input");
        var position=connection.getDeclaredMethod("positionForAction",int.class,int.class);position.setAccessible(true);
        position.invoke(client,53,71);
        connection.getMethod("sendMouseButtonDown",byte.class).invoke(client,(byte)1);
        if(!new String(queue.remove(),java.nio.charset.StandardCharsets.UTF_8).equals("{\"type\":\"move_abs\",\"x\":53,\"y\":71}") ||
                !new String(queue.remove(),java.nio.charset.StandardCharsets.UTF_8).equals("{\"type\":\"button\",\"button\":1,\"down\":true}"))
            throw new AssertionError("v2 must position the cursor before the non-atomic button");
        connection.getMethod("sendMouseButtonUp",byte.class).invoke(client,(byte)1);queue.remove();
        state.invoke(client,parse.invoke(null,(Object)text.replace("\"display\":false","\"display\":true").getBytes(java.nio.charset.StandardCharsets.UTF_8)));
        absolute.invoke(client,1,2);if(!queue.isEmpty())throw new AssertionError("Display state waits for media before input");
        var video=connection.getDeclaredMethod("acceptVideo",byte[].class);video.setAccessible(true);
        byte[] payload=java.nio.ByteBuffer.allocate(25).put((byte)'H').put((byte)1).put((byte)2).putInt(1).putShort((short)800).putShort((short)600)
                .putShort((short)0).putShort((short)0).put((byte)0).putInt(5).put(new byte[]{0,0,1,0x41,1}).array();
        video.invoke(client,(Object)payload);absolute.invoke(client,1,2);
        if(queue.size()!=1)throw new AssertionError("Delivered H frame enables input after display state");queue.clear();
        v2.set(client,false);authenticated.set(client,false);
        try {video.invoke(client,(Object)payload);throw new AssertionError("H accepted without V2 negotiation");}
        catch(java.lang.reflect.InvocationTargetException expected) {if(!(expected.getCause() instanceof IOException)||!"video_not_negotiated".equals(expected.getCause().getMessage()))throw expected;}
        config.invoke(client,800,600,true,true,true);videoError.invoke(client);absolute.invoke(client,1,2);
        if(!queue.isEmpty())throw new AssertionError("V1 fallback disables all new wire messages");
        System.out.println("OfficePacketReaderTest V2 client passed: stored config, dedup, render/control gating and disabled fallback features");
    }
    private static void version2Policy(Class<?> connection,String legacy) throws Exception {
        var auth=connection.getDeclaredMethod("authForVersion",String.class,int.class);auth.setAccessible(true);
        if(!auth.invoke(null,legacy,2).equals(legacy.substring(0,legacy.length()-1)+",\"codec\":\"adaptive-v2\"}"))throw new AssertionError("V2 auth retains signed identity");
        if(!auth.invoke(null,legacy,0).equals(legacy))throw new AssertionError("Final attempt is exact legacy auth");
        var retry=connection.getDeclaredMethod("shouldRetryVersion",int.class,String.class,int.class,String.class);retry.setAccessible(true);
        for(int version:new int[]{1,2})if(!Boolean.TRUE.equals(retry.invoke(null,version,"auth",-1,"Invalid office request")))throw new AssertionError("Only versioned auth rejection retries");
        if(Boolean.TRUE.equals(retry.invoke(null,0,"auth",-1,"Invalid office request"))||Boolean.TRUE.equals(retry.invoke(null,2,"frame",-1,"Invalid office request")))throw new AssertionError("Retries stop at legacy and before media");
        var config=connection.getDeclaredMethod("desktopConfig",int.class,int.class,boolean.class,boolean.class,boolean.class);config.setAccessible(true);
        String json=(String)config.invoke(null,1080,1920,false,false,false);
        if(!json.equals("{\"type\":\"config\",\"width\":1080,\"height\":1920,\"display\":false,\"adapt\":false,\"video\":false}"))throw new AssertionError("Config has exact typed fields");
        for(int[] size:new int[][]{{0,1080},{1080,4097},{4096,4096}}) {
            try {config.invoke(null,size[0],size[1],true,true,true);throw new AssertionError("Invalid desktop config accepted");}
            catch(java.lang.reflect.InvocationTargetException expected) {if(!(expected.getCause() instanceof IllegalArgumentException))throw expected;}
        }
        var parse=Class.forName("com.limelight.control.OfficeAuth").getDeclaredMethod("parseMessage",byte[].class);parse.setAccessible(true);
        var state=connection.getDeclaredMethod("validateState",java.util.Map.class);state.setAccessible(true);
        String valid="{\"type\":\"state\",\"width\":1080,\"height\":1920,\"display\":false,\"adapted\":false,\"reason\":\"disabled\"}";
        state.invoke(null,parse.invoke(null,(Object)valid.getBytes(java.nio.charset.StandardCharsets.UTF_8)));
        for(String invalid:new String[]{valid.replace("disabled","peer secret"),valid.replace("\"display\":false","\"display\":0"),valid.replace("1080","4097"),valid.replace("1920","0"),valid.replace("false,\"reason\"","1,\"reason\""),valid.replace("}",",\"extra\":1}")}) {
            Object object=parse.invoke(null,(Object)invalid.getBytes(java.nio.charset.StandardCharsets.UTF_8));
            try {state.invoke(null,object);throw new AssertionError("Invalid state accepted: "+invalid);}
            catch(java.lang.reflect.InvocationTargetException expected) {if(!(expected.getCause() instanceof IOException))throw expected;}
        }
        var ready=connection.getDeclaredMethod("validateReady",java.util.Map.class,int.class);ready.setAccessible(true);
        String readyJson="{\"type\":\"ready\",\"width\":1080,\"height\":1920,\"fps_limit\":60,\"tile\":64,\"codec\":\"adaptive-v2\"}";
        Object readyObject=parse.invoke(null,(Object)readyJson.getBytes(java.nio.charset.StandardCharsets.UTF_8));ready.invoke(null,readyObject,2);
        for(int version:new int[]{0,1}) {
            try {ready.invoke(null,readyObject,version);throw new AssertionError("V2 cannot be accepted without negotiation");}
            catch(java.lang.reflect.InvocationTargetException expected) {if(!(expected.getCause() instanceof IOException))throw expected;}
        }
    }
    private static void writerHeartbeat() throws Exception {
        Class<?> connection=Class.forName("com.limelight.control.OfficeConnection");
        Class<?> queueType=Class.forName("com.limelight.control.OfficeInputQueue");
        java.lang.reflect.Method next=connection.getDeclaredMethod("nextInputMessage",queueType);
        next.setAccessible(true);
        Object idle=queueType.getConstructor(int.class).newInstance(128);
        long idleStarted=System.nanoTime();
        byte[] heartbeat=(byte[])next.invoke(null,idle);
        if(System.nanoTime()-idleStarted<java.util.concurrent.TimeUnit.MILLISECONDS.toNanos(900))throw new AssertionError("Idle writer must wait before sending independent heartbeat");
        if(!"{\"type\":\"pong\"}".equals(new String(heartbeat,java.nio.charset.StandardCharsets.UTF_8)))throw new AssertionError("Idle heartbeat must be strict pong only");
        @SuppressWarnings("unchecked") java.util.Queue<byte[]> messages=(java.util.Queue<byte[]>)queueType.getConstructor(int.class).newInstance(128);
        byte[] input="{\"type\":\"move\",\"dx\":1,\"dy\":0}".getBytes(java.nio.charset.StandardCharsets.UTF_8);
        messages.add(input);
        if(next.invoke(null,messages)!=input||!messages.isEmpty())throw new AssertionError("Queued input must be sent unchanged instead of heartbeat");
        Thread.currentThread().interrupt();
        try {
            next.invoke(null,messages);
            throw new AssertionError("Interrupting close must cancel idle poll promptly");
        } catch(java.lang.reflect.InvocationTargetException expected) {
            if(!(expected.getCause() instanceof InterruptedException))throw expected;
        } finally {Thread.interrupted();}
        System.out.println("OfficePacketReaderTest heartbeat passed: independent idle pong, normal input, interruptible cancellation");
    }
    public static void main(String[] args) throws Exception {
        if(args.length==1&&"--channels".equals(args[0])) {
            Class.forName("com.limelight.control.OfficeChannelsTest")
                    .getMethod("verify",java.security.cert.X509Certificate.class).invoke(null,new FakeCertificate());
            return;
        }
        if(args.length==1&&"--connection-policy".equals(args[0])) {connectionPolicy();return;}
        if(args.length==1&&"--writer-heartbeat".equals(args[0])) {writerHeartbeat();return;}
        Clock clock=new Clock();Chunks stream=new Chunks(clock,packet('F',20),2,1000);
        byte[] read=reader(stream).readPacket(20000);
        if(read.length!=21 || read[0]!='F' || clock.millis<=5000)throw new AssertionError("Progressive packet must survive >5s total");

        Clock pauseClock=new Clock();Chunks pause=new Chunks(pauseClock,packet('F',8),2,0,7000,1000);
        if(reader(pause).readPacket(20000).length!=9||pauseClock.millis<=5000)throw new AssertionError("A resumed seven-second media pause must survive");

        Clock gapClock=new Clock();Chunks gap=new Chunks(gapClock,packet('F',20),1,0,19999,20000);
        rejects(SocketTimeoutException.class,() -> reader(gap).readPacket(20000));
        if(gapClock.millis!=39999)throw new AssertionError("No progress must stop at twenty seconds");

        Clock totalClock=new Clock();Chunks total=new Chunks(totalClock,packet('F',100),1,19000);
        rejects(SocketTimeoutException.class,() -> reader(total).readPacket(20000));
        if(totalClock.millis!=120000)throw new AssertionError("Trickle must stop at 120s total");

        Clock firstClock=new Clock();Chunks first=new Chunks(firstClock,packet('V',1),10,18000,0);
        if(reader(first).readPacket(20000)[0]!='V' || first.maxTimeout!=20000)throw new AssertionError("Media first-byte idle allowance");
        Clock idleClock=new Clock();Chunks idle=new Chunks(idleClock,packet('J',2),100,20000);
        rejects(SocketTimeoutException.class,() -> reader(idle).readPacket(20000));
        if(idleClock.millis!=20000)throw new AssertionError("Idle read must stop at twenty seconds");

        Clock authClock=new Clock();Chunks auth=new Chunks(authClock,packet('J',20),1,1000);
        rejects(SocketTimeoutException.class,() -> reader(auth).readAuthPacket(5000));
        if(authClock.millis!=5000)throw new AssertionError("Auth budget must not slide");

        for(int count:new int[]{0,1,4,5,7}) {
            Clock eofClock=new Clock();Chunks eof=new Chunks(eofClock,Arrays.copyOf(packet('F',5),count),2);
            rejects(EOFException.class,() -> reader(eof).readPacket(20000));
        }
        for(long length:new long[]{0,1048578L,4294967295L}) {
            byte[] header=ByteBuffer.allocate(4).putInt((int)length).array();
            Chunks invalid=new Chunks(new Clock(),header,4);
            rejects(OfficePacketReader.ProtocolException.class,() -> reader(invalid).readPacket(20000));
            if(invalid.at!=4)throw new AssertionError("Length must be checked before payload read");
        }
        Chunks unknown=new Chunks(new Clock(),packet('X',100),100);
        rejects(OfficePacketReader.ProtocolException.class,() -> reader(unknown).readPacket(20000));
        if(unknown.at!=5)throw new AssertionError("Type must be checked before payload read");
        Chunks largeJson=new Chunks(new Clock(),packet('J',32769),32769);
        rejects(OfficePacketReader.ProtocolException.class,() -> reader(largeJson).readPacket(20000));
        if(largeJson.at!=5)throw new AssertionError("JSON size must be checked before allocation");
        for(char type:new char[]{'F','V','H'}) {
            Chunks duringAuth=new Chunks(new Clock(),packet(type,1048576),8192);
            rejects(OfficePacketReader.ProtocolException.class,() -> reader(duringAuth).readAuthPacket(5000));
            if(duringAuth.at!=5)throw new AssertionError("Handshake and input-only reads must reject media before allocation");
            Chunks max=new Chunks(new Clock(),packet(type,1048576),8192);
            if(reader(max).readPacket(20000).length!=1048577)throw new AssertionError("One MiB visual limit");
        }
        System.out.println("OfficePacketReaderTest passed: progress, idle/first-frame/auth/total deadlines, EOF and bounded protocol");
    }
}
