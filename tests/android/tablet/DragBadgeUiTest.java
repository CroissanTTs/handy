package com.limelight.control;

import android.app.Activity;
import android.app.Application;
import android.os.SystemClock;
import android.view.HapticFeedbackConstants;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;

import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.List;
import static org.junit.Assert.*;

/** Apple A-041 rev. 3. The real views use the same bundled tokens as the APK. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = {21, 28, 34, 35}, application = Application.class)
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

    @Test @Config(sdk=34,qualifiers="sw390dp-w390dp-h820dp-port-mdpi")
    @org.robolectric.annotation.GraphicsMode(org.robolectric.annotation.GraphicsMode.Mode.NATIVE)
    public void badgeOnSyntheticCanvas() throws Exception {
        drawBadge(390);
        drawBadge(1180);
    }
    private void drawBadge(int width) throws Exception {
        badge.setDragging(true);
        size(width,820);
        TextView view=bubble();
        checkPlacement(view);
        assertEquals(108,view.getWidth());
        assertEquals(42,view.getHeight());
        // A horizontally scrolling single-line TextView resolves centre alignment
        // during pre-draw, after the overlay positions it. Do not capture before it.
        int left=view.getLeft(),top=view.getTop();
        view.getViewTreeObserver().dispatchOnPreDraw();
        android.graphics.Bitmap frame=android.graphics.Bitmap.createBitmap(width,820,android.graphics.Bitmap.Config.ARGB_8888);
        try {
            android.graphics.Canvas canvas=new android.graphics.Canvas(frame);
            canvas.drawColor(0xff415064);
            // Mirror the parent-to-child canvas transform, including TextView's scroll.
            canvas.translate(left-view.getScrollX(),top-view.getScrollY());
            view.draw(canvas);
            int ink=0;
            for(int y=top+5;y<top+37;y++)for(int x=left+18;x<left+90;x++)
                if(android.graphics.Color.red(frame.getPixel(x,y))>170)ink++;
            assertTrue("No badge text, ink="+ink+", baseline="+view.getBaseline()+
                    ", scroll="+view.getScrollX()+"/"+view.getScrollY()+
                    ", layout="+view.getLayout().getWidth()+", left="+view.getLayout().getLineLeft(0)+
                    ", color="+Integer.toHexString(view.getCurrentTextColor()),ink>30);
            String path=System.getProperty("handyTabletFrames");
            if(path!=null) {
                java.io.File dir=new java.io.File(path);
                if(!dir.isDirectory())assertTrue(dir.mkdirs());
                try(var output=new java.io.FileOutputStream(new java.io.File(dir,"drag-"+width+".png"))) {
                    assertTrue(frame.compress(android.graphics.Bitmap.CompressFormat.PNG,100,output));
                }
            }
        } finally {frame.recycle();}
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

    private TrackpadInput wiredInput(List<String> edges) {
        TrackpadInput input = new TrackpadInput(new TrackpadInput.Sink() {
            @Override public void button(int key, boolean down) { edges.add(key + (down ? "+" : "-")); }
            @Override public void scroll(int v, int h) { fail("unexpected wheel"); }
            @Override public void move(int dx, int dy) {}
        });
        input.setReady(true);
        new TrackpadTouch(pad, input);
        return input;
    }

    @Test public void heldLeftRequiresMotionAndSurvivesATransferToTheDragLock() {
        List<String> edges = new ArrayList<>();
        TrackpadInput input = wiredInput(edges);
        for (int[] screen : new int[][]{{390,820}, {820,390}, {800,1232}, {1232,800}}) {
            size(screen[0], screen[1]);
            for (boolean accepts : new boolean[]{true,false}) {
                pad.accepted = accepts;
                int before = pad.requests;
                edges.clear();
                input.setManualButton(3, true);
                input.pointerMoved();
                input.setManualButton(3, false);
                input.setManualButton(1, true);
                assertEquals(before, pad.requests);
                input.pointerMoved();
                input.pointerMoved();
                input.toggleDrag();
                input.setManualButton(1, false);
                assertEquals(before + 1, pad.requests);
                assertEquals(List.of("3+","3-","1+"), edges);
                controller.windowFocusChanged(false);
                assertEquals(List.of("3+","3-","1+","1-"), edges);
                controller.windowFocusChanged(true);
                assertEquals(before + 1, pad.requests);
                assertFalse(input.isDragging());
            }
        }
    }

    @Test public void quietHoldArmsOnlyAndASecondFingerOrRevocationReleasesTheDrag() {
        List<String> edges = new ArrayList<>();
        TrackpadInput input = wiredInput(edges);
        input.setFullScreen(true);
        for (boolean revoke : new boolean[]{false,true}) {
            edges.clear();
            int before = pad.requests;
            long start = SystemClock.uptimeMillis(), held = start + input.longPressDelayMs();
            input.begin(0, 20, 75, start);
            input.advanceTime(held);
            assertTrue(input.holdRecognized(held));
            assertEquals(before, pad.requests);
            assertTrue(edges.isEmpty());
            input.move(new int[]{0}, new float[]{84}, new float[]{75}, held + 1);
            assertEquals(List.of("1+"), edges);
            assertEquals(before + 1, pad.requests);
            if (revoke) input.setReady(false);
            else input.changePointers(new int[]{0,1}, new float[]{84,100}, new float[]{75,76}, held + 2);
            assertFalse(input.isDragging());
            assertEquals(List.of("1+","1-"), edges);
            input.cancelAll();
            assertEquals(2, edges.size());
            assertEquals(before + 1, pad.requests);
        }
    }

    private void contacts(TrackpadTouch touch,long t,int elapsed,int action,float... points) {
        float density=pad.getResources().getDisplayMetrics().density;
        int n=points.length/3;
        MotionEvent.PointerProperties[] ids=new MotionEvent.PointerProperties[n];
        MotionEvent.PointerCoords[] coords=new MotionEvent.PointerCoords[n];
        for(int i=0;i<n;i++) {
            ids[i]=new MotionEvent.PointerProperties();
            ids[i].id=(int)points[3*i];
            ids[i].toolType=MotionEvent.TOOL_TYPE_FINGER;
            coords[i]=new MotionEvent.PointerCoords();
            coords[i].x=points[3*i+1]*density;
            coords[i].y=points[3*i+2]*density;
            coords[i].pressure=1f;
        }
        MotionEvent event=MotionEvent.obtain(t,t+elapsed,action,n,ids,coords,0,0,1f,1f,0,0,
                android.view.InputDevice.SOURCE_TOUCHSCREEN,0);
        try {touch.touch(event,TrackpadInput.LEFT);} finally {event.recycle();}
    }

    @Test public void m26UnevenMotionEventsScrollOrZoomWithoutSendingAnyTap() {
        for(boolean direct:new boolean[]{false,true}) {
            List<Integer> wheel=new ArrayList<>();
            List<Float> zoom=new ArrayList<>();
            List<Float> targets=new ArrayList<>();
            TrackpadInput input=new TrackpadInput(new TrackpadInput.Sink(){
                public void button(int key,boolean down){fail("two-finger movement clicked");}
                public void move(int x,int y){fail("two-finger movement moved cursor");}
                public void scroll(int y,int x){assertEquals(0,x);wheel.add(y);}
            },(fx,fy,tx,ty,scale)->zoom.add(scale));
            input.setFullScreen(true);input.setDesktopScroll(true);
            if(direct)input.setDirect((x,y)->{targets.add(x);targets.add(y);return true;});
            input.setReady(true);
            TrackpadTouch touch=new TrackpadTouch(pad,input);
            long t=android.os.SystemClock.uptimeMillis();
            contacts(touch,t,0,MotionEvent.ACTION_DOWN,7,140,200);
            contacts(touch,t,1,MotionEvent.ACTION_POINTER_DOWN|(1<<MotionEvent.ACTION_POINTER_INDEX_SHIFT),
                    7,140,200,8,220,200);
            contacts(touch,t,18,MotionEvent.ACTION_MOVE,8,223,200,7,137,208);
            assertTrue(zoom.isEmpty()&&wheel.isEmpty()&&targets.isEmpty());
            contacts(touch,t,35,MotionEvent.ACTION_MOVE,7,136,212,8,224,212);
            contacts(touch,t,52,MotionEvent.ACTION_POINTER_UP,8,226,224,7,134,224);
            contacts(touch,t,69,MotionEvent.ACTION_UP,7,134,226);
            assertEquals(List.of(60,60),wheel);
            assertEquals(direct?List.of(180f,200f):List.of(),targets);
            assertTrue(zoom.isEmpty());
            wheel.clear();targets.clear();
            t+=100;
            contacts(touch,t,0,MotionEvent.ACTION_DOWN,7,140,200);
            contacts(touch,t,1,MotionEvent.ACTION_POINTER_DOWN,8,220,200,7,140,200);
            contacts(touch,t,18,MotionEvent.ACTION_MOVE,7,132,200,8,228,200);
            contacts(touch,t,35,MotionEvent.ACTION_MOVE,7,132,224,8,228,224);
            contacts(touch,t,52,MotionEvent.ACTION_POINTER_UP,8,228,224,7,132,224);
            contacts(touch,t,69,MotionEvent.ACTION_UP,7,132,224);
            assertEquals(1.2f,zoom.get(0),.0001f);
            assertTrue(wheel.isEmpty()&&targets.isEmpty());
        }
    }

    @Test public void actualGestureBubbleAndHaptic() throws Exception {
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
