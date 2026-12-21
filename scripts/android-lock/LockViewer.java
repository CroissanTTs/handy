package com.limelight.control;

import android.content.Context;
import java.awt.image.BufferedImage;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.concurrent.TimeUnit;
import java.util.function.BooleanSupplier;
import javax.imageio.ImageIO;

/** Headless Android transport. Only the in-memory Swift test host may approve this pairing. */
public final class LockViewer implements OfficeConnection.Listener {
    private static final String LOOPBACK = "127.0.0.1";
    private final Path session;
    private final OfficeConnection link;
    private final OfficeFrameOrder order = new OfficeFrameOrder();
    private volatile String failure;
    private volatile int shown;
    private volatile boolean paused, resumed;
    private volatile int batches, videoFrames;
    private final String policy;
    private int color = -1;

    private LockViewer(Path session, Context context, int port, PcIdentity.Entry peer, String policy) {
        this.policy = policy;
        this.session = session;
        require(LOOPBACK.equals(peer.host), "unexpected address");
        link = new OfficeConnection(context, LOOPBACK, peer.pin, this,
                (channel, host, pin, notify) -> OfficeChannel.connect(channel, LOOPBACK, pin, notify, port));
        link.configurePolicy(policy, "office".equals(policy) ? 1024 : 4096);
        link.setSavedPcPeer((fp, nonce, codec, parent) ->
                PcIdentity.open(context, LOOPBACK, peer.pin, peer.client).auth(fp, nonce, codec, parent), true);
    }

    private static void require(boolean ok, String stage) {
        if (!ok) throw new IllegalStateException(stage);
    }

    private void await(String phase, BooleanSupplier ready) throws Exception {
        long end = System.nanoTime() + TimeUnit.SECONDS.toNanos(9);
        while (!ready.getAsBoolean()) {
            if (failure != null) throw new IOException(failure);
            require(System.nanoTime() < end, "timed out at " + phase + " after " + shown + " surfaces");
            Thread.sleep(20);
        }
    }

    private void waitFor(String name) throws Exception {
        await(name, () -> Files.isRegularFile(session.resolve(name)));
    }

    @Override public boolean canDecodePcVideo() { return !"office".equals(policy); }

    // Only one full-frame change between source resets. There must not be a
    // reference to a previous protected surface. No bitstream is written to disk.
    @Override public void onVideo(OfficeVideoFrame frame) {
        try {
            order.acceptVideo(frame.sequence, frame.width, frame.height, frame.reset);
            require(frame.reset && frame.regionWidth == 0, "non-independent video picture");
            Process sink = new ProcessBuilder(System.getenv("HANDY_TEST_FFMPEG"), "-loglevel", "error",
                    "-threads", "1", "-filter_threads", "1", "-f", "h264", "-i", "pipe:0",
                    "-frames:v", "1", "-vf", "scale=1:1:flags=area", "-pix_fmt", "rgb24",
                    "-threads", "1", "-f", "rawvideo", "pipe:1")
                    .redirectError(ProcessBuilder.Redirect.DISCARD).start();
            try {
                try (var out = sink.getOutputStream()) { out.write(frame.data); }
                require(sink.waitFor(4, TimeUnit.SECONDS) && sink.exitValue() == 0, "AVC decode failed");
                try (var in = sink.getInputStream()) {
                    byte[] rgb = in.readNBytes(4);
                    require(rgb.length == 3, "missing AVC sample");
                    videoFrames++;
                    present(frame.sequence, (rgb[0] & 255) << 16 | (rgb[1] & 255) << 8 | (rgb[2] & 255),
                            frame.width, frame.height);
                }
            } finally {
                if (sink.isAlive()) sink.destroyForcibly();
            }
        } catch (Exception error) {
            failure = "video after " + shown + " (" + error.getClass().getSimpleName() + ")";
            link.close();
        }
    }

    @Override public void onReady(int width, int height) {
        require(link.isMacPeer() && link.isVersion4() && width == 960 && height == 540,
                "expected a Mac with split input and a waiting card");
        require(link.pcVideoNegotiated() == canDecodePcVideo(), "unexpected video policy");
        order.enablePcVisuals();
        if (link.pcVideoNegotiated()) order.enablePcVideoPatches(true);
    }

    @Override public void onDisplayPaused(boolean value, long epoch) {
        order.resetForResume();
        paused = value;
    }

    @Override public void onDisplayResumed(long epoch) { resumed = true; }

    // Each synthetic surface has one solid color. Verify actual pixels, including
    // the first screen after the cover, before acknowledging the final batch.
    private int sample(OfficeFrame.Patch patch) throws IOException {
        if (patch.source == 257) {
            byte[] rgb = patch.rgb(null);
            return (rgb[0] & 255) << 16 | (rgb[1] & 255) << 8 | (rgb[2] & 255);
        }
        BufferedImage image = ImageIO.read(new ByteArrayInputStream(patch.png));
        require(image != null && image.getWidth() == patch.width && image.getHeight() == patch.height, "bad image");
        return image.getRGB(image.getWidth() / 2, image.getHeight() / 2) & 0xffffff;
    }

