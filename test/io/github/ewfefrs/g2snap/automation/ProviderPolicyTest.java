package io.github.ewfefrs.g2snap.automation;
public final class ProviderPolicyTest {
    private static int checks;
    private static void check(boolean ok, String message) {
        checks++;
        if (!ok) throw new AssertionError(message);
    }
    public static void main(String[] args) {
        String ds = ProviderPolicy.DEEPSEEK, gpt = ProviderPolicy.CHATGPT;
        check(ProviderPolicy.signatureKey("sig_", ds, "DS_SEND").equals("sig_DS_SEND"), "preserve DeepSeek calibration");
        check(!ProviderPolicy.signatureKey("sig_", ds, "DS_SEND").equals(ProviderPolicy.signatureKey("sig_", gpt, "DS_SEND")), "isolate ChatGPT calibration");
        check(!ProviderPolicy.signatureKey("learn_", gpt, "DS_SEND").equals(ProviderPolicy.signatureKey("learn_", "org.clone.chat", "DS_SEND")), "isolate clones");
        check(ProviderPolicy.signatureKey("sig_", gpt, "EV_START").equals("sig_EV_START"), "keep Even calibration shared");
        check(!ProviderPolicy.signalKey(ds).equals(ProviderPolicy.signalKey(gpt)), "isolate upload evidence");
        check(ProviderPolicy.uploadWait(ds, 1, false, -1) == 1800, "preserve hidden DeepSeek upload margin");
        check(ProviderPolicy.uploadWait(gpt, 1, false, -1) == 400, "fast ChatGPT fallback");
        check(ProviderPolicy.uploadWait(gpt, 3, false, -1) == 700, "multiple images have a margin");
        check(ProviderPolicy.uploadWait(gpt, 1, false, 0) == 0, "explicit zero delay");
        check(ProviderPolicy.uploadWait(gpt, 1, true, -1) == 150, "known upload indicator skips fallback");
        check(ProviderPolicy.uploadWait(gpt, 1, false, Integer.MAX_VALUE) == 10000, "cap corrupt preference");
        check(ProviderPolicy.photosVisible(gpt, 0, 1, 1), "ChatGPT may hide filenames");
        check(!ProviderPolicy.photosVisible(gpt, 0, 1, 3), "do not confirm missing photos");
        check(!ProviderPolicy.photosVisible(gpt, 0, 0, 1), "no photo is never confirmed");
        check(!ProviderPolicy.photosVisible(gpt, 0, 1, 2, 0), "gallery must confirm all expected photos without names");
        check(ProviderPolicy.photosVisible(gpt, 0, 2, 2, 0), "gallery confirms two thumbnails");
        check(!ProviderPolicy.photosVisible(ds, 0, 1, 2, 0), "DeepSeek gallery must confirm every expected photo");
        check(ProviderPolicy.photosVisible(ds, 0, 2, 2, 0), "DeepSeek gallery confirms complete thumbnail batch");
        check(!ProviderPolicy.photosVisible(ds, 1, 2, 2, 2), "one named DeepSeek attachment cannot confirm a batch");
        check(ProviderPolicy.photosVisible(ds, 2, 0, 2, 2), "all named DeepSeek attachments confirm a batch");
        check(!ProviderPolicy.photosVisible(ds, 0, 1, 1, 1), "old unnamed DeepSeek photo cannot replace the current named attachment");
        check(!ProviderPolicy.photosVisible(ds, 0, 0, 1, 0), "DeepSeek empty gallery never confirms a photo");
        check(!ProviderPolicy.photosVisible(ds, 10, 12, 12, 12), "DeepSeek confirms every filename beyond ten attachments");
        check(!ProviderPolicy.photosVisible(gpt, 0, 10, 12, 0), "attachment count is not capped at ten");
        check(!ProviderPolicy.photoResultReady(gpt, null), "upload timeout must not send");
        check(!ProviderPolicy.photoResultReady(gpt, "stuck"), "blocked send must not bypass readiness");
        check(ProviderPolicy.photoResultReady(gpt, "quiet") && ProviderPolicy.photoResultReady(gpt, "done"), "successful readiness states");
        check(!ProviderPolicy.photoResultReady(ds, null), "DeepSeek upload timeout must not send");
        check(!ProviderPolicy.photoResultReady(ds, "stuck"), "DeepSeek blocked Send must not bypass readiness");
        check(!ProviderPolicy.photoResultReady(ds, "none"), "DeepSeek missing photo must not bypass readiness");
        check(ProviderPolicy.photoResultReady(ds, "quiet") && ProviderPolicy.photoResultReady(ds, "done"), "DeepSeek accepts only confirmed readiness states");
        check(!ProviderPolicy.thumbnailCandidate("android.widget.ImageView", "Send prompt", 140, 110, 2185, 2120, 1080, 2400), "send icon is not a photo");
        check(!ProviderPolicy.thumbnailCandidate("android.widget.ImageView", "Add photos & files", 110, 110, 2185, 2120, 1080, 2400), "attach icon is not a photo");
        check(!ProviderPolicy.thumbnailCandidate("android.widget.ImageView", "Start voice mode", 150, 130, 175, 2120, 1080, 2400), "voice icon is not a photo");
        check(!ProviderPolicy.thumbnailCandidate("android.widget.ImageView", "", 110, 110, 2185, 2120, 1080, 2400), "unlabelled composer control is not a photo");
        check(ProviderPolicy.thumbnailCandidate("android.widget.ImageView", "Photo attachment", 260, 260, 1750, 2120, 1080, 2400), "hidden filename thumbnail");
        check(ProviderPolicy.thumbnailCandidate("android.view.View", "Image attachment preview", 260, 260, 2170, 2120, 1080, 2400), "Compose semantic thumbnail");
        check(!ProviderPolicy.thumbnailCandidate("android.widget.ImageView", "User avatar", 110, 110, 1750, 2120, 1080, 2400), "avatar is not an attachment");
        check(!ProviderPolicy.thumbnailCandidate("android.widget.ImageView", "Photo attachment", 260, 260, 400, 2120, 1080, 2400), "old chat photo outside composer is ignored");
        check(!ProviderPolicy.thumbnailCandidate("android.widget.ImageView", "", 260, 260, 1750, 2120, 1080, 2400), "anonymous old message image never confirms a new attachment");
        check(ProviderPolicy.thumbnailCandidate("android.widget.ImageView", "", 260, 260, 1750, 2120, 1080, 2400, true), "remove-image control proves an anonymous composer preview");
        check(!ProviderPolicy.thumbnailCandidate("android.widget.ImageView", "Remove image", 110, 110, 1800, 2120, 1080, 2400, true), "remove button itself is not a thumbnail");
        check(ProviderPolicy.isRemoveAttachment("Remove image"), "official ChatGPT removal label");
        check(ProviderPolicy.isRemoveAttachment("Удалить", "Вложение"), "Russian ChatGPT attachment removal from the phone's failed screen");
        check(ProviderPolicy.isRemoveAttachment("Remove", "Attachment"), "English attachment removal with preview context");
        check(!ProviderPolicy.isRemoveAttachment("Удалить"), "a bare Delete label is not attachment evidence by itself");
        check(!ProviderPolicy.isRemoveAttachment("Удалить", "Old message image"), "message deletion must not prove a new attachment");
        check(!ProviderPolicy.isRemoveAttachment("Delete message", "Вложение"), "explicit message deletion is never attachment evidence");
        check(ProviderPolicy.thumbnailCandidate("android.widget.ImageView", "Вложение", 288, 360, 1134, 1362, 1080, 2400, true), "actual Russian ChatGPT preview bounds");
        check(!ProviderPolicy.isRemoveAttachment("Delete message"), "message deletion is not composer evidence");
        check(ProviderPolicy.validPackage(gpt), "official package");
        check(!ProviderPolicy.validPackage("com.openai.chatgpt "), "reject invalid package");
        check((ProviderPolicy.shareFlags(ds) & 0x8000) != 0, "preserve DeepSeek warm-share fix");
        check((ProviderPolicy.shareFlags(gpt) & 0x8000) == 0, "preserve other apps' tasks");
        System.out.println("ProviderPolicy: " + checks + " checks passed");
    }
}
