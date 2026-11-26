import android.content.ContextWrapper;
import android.graphics.Bitmap;
import java.io.File;
import java.io.FileOutputStream;
import java.util.List;
import java.util.TreeSet;

/** Real native PhotoStore over owned valid JPEGs, not the user's actual queue. */
public final class PhotoStoreArt {
    static void check(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }
    static void jpeg(File file) throws Exception {
        Bitmap image = Bitmap.createBitmap(4, 4, Bitmap.Config.ARGB_8888);
        try (FileOutputStream output = new FileOutputStream(file)) {
            check(image.compress(Bitmap.CompressFormat.JPEG, 80, output), "Fixture JPEG compression failed");
        } finally { image.recycle(); }
    }
    static void exercise(String scenario) throws Throwable {
        File root = new File("/data/local/tmp/g2-photos-art-" + java.util.UUID.randomUUID());
        check(root.mkdir(), "Cannot create owned PhotoStore test directory");
        File photos = new File(root, "photos");
        try {
            ContextWrapper context = new ContextWrapper(null) {
                public File getFilesDir() { return root; }
                public File getCacheDir() { return new File(root, "cache"); }
            };
            Class<?> type = Class.forName("io.github.ewfefrs.g2snap.PhotoStore");
            Object store = type.getConstructor(android.content.Context.class).newInstance(context);
            TreeSet<String> expected = new TreeSet<>();
            for (String name : new String[]{"IMG_1.jpg", "G2_DIAG_2.jpg", "imported.jpg", "CameraXholiday.jpg"}) {
                jpeg(new File(photos, name));
                expected.add(name);
            }
            File producer = new File(photos, "CameraX12345678-1234-1234-1234-123456789abc.jpg");
            long producerBytes = 0;
            if (scenario.equals("producer-jpeg-excluded")) {
                jpeg(producer);
                producerBytes = producer.length();
            }
            if (scenario.equals("unready-files-ignored")) {
                check(new File(photos, "IMG_3.jpg").createNewFile(), "Cannot create empty placeholder");
                check(new File(photos, "folder.jpg").mkdir(), "Cannot create directory fixture");
                try (FileOutputStream output = new FileOutputStream(new File(photos, "other.tmp"))) { output.write(1); }
            }
            List<?> files = (List<?>) type.getMethod("list").invoke(store);
            TreeSet<String> actual = new TreeSet<>();
            for (Object file : files) actual.add(((File) file).getName());
            check(actual.equals(expected), "Eligible photos differ: " + actual + "; expected " + expected);
            if (producerBytes != 0) check(producer.isFile() && producer.length() == producerBytes,
                    "Listing changed an in-progress CameraX file");
        } finally {
            if (photos.exists()) {
                File[] files = photos.listFiles();
                check(files != null, "Cannot enumerate owned cleanup files");
                for (File file : files) check(file.delete(), "Cannot delete owned fixture " + file.getName());
                check(photos.delete(), "Cannot remove owned photos directory");
            }
            check(root.delete(), "Cannot remove owned PhotoStore test directory");
        }
    }
    public static void main(String[] args) {
        int failed = 0;
        for (String scenario : new String[]{"complete-files", "producer-jpeg-excluded", "unready-files-ignored"}) {
            try { exercise(scenario); System.out.println("PASS " + scenario); }
            catch (Throwable t) { failed++; System.out.println("FAIL " + scenario + ": " + t); }
        }
        if (failed == 0) System.out.println("PHOTO_STORE_ART_PASS 3");
        System.exit(failed == 0 ? 0 : 1);
    }
}
