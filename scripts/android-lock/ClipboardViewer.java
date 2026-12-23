package com.limelight.control;

import android.content.Context;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;
import java.util.function.BooleanSupplier;

/** Run the reviewed Android paste path against the same private board as the Windows viewer. */
public final class ClipboardViewer implements OfficeConnection.Listener {
    private static final String LOOPBACK = "127.0.0.1";
    private final OfficeConnection link;
    private final OfficeFrameOrder order = new OfficeFrameOrder();
    private final LinkedBlockingQueue<Runnable> ui = new LinkedBlockingQueue<>();
    private volatile boolean failed;

    private ClipboardViewer(Context context, int port, PcIdentity.Entry peer) {
        if (!LOOPBACK.equals(peer.host)) throw new IllegalArgumentException("isolated peer required");
        link = new OfficeConnection(context, LOOPBACK, peer.pin, this,
                (channel, host, pin, notify) -> OfficeChannel.connect(channel, LOOPBACK, pin, notify, port));
        link.configurePolicy("office", 1024);
        link.setSavedPcPeer((fp, nonce, codec, parent) ->
                PcIdentity.open(context, LOOPBACK, peer.pin, peer.client).auth(fp, nonce, codec, parent),
                true, PcIdentity.clipboardSession(peer.client));
    }

    @Override public void onReady(int width, int height) {
        if (!link.isMacPeer() || !link.isVersion4() || width != 128 || height != 64) failed = true;
        order.enablePcVisuals();
    }

    @Override public void onFrame(OfficeFrame frame) {
        try {
            order.accept(frame);
            if (frame.last) link.acknowledgeFrame(frame.sequence);
        } catch (IOException error) {
            failed = true;
        }
    }

    @Override public void onError(String stage, int code, String message) { failed = true; }
    @Override public void onClosed() { failed = true; }

    private void await(String stage, BooleanSupplier ready) throws Exception {
        long end = System.nanoTime() + TimeUnit.SECONDS.toNanos(6);
        while (!ready.getAsBoolean()) {
            if (failed || System.nanoTime() >= end) throw new IOException("failed at " + stage);
            Runnable next = ui.poll(10, TimeUnit.MILLISECONDS);
            if (next != null) next.run();
        }
        if (failed) throw new IOException("failed at " + stage);
    }

    private void verify(Path session, boolean shortcuts) throws Exception {
        link.start();
        try {
            await("first frame", () -> Files.isRegularFile(session.resolve("ack")) && link.isInputChannelReady());
            if (!link.canPasteLocal()) throw new IOException("missing clipboard grant");
            for (int index = 0; index < 4; index++) {
                // The receiver performs a local menu copy after the first V-down.
                // Only the last request is a new mobile copy of the same text.
                Path observed = session.resolve("pasted-" + index);
                if (shortcuts && index == 1) {
                    // Losing focus must consume the shortcut without pressing V. A temporarily
                    // unreadable mobile revision is not evidence of a newer mobile copy.
                    if (!link.pasteIfConfirmed(1, () -> false, () -> failed = true, note -> failed = true)
                            || !link.pasteIfConfirmed(-1, () -> true, null, note -> failed = true)) {
                        throw new IOException("shortcut lost desktop precedence");
                    }
                } else {
                    if (shortcuts && index == 3
                            && link.pasteIfConfirmed(2, () -> false, null, note -> failed = true)) {
                        throw new IOException("new mobile revision ignored");
                    }
                    link.pasteLocal("  A中\r\n\n\n\t🙂  ", index == 3 ? 2 : 1, ui::add, () -> true, note -> failed = true);
                }
                await("paste " + index, () -> Files.isRegularFile(observed));
            }
            Files.createFile(session.resolve("done"));
            System.out.println("Android JVM: 4 paste chords, host menu copy, same-text new revision");
            if (shortcuts) System.out.println("Android JVM: focus loss and unavailable revision checked");
        } finally {
            link.close();
        }
    }

    public static void main(String[] args) throws Exception {
        Path session = Path.of(args[0]);
        Context context = new Context(session.toFile());
        int port = Integer.parseInt(Files.readString(session.resolve("port")));
        new ClipboardViewer(context, port, LockViewer.pair(session, context, port))
                .verify(session, args.length > 1 && args[1].equals("shortcuts"));
    }
}
