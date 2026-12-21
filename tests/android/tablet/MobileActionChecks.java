package com.limelight.control;

import android.util.TypedValue;
import android.view.View;
import android.view.ViewGroup;
import android.widget.EditText;
import android.widget.TextView;
import static org.junit.Assert.assertTrue;

/** Review the actual UI tree even when saving preview images is disabled. */
final class MobileActionChecks {
    private MobileActionChecks() {}

    static void verify(View view, String scene) {
        if (view.getVisibility() != View.VISIBLE || view.getAlpha() == 0f) return;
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
        assertTrue(description + " width " + view.getWidth(), view.getWidth() >= target);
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
