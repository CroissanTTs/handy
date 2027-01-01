package com.limelight.control;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.util.TypedValue;
import android.view.View;
import android.view.ViewGroup;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.TextView;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/** Review the actual UI tree even when saving preview images is disabled. */
final class MobileActionChecks {
    private MobileActionChecks() {}

    // Compare the rendered ink against the known vector at the same size and tint.
    // A plain arrow, a string fallback or an invisible image must fail the check.
    static void checkIcon(String label,ImageView icon,int expected) {
        checkIcon(label,icon,expected,icon.getColorFilter());
    }

    static void checkIcon(String label,ImageView icon,int expected,android.graphics.ColorFilter tint) {
        assertEquals(label,View.VISIBLE,icon.getVisibility());
        assertEquals(label,1f,icon.getAlpha(),0f);
        assertTrue(label+" missing vector",icon.getDrawable()!=null);
        int w=icon.getWidth(),h=icon.getHeight();
        assertTrue(label+" has no bounds",w>0&&h>0);
        ImageView sample=new ImageView(icon.getContext());
        sample.setScaleType(ImageView.ScaleType.FIT_CENTER);
        sample.setImageResource(expected);
        sample.setColorFilter(tint);
        sample.measure(View.MeasureSpec.makeMeasureSpec(w,View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(h,View.MeasureSpec.EXACTLY));
        sample.layout(0,0,w,h);
        Bitmap actual=Bitmap.createBitmap(w,h,Bitmap.Config.ARGB_8888);
        Bitmap reference=Bitmap.createBitmap(w,h,Bitmap.Config.ARGB_8888);
        try {
            // Compare the face only. The badge plate changes fill with selection.
            android.graphics.drawable.Drawable background=icon.getBackground();
            try {
                icon.setBackground(null);
                icon.draw(new Canvas(actual));
            } finally {
                icon.setBackground(background);
            }
            assertFalse(label+" has no ink",actual.sameAs(reference));
            sample.draw(new Canvas(reference));
            assertTrue(label+" does not match the reference vector",actual.sameAs(reference));
        } finally {
            reference.recycle();
            actual.recycle();
        }
    }

    // A weighted caption may be remeasured at its final width after its parent's
    // height was fixed. Check the actual last line, not just the touch target.
    private static void verifyText(TextView view,String scene) {
        android.text.Layout layout=view.getLayout();
        if(layout==null||view.getText().length()==0||layout.getLineCount()==0)return;
        int available=view.getHeight()-view.getCompoundPaddingTop()-view.getCompoundPaddingBottom();
        int width=view.getWidth()-view.getCompoundPaddingLeft()-view.getCompoundPaddingRight();
        if(available<=0||width<=0)return;
        int last=layout.getLineCount()-1;
        String detail=scene+" "+view.getClass().getSimpleName();
        assertTrue(detail+" last line clipped",layout.getLineBottom(last)<=available+1);
        for(int i=0;i<=last;i++) {
            float left=layout.getLineLeft(i)-view.getScrollX();
            float right=layout.getLineRight(i)-view.getScrollX();
            if(layout.getLineMax(i)>0)
                assertTrue(detail+" text off canvas at "+left+".."+right+" of "+width,
                        left>=-1.5f&&right<=width+1.5f);
            if(layout.getEllipsisCount(i)>0)continue; // Intentional abbreviation of long device names.
            assertTrue(detail+" line too wide",layout.getLineMax(i)<=width+1.5f);
        }
    }

    static void verify(View view, String scene) {
        if (view.getVisibility() != View.VISIBLE || view.getAlpha() == 0f) return;
        if(view instanceof TextView t&&!(view instanceof EditText)&&!(view instanceof LiveImeView))
            verifyText(t,scene);
        if (view instanceof ViewGroup group) {
            for (int i = 0; i < group.getChildCount(); i++) verify(group.getChildAt(i), scene);
        }
        if (!view.isClickable() || view.getImportantForAccessibility() == View.IMPORTANT_FOR_ACCESSIBILITY_NO
                || view.getImportantForAccessibility() == View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS) return;
        // Some containers consume taps on empty space to protect the remote desktop.
        // Their children, not those containers, are the named actions.
        if (view instanceof ViewGroup && !view.hasOnClickListeners()) return;
        boolean field = view instanceof EditText || view instanceof LiveImeView;
        String text = view instanceof TextView t ? t.getText().toString().trim() : "";
        String name = view.getContentDescription() == null ? "" : view.getContentDescription().toString().trim();
        String description = scene + " " + view.getClass().getSimpleName() + " " + (field ? "input" : text);
        int target = Math.round(TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, 44,
                view.getResources().getDisplayMetrics()));
        assertTrue(description + " height " + view.getHeight(), view.getHeight() >= target);
        int minimum=target;
        if(view instanceof DesktopKeyCap cap && cap.paged) {
            int gutter=Math.round(3*view.getResources().getDisplayMetrics().density);
            minimum=Math.min(target,(((View)view.getParent()).getWidth()-2*gutter)/10);
            assertTrue("paged key attached to an empty board",minimum>0);
        }
        assertTrue(description + " width " + view.getWidth(), view.getWidth() >= minimum);
        if (field || (view instanceof ViewGroup && !(view instanceof SessionArt77.Tool))) return;
        if (text.isEmpty()) {
            assertTrue(description + " missing accessible name", !name.isEmpty());
            // The directional Key draws its vector directly on its own canvas.
            if (view instanceof TextView button && !(view instanceof SessionArt77.Key)) {
                boolean drawn = false;
                for (var d : button.getCompoundDrawables()) if (d != null) drawn = true;
                assertTrue(description + " missing artwork for " + name, drawn);
            }
        } else {
            // The displayed Shift legend and a user's shortcut name are literal content.
            boolean shiftLegend = text.equals("⇧") && name.equals("Shift 键显示为符号");
            assertTrue(description + " uses a text symbol for an action",
                    shiftLegend || name.startsWith("执行快捷键，") || text.codePoints().anyMatch(Character::isLetterOrDigit));
        }
    }
}
