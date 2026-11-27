package io.github.ewfefrs.g2snap.glasses;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.RandomAccessFile;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

/**
 * A small rotating text log on disk (files/diag/glasses.log) so a glasses drop can be explained after
 * logcat has rotated. One timestamped line per call; the file never grows past {@link #MAX_BYTES}: when a
 * line would pass it, only the newest {@link #KEEP_BYTES} (from a line start) are kept. Pure Java, never
 * throws; thread-safe.
 */
final class DiagLog {
    static final int MAX_BYTES = 64 * 1024, KEEP_BYTES = 32 * 1024, MAX_LINE = 400;
    private static final Object LOCK = new Object();
    private static volatile File file;

    private DiagLog() {}

    /** Sets the log file (files/diag/glasses.log under the app's files dir). */
    static void init(File filesDir) {
        if (filesDir != null) file = new File(new File(filesDir, "diag"), "glasses.log");
    }

    static File file() { return file; }

    /** Appends one line «yyyy-MM-dd HH:mm:ss.SSS text» (cut to MAX_LINE chars, line breaks flattened). */
    static void line(String text) {
        File f = file;
        if (f == null) return;
        String t = text == null ? "" : text.replace('\r', ' ').replace('\n', ' ');
        if (t.length() > MAX_LINE) t = t.substring(0, MAX_LINE) + "…";
        String stamp = new SimpleDateFormat("yyyy-MM-dd HH:mm:ss.SSS", Locale.ROOT).format(new Date());
        append(f, (stamp + " " + t + "\n").getBytes(StandardCharsets.UTF_8));
    }

    static void append(File f, byte[] line) {
        synchronized (LOCK) {
            try {
                File dir = f.getParentFile();
                if (dir != null && !dir.isDirectory() && !dir.mkdirs()) return;
                if (f.length() + line.length > MAX_BYTES) trim(f);
                try (FileOutputStream out = new FileOutputStream(f, true)) { out.write(line); }
            } catch (IOException | RuntimeException ignored) {
                // diagnostics must never break the link
            }
        }
    }

    /** Keeps the newest KEEP_BYTES of the file, starting at a line start. */
    private static void trim(File f) throws IOException {
        byte[] tail;
        try (RandomAccessFile r = new RandomAccessFile(f, "r")) {
            long len = r.length();
            int n = (int) Math.min(len, KEEP_BYTES);
            tail = new byte[n];
            r.seek(len - n);
            r.readFully(tail);
        }
        int start = 0;
        if (tail.length == KEEP_BYTES) {                 // cut mid-line: drop the partial first line
            while (start < tail.length && tail[start] != '\n') start++;
            start = Math.min(tail.length, start + 1);
        }
        try (FileOutputStream out = new FileOutputStream(f, false)) { out.write(tail, start, tail.length - start); }
    }
}
