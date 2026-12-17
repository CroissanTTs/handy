package com.limelight.control;

import android.app.Activity;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.graphics.Rect;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Log;
import android.view.PixelCopy;
import android.view.View;
import android.view.WindowManager;
import android.widget.FrameLayout;

import java.io.DataInputStream;
import java.util.ArrayList;
import java.util.List;

/**
 * Own application, no permissions. Submit only bundled synthetic samples to the
 * shipping decoder, filter and TextureView, then measure a 16x16 patch of this
 * activity's own window. No image leaves the process.
 */
public final class SyntheticVideoActivity extends Activity {
    private static final String TAG = "HandyPixelTest";
    private final Handler handler = new Handler(Looper.getMainLooper());
    private SpatialVideoLayer layer;
    private OfficeVideoSurface surface;
    private final List<OfficeVideoFrame> frames = new ArrayList<>();
    private long started;
    private int rendered, retries, checked, misses, highest;
    private boolean ended;
    private int mode;
    private boolean holdFilter;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_FULLSCREEN |
                View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY |
                View.SYSTEM_UI_FLAG_LAYOUT_STABLE | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN |
                View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
        mode = getIntent().getIntExtra("mode", 0);
        // Synthetic colors only. This isolates filter correctness from the
        // shipping performance guard on a slow software-rendered emulator.
        holdFilter = getIntent().getBooleanExtra("holdFilter", false);
        if (mode < 0 || mode > 3) { finish(); return; }
        surface = new OfficeVideoSurface(this);
        layer = new SpatialVideoLayer(this);
        layer.addView(surface, new FrameLayout.LayoutParams(-1,-1));
        setContentView(layer);
        String name = mode == 0 ? "native.dat" : "compact.dat";
        try (DataInputStream stream = new DataInputStream(getAssets().open(name))) {
            int count = stream.readInt();
            if (count < 1 || count > 150) throw new IllegalArgumentException();
            for (int i = 0; i < count; i++) {
                int size = stream.readInt();
                if (size < 24 || size > 1048576) throw new IllegalArgumentException();
                byte[] bytes = new byte[size];
                stream.readFully(bytes);
                frames.add(OfficeVideoFrame.parse(bytes, mode != 0));
            }
        } catch (Exception error) {
            end("parse " + error.getClass().getSimpleName() + " " + error.getMessage());
            return;
        }
        handler.postDelayed(() -> {
            if (ended) return;
            started = SystemClock.elapsedRealtime();
            layer.setMode(mode);
            Log.i(TAG,"start mode=" + mode + " size=" + layer.getWidth()+"x"+layer.getHeight() +
                    " hardware=" + layer.isHardwareAccelerated() + " fixed=" + holdFilter);
            next();
        },500);
        handler.postDelayed(() -> end("deadline"), 60000);
    }

    private void next() {
        if (ended) return;
        if (rendered == frames.size()) {
            end(misses == 0 && checked >= 3 ? "ok" : "pixel-mismatch");
            return;
        }
        OfficeVideoFrame frame = frames.get(rendered);
        surface.fit(frame.width,frame.height,frame.streamWidth,frame.streamHeight);
        layer.geometry(frame);
        if (rendered == 0) Log.i(TAG,"filter " + layer.detail());
        surface.submit(frame, new OfficeVideoSurface.Callback() {
            @Override public void onPresentationTime(long ms) {
                highest = Math.max(highest,(int)ms);
                if (!holdFilter) layer.presented(ms);
            }
            @Override public void onPresentationDelayed() {
                if (!holdFilter) handler.post(layer::presentationDelayed);
            }
            @Override public void onSoftwareRetry(String stage) {
                retries++;
                Log.i(TAG,"retry " + stage);
            }
            @Override public void onFailure() { onFailure("decode"); }
            @Override public void onFailure(String stage) { handler.post(() -> end("failed " + stage)); }
            @Override public void onCancelled() { handler.post(() -> end("cancelled")); }
            @Override public void onRendered(long sequence) {
                handler.post(() -> {
                    if (ended) return;
                    if (frame.sequence != sequence) { end("order"); return; }
                    int index = rendered++;
                    if (index % 4 == 0 || rendered == frames.size()) {
                        // Wait for the GPU to compose the latched texture before checking.
                        layer.postOnAnimation(() -> layer.postOnAnimation(() -> inspect(index,0)));
                    } else next();
                });
            }
        });
    }

    private void inspect(int index,int attempt) {
        if (ended || isDestroyed()) return;
        int[] xy = new int[2];
        layer.getLocationInWindow(xy);
        int x = xy[0]+layer.getWidth()/2, y = xy[1]+layer.getHeight()/2;
        Bitmap bitmap = Bitmap.createBitmap(16,16,Bitmap.Config.ARGB_8888);
        PixelCopy.request(getWindow(), new Rect(x-8,y-8,x+8,y+8),bitmap, result -> {
            int color = bitmap.getPixel(8,8);
            bitmap.recycle();
            if (ended) return;
            boolean red = (index/4)%2 == 0;
            int channel = Color.red(color) - Color.blue(color);
            if (result != PixelCopy.SUCCESS || (red ? channel < 60 : channel > -60)) {
                if (attempt < 3) {
                    handler.postDelayed(() -> inspect(index,attempt+1),60);
                    return;
                }
                ++misses;
                Log.i(TAG,"mismatch frame=" + index + " result=" + result + " color=" + Integer.toHexString(color));
            }
            checked++;
            next();
        }, handler);
    }

    private void end(String outcome) {
        if (ended) return;
        ended = true;
        handler.removeCallbacksAndMessages(null);
        Log.i(TAG, "done mode=" + mode + " frames=" + rendered + "/" + frames.size() +
                " elapsed=" + (SystemClock.elapsedRealtime()-started) + " maxLatch=" + highest +
                " checks=" + checked + " mismatches=" + misses + " retries=" + retries +
                " final=" + layer.detail() + " status=" + outcome);
        surface.close();
        finish();
    }
    @Override protected void onDestroy() {
        ended = true;
        handler.removeCallbacksAndMessages(null);
        if (surface != null) surface.close();
        super.onDestroy();
    }
}
