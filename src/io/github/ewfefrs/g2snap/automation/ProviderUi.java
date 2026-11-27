package io.github.ewfefrs.g2snap.automation;

import io.github.ewfefrs.g2snap.core.Finder;
import io.github.ewfefrs.g2snap.core.Bounds;
import io.github.ewfefrs.g2snap.core.UiLabels;
import io.github.ewfefrs.g2snap.core.UiNode;
import io.github.ewfefrs.g2snap.core.UiSnapshot;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.Collections;
import java.util.List;

/** Controls selected from the current accessibility tree. */
public final class ProviderUi {
    private ProviderUi() {}
    public static UiNode send(Finder f, UiSnapshot s, String pkg, UiNode input) {
        ProviderSignals state = ProviderSignals.read(s, pkg, "");
        if (!state.foreground || state.generating || state.thinking || uploadBlocked(s, pkg, input)) return null;
        return f.button(s, pkg, UiLabels.INSTANCE.getSEND(), 60);
    }
    public static UiNode attach(Finder f, UiSnapshot s, String pkg, UiNode input) {
        if (!ProviderSignals.read(s, pkg, "").foreground) return null;
        return f.button(s, pkg, UiLabels.INSTANCE.getATTACH(), 60);
    }
    public static UiNode newChat(Finder f, UiSnapshot s, String pkg) {
        if (!ProviderSignals.read(s, pkg, "").foreground) return null;
        UiNode found = f.button(s, pkg, UiLabels.INSTANCE.getNEW_CHAT(), 60);
        return found != null || !ProviderPolicy.CLAUDE.equals(pkg) ? found : claudeNewChat(s, pkg);
    }
    /** Claude's top-bar «Новая сессия» (formerly «Новый чат»); only in the top fifth of the screen. */
    static UiNode claudeNewChat(UiSnapshot s, String pkg) {
        for (Object item : s.getNodes()) {
            UiNode n = (UiNode) item;
            if (!pkg.equals(n.getPackageName()) || !n.getVisible() || n.getEditable()
                    || n.getBounds().getCenterY() > s.getScreenHeight() / 5) continue;
            String d = n.getDesc();
            if (!ProviderPolicy.claudeNewChat(d == null || d.trim().isEmpty() ? n.getText() : d)) continue;
            UiNode target = n.clickTarget(3);
            if (target != null && target.getClickable() && target.getEnabled()) return target;
        }
        return null;
    }
    public static Finder.Attachments attachments(Finder f, UiSnapshot s, String pkg, UiNode input, Collection<String> names) {
        Finder.Attachments original = f.attachmentsLegacy(s, pkg, input, names);
        if (ProviderPolicy.isDeepSeek(pkg)) return original;
        List<UiNode> photos = new ArrayList<>();
        boolean uploading = original.getUploading();
        int inputTop = input == null ? s.getScreenHeight() * 70 / 100 : input.getBounds().getTop();
        int bottom = input == null ? s.getScreenHeight() : input.getBounds().getBottom();
        for (Object item : s.getNodes()) {
            UiNode n = (UiNode) item;
            if (!pkg.equals(n.getPackageName()) || !n.getVisible() || n.getEditable()) continue;
            Bounds b = n.getBounds();
            if (b.getCenterY() > bottom) continue;
            String label = n.getDesc() == null ? n.getText() : n.getDesc();
            UiNode clipped = clippedRemoval(s, pkg, n, inputTop);
            UiNode remove = clipped != null ? clipped : removal(s, pkg, n, label, inputTop);
            // A message image can have the same label as a composer preview. Every
            // unnamed thumbnail needs its own nearby Remove-image control.
            if (remove == null) continue;
            if (clipped == null && !ProviderPolicy.thumbnailCandidate(n.getClassName(), label, b.getRight() - b.getLeft(),
                    b.getBottom() - b.getTop(), b.getCenterY(), inputTop, s.getScreenWidth(), s.getScreenHeight(), true)) continue;
            boolean duplicate = false;
            // One actionable Remove belongs to one attachment, even when its
            // accessibility image wrappers overlap without containing each other.
            for (UiNode seen : photos) if (seen == remove) { duplicate = true; break; }
            if (!duplicate) photos.add(remove);
            // Claude shows upload progress as a ProgressBar over the preview, with Send enabled.
            uploading |= progressInside(s, pkg, b);
        }
        return new Finder.Attachments(photos.size(), uploading, original.getFailed(), original.getNamed());
    }
    private static boolean progressInside(UiSnapshot s, String pkg, Bounds photo) {
        for (Object item : s.getNodes()) {
            UiNode n = (UiNode) item;
            if (!pkg.equals(n.getPackageName()) || !n.getVisible()
                    || !"android.widget.ProgressBar".equals(n.getClassName())) continue;
            Bounds p = n.getBounds();
            if (p.getCenterX() > photo.getLeft() && p.getCenterX() < photo.getRight()
                    && p.getCenterY() > photo.getTop() && p.getCenterY() < photo.getBottom()) return true;
        }
        return false;
    }
    public static boolean uploadBlocked(UiSnapshot s, String pkg, UiNode input) {
        ProviderSignals state = ProviderSignals.read(s, pkg, "");
        if (state.generating || state.thinking) return true;
        Finder.Attachments a = Finder.INSTANCE.attachmentsLegacy(s, pkg, input, Collections.emptyList());
        return a.getUploading() || a.getFailed();
    }
    private static UiNode clippedRemoval(UiSnapshot s, String pkg, UiNode image, int inputTop) {
        Bounds photo = image.getBounds();
        String label = ProviderSignals.label(image);
        int width = photo.getRight() - photo.getLeft(), height = photo.getBottom() - photo.getTop();
        int pad = s.getScreenWidth() / 20;
        // Compose can clip a carousel image to a thin edge and shift its reported top
        // below its Remove control. Only a labelled, image-height edge plus an actual
        // shared card ancestor can prove this case; proximity alone is insufficient.
        if (!(label.equals("вложение") || label.equals("attachment"))
                || image.getClassName() == null || !image.getClassName().toLowerCase(java.util.Locale.ROOT).contains("image")
                || width <= 0 || width >= s.getScreenWidth() * .08
                || height < s.getScreenWidth() * .08 || height > s.getScreenWidth() * .60
                || photo.getRight() <= 0 || photo.getLeft() >= s.getScreenWidth()
                || photo.getLeft() > pad && photo.getRight() < s.getScreenWidth() - pad) return null;
        UiNode card = image.getParent();
        for (int depth = 0; card != null && depth < 3; depth++, card = card.getParent()) {
            Bounds area = card.getBounds();
            if (!pkg.equals(card.getPackageName()) || !card.getVisible() || card.getScrollable()
                    || area.getRight() <= area.getLeft()
                    || area.getRight() - area.getLeft() > s.getScreenWidth() * .60
                    || area.getBottom() - area.getTop() < s.getScreenWidth() * .08
                    || area.getBottom() - area.getTop() > s.getScreenWidth() * .60
                    || area.getBottom() > inputTop + pad
                    || area.getTop() < inputTop - s.getScreenHeight() * .30) continue;
            for (Object item : s.getNodes()) {
                UiNode remove = (UiNode) item;
                if (!remove.getVisible() || !pkg.equals(remove.getPackageName())
                        || !remove.getEnabled() || !remove.clickTarget(3).getClickable()
                        || !ProviderPolicy.isRemoveAttachment(ProviderSignals.label(remove), label)) continue;
                UiNode ancestor = remove.getParent();
                boolean sameCard = false;
                for (int up = 0; ancestor != null && up < 6; up++, ancestor = ancestor.getParent()) {
                    if (ancestor == card) { sameCard = true; break; }
                }
                Bounds control = remove.getBounds();
                if (sameCard && control.getCenterX() >= area.getLeft() - pad
                        && control.getCenterX() <= area.getRight() + pad
                        && control.getCenterY() >= area.getTop() - pad
                        && control.getCenterY() <= area.getTop() + (area.getBottom() - area.getTop()) * 2 / 5) return remove.clickTarget(3);
            }
        }
        return null;
    }
    private static UiNode removal(UiSnapshot s, String pkg, UiNode image, String previewLabel, int inputTop) {
        Bounds photo = image.getBounds();
        int pad = s.getScreenWidth() / 20;
        UiNode best = null;
        long bestScore = Long.MAX_VALUE;
        for (Object item : s.getNodes()) {
            UiNode n = (UiNode) item;
            if (!n.getVisible() || !pkg.equals(n.getPackageName())) continue;
            String label = n.getDesc() == null ? n.getText() : n.getDesc();
            if (!ProviderPolicy.isRemoveAttachment(label, previewLabel)) continue;
            Bounds b = n.getBounds();
            if (!ProviderPolicy.isRemoveAttachment(label)) {
                // A context-free Delete belongs to an attachment only above the
                // editor, in the preview's top-right corner (actual Compose UI).
                if (photo.getBottom() > inputTop + pad
                        || b.getCenterX() < photo.getLeft() + (photo.getRight() - photo.getLeft()) / 2
                        || b.getCenterY() > photo.getTop() + (photo.getBottom() - photo.getTop()) * 2 / 5) continue;
            }
            if (b.getCenterX() >= photo.getLeft() - pad && b.getCenterX() <= photo.getRight() + pad
                    && b.getCenterY() >= photo.getTop() - pad && b.getCenterY() <= photo.getBottom() + pad) {
                long dx = (long) b.getCenterX() - photo.getRight(), dy = (long) b.getCenterY() - photo.getTop();
                long score = dx * dx + dy * dy;
                // Prefer the control inside this image's own bounded card. If a
                // provider omits that grouping, nearest top-right remains the fallback.
                if (!sharedCard(s, image, n)) score += 1_000_000_000_000L;
                if (score < bestScore) { bestScore = score; best = n.clickTarget(3); }
            }
        }
        return best;
    }
    private static boolean sharedCard(UiSnapshot s, UiNode image, UiNode control) {
        UiNode card = image.getParent();
        for (int depth = 0; card != null && depth < 6; depth++, card = card.getParent()) {
            Bounds b = card.getBounds();
            if (!card.getVisible() || card.getScrollable() || b.getRight() <= b.getLeft()
                    || b.getRight() - b.getLeft() > s.getScreenWidth() * .60
                    || b.getBottom() - b.getTop() > s.getScreenWidth() * .60) continue;
            UiNode parent = control.getParent();
            for (int up = 0; parent != null && up < 6; up++, parent = parent.getParent()) {
                if (parent == card) return true;
            }
        }
        return false;
    }
    public static List<String> labels(List<String> original, String kind) {
        List<String> all = new ArrayList<>(original);
        switch (kind) {
            case "SEND": all.addAll(Arrays.asList("Send prompt", "Submit", "Отправить запрос")); break;
            case "ATTACH": all.addAll(Arrays.asList("Add attachments", "Add photos & files", "Open attachments",
                    "Добавить фотографии и файлы", "Добавить фото и файлы")); break;
            case "ATTACH_PHOTOS": all.addAll(Arrays.asList("Add photos & files", "Photos & files", "Choose from library",
                    "Add photos", "Upload photo", "Photo library", "Добавить фотографии и файлы", "Добавить фото и файлы", "Добавить фото", "Загрузить фото", "Выбрать из галереи")); break;
            case "COPY": all.addAll(Arrays.asList("Copy response", "Copy message", "Копировать ответ", "Скопировать ответ",
                    "Копировать сообщение", "Скопировать сообщение")); break;
            case "NEW_CHAT": all.addAll(Arrays.asList("Start new chat", "Начать новый разговор")); break;
        }
        return all;
    }
}
