package com.limelight.control;

import com.limelight.binding.PlatformBinding;
import com.limelight.nvstream.http.LimelightCryptoProvider;
import java.io.Closeable;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.PrivateKey;
import java.security.Signature;
import java.security.cert.X509Certificate;
import java.util.ArrayDeque;
import java.util.Arrays;
import java.util.Base64;
import java.util.Map;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

/** Real connection threads and protocol over bounded, synthetic byte streams. No DNS, sockets or device identity. */
public final class OfficeChannelsTest {
    private static void check(boolean value,String failure) {
        if(!value)throw new AssertionError(failure);
    }
    private static void await(CountDownLatch event,String failure) throws InterruptedException {
        check(event.await(3,TimeUnit.SECONDS),failure);
    }
    private static String nonce(int n) {
        return Base64.getUrlEncoder().withoutPadding().encodeToString(ByteBuffer.allocate(32).putInt(n).array());
    }
    private static final class Wire extends InputStream implements Closeable {
        final BlockingQueue<byte[]> incoming=new LinkedBlockingQueue<>(32);
        final BlockingQueue<Map<String,Object>> sent=new LinkedBlockingQueue<>(64);
        final CountDownLatch closed=new CountDownLatch(1),blocked=new CountDownLatch(1),unblock=new CountDownLatch(1);
        final String challenge;
        volatile boolean blockAck,blockRelease;
        boolean supportsPcSplit,pcOffered;
        String selected;
        String[] offered;
        private ByteBuffer bytes=ByteBuffer.allocate(0);
        Wire(String host,int id) {
            challenge=nonce(id);
            json("{\"type\":\"hello\",\"host\":\""+host+"\",\"nonce\":\""+challenge+"\"}");
        }
        Wire splitCapable() {supportsPcSplit=true;return this;}
        Wire select(String protocol) {selected=protocol;return this;}
        void packet(char tag,byte[] data) {
            incoming.add(ByteBuffer.allocate(data.length+5).putInt(data.length+1).put((byte)tag).put(data).array());
        }
        void json(String message) {packet('J',message.getBytes(StandardCharsets.UTF_8));}
        void ready(int version) {
            ready(version,"");
        }
        void ready(int version,String extra) {
            json("{\"type\":\"ready\",\"width\":800,\"height\":400,\"fps_limit\":60,\"tile\":64,\"codec\":\"adaptive-v"+version+"\""+extra+"}");
        }
        void state(boolean display) {
            state(display,800,400);
        }
        void state(boolean display,int width,int height) {
            json("{\"type\":\"state\",\"width\":"+width+",\"height\":"+height+",\"adapted\":false,\"display\":"+display+",\"reason\":\"disabled\"}");
        }
        void frame(int number) {
            frame(number,800,400,number==1);
        }
        void frame(int number,int width,int height,boolean reset) {
            packet('F',ByteBuffer.allocate(19).put((byte)1).put((byte)(reset?3:2)).putInt(number)
                    .putShort((short)width).putShort((short)height).putShort((short)0).putShort((short)0)
                    .put((byte)1).putInt(0).array());
        }
        void paused(boolean value) {json("{\"type\":\"display_paused\",\"paused\":"+value+"}");}
        void ping() throws InterruptedException {json("{\"type\":\"ping\"}");take("pong");}
        void expectPause(boolean value) throws InterruptedException {
            check(take("display_pause").equals(Map.of("type","display_pause","paused",value)),"Pause changed shape");
        }
        private static byte[] image(String type,int w,int h) throws IOException { return image(type,w,h,0); }
        private static byte[] image(String type,int w,int h,int rgb) throws IOException {
            java.awt.image.BufferedImage image=new java.awt.image.BufferedImage(w,h,java.awt.image.BufferedImage.TYPE_INT_RGB);
            if(rgb!=0)for(int y=0;y<h;y++)for(int x=0;x<w;x++)image.setRGB(x,y,rgb);
            java.io.ByteArrayOutputStream out=new java.io.ByteArrayOutputStream();
            javax.imageio.ImageIO.write(image,type,out);
            return out.toByteArray();
        }
        void visual(int number) throws IOException { visual(number,false); }
        void visual(int number,boolean restored) throws IOException {
            surface(number,32,16,restored?0x2878a0:0);
        }
        void surface(int number,int width,int height,int color) throws IOException {
            byte[] jpeg=image("JPEG",width,height,color);
            packet('V',ByteBuffer.allocate(19+jpeg.length).put((byte)1).put((byte)3).putInt(number)
                    .putShort((short)width).putShort((short)height).putInt(0).put((byte)0).putInt(jpeg.length).put(jpeg).array());
        }
        void keyframe(int number) {
            // Synthetic baseline 32x16 progressive SPS, PPS and IDR envelope.
            byte[] au=java.util.HexFormat.of().parseHex("000000016742c01eda2ff400000168010000016501");
            packet('H',ByteBuffer.allocate(19+au.length).put((byte)1).put((byte)3).putInt(number)
                    .putShort((short)32).putShort((short)16).putInt(0).put((byte)0).putInt(au.length).put(au).array());
        }
        void tile(int number,int flags,int x,boolean cached) throws IOException {
            byte[] png=cached?new byte[0]:image("PNG",16,16);
            packet('F',ByteBuffer.allocate(35+png.length).put((byte)1).put((byte)flags).putInt(number)
                    .putShort((short)32).putShort((short)16).putInt(0).put((byte)0).putInt(1)
                    .putShort((short)x).putShort((short)0).putShort((short)16).putShort((short)16)
                    .putInt(1).putInt(png.length).put(png).array());
        }
        @Override public int read() {throw new AssertionError("Unexpected single-byte read");}
        @Override public int read(byte[] data,int offset,int length) throws IOException {
            try {
                if(!bytes.hasRemaining()) {
                    byte[] next=incoming.poll(5,TimeUnit.SECONDS);
                    if(next==null || next.length==0)return -1;
                    bytes=ByteBuffer.wrap(next);
                }
                int count=Math.min(length,bytes.remaining());bytes.get(data,offset,count);return count;
            } catch(InterruptedException e) {throw new IOException(e);}
        }
        @Override public void close() {
            incoming.offer(new byte[0]);unblock.countDown();closed.countDown();
        }
        final OutputStream output=new OutputStream(){
            @Override public void write(int b){throw new AssertionError("Unexpected single-byte write");}
            @Override public void write(byte[] data) throws IOException {
                ByteBuffer header=ByteBuffer.wrap(data);
                check(header.getInt()==data.length-4&&header.get()=='J',"Only framed JSON may be sent");
                Map<String,Object> value=OfficeAuth.parseMessage(Arrays.copyOfRange(data,5,data.length));
                if(blockAck&&"ack".equals(value.get("type"))||blockRelease&&Boolean.FALSE.equals(value.get("down"))) {
                    blocked.countDown();
                    try {await(unblock,"Blocked feedback write was never cancelled");}
                    catch(InterruptedException e){throw new IOException(e);}
                }
                sent.add(value);
            }
        };
        Map<String,Object> take(String type) throws InterruptedException {
            for(int i=0;i<5;i++) {
                Map<String,Object> value=sent.poll(2,TimeUnit.SECONDS);
                check(value!=null,"Missing "+type);
                if("pong".equals(value.get("type"))&&!"pong".equals(type))continue;
                check(type.equals(value.get("type")),"Expected "+type+", got "+value.get("type"));
                return value;
            }
            throw new AssertionError("Only heartbeats while waiting for "+type);
        }
        void eof(){incoming.add(new byte[0]);}
    }
    private static final class Session implements OfficeConnection.Listener,AutoCloseable {
        final CountDownLatch bound=new CountDownLatch(1),ready=new CountDownLatch(1),state=new CountDownLatch(1),
                rendering=new CountDownLatch(1),resume=new CountDownLatch(1),closed=new CountDownLatch(1),resized=new CountDownLatch(1);
        final AtomicInteger opened=new AtomicInteger(),errors=new AtomicInteger(),closes=new AtomicInteger();
        final BlockingQueue<String> displayEvents=new LinkedBlockingQueue<>();
        volatile boolean manualPresentation;
        volatile boolean sampleSurface;
        volatile int width,height,color;
        final OfficeConnection connection;
        volatile int error;
        volatile String errorStage,errorDetail;
        volatile String deviceKind;
        volatile int hintCount;
        boolean decoder;
        public boolean canDecodePcVideo(){return decoder;}
        boolean failHint;
        Session(X509Certificate pin,Wire... paths) {
            ArrayDeque<Wire> wires=new ArrayDeque<>(Arrays.asList(paths));
            connection=new OfficeConnection(new android.content.Context(),"fixture.invalid",pin,this,
                    (channel,host,expected,securing)->{
                        check(pin==expected&&host.equals("fixture.invalid"),"Both paths must use the same host and pin");
                        opened.incrementAndGet();
                        Wire wire=wires.remove();
                        securing.run();channel.attach(wire);
                        check(!channel.offerPcSplit||!channel.offerSpatial,"Mobile and PC protocols must not mix");
                        wire.pcOffered=channel.offerPcSplit;
                        wire.offered=channel.protocols();
                        channel.selectProtocol(wire.supportsPcSplit&&wire.pcOffered?"handy-pc-v4":wire.selected);
                        channel.bind(wire,wire.output,millis->check(millis>0,"Finite packet deadline required"));
                    });
        }
        public void onDeviceKind(String kind) {
            check(hintCount++==0&&ready.getCount()==1,"Host kind must precede ready exactly once");
            if(failHint)throw new IllegalStateException("Synthetic hint storage failure");
            deviceKind=kind;
        }
        public void onReady(int w,int h){check(hintCount==1,"Missing device callback");ready.countDown();}
        public void onInputReady(){bound.countDown();}
        public void onDisplayPaused(boolean paused,long epoch) {displayEvents.add(paused+":"+epoch);}
        public void onDisplayResumed(long epoch) {displayEvents.add("shown:"+epoch);}
        void event(String expected) throws InterruptedException {
            String value=displayEvents.poll(2,TimeUnit.SECONDS);
            check(expected.equals(value),"Expected "+expected+", got "+value+", error="+errorDetail);
        }
        public void onUnsupportedVideo(long seq,int w,int h,boolean reset){
            check(seq==3 && w==800 && h==400 && reset,"unsupported video must retain validated envelope metadata");
            connection.reportVideoError();
        }
        public void onState(int w,int h,boolean display,boolean adapted,String reason){
            state.countDown();if(w==320&&h==200)resized.countDown();
        }
        public void onFrame(OfficeFrame frame) {
            if(manualPresentation) {
                if(sampleSurface)try {
                    var image=javax.imageio.ImageIO.read(new java.io.ByteArrayInputStream(frame.patches.get(0).png));
                    width=image.getWidth();height=image.getHeight();color=image.getRGB(width/2,height/2);
                } catch(IOException error) {throw new IllegalStateException(error);}
                displayEvents.add((frame.last?"frame:":"partial:")+frame.sequence);
                return;
            }
            if(frame.sequence==2) {
                rendering.countDown();
                try {await(resume,"Media callback never released");}
                catch(InterruptedException e){Thread.currentThread().interrupt();}
            }
            connection.acknowledgeFrame(frame.sequence);
        }
        public void onVideo(OfficeVideoFrame frame) {displayEvents.add("video:"+frame.sequence);}
        public void onError(String stage,int code,String message) {error=code;errorStage=stage;errorDetail=message;errors.incrementAndGet();}
        public void onClosed(){closes.incrementAndGet();closed.countDown();}
        public void close(){resume.countDown();connection.close();}
    }
    private static void split(X509Certificate pin,String host,KeyPair pair) throws Exception {
        Wire media=new Wire(host,1),input=new Wire(host,2);
        try(Session session=new Session(pin,media,input)) {
            OfficeConnection client=session.connection;
            client.start();client.start();
            check("adaptive-v4".equals(media.take("auth").get("codec")),"Primary must request v4");
            Map<String,Object> initial=media.take("config");
            check(Boolean.TRUE.equals(initial.get("input")),"Desktop must opt into input");
            check("ping-v1".equals(initial.get("timing")),"only the opening v4 offer asks for measured channel latency");
            check("dict-v1".equals(initial.get("tile_codec")),"v4 must opt into dictionary tiles on its first configuration");
            media.ready(4);media.state(true);media.frame(1);
            Map<String,Object> auth=input.take("auth");
            check(auth.size()==5&&"input-v1".equals(auth.get("codec"))&&media.challenge.equals(auth.get("session")),"Invalid binding shape");
            Signature verifier=Signature.getInstance("SHA256withRSA");verifier.initVerify(pair.getPublic());
            verifier.update(("LRO1\n"+host+"\n"+input.challenge+"\ninput-v1\n"+media.challenge).getBytes(StandardCharsets.US_ASCII));
            check(verifier.verify(Base64.getUrlDecoder().decode((String)auth.get("signature"))),"Signature must bind both challenges");
            media.take("ack");client.sendUtf8Text("discard-before-binding");client.sendMouseAbsolute(11,22);
            check(!client.isInputChannelReady(),"Input enabled before side confirmation");
            input.json("{\"type\":\"input_ready\"}");await(session.bound,"Missing input binding");
            client.sendMouseButtonDown((byte)1);
            check(Long.valueOf(2048).equals(input.take("pointer_button").get("x")),"pre-binding motion cannot influence the next click");
            client.sendMouseButtonUp((byte)1);input.take("pointer_button");
            client.positionForAction(34,56);client.sendMouseButtonDown((byte)3);
            Map<String,Object> positioned=input.take("pointer_button");
            check(Long.valueOf(34).equals(positioned.get("x"))&&Long.valueOf(56).equals(positioned.get("y")),
                    "Carry local cursor in the atomic button without preceding move_abs");
            client.positionForAction(38,57);client.sendMouseButtonUp((byte)3);
            check(Long.valueOf(38).equals(input.take("pointer_button").get("x")),"position the final drag release");
            client.positionForAction(48,66);client.sendMouseHighResScroll((short)120);
            check(Long.valueOf(66).equals(input.take("pointer_wheel").get("y")),"position wheel without extra movement");
            media.frame(2);await(session.rendering,"Media callback must be stalled");
            client.sendMouseAbsolute(20,35);client.sendMouseButtonDown((byte)1);client.sendMouseButtonUp((byte)1);
            input.take("move_abs");
            check(Boolean.TRUE.equals(input.take("pointer_button").get("down")),"Mouse down blocked by render");
            check(Boolean.FALSE.equals(input.take("pointer_button").get("down")),"Mouse up blocked by render");
            media.blockAck=true;session.resume.countDown();await(media.blocked,"Expected blocked ACK write");
            client.sendUtf8Text("split");check("split".equals(input.take("text").get("text")),"Text stalled behind feedback write");
            input.json("{\"type\":\"ping\"}");input.take("pong");
            String stamp="71F6915f-fc08-4423-814a-3353e6153b65";
            client.sendUtf8Text("before-resize");
            input.json("{\"type\":\"ping\",\"fence\":\""+stamp+"\"}");
            check("before-resize".equals(input.take("text").get("text")),"Do not overtake old input");
            check(stamp.equals(input.take("pong").get("fence")),"Echo the exact resize fence on the input socket");
            check(!client.deliverySummary().contains("往返"),"no made up latency before the first measurement");
            input.json("{\"type\":\"ping\",\"probe\":345,\"rtt_ms\":4}");
            check(Long.valueOf(345).equals(input.take("pong").get("probe")),"reply to the matching input probe");
            check(client.deliverySummary().contains("操作往返 4 ms"),"expose measured round trip separately from applied frames");
            media.unblock.countDown();media.take("ack");
            client.configurePolicy("auto",512);Map<String,Object> updated=media.take("config");
            check(Boolean.TRUE.equals(updated.get("input"))&&!updated.containsKey("tile_codec")&&!updated.containsKey("timing"),"Reconfiguration must preserve the binding without repeating the dictionary offer");
            // Synthetic 800x400 High-profile SPS/PPS followed by an IDR prefix.
            // The incompatible payload must never be handed to a decoder.
            byte[] high=java.util.HexFormat.of().parseHex("000000016764001eacb201906742000003000200000300791e2c5c9000000168ebc3cb22c000000165888404bf");
            media.packet('H',ByteBuffer.allocate(19+high.length).put((byte)1).put((byte)3).putInt(3)
                    .putShort((short)800).putShort((short)400).putShort((short)0).putShort((short)0)
                    .put((byte)0).putInt(high.length).put(high).array());
            media.take("video_error");media.frame(4);media.take("ack");
            client.sendUtf8Text("still-live");input.take("text");
            input.eof();await(media.closed,"Input loss must release media");await(session.closed,"Session not closed");
            check(session.opened.get()==2&&session.errors.get()==1&&session.closes.get()==1,"One error and no reconnect after input failure");
            client.sendUtf8Text("discard-after-close");client.start();
            check(!client.isInputChannelReady()&&session.opened.get()==2,"A retired connection must not accept events or reconnect");
        }
    }
    private static void roles(X509Certificate pin,String host) throws Exception {
        Wire viewer=new Wire(host,3);
        try(Session s=new Session(pin,viewer)) {
            OfficeConnection c=s.connection;c.setDisplayOnly(true);c.configureDesktop(800,400,false,true,true);c.start();
            viewer.take("auth");Map<String,Object> config=viewer.take("config");
            check(Boolean.FALSE.equals(config.get("input"))&&Boolean.FALSE.equals(config.get("adapt"))&&Boolean.TRUE.equals(config.get("display")),"View-only must never opt into input or resize");
            viewer.ready(4);viewer.state(true);viewer.frame(1);viewer.take("ack");
            c.sendUtf8Text("forbidden");c.sendMouseButtonDown((byte)1);c.sendMouseMove((short)1,(short)1);
            c.sendKeyboardInput((short)65,(byte)3,(byte)0,(byte)0);
            c.suspendInput(true);c.suspendInput(false);
            s.resume.countDown();viewer.state(true);viewer.frame(2);viewer.take("ack");
            c.configurePolicy("auto",512);viewer.take("config");
            check(!c.isInputChannelReady()&&s.opened.get()==1,"Viewer must not open a side channel");
            try {c.setDisplayOnly(false);throw new AssertionError("View-only role became mutable");}catch(IllegalStateException expected){}
        }
        Wire mouse=new Wire(host,4);
        try(Session s=new Session(pin,mouse)) {
            OfficeConnection c=s.connection;c.setControllerOnly(true);c.start();
            check("adaptive-v3".equals(mouse.take("auth").get("codec")),"Controller uses a single v3 path");
            Map<String,Object> cfg=mouse.take("config");
            check("controller".equals(cfg.get("role"))&&Boolean.FALSE.equals(cfg.get("display"))&&Boolean.FALSE.equals(cfg.get("video"))&&!cfg.containsKey("input"),"Pure mouse cannot negotiate video");
            mouse.ready(3);mouse.state(false);await(s.state,"Controller state required");c.sendMouseButtonAtCursor((byte)1,true);mouse.take("button");
            mouse.frame(1);await(s.closed,"Controller must reject unexpected frames");
            check(s.opened.get()==1&&s.errors.get()==1,"Controller cannot retry on a media violation");
        }
    }
    private static void failureAndFallback(X509Certificate pin,String host) throws Exception {
        String rejected="{\"type\":\"error\",\"code\":-1,\"message\":\"Invalid office request\"}";
        Wire old=new Wire(host,5),legacy=new Wire(host,6);
        try(Session s=new Session(pin,old,legacy)) {
            OfficeConnection c=s.connection;c.start();old.take("auth");old.take("config");old.json(rejected);
            check("adaptive-v3".equals(legacy.take("auth").get("codec")),"Legacy retry needs v3");
            Map<String,Object> cfg=legacy.take("config");
            check(!cfg.containsKey("input")&&!cfg.containsKey("tile_codec"),"Legacy retry must preserve exact v3 shape");
            legacy.ready(3);legacy.state(true);legacy.frame(1);legacy.take("ack");
            c.sendKeyboardInput((short)0x80a2,(byte)3,(byte)0,(byte)0);
            check(Long.valueOf(0x80a2).equals(legacy.take("key").get("code")),"Sunshine must retain Moonlight keyboard flags");
            c.sendUtf8Text("legacy");legacy.take("text");check(!c.isVersion4()&&s.opened.get()==2,"Fallback did not stay single-channel");
        }
        for(String response:new String[]{rejected,"{\"type\":\"input_ready\",\"extra\":1}","{\"type\":\"ready\"}"}) {
            Wire a=new Wire(host,7),b=new Wire(host,8);
            try(Session s=new Session(pin,a,b)) {
                s.connection.start();a.take("auth");a.take("config");a.ready(4);b.take("auth");b.json(response);
                await(s.closed,"Secondary authentication failure did not end session");
                await(a.closed,"Primary remained active after rejection");await(b.closed,"Secondary remained active after rejection");
                check(s.opened.get()==2&&s.bound.getCount()==1&&s.errors.get()==1,"Side rejection cannot downgrade to v3");
            }
        }
        Wire a=new Wire(host,9),b=new Wire(host,10);
        try(Session s=new Session(pin,a,b)) {
            s.connection.start();a.take("auth");a.take("config");a.ready(4);b.take("auth");b.json("{\"type\":\"input_ready\"}");
            await(s.bound,"Side failed to bind");s.connection.sendUtf8Text("discard-before-pixels");b.json("{\"type\":\"ping\"}");b.take("pong");
            a.eof();await(b.closed,"Display loss must release input");await(s.closed,"Display loss did not end session");
        }
    }
    private static void pc(X509Certificate pin,String host) throws Exception {
        String ready="{\"type\":\"ready\",\"width\":800,\"height\":400,\"fps_limit\":24,\"tile\":64,"+
                "\"codec\":\"adaptive-v3\",\"platform\":\"macos\",\"capabilities\":";
        for(int i=0;i<4;i++) {
            Wire media=new Wire(host,100+i);
            boolean controller=i==1,viewOnly=i==2,locked=i==3;
            try(Session s=new Session(pin,media)) {
                OfficeConnection c=s.connection;
                c.setPcPeer((fingerprint,nonce,codec,session)->{
                    check(host.equals(fingerprint)&&media.challenge.equals(nonce)&&"adaptive-v3".equals(codec)&&session==null,"wrong PC proof");
                    return "{\"type\":\"pc_auth\",\"codec\":\"adaptive-v3\"}";
                });
                c.setControllerOnly(controller);c.setDisplayOnly(viewOnly);
                c.configurePolicy("video",1024,true);c.configureDesktop(800,400,true,true,true);c.start();
                media.take("pc_auth");Map<String,Object> initial=media.take("config");
                check(media.pcOffered!=controller,"Only desktop roles offer the PC split protocol");
                check(!initial.containsKey("input")&&!initial.containsKey("video_scale")&&!initial.containsKey("tile_codec")
                        &&"office".equals(initial.get("strategy"))&&Boolean.FALSE.equals(initial.get("video"))
                        &&Boolean.FALSE.equals(initial.get("adapt"))&&Boolean.valueOf(!controller).equals(initial.get("display")),
                        "PC v3 must start with compatible JPEG/PNG and fixed role");
                media.json(ready+(locked?"[\"files-v2\"]}":controller?
                        "[\"input\",\"files-v2\",\"display-pause-v1\"]}":"[\"input\",\"files-v2\"]}"));
                media.state(!controller);await(s.state,"PC state rejected");
                check(!c.supportsDisplayPause()&&!c.setDisplayPaused(true),"PC controller or legacy session paused");
                if(!controller) {media.frame(1);media.take("ack");}
                check(c.isInputChannelReady()==(!locked&&!viewOnly),"unexpected PC input permission");
                check(!c.canReconfigure()&&c.canUseFiles()==(!viewOnly&&!controller),"wrong PC capabilities");
                check(!c.supportsKeyboard104(),"legacy Mac cannot receive 104 positions");
                c.configureDesktop(123,234,false,true,true);
                c.sendUtf8Text("test");
                if(!locked&&!viewOnly) {
                    media.take("text");c.sendMouseButtonDown((byte)1);
                    Map<String,Object> click=media.take("pointer_button");
                    check((Long)click.get("x")<800&&(Long)click.get("y")<400,"PC click outside actual desktop");
                    int[] panelKeys={160,161,162,163,164,165,91,92,65,13,112,192,189,187,219,221,220,186,222,188,190,191};
                    int[] macKeys={16,0x136,17,0x19d,18,0x1b8,91,92,65,13,112,0x129,0x10c,0x10d,0x11a,0x11b,0x12b,0x127,0x128,0x133,0x134,0x135};
                    for(int k=0;k<panelKeys.length;k++)for(int dir:new int[]{3,4}) {
                        c.sendKeyboardInput((short)(0x8000|panelKeys[k]),(byte)dir,(byte)0,(byte)0);
                        Map<String,Object> stroke=media.take("key");
                        check(Long.valueOf(macKeys[k]).equals(stroke.get("code"))&&Boolean.valueOf(dir==3).equals(stroke.get("down")),"Mac key mapping");
                    }
                    try {c.sendKeyboardInput((short)0x802d,(byte)3,(byte)0,(byte)0);throw new AssertionError("Mac Insert");}
                    catch(IllegalArgumentException expected) {}
                }
                media.json("{\"type\":\"ping\"}");media.take("pong");
            }
        }
        Wire win=new Wire(host,107);
        try(Session s=new Session(pin,win)) {
            OfficeConnection c=s.connection;c.setPcPeer((fp,n,k,session)->"{\"type\":\"pc_auth\"}");
            c.start();win.take("pc_auth");win.take("config");
            win.json(ready.replace("macos","windows").replace("24","60")+"[\"input\",\"reconfigure\"]}");
            win.state(true);win.frame(1);win.take("ack");
            check(!c.isMacPeer()&&c.canReconfigure()&&!c.canUseFiles(),"Windows PC hints");
            c.sendKeyboardInput((short)0x80a2,(byte)3,(byte)0,(byte)0);
            check(Long.valueOf(0x80a2).equals(win.take("key").get("code")),"Windows PC must retain Moonlight flags");
        }
        Map<String,String> conflicts=Map.of(
                "desktop_active","正在使用", "desktop_paused","后台", "controller_active","键鼠",
                "approval_pending","核对", "temporary_access","临时", "transfer_active","文件",
                "desktop_transition","释放", "host_locked","暂时无法接入这台 Mac", "unrecognized_peer_text","正忙");
        for(var conflict:conflicts.entrySet()) {
            Wire media=new Wire(host,109);
            try(Session s=new Session(pin,media)) {
                s.connection.setPcPeer((fp,n,c,session)->"{\"type\":\"pc_auth\"}");
                s.connection.start();media.take("pc_auth");media.take("config");
                media.json("{\"type\":\"error\",\"code\":-3,\"reason\":\""+conflict.getKey()+"\"}");
                await(s.closed,"PC display conflict must close the rejected connection");
                check(s.opened.get()==1&&s.errors.get()==1&&s.error==-3,"No fallback or pairing on desktop conflict");
                check(s.errorDetail.contains(conflict.getValue())&&!s.errorDetail.contains("unrecognized_peer_text"),
                        "Present a local message for "+conflict.getKey());
                if(conflict.getKey().equals("unrecognized_peer_text"))
                    check(!s.errorStage.equals(conflict.getKey()),"Unknown reason must stay private");
                else check(s.errorStage.equals(conflict.getKey()),"Match Mac conflict with UI stage");
            }
        }
        for(String response:new String[]{"{\"type\":\"error\",\"code\":-2}",
                "{\"type\":\"error\",\"code\":-3,\"reason\":\"host_locked\"}",
                "{\"type\":\"error\",\"code\":-3}",
                "{\"type\":\"error\",\"code\":-3,\"reason\":\"injected_value\"}",
                "{\"type\":\"error\",\"code\":-2,\"reason\":\"host_locked\"}",
                "{\"type\":\"error\",\"code\":-3,\"reason\":\"host_locked\",\"extra\":true}",
                "{\"type\":\"error\",\"code\":-1,\"message\":\"Invalid office request\"}",
                ready+"[\"input\",\"input\"]}",ready+"[[\"input\"]]}",ready+"[true]}"}) {
            Wire media=new Wire(host,108);
            try(Session s=new Session(pin,media)) {
                s.connection.setPcPeer((fp,n,c,session)->"{\"type\":\"pc_auth\"}");
                s.connection.start();media.take("pc_auth");media.take("config");media.json(response);
                await(s.closed,"PC rejection not terminal");
                check(s.errors.get()==1&&s.opened.get()==1,"PC must not fall back to Sunshine or legacy");
                if(response.endsWith("-2}"))check(s.error==-2,"Mac denials without a message must keep the code");
                if(response.endsWith("-3}"))check(s.error==-3&&!"host_locked".equals(s.errorStage)
                        &&s.errorDetail.contains("正忙"),"Busy still has its own recovery");
                if(response.endsWith("-3,\"reason\":\"host_locked\"}"))
                    check(s.error==-3&&"host_locked".equals(s.errorStage)&&s.errorDetail.equals("暂时无法接入这台 Mac"),
                            "Mac ready lock must not look like a busy viewer or invalid protocol");
                else check(!"host_locked".equals(s.errorStage)&&!s.errorDetail.contains("injected_value"),
                        "Ignore unrelated lock reasons and do not surface untrusted remote text");
            }
        }
    }
    private static String splitReady(String platform,String capabilities) {
        return "{\"type\":\"ready\",\"width\":800,\"height\":400,\"fps_limit\":24,\"tile\":64,"+
                "\"codec\":\"adaptive-v4\",\"platform\":\""+platform+"\",\"capabilities\":"+capabilities+"}";
    }
    private static void openPcSplit(Session s,String host,Wire media,Wire side,boolean viewer) throws Exception {
        OfficeConnection c=s.connection;
        c.setPcPeer((fp,n,codec,session)->{
            check(host.equals(fp),"Proof requested for wrong peer");
            if(session==null)check("adaptive-v4".equals(codec)&&media.challenge.equals(n),"Wrong main proof");
            else check("input-v1".equals(codec)&&media.challenge.equals(session)&&side!=null&&
                    side.challenge.equals(n),"Side proof must bind both nonces");
            return "{\"type\":\"pc_auth\",\"codec\":\""+codec+"\"}";
        });
        c.setDisplayOnly(viewer);c.configurePolicy("video",1024,true);c.configureDesktop(800,400,!viewer,true,true);c.start();
        check("adaptive-v4".equals(media.take("pc_auth").get("codec")),"Signed desktop protocol mismatch");
        Map<String,Object> cfg=media.take("config");
        check(cfg.size()==10&&Boolean.valueOf(!viewer).equals(cfg.get("input"))&&"display".equals(cfg.get("role"))&&
                Boolean.TRUE.equals(cfg.get("display"))&&Boolean.FALSE.equals(cfg.get("video"))&&Boolean.FALSE.equals(cfg.get("adapt"))&&
                "office".equals(cfg.get("strategy"))&&!cfg.containsKey("timing")&&!cfg.containsKey("video_scale")&&!cfg.containsKey("tile_codec"),
                "Only the input request may be added to the PC config");
    }
    private static void regionalKeys(X509Certificate pin,String host) throws Exception {
        for(int scenario=0;scenario<5;scenario++) {
            boolean mac=scenario!=0,full=scenario!=1,extra=scenario!=2,viewer=scenario==3;
            boolean allowed=mac&&full&&extra&&!viewer;
            Wire media=new Wire(host,210).splitCapable(),side=new Wire(host,211).splitCapable();
            try(Session s=new Session(pin,media,side)) {
                OfficeConnection c=s.connection;
                openPcSplit(s,host,media,side,viewer);
                String permissions="[\"input\",\"input-v1\""+(full?",\"keyboard-104-v1\"":"")+
                        (extra?",\"mac-regional-keys-v1\"":"")+"]";
                media.json(splitReady(mac?"macos":"windows",permissions));media.state(true);
                if(!viewer) {
                    side.take("pc_auth");
                    side.json("{\"type\":\"input_ready\"}");await(s.bound,"Regional input binding");
                }
                // No early keystroke may be replayed after the first real frame.
                c.sendKeyboardInput((short)0x156,(byte)3,(byte)0,(byte)0);
                media.frame(1);media.take("ack");
                check(c.supportsRegionalKeys()==allowed,"Regional key UI scope");
                for(int code:new int[]{0x156,0x17d,0x173,0x17b,0x179}) {
                    for(int dir:new int[]{3,4}) {
                        c.sendKeyboardInput((short)code,(byte)dir,(byte)0,(byte)0);
                        if(allowed) {
                            Map<String,Object> event=side.take("key");
                            check(Long.valueOf(code).equals(event.get("code"))&&Boolean.valueOf(dir==3).equals(event.get("down")),
                                    "Regional Mac key changed on wire");
                        }
                    }
                }
                if(!viewer) {
                    c.sendUtf8Text("end");
                    check("end".equals(side.take("text").get("text")),"Unsupported positions reached the host");
                } else {
                    media.json("{\"type\":\"ping\"}");media.take("pong");
                    check(s.opened.get()==1,"Viewer opened an input channel");
                }
            }
        }
    }
    private static void pcSplit(X509Certificate pin,String host) throws Exception {
        final String permissions="[\"input\",\"input-v1\",\"reconfigure\",\"files-v2\"]";
        final String token="E4F33C19-F651-460a-8767-9D06B6909F12";
        final String fence="{\"type\":\"ping\",\"fence\":\""+token+"\"}";
        for(boolean mac:new boolean[]{true,false}) {
            Wire media=new Wire(host,201).splitCapable(),side=new Wire(host,202).splitCapable();
            try(Session s=new Session(pin,media,side)) {
                OfficeConnection c=s.connection;
                openPcSplit(s,host,media,side,false);
                String advertised=mac?permissions.replace("files-v2","files-v2\",\"keyboard-104-v1"):permissions;
                media.json(splitReady(mac?"macos":"windows",advertised));media.state(true);
                check("input-v1".equals(side.take("pc_auth").get("codec")),"PC must sign the input protocol");
                side.json("{\"type\":\"input_ready\"}");await(s.bound,"PC side binding");
                check(c.isVersion4()&&c.isMacPeer()==mac&&c.canReconfigure()!=mac&&c.canUseFiles(),"PC capability mismatch");
                c.sendUtf8Text("discard-before-frame");
                side.json("{\"type\":\"ping\"}");side.take("pong");
                media.frame(1);media.take("ack");
                check(c.supportsKeyboard104(),"104-key capability mismatch");
                for(int key:new int[]{0x11c,0x19c,0x1d2,0x1dd,0x12a,0x136,0x11d,0x19d,0x138,0x1b8,0x1cb,0x14b,0x1cd,0x14d})
                    for(int dir:new int[]{3,4}) {
                        c.sendKeyboardInput((short)key,(byte)dir,(byte)0,(byte)0);
                        Map<String,Object> stroke=side.take("key");
                        check(Long.valueOf(key).equals(stroke.get("code"))&&Boolean.valueOf(dir==3).equals(stroke.get("down")),
                                "Physical key position changed on "+(mac?"Mac":"Windows"));
                    }
                c.sendKeyboardInput((short)0x80a2,(byte)3,(byte)0,(byte)0);
                check(Long.valueOf(mac?17:0x80a2).equals(side.take("key").get("code")),"Wrong PC local keyboard mapping");
                media.frame(2);await(s.rendering,"PC render did not block");
                c.sendMouseAbsolute(700,344);side.take("move_abs");
                media.blockAck=true;s.resume.countDown();await(media.blocked,"PC feedback did not stall");
                c.sendUtf8Text("independent");check("independent".equals(side.take("text").get("text")),"PC input blocked");
                media.unblock.countDown();media.take("ack");
                media.state(true,320,200);await(s.resized,"Missing resize state");
                Map<String,Object> released=side.take("key");
                check(Boolean.FALSE.equals(released.get("down"))&&Long.valueOf(mac?17:0x80a2).equals(released.get("code")),
                        "PC resize must release the same mapped key before the new geometry");
                c.sendUtf8Text("discard-during-resize");
                side.json("{\"type\":\"ping\"}");side.take("pong");
                media.frame(3,320,200,true);media.take("ack");
                side.json(fence);check(token.equals(side.take("pong").get("fence")),"Resize pong missing or on wrong channel");
                c.sendMouseButtonDown((byte)1);Map<String,Object> click=side.take("pointer_button");
                check(Long.valueOf(160).equals(click.get("x"))&&Long.valueOf(100).equals(click.get("y")),"Old PC geometry reused");
                c.configurePolicy("video",512,true);
                if(!mac)check(!media.take("config").containsKey("input"),"PC cannot re-request input after authorization");
                media.json("{\"type\":\"ping\"}");media.take("pong");
                side.eof();await(s.closed,"Side loss did not release PC");await(media.closed,"PC media not cancelled");
                check(s.errors.get()==1&&s.opened.get()==2&&!c.isInputChannelReady(),"PC reconnect after disconnect");
            }
        }
        for(String caps:new String[]{permissions,"[\"reconfigure\",\"input\"]","[\"reconfigure\",\"input-v1\"]","[\"reconfigure\"]"}) {
            Wire media=new Wire(host,211).splitCapable();
            try(Session s=new Session(pin,media)) {
                boolean viewer=caps.equals(permissions);
                openPcSplit(s,host,media,null,viewer);
                media.json(splitReady("windows",caps));media.state(true);media.frame(1);media.take("ack");
                OfficeConnection c=s.connection;
                check(!c.canUseInput()&&!c.canUseFiles()&&s.opened.get()==1,"Missing PC grant or view-only must not open input");
                c.sendUtf8Text("forbidden");c.sendMouseButtonDown((byte)1);
                c.sendKeyboardInput((short)65,(byte)3,(byte)0,(byte)0);
                s.resume.countDown();media.state(true);media.frame(2);media.take("ack");
                c.configurePolicy("auto",512);
                check(!media.take("config").containsKey("input"),"Reduced grants must not be overwritten");
                media.json("{\"type\":\"ping\"}");media.take("pong");
            }
        }
        for(String fault:new String[]{"main-denied","version","no-alpn","wrong-peer","same-nonce","side-denied",
                "bad-ready","malformed-fence","media-fence","probe"}) {
            Wire media=new Wire(host,220).splitCapable();
            Wire side=new Wire(fault.equals("wrong-peer")?"0".repeat(64):host,fault.equals("same-nonce")?220:221);
            if(!fault.equals("no-alpn"))side.splitCapable();
            try(Session s=new Session(pin,media,side)) {
                openPcSplit(s,host,media,side,false);
                String ready=splitReady("macos",permissions);
                boolean main=fault.equals("main-denied")||fault.equals("version");
                boolean preProof=fault.equals("no-alpn")||fault.equals("wrong-peer")||fault.equals("same-nonce");
                if(main)media.json(fault.equals("version")?ready.replace("v4","v3"):
                        "{\"type\":\"error\",\"code\":-1,\"message\":\"Invalid office request\"}");
                else {
                    media.json(ready);
                    if(!preProof) {
                        side.take("pc_auth");
                        if(fault.equals("side-denied"))side.json("{\"type\":\"error\",\"code\":-2}");
                        else if(fault.equals("bad-ready"))side.json("{\"type\":\"input_ready\",\"extra\":true}");
                        else {
                            side.json("{\"type\":\"input_ready\"}");await(s.bound,"PC malformed packet fixture");
                            if(fault.equals("media-fence"))media.json(fence);
                            else if(fault.equals("probe"))side.json("{\"type\":\"ping\",\"probe\":1,\"rtt_ms\":2}");
                            else side.json(fence.replace(token,"1-2-3-4-5"));
                        }
                    }
                }
                await(s.closed,"PC protocol violation was not terminal: "+fault);
                await(media.closed,"Primary not cancelled: "+fault);
                if(!main)await(side.closed,"Secondary not cancelled: "+fault);
                check(s.opened.get()==(main?1:2)&&s.errors.get()==1&&s.closes.get()==1&&(!preProof||side.sent.isEmpty()),
                        "Unexpected PC retry or proof: "+fault);
            }
        }
    }
    private static void mobileHints(X509Certificate pin,String host) throws Exception {
        for(boolean viewer:new boolean[]{false,true}) {
            Wire first=new Wire(host,410).select("handy-spatial-v1");
            String protocol=viewer?"handy-spatial-hints-v1":"handy-mobile-edit-hints-v1";
            Wire display=new Wire(host,411).select(protocol);
            try(Session s=new Session(pin,first,display)) {
                OfficeConnection c=s.connection;
                c.deviceKind("droidpad");c.setDisplayOnly(viewer);c.configurePolicy("auto",1024,true);c.start();
                check(first.take("auth").size()==4&&!first.take("config").containsKey("device_kind"),"Legacy v4 wire changed");
                check(Arrays.equals(first.offered,viewer?
                        new String[]{"handy-mobile-regions-pause-v1","handy-mobile-regions-hints-v1","handy-mobile-regions-v1","handy-spatial-v1"}:
                        new String[]{"handy-mobile-regions-pause-v1","handy-mobile-regions-hints-v1","handy-mobile-regions-v1","handy-mobile-edit-v1","handy-spatial-v1"}),
                        "Only v4 hints may be offered with v4 auth");
                first.json("{\"type\":\"error\",\"code\":-1,\"message\":\"Invalid office request\"}");
                check("adaptive-v3".equals(display.take("auth").get("codec")),"Expected v3 after exact legacy refusal");
                String pause=protocol.replace("-hints-","-pause-");
                check(Arrays.equals(display.offered,viewer?new String[]{pause,protocol,"handy-spatial-v1"}:
                        new String[]{pause,protocol,"handy-mobile-edit-v1","handy-spatial-v1"}),"v3 mobile ALPN order");
                Map<String,Object> cfg=display.take("config");
                check("compact".equals(cfg.get("video_scale"))&&"droidpad".equals(cfg.get("device_kind"))&&
                        !cfg.containsKey("input")&&!cfg.containsKey("tile_codec"),"v3 compact main offer");
                check(s.hintCount==0,"Host kind before ready");
                display.ready(3,",\"device_kind\":\"convertible\"");await(s.ready,"Missing v3 ready");
                check("convertible".equals(s.deviceKind)&&c.supportsCompact()&&c.canOutput()!=viewer&&!c.canSync(),
                        "v3 hints changed compact display or edit capabilities");
                c.configurePolicy("auto",512,true);
                check(!display.take("config").containsKey("device_kind"),"Hint repeated on reconfiguration");
            }
        }
        for(boolean hints:new boolean[]{true,false}) {
            Wire mouse=new Wire(host,412).select(hints?"handy-mobile-edit-hints-v1":"handy-mobile-edit-v1");
            try(Session s=new Session(pin,mouse)) {
                OfficeConnection c=s.connection;c.setControllerOnly(true);c.deviceKind("fold");c.start();
                check(mouse.take("auth").size()==4,"Mobile main auth shape");
                check(Arrays.equals(mouse.offered,new String[]{"handy-mobile-edit-hints-v1","handy-mobile-edit-v1"}),
                        "Controller must never offer display capabilities");
                Map<String,Object> config=mouse.take("config");
                check("fold".equals(config.get("device_kind"))==hints&&!config.containsKey("video_scale")
                        &&Boolean.FALSE.equals(config.get("display")),"Controller config changed");
                mouse.ready(3,hints?",\"device_kind\":\"laptop\"":"");await(s.ready,"Missing controller ready");
                check(c.canOutput()&&!c.canSync()&&!c.supportsCompact()&&(hints?"laptop":"pc").equals(s.deviceKind),
                        "Keep batch output independent from display and sync");
            }
        }
        Wire media=new Wire(host,413).select("handy-mobile-60-hints-v1"),input=new Wire(host,414);
        try(Session s=new Session(pin,media,input)) {
            OfficeConnection c=s.connection;c.deviceKind("android");c.setScreenRefreshRate(120);c.start();
            check(media.take("auth").size()==4,"Unexpected mobile auth field");
            Map<String,Object> cfg=media.take("config");
            check(Arrays.equals(media.offered,new String[]{"handy-mobile-60-pause-v1","handy-mobile-60-hints-v1","handy-mobile-60-v1",
                    "handy-mobile-regions-v1","handy-mobile-edit-v1","handy-spatial-v1"}),"v4 high refresh ordering");
            check("android".equals(cfg.get("device_kind"))&&"dict-v1".equals(cfg.get("tile_codec"))
                    &&"ping-v1".equals(cfg.get("timing")),"Mobile v4 capabilities");
            media.ready(4,",\"device_kind\":\"winmini\"");
            check(input.take("auth").size()==5&&input.offered.length==0,"No hints on mobile input");
            input.json("{\"type\":\"input_ready\"}");await(s.bound,"No input ready");
            check(s.hintCount==1&&"winmini".equals(s.deviceKind)&&c.highRefreshEnabled()&&c.canSync()&&c.supportsCompact(),
                    "Extended high refresh lost capabilities");
            c.deviceKind("matepad");c.configurePolicy("auto",512);
            check(!media.take("config").containsKey("device_kind"),"Updated kind leaked after first config");
        }
    }
    private static void hintBoundaries(X509Certificate pin,String host) throws Exception {
        Wire media=new Wire(host,417).select("handy-mobile-regions-hints-v1"),input=new Wire(host,418);
        try(Session s=new Session(pin,media,input)) {
            s.failHint=true;
            s.connection.start();media.take("auth");media.take("config");
            media.ready(4,",\"device_kind\":\"tower\"");
            await(s.ready,"A failed appearance callback suppressed onReady");
            check("input-v1".equals(input.take("auth").get("codec")),"Expected bound input after onReady");
            input.json("{\"type\":\"input_ready\"}");await(s.bound,"A failed appearance callback suppressed onInputReady");
            media.frame(1);media.take("ack");
            s.connection.sendUtf8Text("active");input.take("text");
            check(s.hintCount==1&&s.deviceKind==null&&s.errors.get()==0&&s.opened.get()==2,
                    "Optional appearance failure interrupted the session");
        }
        Wire other=new Wire("0".repeat(64),419).select("handy-mobile-regions-hints-v1");
        try(Session s=new Session(pin,other)) {
            s.connection.deviceKind("android");s.connection.start();
            await(s.closed,"Mismatched hello was accepted");
            check(s.hintCount==0&&s.opened.get()==1&&other.sent.isEmpty(),"Proof or kind disclosed to the wrong host");
        }
        for(String value:new String[]{"","\"unknown\"","\"android\"","123","false","null","[]","{\"nested\":[true,-3.1e5]}"}) {
            Wire viewer=new Wire(host,420).select("handy-mobile-regions-hints-v1");
            try(Session s=new Session(pin,viewer)) {
                OfficeConnection c=s.connection;c.setDisplayOnly(true);c.deviceKind("Synthetic model number");c.start();
                viewer.take("auth");
                check(!viewer.take("config").containsKey("device_kind"),"Unknown model identifier escaped");
                viewer.ready(4,value.isEmpty()?"":",\"device_kind\":"+value);await(s.ready,"Ignore irrelevant hint "+value);
                check("pc".equals(s.deviceKind)&&!c.highRefreshEnabled()&&!c.canUseInput()&&!c.canOutput()&&c.supportsCompact(),
                        "Unknown hints must not grant features");
            }
        }
        for(String invalid:new String[]{"[1,]","01","{\"nested\":true,\"nested\":false}","[".repeat(17)+"]".repeat(17)}) {
            byte[] bytes=("{\"device_kind\":"+invalid+"}").getBytes(StandardCharsets.UTF_8);
            try {OfficeAuth.parseMessage(bytes,false,true);throw new AssertionError("Malformed hint accepted: "+invalid);}
            catch(IOException expected) {}
        }
        for(String error:new String[]{"-2","-4","-1","wrong-version","legacy-extra","duplicate","wrong-channel","extra"}) {
            Wire wire=new Wire(host,421).select(error.equals("legacy-extra")?"handy-mobile-regions-v1":
                    error.equals("wrong-channel")?"handy-mobile-edit-hints-v1":"handy-mobile-regions-hints-v1");
            try(Session s=new Session(pin,wire)) {
                OfficeConnection c=s.connection;c.deviceKind("harmony");c.setDisplayOnly(true);c.start();
                if(!error.equals("wrong-channel")) {
                    wire.take("auth");Map<String,Object> config=wire.take("config");
                    check("harmony".equals(config.get("device_kind"))!=error.equals("legacy-extra"),"Hint negotiation mismatch");
                    if(error.startsWith("-"))wire.json("{\"type\":\"error\",\"code\":"+error+",\"message\":\"Invalid office request\"}");
                    else wire.ready(error.equals("wrong-version")?3:4,",\"device_kind\":\"tower\""+
                            (error.equals("duplicate")?",\"device_kind\":\"pc\"":error.equals("extra")?",\"platform\":\"windows\"":""));
                }
                await(s.closed,"Invalid response accepted: "+error);
                check(s.hintCount==0&&s.opened.get()==1&&s.errors.get()==1&&wire.sent.isEmpty(),"Unsafe fallback or hint: "+error);
                if(error.startsWith("-"))check(s.error==Integer.parseInt(error),"Authorization code lost");
            }
        }
    }
    private static void pcMedia(X509Certificate pin,String host) throws Exception {
        final String[] extended={"handy-pc-tiles-hints-v1","handy-pc-tiles-v1","handy-pc-hints-v1","handy-pc-v4"};
        for(int index=0;index<8;index++) {
            boolean decoder=index!=4,requested=index!=5;
            String strategy=index==6?"office":index==1?"video":"auto";
            int rate=index==7?512:index==1?1024:4096;
            boolean capable=index<4, tiles=index<2, hints=index==0||index==2;
            boolean viewer=index!=0;
            Wire main=new Wire(host,460+index).select(extended[Math.min(3,index)]);
            Wire side=new Wire(host,480+index).splitCapable();
            try(Session s=new Session(pin,main,side)) {
                OfficeConnection c=s.connection;
                s.decoder=decoder;
                c.deviceKind("fold");c.setDisplayOnly(viewer);
                c.setScreenRefreshRate(60f);
                c.setPcPeer((fp,n,codec,session)->{
                    check(host.equals(fp),"PC proof used the wrong certificate");
                    if(session!=null)check(session.equals(main.challenge)&&n.equals(side.challenge),"Missing session binding");
                    return "{\"type\":\"pc_auth\",\"codec\":\""+codec+"\"}";
                });
                c.configureDesktop(1920,1080,true,true,requested);c.configurePolicy(strategy,rate,true);c.start();
                check("adaptive-v4".equals(main.take("pc_auth").get("codec")),"PC media must retain v4 auth");
                check(Arrays.equals(main.offered,capable?extended:new String[]{"handy-pc-hints-v1","handy-pc-v4"}),
                        "Unexpected PC media ALPN "+Arrays.toString(main.offered));
                Map<String,Object> cfg=main.take("config");
                check(cfg.size()==10+(tiles?1:0)+(hints?1:0)&&Boolean.valueOf(!viewer).equals(cfg.get("input"))
                        &&"display".equals(cfg.get("role"))&&Boolean.TRUE.equals(cfg.get("display"))
                        &&Boolean.FALSE.equals(cfg.get("adapt"))&&Boolean.valueOf(tiles).equals(cfg.get("video"))
                        &&"dict-v1".equals(cfg.get("tile_codec"))==tiles&&"fold".equals(cfg.get("device_kind"))==hints
                        &&(tiles?strategy:"office").equals(cfg.get("strategy"))&&Long.valueOf(rate).equals(cfg.get("rate_kbps"))
                        &&Long.valueOf(1920).equals(cfg.get("width"))&&Long.valueOf(1080).equals(cfg.get("height")),
                        "PC strategy or role changed "+cfg);
                main.json(splitReady(index==0?"windows":"macos","[\"input\",\"input-v1\",\"reconfigure\",\"files-v2\"]")
                        .replace("\"fps_limit\":24","\"fps_limit\":60"));
                await(s.ready,"PC display did not open");
                if(!viewer) {
                    check("input-v1".equals(side.take("pc_auth").get("codec"))&&
                            Arrays.equals(side.offered,new String[]{"handy-pc-v4"}),"Media ALPN leaked to input");
                    side.json("{\"type\":\"input_ready\"}");await(s.bound,"PC controls did not bind");
                }
                check(c.canUseInput()==!viewer&&c.canUseFiles()==!viewer&&s.opened.get()==(viewer?1:2),"Unexpected grant");
                check(c.highRefreshEnabled()==tiles&&!c.supportsCompact(),"PC cadence or spatial media mixed");
                main.state(true);await(s.state,"PC media state");main.frame(1);main.take("ack");
                if(tiles) {
                    c.sendUtf8Text("typed");
                    if(!viewer)side.take("text");
                    else check(side.sent.isEmpty()&&main.sent.isEmpty(),"Viewer emitted input");
                    if(c.canReconfigure()) {
                        c.configurePolicy("video",2048,true);
                        Map<String,Object> next=main.take("config");
                        check(next.size()==9&&"video".equals(next.get("strategy"))&&Boolean.TRUE.equals(next.get("video"))&&
                                !next.containsKey("input")&&!next.containsKey("tile_codec")&&!next.containsKey("device_kind")&&
                                !next.containsKey("video_scale")&&!next.containsKey("timing"),"Repeat config re-negotiated "+next);
                    }
                }
                byte[] high=java.util.HexFormat.of().parseHex("000000016764001eacb201906742000003000200000300791e2c5c9000000168ebc3cb22c000000165888404bf");
                main.packet('H',ByteBuffer.allocate(19+high.length).put((byte)1).put((byte)3).putInt(3)
                        .putShort((short)800).putShort((short)400).putShort((short)0).putShort((short)0)
                        .put((byte)0).putInt(high.length).put(high).array());
                if(tiles) {
                    main.take("video_error");main.frame(4,800,400,true);main.take("ack");
                    check(s.errors.get()==0&&s.opened.get()==(viewer?1:2),"H1 recovery changed authentication");
                } else {
                    await(s.closed,"Unexpected H accepted on plain v4");
                    check(s.errors.get()==1&&main.sent.isEmpty(),"Unnegotiated media must not be ACKed");
                }
            }
        }
    }
    private static void pcHints(X509Certificate pin,String host) throws Exception {
        for(String[] row:new String[][]{{"macos","air","air"},{"macos","tower","mac"},{"windows","mini","pc"},
                {"windows","aio","aio"},{"windows","unknown","pc"},{"macos","","mac"}}) {
            Wire main=new Wire(host,430).select("handy-pc-hints-v1"),side=new Wire(host,431).splitCapable();
            try(Session s=new Session(pin,main,side)) {
                OfficeConnection c=s.connection;
                c.deviceKind("matepad");
                c.setPcPeer((fp,n,codec,session)->"{\"type\":\"pc_auth\",\"codec\":\""+codec+"\"}");c.start();
                check("adaptive-v4".equals(main.take("pc_auth").get("codec"))&&Arrays.equals(main.offered,
                        new String[]{"handy-pc-hints-v1","handy-pc-v4"}),"PC display ALPN");
                Map<String,Object> cfg=main.take("config");
                check("matepad".equals(cfg.get("device_kind"))&&Boolean.TRUE.equals(cfg.get("input"))&&
                        !cfg.containsKey("tile_codec")&&!cfg.containsKey("timing"),"PC does not offer dictionary tiles");
                String ready=splitReady(row[0],"[\"input\",\"input-v1\",\"reconfigure\"]");
                main.json(row[1].isEmpty()?ready:ready.replace("}",",\"device_kind\":\""+row[1]+"\"}"));
                check("input-v1".equals(side.take("pc_auth").get("codec"))&&Arrays.equals(side.offered,
                        new String[]{"handy-pc-v4"}),"Old PC input ALPN required");
                side.json("{\"type\":\"input_ready\"}");await(s.bound,"No PC input ready");
                check(s.hintCount==1&&row[2].equals(s.deviceKind)&&c.isMacPeer()==row[0].equals("macos")&&!c.canUseFiles(),
                        "Host art must respect platform without changing permissions");
                if(c.canReconfigure()) {
                    c.configurePolicy("auto",512);
                    check(!main.take("config").containsKey("device_kind"),"Repeated PC hint");
                }
            }
        }
        for(boolean allowed:new boolean[]{false,true}) {
            Wire main=new Wire(host,432).select("handy-hints-v1");
            try(Session s=new Session(pin,main)) {
                OfficeConnection c=s.connection;c.deviceKind("pc");c.setControllerOnly(true);
                c.setPcPeer((fp,n,codec,session)->"{\"type\":\"pc_auth\",\"codec\":\""+codec+"\"}");c.start();
                check("adaptive-v3".equals(main.take("pc_auth").get("codec"))&&
                        Arrays.equals(main.offered,new String[]{"handy-hints-v1"}),"PC controller ALPN");
                Map<String,Object> cfg=main.take("config");
                check(!cfg.containsKey("device_kind")&&"controller".equals(cfg.get("role"))&&!cfg.containsKey("input"),
                        "Desktop kind cannot be sent as Android identity");
                main.json(splitReady("macos",allowed?"[\"input\"]":"[]").replace("v4","v3").replace("}",",\"device_kind\":\"neo\"}"));
                if(allowed) {
                    await(s.ready,"Missing PC controller ready");
                    check("neo".equals(s.deviceKind)&&c.canUseInput()&&!c.canSync(),"PC controller capabilities");
                } else {
                    await(s.closed,"Unauthorized PC controller accepted");
                    check(s.hintCount==0&&s.error==-2&&s.opened.get()==1,"Unauthorized PC hint or fallback");
                }
            }
        }
    }
    private static void heldDuringRecovery(X509Certificate pin,String host) throws Exception {
        for(boolean split:new boolean[]{true,false}) {
            Wire first=new Wire(host,301),other=new Wire(host,302);
            Wire media=split?first:other,controls=other;
            try(Session s=new Session(pin,first,other)) {
                OfficeConnection c=s.connection;c.start();first.take("auth");first.take("config");
                if(!split) {
                    first.json("{\"type\":\"error\",\"code\":-1,\"message\":\"Invalid office request\"}");
                    media.take("auth");media.take("config");
                }
                media.ready(split?4:3);media.state(true);
                c.sendMouseButtonDown((byte)3); // not ready, must not create any later release
                if(split) {
                    controls.take("auth");controls.json("{\"type\":\"input_ready\"}");await(s.bound,"Input not bound");
                }
                media.frame(1);media.take("ack");
                for(int n=0;n<2;n++) {
                    c.sendKeyboardInput((short)0x80a2,(byte)3,(byte)0,(byte)0);controls.take("key");
                }
                c.sendMouseAbsolute(611,245);controls.take("move_abs");
                c.sendMouseButtonDown((byte)1);controls.take("pointer_button");
                c.sendMouseButtonDown((byte)2);controls.take("pointer_button");
                c.sendMouseButtonUp((byte)2);controls.take("pointer_button");
                // Same geometry: a slow H.264 fallback still retires a drag and a repeated modifier down.
                c.reportVideoError();media.take("video_error");media.state(true);
                Map<String,Object> mouse=controls.take("button"),key=controls.take("key");
                check(mouse.size()==3&&Boolean.FALSE.equals(mouse.get("down"))&&Long.valueOf(1).equals(mouse.get("button")),
                        "A suspended drag needs an unpositioned release on the correct channel");
                check(Boolean.FALSE.equals(key.get("down"))&&Long.valueOf(0x80a2).equals(key.get("code")),
                        "A repeated Ctrl down must be released once before waiting for the next image");
                c.sendMouseButtonUp((byte)1);c.sendMouseButtonDown((byte)3);c.sendMouseAbsolute(90,50);
                c.sendKeyboardInput((short)65,(byte)3,(byte)0,(byte)0);c.sendUtf8Text("not-ready");
                media.state(true);s.resume.countDown();media.frame(2);media.take("ack");
                c.sendKeyboardInput((short)0x80a2,(byte)4,(byte)0,(byte)0);c.sendMouseButtonUp((byte)1);
                c.sendUtf8Text("restored");check("restored".equals(controls.take("text").get("text")),
                        "No queued input or stale release may cross recovery");
                c.sendMouseButtonDown((byte)2);controls.take("pointer_button");
                c.suspendInput(true);c.suspendInput(true);
                check(Long.valueOf(2).equals(controls.take("button").get("button")),"Explicit suspension must release held buttons once");
                c.sendMouseButtonDown((byte)1);c.sendKeyboardInput((short)68,(byte)3,(byte)0,(byte)0);c.sendUtf8Text("hidden");
                c.suspendInput(false);c.sendUtf8Text("active");
                check("active".equals(controls.take("text").get("text")),"Suspension cannot pass other input");
            }
        }
    }
    private static final String PAUSE_CAPS="[\"input\",\"input-v1\",\"display-pause-v1\",\"future-option\"]";
    private static void pauseSplit(X509Certificate pin,String host,boolean mac) throws Exception {
        Wire media=new Wire(host,510).splitCapable(),side=new Wire(host,511).splitCapable();
        try(Session s=new Session(pin,media,side)) {
            OfficeConnection c=s.connection;
            openPcSplit(s,host,media,side,false);
            media.json(splitReady(mac?"macos":"windows",PAUSE_CAPS));
            side.take("pc_auth");side.json("{\"type\":\"input_ready\"}");await(s.bound,"PC split unavailable");
            check(!c.supportsDisplayPause()&&!c.setDisplayPaused(true),"Cannot pause before state");
            media.state(true);media.frame(1);media.take("ack");
            check(c.supportsDisplayPause()&&c.acceptsDisplayFrames()&&c.isInputChannelReady(),"Missing PC pause");
            long ctrl=mac?17L:0x80a2L;
            c.sendKeyboardInput((short)0x80a2,(byte)3,(byte)0,(byte)0);
            check(side.take("key").equals(Map.of("type","key","code",ctrl,"down",true)),"Wrong pre-pause Ctrl");
            c.sendMouseButtonDown((byte)1);side.take("pointer_button");
            media.frame(2);await(s.rendering,"Pre-pause frame did not reach the renderer");
            long previous=c.displayEpoch();
            side.blockRelease=true;
            check(c.setDisplayPaused(true)&&!c.acceptsDisplayFrames()&&!c.isInputChannelReady(),"Pause failed to gate input");
            check(!c.canParkDesktop(),"An outstanding pause is not a host confirmation");
            check(c.deliverySummary().startsWith("更新 0 次/秒"),"Pause retained the preceding presentation count");
            await(side.blocked,"Release write missing");
            s.resume.countDown();media.ping(); // No pause or delayed ACK can overtake the release.
            side.unblock.countDown();
            media.expectPause(true);
            check(Boolean.FALSE.equals(side.take("button").get("down"))&&
                    side.take("key").equals(Map.of("type","key","code",ctrl,"down",false)),"Lost held controls");
            c.setDisplayPaused(false);c.setDisplayPaused(true);c.setDisplayPaused(true);c.setDisplayPaused(false);
            long epoch=c.displayEpoch();
            check(epoch>previous&&!c.acceptsDisplayFrames(),"Re-entry raced the pause confirmation");
            c.sendUtf8Text("before ack");c.sendMouseButtonUp((byte)1);c.reportVideoError();
            media.frame(3);media.ping();side.ping();
            media.paused(true);s.event("true:"+epoch);media.expectPause(false);
            c.sendUtf8Text("before resume");media.ping();side.ping();
            // Apple 59 fences before the resume receipt. Windows fences
            // after fresh presentation. Neither round trip stands for paint.
            if(mac) {
                resumeFence(side);
                check(!c.acceptsDisplayFrames()&&!c.isInputChannelReady(),"Input fence cannot restore the canvas");
            }
            s.manualPresentation=true;media.paused(false);s.event("false:"+epoch);
            check(c.acceptsDisplayFrames()&&!c.isInputChannelReady(),"Input before fresh image");
            media.state(true,32,16);media.visual(4);s.event("frame:4");
            c.acknowledgeFrame(2);c.acknowledgeFrame(3);c.acknowledgeFrame(4,false);
            c.sendUtf8Text("not yet shown");side.ping();media.ping();
            check(!c.isInputChannelReady(),"Dropped or batched feedback unlocked input");
            check(c.deliverySummary().startsWith("更新 0 次/秒"),"Old ACK or hidden resume frame counted as a presentation");
            c.acknowledgeFrame(4);s.event("shown:"+epoch);
            check(c.deliverySummary().startsWith("更新 1 次/秒"),"First live image must count exactly once");
            check(Long.valueOf(4).equals(media.take("ack").get("sequence")),"Incorrect resume ACK");
            if(!mac)resumeFence(side);
            c.acknowledgeFrame(2);c.acknowledgeFrame(4);media.ping();
            check(c.isInputChannelReady()&&c.offerText("new"),"Fresh presentation did not enable input");
            check("new".equals(side.take("text").get("text")),"Old controls arrived after the fence");
            check(c.setDisplayPaused(true),"Second pause");media.expectPause(true);media.paused(true);
            s.event("true:"+c.displayEpoch());side.ping();media.ping();
            check(!c.canParkDesktop(),"The UI still owns active input");
            c.suspendInput(true);
            check(c.canParkDesktop()&&!c.offerText("background")&&c.startClipboard(null)==null,
                    "Park only the settled pause with suspended input and no clipboard");
            media.json("{\"type\":\"error\",\"code\":-6}");await(s.closed,"Revocation lost during pause");
            check(s.error==-6&&s.opened.get()==2&&!c.supportsDisplayPause()&&!c.setDisplayPaused(false)&&!c.canParkDesktop(),
                    "Pause masked revocation or redialed");
        }
    }
    private static void resumeFence(Wire side) throws Exception {
        String fence="331551AF-3127-4C11-831A-A30C983602AE";
        side.json("{\"type\":\"ping\",\"fence\":\""+fence+"\"}");
        check(fence.equals(side.take("pong").get("fence")),"Lost input fence");
    }
    // The same cadence also checks that no synthetic input is used for keepalive.
    private static void appleIdle(Wire media, Wire side, Session session) throws Exception {
        for(int tick=0;tick<32;tick++) {
            if("1".equals(System.getenv("HANDY_PROTECTED_SOAK")))Thread.sleep(500);
            media.ping();side.ping();
        }
        check(session.displayEvents.isEmpty()&&session.errors.get()==0&&session.opened.get()==2,
                "Silent still changed display state, failed or redialed");
    }
    private static void marker(Wire side,int value) throws Exception {
        String token=String.format(java.util.Locale.ROOT,"0C0ADE00-0000-0000-0000-%012x",value);
        side.json("{\"type\":\"ping\",\"fence\":\""+token+"\"}");
        check(side.take("pong").equals(Map.of("type","pong","fence",token)),"Wrong marker or input replay");
    }
    /** A-043: generated colors only. No console, credentials, OS input or actual desktop. */
    private static void appleSurfaces(X509Certificate pin,String host) throws Exception {
        final int[] palette={0xf00000,0x00f000,0xf0f000,0xf000f0,0x0000f0};
        for(boolean resize:new boolean[]{false,true})for(int pauseAt:new int[]{2,4}) {
            Wire media=new Wire(host,560).splitCapable(),side=new Wire(host,561).splitCapable();
            try(Session s=new Session(pin,media,side)) {
                s.manualPresentation=s.sampleSurface=true;
                OfficeConnection c=s.connection;
                openPcSplit(s,host,media,side,false);
                media.json(splitReady("macos",PAUSE_CAPS));
                side.take("pc_auth");side.json("{\"type\":\"input_ready\"}");await(s.bound,"Missing split input");
                for(int sequence=1;sequence<=5;sequence++) {
                    final int width=sequence==5&&resize?1024:960,height=sequence==5&&resize?640:540;
                    // Third image is an ordinary refresh within the same source.
                    boolean changed=sequence!=3;
                    if(sequence==pauseAt) {
                        check(c.setDisplayPaused(true),"No pause");
                        media.expectPause(true);media.paused(true);s.event("true:"+c.displayEpoch());
                        check(!c.offerText("hidden"),"Background text");
                        check(c.setDisplayPaused(false),"No resume");media.expectPause(false);
                        marker(side,100+sequence);
                        media.paused(false);s.event("false:"+c.displayEpoch());
                    }
                    if(changed) {
                        media.state(true,width,height);media.ping();
                        long active=c.displayEpoch();
                        media.state(true,width,height);media.ping();
                        check(c.displayEpoch()==active,"Duplicate state purged a second surface");
                        check(!c.offerText("old"),"Input pending replacement");
                    }
                    int expected=palette[sequence-1];
                    media.surface(sequence,width,height,expected);s.event("frame:"+sequence);
                    check(s.width==width&&s.height==height,"Wrong surface geometry");
                    for(int shift:new int[]{0,8,16})
                        check(Math.abs((s.color>>shift&255)-(expected>>shift&255))<4,"Old or missing pixels");
                    if(changed) {
                        c.sendMouseButtonDown((byte)1);
                        check(!c.offerText("early"),"A decoded image is not a presented image");
                        c.acknowledgeFrame(sequence-1);c.acknowledgeFrame(sequence,false);
                        check(!c.isInputChannelReady(),"A stale or implicit ACK reopened input");
                        media.ping();side.ping();
                    } else check(c.isInputChannelReady(),"Ordinary refresh blocked input");
                    c.acknowledgeFrame(sequence);
                    if(sequence==pauseAt)s.event("shown:"+c.displayEpoch());
                    check(Long.valueOf(sequence).equals(media.take("ack").get("sequence")),"Incorrect source ACK");
                    if(changed&&sequence!=1)marker(side,sequence);
                    if(sequence==2||sequence==5) {
                        c.positionForAction(40,30);
                        c.sendMouseButtonDown((byte)1);c.sendMouseButtonUp((byte)1);
                        for(boolean down:new boolean[]{true,false}) {
                            var event=side.take("pointer_button");
                            check(event.get("down").equals(down)&&event.get("x").equals(40L)&&event.get("y").equals(30L),
                                    "Old click or coordinates replayed");
                        }
                        for(boolean down:new boolean[]{true,false}) {
                            c.sendKeyboardInput((short)0x8009,(byte)(down?3:4),(byte)0,(byte)0);
                            check(side.take("key").equals(Map.of("type","key","code",9L,"down",down)),"Unexpected key");
                        }
                    }
                    String label="current-"+sequence;
                    check(c.offerText(label)&&label.equals(side.take("text").get("text")),"Wrong current target");
                }
                check(s.errors.get()==0&&s.opened.get()==2&&s.displayEvents.isEmpty(),"Changed connection or authorization");
            }
        }
    }
    private static void appleInvalidSurface(X509Certificate pin,String host) throws Exception {
        for(String fault:new String[]{"previous","delta","cache","incomplete","geometry"}) {
            Wire media=new Wire(host,580).splitCapable(),side=new Wire(host,581).splitCapable();
            try(Session s=new Session(pin,media,side)) {
                OfficeConnection c=s.connection;
                openPcSplit(s,host,media,side,false);
                media.json(splitReady("macos",PAUSE_CAPS));side.take("pc_auth");
                side.json("{\"type\":\"input_ready\"}");await(s.bound,"No split link");
                media.state(true,32,16);media.visual(1);media.take("ack");
                media.state(true,32,16);
                switch(fault) {
                    case "previous":media.visual(1);break;
                    case "delta":media.frame(2,32,16,false);break;
                    case "cache":media.tile(2,3,0,true);break;
                    case "incomplete":media.tile(2,3,0,false);break;
                    case "geometry":media.surface(2,64,32,0xff0000);break;
                }
                await(s.closed,"Unsafe replacement accepted: "+fault);
                check(s.errors.get()==1&&!c.isInputChannelReady()&&s.opened.get()==2&&
                        media.sent.stream().noneMatch(item->"ack".equals(item.get("type"))),
                        "Invalid source became live: "+fault);
            }
        }
    }
    private static void appleQueueBoundary(X509Certificate pin,String host) throws Exception {
        Wire media=new Wire(host,570).splitCapable(),side=new Wire(host,571).splitCapable();
        try(Session s=new Session(pin,media,side)) {
            OfficeConnection c=s.connection;
            openPcSplit(s,host,media,side,false);
            media.json(splitReady("macos",PAUSE_CAPS));side.take("pc_auth");
            side.json("{\"type\":\"input_ready\"}");await(s.bound,"Missing input binding");
            media.state(true,32,16);media.visual(1);media.take("ack");
            c.sendKeyboardInput((short)0x80a2,(byte)3,(byte)0,(byte)0);side.take("key");
            c.sendMouseButtonDown((byte)1);side.take("pointer_button");
            side.blockRelease=true;
            c.sendMouseButtonUp((byte)1);await(side.blocked,"Release not dispatched");
            // These pending edges and text have not been sent. Only the Ctrl
            // release is owed. An ordinary ping still belongs to its own lane.
            c.sendKeyboardInput((short)0x80a2,(byte)4,(byte)0,(byte)0);
            c.sendMouseButtonDown((byte)2);c.sendMouseButtonUp((byte)2);
            c.sendKeyboardInput((short)0x8009,(byte)3,(byte)0,(byte)0);
            c.sendMouseAbsolute(2,2);c.sendUtf8Text("stale");
            media.state(true,32,16);media.ping();side.unblock.countDown();
            check(Boolean.FALSE.equals(side.take("pointer_button").get("down")),"Missing dispatched release");
            check(side.take("key").equals(Map.of("type","key","code",17L,"down",false)),"Lost held control");
            marker(side,11);
            s.manualPresentation=true;media.visual(2);s.event("frame:2");
            c.acknowledgeFrame(2);media.take("ack");marker(side,12);
            check(c.offerText("current")&&"current".equals(side.take("text").get("text")),"Queued action replayed");
        }
    }
    /** A-032 uses a black JPEG with no cursor, followed by ordinary same-size resets. */
    private static void appleStaticWait(X509Certificate pin,String host) throws Exception {
        Wire media=new Wire(host,532).splitCapable(),side=new Wire(host,533).splitCapable();
        try(Session s=new Session(pin,media,side)) {
            OfficeConnection c=s.connection;
            openPcSplit(s,host,media,side,false);
            media.json(splitReady("macos",PAUSE_CAPS));
            side.take("pc_auth");side.json("{\"type\":\"input_ready\"}");await(s.bound,"No control binding");
            s.manualPresentation=true;
            media.state(true,32,16);
            int n=0;
            for(int cycle=0;cycle<2;cycle++) {
                media.visual(++n);s.event("frame:"+n);c.acknowledgeFrame(n);
                check(Long.valueOf(n).equals(media.take("ack").get("sequence")),"Missing Apple still ACK");
                // Keep the scripted peer cadence shorter than the client's unsolicited
                // one-second idle pong, so the two independent queues stay drained.
                appleIdle(media,side,s);
                if(cycle==0) {
                    check(c.setDisplayPaused(true),"Pause Apple wait");media.expectPause(true);
                    media.visual(++n); // Already in flight. The sender must stop before its pause receipt.
                    media.paused(true);s.event("true:"+c.displayEpoch());
                    c.sendUtf8Text("background");
                    appleIdle(media,side,s);
                    check(!c.isInputChannelReady(),"Background cover restored input");
                    check(c.setDisplayPaused(false),"Resume Apple wait");media.expectPause(false);
                    resumeFence(side);media.paused(false);s.event("false:"+c.displayEpoch());
                    media.state(true,32,16);media.visual(++n);s.event("frame:"+n);
                    c.sendUtf8Text("before paint");side.ping();
                    check(!c.isInputChannelReady(),"Cover input enabled before fresh paint");
                    c.acknowledgeFrame(n);s.event("shown:"+c.displayEpoch());
                    check(Long.valueOf(n).equals(media.take("ack").get("sequence")),"Wrong wait resume ACK");
                }
                // A still is indistinguishable from real content to the controller. The
                // synthetic locked peer discards input until its fence and reset ACK.
                check(c.offerText("discard"),"Unexpected local lock inference");
                check("discard".equals(side.take("text").get("text")),"Missing pre-fence probe");
                resumeFence(side);
                media.state(true,32,16);media.visual(++n,true);s.event("frame:"+n);
                c.acknowledgeFrame(n-1);media.ping();side.ping();
                c.acknowledgeFrame(n);
                check(Long.valueOf(n).equals(media.take("ack").get("sequence")),"Same-size reset lost");
                check(c.offerText("after-"+cycle),"No input after reset");
                check(("after-"+cycle).equals(side.take("text").get("text")),"Pre-reset input replayed");
                media.ping();side.ping();
            }
            c.close();await(s.closed,"Local close ignored while waiting");
            check(s.opened.get()==2&&s.errors.get()==0,"Manual close caused an error or reconnect");
        }
    }
    private static void pauseRoutes(X509Certificate pin,String host) throws Exception {
        for(String protocol:new String[]{"handy-mobile-60-pause-v1","handy-mobile-regions-pause-v1",
                "handy-mobile-edit-pause-v1","handy-spatial-pause-v1","pc-v3","pc-view","pc-v4"}) {
            boolean pc=protocol.startsWith("pc"),v3=protocol.contains("edit")||protocol.contains("spatial")||protocol.equals("pc-v3");
            boolean viewer=!protocol.equals("pc-v3")&&!protocol.contains("edit");
            boolean high=protocol.contains("-60-");
            Wire old=new Wire(host,520),media=new Wire(host,521).select(pc?null:protocol);
            if(pc&&!v3)media.splitCapable();
            try(Session s=new Session(pin,v3&&!pc?new Wire[]{old,media}:new Wire[]{media})) {
                OfficeConnection c=s.connection;
                if(pc)c.setPcPeer((fp,n,codec,session)->"{\"type\":\"pc_auth\"}");
                c.setDisplayOnly(viewer&&!protocol.equals("pc-view"));c.deviceKind("fold");c.setScreenRefreshRate(high?120:50);c.start();
                if(v3&&!pc) {
                    old.take("auth");old.take("config");
                    old.json("{\"type\":\"error\",\"code\":-1,\"message\":\"Invalid office request\"}");
                }
                media.take(pc?"pc_auth":"auth");
                Map<String,Object> cfg=media.take("config");
                if(pc)media.json(splitReady("windows",protocol.equals("pc-view")?"[\"display-pause-v1\"]":PAUSE_CAPS)
                        .replace("v4",v3?"v3":"v4"));
                else {
                    check("fold".equals(cfg.get("device_kind"))&&protocol.equals(media.offered[0]),"Lost negotiated hint");
                    media.ready(v3?3:4,",\"device_kind\":\"tower\",\"capabilities\":"+PAUSE_CAPS);
                }
                media.state(true);await(s.state,"Pause display state missing: "+protocol);
                check(c.supportsDisplayPause()&&c.highRefreshEnabled()==high&&c.canUseInput()!=viewer&&
                        c.supportsCompact()!=pc&&c.canOutput()==(!pc&&!viewer),"Role drift: "+protocol);
                media.frame(-2,32,16,true);media.take("ack");
                c.setDisplayPaused(true);media.expectPause(true);
                media.frame(-1,32,16,false);media.paused(true);s.event("true:"+c.displayEpoch());
                c.sendUtf8Text("paused");media.ping();
                c.setDisplayPaused(false);media.expectPause(false);
                c.setDisplayPaused(true);media.paused(false);s.event("false:"+c.displayEpoch());media.expectPause(true);
                check(!c.acceptsDisplayFrames(),"Intermediate resume must stay hidden");
                media.paused(true);s.event("true:"+c.displayEpoch());
                c.setDisplayPaused(false);media.expectPause(false);s.manualPresentation=true;
                media.paused(false);s.event("false:"+c.displayEpoch());
                media.tile(0,1,0,false);s.event("partial:0");
                c.acknowledgeFrame(0);c.sendUtf8Text("partial");media.ping();
                media.tile(0,2,16,true);s.event("frame:0");
                c.acknowledgeFrame(0);s.event("shown:"+c.displayEpoch());
                check(Long.valueOf(0).equals(media.take("ack").get("sequence"))&&c.isInputChannelReady()!=viewer,
                        "Resume requires one complete new sequence, including unsigned wrap");
                check(c.offerText("fresh")!=viewer,"Permission changed across pause");
                if(!viewer)media.take("text");
                media.ping();
                check(s.errors.get()==0&&s.opened.get()==(v3&&!pc?2:1),"Unnecessary authentication: "+protocol);
            }
        }
    }
    private static void pauseGeometry(X509Certificate pin,String host) throws Exception {
        Wire old=new Wire(host,525),media=new Wire(host,526).select("handy-mobile-edit-pause-v1");
        try(Session s=new Session(pin,old,media)) {
            OfficeConnection c=s.connection;
            c.start();old.take("auth");old.take("config");
            old.json("{\"type\":\"error\",\"code\":-1,\"message\":\"Invalid office request\"}");
            media.take("auth");media.take("config");media.ready(3,",\"capabilities\":"+PAUSE_CAPS);
            media.state(true);media.frame(1);media.take("ack");s.manualPresentation=true;
            c.suspendInput(true);c.setDisplayPaused(true);media.expectPause(true);
            check(!c.canParkDesktop(),"Cannot park pending a compatibility pause");
            media.paused(true);s.event("true:1");c.configurePolicy("auto",512);media.ping();
            check(c.canParkDesktop(),"Compatibility host acknowledged its pause");
            c.setDisplayPaused(false);media.expectPause(false);media.paused(false);s.event("false:1");
            check(!c.canParkDesktop(),"Resumed compatibility transport cannot be parked");
            media.keyframe(2);s.event("video:2");
            // Display fallback can issue another state even at the same size.
            media.state(true,32,16);media.ping();
            c.acknowledgeFrame(2);media.ping();
            check(!c.isInputChannelReady(),"Old geometry unlocked controls");
            media.keyframe(3);s.event("video:3");c.acknowledgeFrame(3);s.event("shown:1");
            check(Long.valueOf(3).equals(media.take("ack").get("sequence")),"Wrong keyframe ACK");
            check(Long.valueOf(512).equals(media.take("config").get("rate_kbps")),"Deferred policy lost");
            check(!c.offerText("still suspended"),"Pause lifted activity suspension");
            c.suspendInput(false);check(c.offerText("live"),"No input after full H reset");media.take("text");
            c.configureDesktop(32,16,false,false,false);media.take("config");media.state(false);media.ping();
            check(!c.supportsDisplayPause()&&!c.setDisplayPaused(true),"Pause leaked to text role");
            media.ping();
        }
    }
    private static void pauseBoundaries(X509Certificate pin,String host) throws Exception {
        Wire text=new Wire(host,529).select("handy-mobile-regions-hints-v1");
        try(Session s=new Session(pin,text)) {
            OfficeConnection c=s.connection;
            c.configureDesktop(80,80,false,false,false);c.start();text.take("auth");
            check(Boolean.FALSE.equals(text.take("config").get("display"))&&
                    Arrays.stream(text.offered).noneMatch(v->v.contains("-pause-")),"Text mode offered pause");
        }
        for(String fault:new String[]{"legacy","wrong-alpn","undeclared","unknown","unsolicited","mismatch","number",
                "string","extra","duplicate","paused-media","old-sequence","replayed-flight","missing-reset","reused-cache","partial","predictive"}) {
            boolean legacy=fault.equals("legacy")||fault.equals("wrong-alpn");
            Wire media=new Wire(host,530).select(legacy?"handy-mobile-regions-hints-v1":"handy-mobile-regions-pause-v1");
            try(Session s=new Session(pin,media)) {
                OfficeConnection c=s.connection;c.setDisplayOnly(true);c.start();
                media.take("auth");media.take("config");
                boolean absent=fault.equals("legacy")||fault.equals("undeclared");
                media.ready(4,absent?"":",\"capabilities\":"+(fault.equals("unknown")?"[\"other\"]":PAUSE_CAPS));
                if(!fault.equals("wrong-alpn")) {
                    media.state(true);media.frame(1);media.take("ack");
                    if(absent||fault.equals("unknown")) {
                        check(!c.supportsDisplayPause()&&!c.setDisplayPaused(true),"No declaration: "+fault);
                        media.ping();media.paused(true);
                    } else if(fault.equals("unsolicited"))media.paused(true);
                    else {
                        c.setDisplayPaused(true);media.expectPause(true);
                        switch(fault) {
                            case "replayed-flight":media.frame(1);break;
                            case "mismatch":media.paused(false);break;
                            case "number":media.json("{\"type\":\"display_paused\",\"paused\":1}");break;
                            case "string":media.json("{\"type\":\"display_paused\",\"paused\":\"true\"}");break;
                            case "extra":media.json("{\"type\":\"display_paused\",\"paused\":true,\"extra\":false}");break;
                            default:
                                media.paused(true);s.event("true:"+c.displayEpoch());
                                if(fault.equals("duplicate"))media.paused(true);
                                else if(fault.equals("paused-media"))media.frame(2);
                                else {
                                    c.setDisplayPaused(false);media.expectPause(false);media.paused(false);
                                    s.event("false:"+c.displayEpoch());s.manualPresentation=true;
                                    switch(fault) {
                                        case "old-sequence":media.visual(1);break;
                                        case "missing-reset":media.frame(2);break;
                                        case "reused-cache":media.tile(2,1,0,true);break;
                                        case "partial":media.tile(2,3,0,false);break;
                                        case "predictive":
                                            media.packet('H',ByteBuffer.allocate(24).put((byte)1).put((byte)2).putInt(2)
                                                    .putShort((short)32).putShort((short)16).putInt(0).put((byte)0)
                                                    .putInt(5).put(new byte[]{0,0,1,0x41,1}).array());break;
                                    }
                                }
                        }
                    }
                }
                await(s.closed,"Bad pause accepted: "+fault);
                check(s.errors.get()==1&&s.opened.get()==1&&s.displayEvents.isEmpty()&&media.sent.isEmpty(),
                        "Invalid pause emitted callbacks, feedback or redial: "+fault);
            }
        }
        Wire media=new Wire(host,531).splitCapable(),side=new Wire(host,532).splitCapable();
        try(Session s=new Session(pin,media,side)) {
            openPcSplit(s,host,media,side,false);media.json(splitReady("windows",PAUSE_CAPS));media.state(true);
            side.take("pc_auth");side.json("{\"type\":\"input_ready\"}");await(s.bound,"Side not bound");
            await(s.state,"Display not ready");s.connection.setDisplayPaused(true);media.expectPause(true);
            side.paused(true);await(s.closed,"Independent input accepted a display ack");
            check(s.displayEvents.isEmpty()&&s.errors.get()==1,"Wrong channel changed pause state");
        }
    }
    public static void verify(X509Certificate pin) throws Exception {
        KeyPairGenerator rsa=KeyPairGenerator.getInstance("RSA");rsa.initialize(2048);KeyPair pair=rsa.generateKeyPair();
        PlatformBinding.identity=new LimelightCryptoProvider(){
            public X509Certificate getClientCertificate(){return pin;}
            public PrivateKey getClientPrivateKey(){return pair.getPrivate();}
            public byte[] getPemEncodedClientCertificate(){throw new AssertionError();}
            public String encodeBase64String(byte[] data){throw new AssertionError();}
        };
        String host=OfficeAuth.fingerprint(pin);
        OfficeChannel mobile=new OfficeChannel();
        mobile.offerRegions=mobile.offerEdit=mobile.offerSpatial=mobile.offerHighRefresh=true;
        check(Arrays.equals(mobile.protocols(),new String[]{"handy-mobile-60-v1","handy-mobile-regions-v1","handy-mobile-edit-v1","handy-spatial-v1"}),"prefer high refresh with exact older fallbacks");
        mobile.selectMobile("handy-mobile-60-v1");
        check(mobile.highRefresh&&mobile.regions&&mobile.edit&&mobile.spatial,"60 preserves all negotiated mobile features");
        mobile.selectMobile("handy-mobile-regions-v1");
        check(!mobile.highRefresh&&mobile.regions&&mobile.spatial,"older hosts keep region support");
        mobile.offerEdit=false;mobile.selectMobile("handy-mobile-60-v1");
        check(!mobile.edit&&mobile.highRefresh&&!Arrays.asList(mobile.protocols()).contains("handy-mobile-edit-v1"),"viewer must never gain edit access");
        mobile.offerHighRefresh=false;mobile.selectMobile("handy-mobile-60-v1");
        check(!mobile.highRefresh&&!mobile.regions&&mobile.protocols()[0].equals("handy-mobile-regions-v1"),"no upgrade without mutual agreement");
        mobile.offerHighRefresh=true;mobile.offerPcSplit=true;
        check(Arrays.equals(mobile.protocols(),new String[]{"handy-pc-v4"}),"PC split stays independent");
        check(OfficeConnection.supportsHighRefresh(59.94f)&&OfficeConnection.supportsHighRefresh(120f)
                &&!OfficeConnection.supportsHighRefresh(50f)&&!OfficeConnection.supportsHighRefresh(0f)
                &&!OfficeConnection.supportsHighRefresh(Float.NaN)&&!OfficeConnection.supportsHighRefresh(Float.POSITIVE_INFINITY),"real screen cadence eligibility");
        split(pin,host,pair);roles(pin,host);failureAndFallback(pin,host);pc(pin,host);pcMedia(pin,host);heldDuringRecovery(pin,host);pcSplit(pin,host);
        mobileHints(pin,host);pcHints(pin,host);hintBoundaries(pin,host);regionalKeys(pin,host);
        pauseRoutes(pin,host);pauseSplit(pin,host,true);pauseSplit(pin,host,false);
        pauseGeometry(pin,host);pauseBoundaries(pin,host);appleStaticWait(pin,host);
        appleSurfaces(pin,host);appleQueueBoundary(pin,host);appleInvalidSurface(pin,host);
        String signed=OfficeAuth.filesAuthJson(pin,host,nonce(90),pin,pair.getPrivate());
        Map<String,Object> files=OfficeAuth.parseMessage(signed.getBytes(StandardCharsets.UTF_8));
        check("files-v2".equals(files.get("codec"))&&files.size()==4,"Invalid file challenge shape");
        Signature verify=Signature.getInstance("SHA256withRSA");verify.initVerify(pair.getPublic());
        verify.update(("LRO1\n"+host+"\n"+nonce(90)+"\nfiles-v2").getBytes(StandardCharsets.UTF_8));
        check(verify.verify(Base64.getUrlDecoder().decode((String)files.get("signature"))),"File authentication reused desktop signature");
        System.out.println("OfficeChannelsTest passed: authenticated binding, pause/resume ordering, Mac surface replacement, fresh presentation, role isolation and bounded fallback");
    }
}