    // This optional fixture renders real app-generated covers on a test-only
    // socket. Compare the synthetic title pixels in memory; never infer a
    // session state from an image in the product or persist an image here.
    private boolean covers, reference;
    private int sources;
    private final java.util.Set<java.util.BitSet> titles = new java.util.HashSet<>();
    private java.util.BitSet title;

    private void receiveCover(OfficeFrame frame) throws IOException {
        int next = shown + 1;
        boolean card = reference ? next != 4 && next != 9 : next == 1 || next == 3 || next == 4;
        boolean login = !reference && next == 5;
        int w = card ? 960 : login ? 480 : 128;
        int h = card ? 540 : login ? 270 : 64;
        require(next <= (reference ? 9 : 6) && w == frame.width && h == frame.height,
                "unexpected cover geometry or extra frame");
        if (order.accept(frame)) {
            sources++;
            require(frame.reset && frame.copies.isEmpty(), "source changed without an independent frame");
            title = new java.util.BitSet();
        }
        for (OfficeFrame.Patch p : frame.patches) {
            byte[] rgb = p.source == 0 ? null : p.rgb(null);
            BufferedImage image = rgb == null ? ImageIO.read(new ByteArrayInputStream(p.png)) : null;
            require(rgb != null || (image != null && image.getWidth() == p.width && image.getHeight() == p.height),
                    "invalid synthetic surface");
            if (!card) continue;
            for (int y = Math.max(0, 245 - p.y); y < Math.min(305 - p.y, p.height); y++) {
                for (int x = 0; x < p.width; x++) {
                    int green = rgb == null ? image.getRGB(x, y) >> 8 & 255 : rgb[(y*p.width+x)*3+1] & 255;
                    if (green > 185) title.set((p.y + y - 245) * w + p.x + x);
                }
            }
        }
        if (frame.last) {
            if (card) {
                require(title.cardinality() > 150, "empty cover");
                for (var previous : titles) {
                    var difference = (java.util.BitSet) previous.clone();
                    difference.xor(title);
                    require(difference.cardinality() > 150, "repeated cover");
                }
                titles.add(title);
            }
            link.acknowledgeFrame(frame.sequence);
            shown = next;
        }
    }

    private void verifyReferences(boolean displayOnly) throws Exception {
        covers = reference = true;
        link.setDisplayOnly(displayOnly);
        String role = displayOnly ? "view" : "control";
        waitFor(role + "-start");
        link.start();
        try {
            for (int n = 1; n <= 9; n++) {
                final int step = n;
                await(role + "-" + step, () -> shown == step && (displayOnly || link.isInputChannelReady()));
                require(!displayOnly || !link.isInputChannelReady(), "view-only input became ready");
                Files.createFile(session.resolve(role + "-ack-" + step));
            }
            waitFor(role + "-done");
            require(failure == null && titles.size() == 7 && shown == 9 && sources == 9,
                    "expected seven independent protection cards and two desktop returns");
            System.out.println("Android " + role + ": 9 frames acknowledged, 8 source changes, 7 covers, 2 desktop returns");
        } finally {
            link.close();
        }
    }

    private void verifyCovers() throws Exception {
        covers = true;
        waitFor("locked");
        link.start();
        try {
            await("wake-only", () -> shown == 1 && link.isInputChannelReady());
            click();
            link.sendUtf8Text("stale");
            Files.createFile(session.resolve("first"));
            await("desktop", () -> shown == 2 && link.isInputChannelReady());
            waitFor("desktop-ready");
            link.sendUtf8Text("resumed");
            await("checking", () -> shown == 3 && link.isInputChannelReady());
            Files.createFile(session.resolve("waiting"));
            await("retry", () -> shown == 4 && link.isInputChannelReady());
            waitFor("retry-ready");
            click();
            await("view-only", () -> shown == 5 && link.isInputChannelReady());
            waitFor("login-ready");
            link.sendUtf8Text("stale");
            click();
            Files.createFile(session.resolve("viewed"));
            await("second desktop", () -> shown == 6 && link.isInputChannelReady());
            waitFor("second-ready");
            link.sendUtf8Text("resumed");
            waitFor("done");
            require(failure == null && titles.size() == 3 && shown == 6, "lost lock cover");
            System.out.println("Android JVM: 3 different Mac covers, view-only sample, 2 desktop returns");
        } finally {
            link.close();
        }
    }

