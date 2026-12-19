package com.limelight.control;

import android.app.Activity;
import android.os.SystemClock;
import android.view.HapticFeedbackConstants;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;

import com.limelight.ui.HandyUi;

import org.json.JSONObject;
import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;

import java.io.InputStream;
import java.lang.reflect.Field;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import static org.junit.Assert.*;

/** Optional Android RC 9 review fixture. Use JUnit 4, Robolectric and the shared tokens.json. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = {21, 28, 34, 35}, manifest = Config.NONE)
public class DragBadgeUiTest {
    private ActivityController<Activity> controller;
    private ViewGroup area;
    private Pad pad;
    private int cancelled;
    private DragBadge badge;

    static class Pad extends View {
        int requests, touches;
        boolean accepted;
        Pad(Activity activity) { super(activity); }
        @Override public boolean performHapticFeedback(int kind) {
            assertEquals(HapticFeedbackConstants.LONG_PRESS, kind);
            requests++;
            return accepted;
        }
        @Override public boolean onTouchEvent(MotionEvent event) {
            touches++;
            return true;
        }
    }

    @Before public void setUp() throws Exception {
        controller = Robolectric.buildActivity(Activity.class).setup();
        Activity activity = controller.get();
        controller.windowFocusChanged(true);
        area = activity.findViewById(android.R.id.content);
        pad = new Pad(activity);
        activity.setContentView(pad);
        badge = new DragBadge(pad, () -> {
            cancelled++;
            badge.setDragging(false);
        });
        size(390, 820);
        assertTrue(pad.isAttachedToWindow());
    }

    @After public void finish() {
        badge.setDragging(false);
        controller.pause().stop().destroy();
    }

    private TextView bubble() throws Exception {
        Field field = DragBadge.class.getDeclaredField("label");
        field.setAccessible(true);
        return (TextView) field.get(badge);
    }

    private void size(int w, int h) {
        float dp = area.getResources().getDisplayMetrics().density;
        int width = Math.round(w * dp), height = Math.round(h * dp);
        int exact = View.MeasureSpec.EXACTLY;
        area.measure(View.MeasureSpec.makeMeasureSpec(width, exact), View.MeasureSpec.makeMeasureSpec(height, exact));
        area.layout(0, 0, width, height);
    }

    private void checkPlacement(TextView label) {
        assertEquals("拖拽中", label.getText().toString());
        assertNotNull(label.getParent());
        assertFalse(label.isClickable());
        assertTrue(label.getWidth() > 0 && label.getHeight() > 0);
        assertTrue(label.getLeft() >= 0 && label.getRight() <= area.getWidth());
        assertTrue(Math.abs(label.getLeft() + label.getRight() - area.getWidth()) <= 1);
        assertTrue(label.getTop() >= 0 && label.getBottom() <= area.getHeight());
        float fraction = (label.getTop() + label.getBottom()) / (2f * area.getHeight());
        assertTrue("bubble fraction " + fraction, fraction >= .16 && fraction < .34);
    }

    @Test public void placementAndHitTesting() throws Exception {
        assertNull(bubble());
        badge.setDragging(true);
        TextView original = bubble();
        for (int[] viewport : new int[][] {{390,820},{820,390},{800,1232},{1232,800},{320,320}}) {
            size(viewport[0], viewport[1]);
            badge.setDragging(true);
            assertSame(original, bubble());
            checkPlacement(original);
            int before = pad.touches;
            for (int action : new int[]{MotionEvent.ACTION_DOWN, MotionEvent.ACTION_UP}) {
                long t = SystemClock.uptimeMillis();
                MotionEvent event = MotionEvent.obtain(t, t, action, original.getLeft() + 10, original.getTop() + 10, 0);
                assertTrue(area.dispatchTouchEvent(event));
                event.recycle();
            }
            assertEquals(before + 2, pad.touches);
        }
        badge.setDragging(false);
        badge.setDragging(false);
        assertNull(original.getParent());
        assertNull(bubble());
        assertEquals(0, cancelled);
    }

    @Test public void focusAndDetachCancelOnlyOnce() throws Exception {
        badge.setDragging(true);
        controller.windowFocusChanged(false);
        assertEquals(1, cancelled);
        assertNull(bubble());
        controller.windowFocusChanged(true);
        badge.setDragging(true);
        area.removeView(pad);
        assertEquals(2, cancelled);
        assertNull(bubble());
        badge.setDragging(true);
        assertNull(bubble());
        controller.windowFocusChanged(false);
        assertEquals(2, cancelled);
    }

    @Test public void actualGestureBubbleAndHaptic() throws Exception {
        try (InputStream stream = getClass().getResourceAsStream("/tokens.json")) {
            Field field = HandyUi.class.getDeclaredField("tokens");
            field.setAccessible(true);
            field.set(null, new JSONObject(new String(stream.readAllBytes(), StandardCharsets.UTF_8)));
        }
        List<Boolean> buttons = new ArrayList<>();
        TrackpadInput input = new TrackpadInput(new TrackpadInput.Sink() {
            @Override public void button(int key, boolean down) { assertEquals(1, key); buttons.add(down); }
            @Override public void scroll(int v, int h) { fail("unexpected wheel"); }
            @Override public void move(int dx, int dy) {}
        });
        input.setFullScreen(true);
        input.setDirect((x,y) -> true);
        input.setReady(true);
        TrackpadTouch touch = new TrackpadTouch(pad, input);
        for (boolean accepted : new boolean[]{false,true}) {
            pad.accepted = accepted;
            int before = pad.requests;
            long t = SystemClock.uptimeMillis();
            for (int i = 0; i < 4; i++) {
                MotionEvent event = MotionEvent.obtain(t, t + i * 25, i == 0 ? MotionEvent.ACTION_DOWN : MotionEvent.ACTION_MOVE, 20f + i * 60, 72f, 0);
                touch.touch(event, 1);
                event.recycle();
                assertEquals(before + (i == 0 ? 0 : 1), pad.requests);
            }
            assertTrue(input.isDragging());
            controller.windowFocusChanged(false);
            assertFalse(input.isDragging());
            controller.windowFocusChanged(true);
            assertEquals(before + 1, pad.requests);
        }
        assertEquals(List.of(true,false,true,false), buttons);
    }
}
