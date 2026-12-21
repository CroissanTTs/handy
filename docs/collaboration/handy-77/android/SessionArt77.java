package com.limelight.control;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.drawable.Drawable;
import android.os.Build;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageView;

import com.limelight.R;
import com.limelight.ui.HandyUi;

/** Reference binding for A-055. No network, permissions, input or keyboard ownership. */
final class SessionArt77 {
    private SessionArt77() {}

    // The signal is a semantic colour. Do not pass it through a theme tint.
    static int signal(int count) {
        switch (count) {
            case 4: return R.drawable.handy77_signal_4;
            case 3: return R.drawable.handy77_signal_3;
            case 2: return R.drawable.handy77_signal_2;
            case 1: return R.drawable.handy77_signal_1;
            default: return R.drawable.handy77_signal_0;
        }
    }

    // The shortcut editor uses virtual keys, the V board uses physical positions.
    static int direction(int key) {
        switch (key) {
            case 37: case 0x1cb: return R.drawable.handy77_left;
            case 38: case 0x1c8: return R.drawable.handy77_up;
            case 39: case 0x1cd: return R.drawable.handy77_right;
            case 40: case 0x1d0: return R.drawable.handy77_down;
            default: return 0;
        }
    }

    static ImageView picture(Context context, int drawable, int tint) {
        ImageView image = new ImageView(context);
        image.setScaleType(ImageView.ScaleType.FIT_CENTER);
        image.setImageResource(drawable);
        image.setColorFilter(tint, android.graphics.PorterDuff.Mode.SRC_IN);
        image.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        return image;
    }

    static final class Tool extends FrameLayout {
        private final HandyUi ui;
        private final FrameLayout plate;
        private final ImageView face, corner;
        private int art, badge;
        private boolean active;
        private final boolean handle;

        Tool(Context context, int icon, int mark, String label, boolean handle, Runnable action) {
            super(context);
            ui = HandyUi.of(context);
            this.handle = handle;
            plate = new FrameLayout(context);
            plate.setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
            int width = ui.dp(handle ? 32 : 36), height = ui.dp(handle ? 32 : 34);
            addView(plate, new LayoutParams(width, height, Gravity.CENTER));
            face = picture(context, icon, ui.ink);
            int edge = ui.dp(handle ? 18 : 20);
            plate.addView(face, new LayoutParams(edge, edge, Gravity.CENTER));
            corner = picture(context, 0, ui.onAccent);
            plate.addView(corner, new LayoutParams(ui.dp(15), ui.dp(15), Gravity.BOTTOM | Gravity.RIGHT));
            setBackground(ui.touch(0, 10, 0));
            setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_YES);
            ui.click(this, label, action);
            update(icon, mark, label, false);
        }

        void update(int icon, int mark, String label, boolean selected) {
            if (art == icon && badge == mark && active == selected && label.contentEquals(getContentDescription())) return;
            art = icon;
            badge = mark;
            active = selected;
            setSelected(selected);
            setContentDescription(label);
            if (Build.VERSION.SDK_INT >= 26) setTooltipText(label);
            boolean filled = handle || selected;
            plate.setBackground(filled ? ui.shape(ui.accent, handle ? 10 : 9, 0) : null);
            face.setImageResource(icon);
            face.setColorFilter(filled ? ui.onAccent : ui.ink, android.graphics.PorterDuff.Mode.SRC_IN);
            corner.setVisibility(mark == 0 ? GONE : VISIBLE);
            if (mark != 0) {
                corner.setImageResource(mark);
                corner.setColorFilter(selected ? ui.accent : ui.onAccent, android.graphics.PorterDuff.Mode.SRC_IN);
                corner.setBackground(ui.shape(selected ? ui.panel : ui.accent, 8, 0));
            }
        }

        @Override public CharSequence getAccessibilityClassName() {
            return Button.class.getName();
        }
    }

    // Keep the RC13 Button path for quick keys, so its widths and input guards still apply.
    static final class Key extends Button {
        private Drawable icon;
        private final int size;

        Key(Context context) {
            super(context);
            size = HandyUi.of(context).dp(20);
        }

        void glyph(int id, String description) {
            icon = getContext().getDrawable(id).mutate();
            setContentDescription(description);
            if (Build.VERSION.SDK_INT >= 26) setTooltipText(description);
            setFocusable(true);
            invalidate();
        }

        @Override protected void onDraw(Canvas canvas) {
            if (icon == null) {
                super.onDraw(canvas);
                return;
            }
            int x = (getWidth() - size) / 2, y = (getHeight() - size) / 2;
            icon.setBounds(x, y, x + size, y + size);
            icon.setTint(getCurrentTextColor());
            icon.draw(canvas);
        }
    }
}
