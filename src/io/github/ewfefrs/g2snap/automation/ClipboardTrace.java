package io.github.ewfefrs.g2snap.automation;

import android.app.Activity;
import android.content.Intent;
import android.util.Log;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.WeakHashMap;
import java.util.concurrent.CancellationException;

/** Bounded, content-free boundary trace, also included in the existing run log. */
public final class ClipboardTrace {
    private static final String KEY = "g2snap.clipboard.request";
    private static final LinkedHashMap<String, State> REQUESTS = new LinkedHashMap<>();
    private static final WeakHashMap<RunLog, String> LOGGED = new WeakHashMap<>();
    private static final class State {
        final long began = System.nanoTime();
        final ArrayList<String> events = new ArrayList<>();
        boolean created, focused, read;
    }
    private ClipboardTrace() {}

    private static String id(Intent request) {
        String id = request == null ? null : request.getStringExtra(KEY);
        return id != null && id.matches("[0-9a-fA-F-]{36}") ? id : null;
    }
    private static void record(String id, State state, String event) {
        if (state.events.size() == 12) state.events.remove(0);
        state.events.add(event + "@" + Math.max(0L, (System.nanoTime() - state.began) / 1000000L));
        try { Log.i("G2SnapFix", "ClipboardTrace " + id + " " + event); }
        catch (RuntimeException ignored) { /* Diagnostics must not change copy behavior. */ }
    }
    public static synchronized void started(Intent request) {
        try {
            String id = id(request);
            if (id == null) return;
            State state = new State();
            REQUESTS.put(id, state);
            while (REQUESTS.size() > 8) REQUESTS.remove(REQUESTS.keySet().iterator().next());
            record(id, state, "launch_requested");
        } catch (RuntimeException ignored) {}
    }
    public static synchronized void mark(Intent request, String event) {
        try {
            String id = id(request);
            State state = REQUESTS.get(id);
            if (state == null) return;
            if (!"launch_returned".equals(event) && !"reader_created".equals(event)
                    && !"reader_focused".equals(event) && !"read_empty".equals(event)
                    && !"read_value".equals(event)) return;
            if ("reader_created".equals(event)) state.created = true;
            if ("reader_focused".equals(event)) state.focused = true;
            if (event.startsWith("read_")) state.read = true;
            record(id, state, event);
        } catch (RuntimeException ignored) {}
    }
    public static void reader(Activity activity, String event) {
        try { mark(activity.getIntent(), event); } catch (RuntimeException ignored) {}
    }
    public static void readerResult(Activity activity, Object value) {
        reader(activity, value == null ? "read_empty" : "read_value");
    }
    private static synchronized void error(Intent request, String stage, Throwable failure) {
        try {
            String id = id(request);
            State state = REQUESTS.get(id);
            if (state == null) return;
            String type = failure == null ? "unknown" : failure.getClass().getSimpleName();
            if (type.length() > 80) type = type.substring(0, 80);
            type = type.replaceAll("[^A-Za-z0-9_$]", "_");
            record(id, state, stage + ":" + type);
        } catch (RuntimeException ignored) {}
    }
    public static void failure(Intent request, Throwable failure) {
        error(request, failure instanceof CancellationException ? "cancelled" : "bridge_failure", failure);
    }
    public static void readerError(Activity activity, Throwable failure) {
        try { error(activity.getIntent(), "reader_failure", failure); } catch (RuntimeException ignored) {}
    }
    public static synchronized void finished(Intent request, Object value) {
        try {
            String id = id(request);
            State state = REQUESTS.get(id);
            if (state == null) return;
            // A read event can race the deferred timeout before delivery; record observation only.
            String event = value != null ? "returned_value" : state.read ? "returned_null_after_read"
                    : !state.created ? "timeout_before_create" : !state.focused ? "timeout_before_focus" : "timeout_after_focus";
            record(id, state, event);
        } catch (RuntimeException ignored) {}
    }
    public static synchronized String summary() {
        StringBuilder result = new StringBuilder("ClipboardTrace");
        for (java.util.Map.Entry<String, State> entry : REQUESTS.entrySet()) {
            result.append(" [").append(entry.getKey()).append(':');
            for (String event : entry.getValue().events) result.append(' ').append(event);
            result.append(']');
        }
        return result.toString();
    }
    public static synchronized void attached(RunLog log) {
        // A new report with no trace changes need not repeat unchanged recent history.
        try { if (log != null) LOGGED.put(log, summary()); } catch (RuntimeException ignored) {}
    }
    public static synchronized void log(RunLog log) {
        try {
            if (log == null) return;
            String snapshot = summary();
            if (snapshot.equals(LOGGED.get(log))) return;
            if (!"ClipboardTrace".equals(snapshot)) log.line(snapshot);
            LOGGED.put(log, snapshot);
        } catch (RuntimeException ignored) {}
    }
}
