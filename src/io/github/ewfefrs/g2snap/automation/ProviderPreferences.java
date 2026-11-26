package io.github.ewfefrs.g2snap.automation;

import android.content.SharedPreferences;
import io.github.ewfefrs.g2snap.Settings;

/** The smali Settings class exposes its existing preferences to these hooks. */
public final class ProviderPreferences {
    private ProviderPreferences() {}
    public static String read(SharedPreferences p, String pkg, String target, String prefix) {
        return p.getString(ProviderPolicy.signatureKey(prefix, pkg, target), null);
    }
    public static void write(SharedPreferences p, String pkg, String target, String prefix, String value) {
        String key = ProviderPolicy.signatureKey(prefix, pkg, target);
        SharedPreferences.Editor edit = p.edit();
        if (value == null) edit.remove(key); else edit.putString(key, value);
        edit.apply();
    }
    public static long uploadWait(Settings settings, int count) {
        String pkg = settings.getDeepSeekPackage();
        int override = settings.getProviderPreferences().getInt(ProviderPolicy.uploadKey(pkg), -1);
        return ProviderPolicy.uploadWait(pkg, count, settings.getUploadSignal(), override);
    }
    public static boolean getSignal(Settings settings) {
        return settings.getProviderPreferences().getBoolean(ProviderPolicy.signalKey(settings.getDeepSeekPackage()), false);
    }
    public static void setSignal(Settings settings, boolean value) {
        settings.getProviderPreferences().edit().putBoolean(ProviderPolicy.signalKey(settings.getDeepSeekPackage()), value).apply();
    }
    public static void forgetLearned(SharedPreferences p) {
        SharedPreferences.Editor edit = p.edit();
        for (String key : p.getAll().keySet()) {
            if (key.startsWith("learn_") || key.equals("body_tap")
                    || key.equals("upload_signal") || key.startsWith("upload_signal_")) edit.remove(key);
        }
        edit.apply();
    }
    public static void checkPhotoResult(String pkg, String result) throws Runner.StepFailed {
        if ("none".equals(result)) {
            throw new Runner.StepFailed("Не удалось подтвердить вложение фото в " + ProviderPolicy.displayName(pkg)
                    + ". Проверьте передачу через «Поделиться» или используйте галерею.");
        }
        if (!ProviderPolicy.photoResultReady(pkg, result)) {
            throw new Runner.StepFailed("stuck".equals(result)
                    ? "Фото прикреплено, но кнопка отправки не стала активной в " + ProviderPolicy.displayName(pkg)
                    : "Загрузка фото в " + ProviderPolicy.displayName(pkg) + " не завершилась за отведённое время. Повторите отправку.");
        }
    }
}
