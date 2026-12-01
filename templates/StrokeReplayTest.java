package com.secondbuild.replay;

import android.app.Activity;
import android.os.SystemClock;
import android.view.InputDevice;
import android.view.MotionEvent;
import android.view.View;

import androidx.test.core.app.ActivityScenario;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;

import org.junit.Test;
import org.junit.runner.RunWith;

import java.util.Arrays;
import java.util.List;

/**
 * SecondBuild instrumentation template for synthetic pressure-curve stroke replay.
 *
 * <p>Copy this file into {@code app/src/androidTest/java/<your/package>/StrokeReplayTest.java},
 * update the package declaration and {@code TARGET_ACTIVITY}, and replace the sample points
 * with coordinates from your scenario.
 *
 * <p><strong>Note:</strong> This uses Android instrumentation ({@link MotionEvent#obtain}) to
 * inject synthetic pointer pressure and size curves for testing ink tapering logic. It is
 * instrumentation test verification, not physical stylus hardware input.
 */
@RunWith(AndroidJUnit4.class)
public class StrokeReplayTest {

    /** Replace with the Activity under test (e.g., MainActivity.class or NoteEditorActivity.class). */
    private static final Class<? extends Activity> TARGET_ACTIVITY = Activity.class;

    /** Single synthetic stroke sample with normalized stylus pressure [0..1] and touch size [0..1]. */
    public static final class StrokePoint {
        public final float x;
        public final float y;
        public final float pressure;
        public final float size;
        public final long offsetMs;

        public StrokePoint(float x, float y, float pressure, float size, long offsetMs) {
            this.x = x;
            this.y = y;
            this.pressure = pressure;
            this.size = size;
            this.offsetMs = offsetMs;
        }
    }

    @Test
    public void replayPressureCurveStroke() {
        List<StrokePoint> stroke = Arrays.asList(
                new StrokePoint(320f, 480f, 0.15f, 0.20f, 0L),
                new StrokePoint(420f, 500f, 0.55f, 0.45f, 16L),
                new StrokePoint(540f, 520f, 0.85f, 0.65f, 32L),
                new StrokePoint(660f, 540f, 0.90f, 0.70f, 48L),
                new StrokePoint(780f, 555f, 0.45f, 0.40f, 64L),
                new StrokePoint(880f, 565f, 0.12f, 0.15f, 80L)
        );

        try (ActivityScenario<? extends Activity> scenario = ActivityScenario.launch(TARGET_ACTIVITY)) {
            scenario.onActivity(activity -> {
                View targetView = activity.getWindow().getDecorView().findViewById(android.R.id.content);
                injectStroke(targetView, stroke);
            });
            InstrumentationRegistry.getInstrumentation().waitForIdleSync();
        }
    }

    /**
     * Dispatches an {@code ACTION_DOWN} -> {@code ACTION_MOVE}* -> {@code ACTION_UP} sequence
     * carrying {@link MotionEvent.PointerProperties} and {@link MotionEvent.PointerCoords}.
     */
    public static void injectStroke(View targetView, List<StrokePoint> points) {
        if (targetView == null) {
            throw new IllegalArgumentException("targetView must not be null");
        }
        if (points == null || points.size() < 2) {
            throw new IllegalArgumentException("At least 2 points are required to replay a stroke");
        }

        MotionEvent.PointerProperties props = new MotionEvent.PointerProperties();
        props.id = 0;
        props.toolType = MotionEvent.TOOL_TYPE_STYLUS;
        MotionEvent.PointerProperties[] pointerProperties = new MotionEvent.PointerProperties[] { props };

        MotionEvent.PointerCoords coords = new MotionEvent.PointerCoords();
        MotionEvent.PointerCoords[] pointerCoords = new MotionEvent.PointerCoords[] { coords };

        long downTime = SystemClock.uptimeMillis();
        for (int i = 0; i < points.size(); i++) {
            StrokePoint pt = points.get(i);
            coords.clear();
            coords.x = pt.x;
            coords.y = pt.y;
            coords.pressure = pt.pressure;
            coords.size = pt.size;

            int action;
            if (i == 0) {
                action = MotionEvent.ACTION_DOWN;
            } else if (i == points.size() - 1) {
                action = MotionEvent.ACTION_UP;
            } else {
                action = MotionEvent.ACTION_MOVE;
            }

            long eventTime = downTime + Math.max(0L, pt.offsetMs);
            MotionEvent event = MotionEvent.obtain(
                    downTime,
                    eventTime,
                    action,
                    1,
                    pointerProperties,
                    pointerCoords,
                    0,
                    0,
                    1.0f,
                    1.0f,
                    0,
                    0,
                    InputDevice.SOURCE_STYLUS,
                    0
            );
            try {
                targetView.dispatchTouchEvent(event);
            } finally {
                event.recycle();
            }
        }
    }
}