    @Override public void onFrame(OfficeFrame frame) {
        try {
            if (covers) { receiveCover(frame); return; }
            if (order.accept(frame)) color = -1;
            for (OfficeFrame.Patch patch : frame.patches) {
                if (color == -1 && patch.png.length > 0) color = sample(patch);
            }
            if (frame.last) present(frame.sequence, color, frame.width, frame.height);
        } catch (IOException | RuntimeException error) {
            failure = "frame " + shown + " (" + error.getClass().getSimpleName() + ")";
            link.close();
        }
    }

    private void present(long sequence, int rgb, int width, int height) {
        int next = shown;
        if (rgb >= 0) {
            int r = rgb >> 16, g = rgb >> 8 & 255, b = rgb & 255;
            int surface = r > 160 && g < 90 && b < 90 ? 1 :
                    g > 160 && r < 90 && b < 90 ? 2 :
                    r > 160 && g > 160 && b < 90 ? 3 :
                    r > 160 && b > 160 && g < 90 ? 4 :
                    b > 160 && r < 90 && g < 90 ? 5 : -1;
            require(surface == shown || surface == shown + 1, "out-of-order or blank picture");
            require(surface == 5 ? width == 1024 && height == 640 : width == 960 && height == 540,
                    "wrong surface geometry");
            if (surface != shown) {
                if (surface == 2 || surface == 5) link.sendUtf8Text("stale");
                next = surface;
            }
        }
        batches++;
        link.acknowledgeFrame(sequence);
        shown = next;
    }

    @Override public void onError(String stage, int code, String message) { failure = "connection " + stage + " " + code; }
    @Override public void onClosed() { if (failure == null) failure = "closed"; }

    private void click() {
        link.positionForAction(40, 30);
        link.sendMouseButtonDown((byte) 1);
        link.sendMouseButtonUp((byte) 1);
    }

    private void verify(boolean idle) throws Exception {
        waitFor("locked");
        link.start();
        try {
            await("cover", () -> shown == 1 && link.isInputChannelReady());
            click();
            await("login", () -> shown == 2);
            waitFor("login-ready");
            click();
            link.sendKeyboardInput((short) 0x8009, (byte) 3, (byte) 0, (byte) 0);
            link.sendKeyboardInput((short) 0x8009, (byte) 4, (byte) 0, (byte) 0);
            link.sendUtf8Text("sample");
            await("second login picture", () -> shown == 3);
            // Exercise both channels beyond the 20 s idle deadline. A static
            // picture needs heartbeat traffic, not duplicate images.
            if (idle) {
                int before = batches;
                Thread.sleep(21000);
                require(failure == null && batches == before && link.isInputChannelReady(), "idle login connection");
            }
            require(link.setDisplayPaused(true), "pause not negotiated");
            await("pause", () -> paused);
            waitFor("resume");
            require(!link.isInputChannelReady() && shown == 3, "background input or frames");
            require(link.setDisplayPaused(false), "cannot resume");
            await("resumed login", () -> resumed && shown == 4 && link.isInputChannelReady());
            Files.createFile(session.resolve("changed"));
            waitFor("resumed-ready");
            link.sendUtf8Text("again");
            await("restored desktop", () -> shown == 5);
            waitFor("desktop-ready");
            link.sendUtf8Text("desktop");
            waitFor("done");
            require(failure == null, "unexpected disconnect");
            require(!policy.equals("video") || videoFrames > 0, "no AVC received in the video test");
            System.out.println("Android JVM: five surfaces, pause, resume, input and ACK passed, " +
                    policy + ", AVC frames " + videoFrames + ", idle test " + idle);
        } finally {
            link.close();
        }
    }

    public static void main(String[] args) throws Exception {
        ImageIO.setUseCache(false);
        Path session = Path.of(args[0]);
        Context context = new Context(session.toFile());
        int port = Integer.parseInt(Files.readString(session.resolve("port")));
        require(port > 1024 && port <= 65535 && PcIdentity.saved(context).isEmpty(), "isolated test host required");
        PcPairing pairing = new PcPairing(context, LOOPBACK, port);
        pairing.run(code -> {
            Path tmp = Files.writeString(session.resolve("pending"), code);
            Files.move(tmp, session.resolve("check"), StandardCopyOption.ATOMIC_MOVE);
            pairing.approve();
        });
        var peers = PcIdentity.saved(context);
        require(peers.size() == 1, "expected one disposable peer");
        LockViewer viewer = new LockViewer(session, context, port, peers.get(0), args[2]);
        if (args[1].equals("covers14")) {
            viewer.verifyCovers();
            for (boolean displayOnly : new boolean[]{true, false}) {
                new LockViewer(session, context, port, peers.get(0), args[2]).verifyReferences(displayOnly);
            }
        } else if (args[1].equals("covers")) viewer.verifyCovers();
        else viewer.verify(args[1].equals("idle"));
    }
}
