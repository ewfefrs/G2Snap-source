package io.github.ewfefrs.g2snap.automation;

import java.util.Locale;

/** Provider decisions shared by settings and the upload engine; no Android dependencies. */
public final class ProviderPolicy {
    public static final String DEEPSEEK = "com.deepseek.chat";
    public static final String CHATGPT = "com.openai.chatgpt";
    public static final String CLAUDE = "com.anthropic.claude";
    private ProviderPolicy() {}
    public static boolean isDeepSeek(String pkg) { return DEEPSEEK.equals(pkg); }
    public static int shareFlags(String pkg) {
        return isDeepSeek(pkg) ? 0x10008001 : 0x10000001;
    }
    public static boolean validPackage(String pkg) {
        return pkg != null && pkg.matches("[A-Za-z][A-Za-z0-9_]*(\\.[A-Za-z][A-Za-z0-9_]*)+");
    }
    /** Keep existing DeepSeek/Even calibration keys, isolate every other chat app. */
    public static String signatureKey(String prefix, String pkg, String target) {
        return prefix + (target.startsWith("DS_") && !isDeepSeek(pkg) ? pkg + ":" : "") + target;
    }
    public static String uploadKey(String pkg) { return "upload_wait_" + pkg; }
    public static String signalKey(String pkg) {
        return isDeepSeek(pkg) ? "upload_signal" : "upload_signal_" + pkg;
    }
    /** Explicit zero is supported; indicators and disabled Send still prevent sending. */
    public static long uploadWait(String pkg, int count, boolean trusted, int override) {
        if (override >= 0) return Math.min(override, 10000);
        int extra = Math.max(1, Math.min(10, count)) - 1;
        if (trusted) return 150;
        return isDeepSeek(pkg) ? 1800L + extra * 400L : 400L + extra * 150L;
    }
    public static boolean photosVisible(String pkg, int named, int thumbs, int expected) {
        return photosVisible(pkg, named, thumbs, expected, expected);
    }
    public static boolean photosVisible(String pkg, int named, int thumbs, int expected, int namesCount) {
        int required = Math.max(1, expected);
        // Legacy DeepSeek thumbnail counts can include an old conversation image.
        // When current filenames are known, every one must be confirmed by name.
        if (isDeepSeek(pkg)) return namesCount == 0 ? thumbs >= required : named >= required;
        return named >= required || thumbs >= required;
    }
    public static boolean photoResultReady(String pkg, String result) {
        return "done".equals(result) || "quiet".equals(result);
    }
    public static boolean isRemoveAttachment(String label) {
        String t = label == null ? "" : label.toLowerCase(Locale.ROOT).trim();
        for (String word : new String[]{"remove image", "remove photo", "remove attachment", "remove file",
                "удалить изображение", "удалить фото", "удалить вложение", "удалить файл", "убрать фото", "убрать изображение"}) {
            if (t.contains(word)) return true;
        }
        return false;
    }
    public static boolean isRemoveAttachment(String label, String previewLabel) {
        if (isRemoveAttachment(label)) return true;
        String removal = label == null ? "" : label.trim().toLowerCase(Locale.ROOT);
        String preview = previewLabel == null ? "" : previewLabel.trim().toLowerCase(Locale.ROOT);
        // ChatGPT 1.2026.265 exposes "Вложение" plus a separate bare "Удалить"; Claude
        // 1.261021 labels a photo still uploading "Предпросмотр прикрепленного изображения".
        // Never treat a bare Delete control as proof without a labelled preview.
        return (preview.equals("вложение") || preview.equals("attachment") || claudePreview(preview))
                && (removal.equals("удалить") || removal.equals("remove") || removal.equals("delete"));
    }
    static boolean claudePreview(String preview) {
        String t = preview == null ? "" : preview.trim().toLowerCase(Locale.ROOT).replace('ё', 'е');
        return t.equals("предпросмотр прикрепленного изображения") || t.equals("attached image preview")
                || t.equals("preview of attached image");
    }
    /** Composer icons have the same ImageView class and size as small thumbnails. */
    public static boolean thumbnailCandidate(String cls, String label, int width, int height,
                                              int centerY, int inputTop, int screenWidth, int screenHeight) {
        return thumbnailCandidate(cls, label, width, height, centerY, inputTop, screenWidth, screenHeight, false);
    }
    public static boolean thumbnailCandidate(String cls, String label, int width, int height,
                                              int centerY, int inputTop, int screenWidth, int screenHeight, boolean removable) {
        if (width < screenWidth * .08 || width > screenWidth * .60
                || height < screenWidth * .08 || height > screenWidth * .60
                || centerY < inputTop - screenHeight * .30) return false;
        String t = label == null ? "" : label.trim().toLowerCase(Locale.ROOT);
        for (String control : new String[]{"send", "add ", "open attachments", "start voice", "remove", "delete",
                "avatar", "camera", "copy", "отправ", "добавить", "удалить", "голос", "камера", "копировать"}) {
            if (t.contains(control)) return false;
        }
        if (t.equals("attachments") || t.equals("attach") || t.equals("вложения")) return false;
        boolean semantic = t.contains("photo attachment") || t.contains("image attachment")
                || t.contains("image preview") || t.contains("photo preview") || t.contains("attached image")
                || t.contains("вложенное фото") || t.contains("предпросмотр фото") || claudePreview(t)
                || t.matches(".*\\.(jpg|jpeg|png|webp|heic)(?:\\s.*)?");
        if (semantic) return true;
        // Anonymous images are also common in existing messages. ProviderUi accepts
        // those only when a nearby Remove-image control proves a composer attachment.
        return removable && centerY < inputTop && cls != null && cls.toLowerCase(Locale.ROOT).contains("image");
    }
    /** Claude 1.26 replaced the top-bar «Новый чат» with «Новая сессия» (S23 Ultra, 26.11.2026). */
    public static boolean claudeNewChat(String label) {
        String t = label == null ? "" : label.toLowerCase(Locale.ROOT).replace('ё', 'е')
                .replaceAll("[\\s\\u00A0]+", " ").trim();
        return t.equals("новая сессия") || t.equals("начать новую сессию") || t.equals("new session")
                || t.equals("start new session") || t.equals("start a new session")
                || t.equals("новый чат") || t.equals("new chat");
    }
    public static String displayName(String pkg) {
        return isDeepSeek(pkg) ? "DeepSeek" : CHATGPT.equals(pkg) ? "ChatGPT" : CLAUDE.equals(pkg) ? "Claude" : pkg;
    }
}
