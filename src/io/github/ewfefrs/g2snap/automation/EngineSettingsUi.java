package io.github.ewfefrs.g2snap.automation;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ResolveInfo;
import android.graphics.Color;
import android.graphics.Typeface;
import android.text.InputType;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Add provider selection and speed controls without rebuilding the original Kotlin UI. */
public final class EngineSettingsUi {
    private static final String WAIT_TAG = "provider-upload-wait";
    private static final String NAME_TAG = "provider-name";
    private static final class UploadWait extends EditText {
        String profile;
        UploadWait(Activity a, String pkg) { super(a); profile = pkg; }
    }
    private EngineSettingsUi() {}

    private static SharedPreferences prefs(Activity a) { return a.getSharedPreferences("g2snap", 0); }
    private static View view(Activity a, String name) {
        return a.findViewById(a.getResources().getIdentifier(name, "id", a.getPackageName()));
    }
    private static EditText field(Activity a, String name) { return (EditText) view(a, name); }
    private static String pkg(Activity a) {
        String p = field(a, "pkgDeepSeek").getText().toString().trim();
        return p.isEmpty() ? ProviderPolicy.DEEPSEEK : p;
    }
    private static int dp(Activity a, int value) { return Math.round(value * a.getResources().getDisplayMetrics().density); }
    private static TextView text(Activity a, String content, boolean heading) {
        TextView t = new TextView(a);
        t.setText(content);
        t.setTextColor(heading ? Color.WHITE : 0xffbbbbbb);
        t.setTextSize(heading ? 17 : 13);
        t.setPadding(0, dp(a, 10), 0, dp(a, 6));
        if (heading) t.setTypeface(null, Typeface.BOLD);
        return t;
    }
    private static Button button(Activity a, String title) {
        Button b = new Button(a);
        b.setText(title);
        b.setAllCaps(false);
        b.setTextColor(0xffb3ffc3);
        b.setBackgroundTintList(android.content.res.ColorStateList.valueOf(0xff252c29));
        b.setLayoutParams(new LinearLayout.LayoutParams(-1, dp(a, 52)));
        return b;
    }

    public static void attach(final Activity a) {
        final LinearLayout root = (LinearLayout) view(a, "content");
        if (root.findViewWithTag(WAIT_TAG) != null) return;
        LinearLayout box = new LinearLayout(a);
        box.setOrientation(LinearLayout.VERTICAL);
        box.addView(text(a, "ИИ-приложение и скорость", true));
        Button choose = button(a, "Выбрать приложение: " + ProviderPolicy.displayName(pkg(a)));
        choose.setTag(NAME_TAG);
        choose.setOnClickListener(v -> choose(a));
        box.addView(choose);
        box.addView(text(a, "Модель выбирается в самом приложении. Кнопки запоминаются отдельно для каждого приложения.", false));
        box.addView(text(a, "Запас на загрузку фото, мс: −1 — автоматически; 0 — без дополнительного запаса", false));
        UploadWait wait = new UploadWait(a, pkg(a));
        wait.setTag(WAIT_TAG);
        wait.setTextColor(Color.WHITE);
        wait.setSingleLine(true);
        wait.setInputType(InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_FLAG_SIGNED);
        wait.setText(String.valueOf(prefs(a).getInt(ProviderPolicy.uploadKey(pkg(a)), -1)));
        wait.setOnFocusChangeListener((v, hasFocus) -> { if (!hasFocus) save(a); });
        box.addView(wait);
        box.addView(text(a, "Движок проверяет индикатор загрузки и активность отправки. Если приложение скрывает загрузку и игнорирует нажатие, увеличьте запас.", false));
        box.addView(text(a, "Для серии фото выберите «Отправлять через 20 секунд»: каждый новый снимок запускает отсчёт заново. Другую паузу можно задать ниже в разделе «Автоотправка». Также доступны отправка сразу и вручную.", false));
        Button fast = button(a, "Отправлять сразу после снимка");
        fast.setOnClickListener(v -> {
            field(a, "autoSendSec").setText("0");
            View toggle = view(a, "swAutoSend");
            if (toggle instanceof android.widget.CompoundButton) ((android.widget.CompoundButton) toggle).setChecked(true);
            prefs(a).edit().putInt("auto_send_sec", 0).putBoolean("auto_send", true).apply();
            Toast.makeText(a, "Автоотправка без отсчёта. Для серии фото задайте паузу в разделе «Автоотправка».", Toast.LENGTH_LONG).show();
        });
        box.addView(fast);
        Button delayed = button(a, "Отправлять через 20 секунд");
        delayed.setOnClickListener(v -> {
            field(a, "autoSendSec").setText("20");
            View toggle = view(a, "swAutoSend");
            if (toggle instanceof android.widget.CompoundButton) ((android.widget.CompoundButton) toggle).setChecked(true);
            prefs(a).edit().putInt("auto_send_sec", 20).putBoolean("auto_send", true).apply();
            Toast.makeText(a, "Автоотправка через 20 секунд после последнего снимка. Новый снимок начинает отсчёт заново.", Toast.LENGTH_LONG).show();
        });
        box.addView(delayed);
        Button series = button(a, "Несколько фото: отправлять вручную");
        series.setOnClickListener(v -> {
            View toggle = view(a, "swAutoSend");
            if (toggle instanceof android.widget.CompoundButton) ((android.widget.CompoundButton) toggle).setChecked(false);
            prefs(a).edit().putBoolean("auto_send", false).apply();
            Toast.makeText(a, "Сделайте все снимки, затем нажмите «Отправить» на главном экране.", Toast.LENGTH_LONG).show();
        });
        box.addView(series);
        Button detailed = button(a, "Математика подробно, тесты кратко");
        detailed.setOnClickListener(v -> {
            String template = io.github.ewfefrs.g2snap.core.Prompt.INSTANCE.getDEFAULT();
            field(a, "prompt").setText(template);
            field(a, "maxChars").setText("0");
            prefs(a).edit().remove("prompt").putInt("max_chars", 0).apply();
            Toast.makeText(a, "Математика — подробно; физика — Дано, Найти, Решение; тесты — только ответы. Промпт можно редактировать ниже.", Toast.LENGTH_LONG).show();
        });
        box.addView(detailed);
        int at = Math.min(5, root.getChildCount());
        root.addView(box, at);
        root.addView(glasses(a), at + 1);
        LockUi.attach(a, root); // bottom of the list: not in plain sight
        field(a, "pkgDeepSeek").setOnFocusChangeListener((v, hasFocus) -> {
            if (!hasFocus) select(a, pkg(a));
        });
    }

    /** «Вывод на очки: напрямую / через Teleprompt», pref glasses_direct (default: directly). */
    private static LinearLayout glasses(Activity a) {
        LinearLayout box = new LinearLayout(a);
        box.setOrientation(LinearLayout.VERTICAL);
        box.addView(text(a, "Очки", true));
        android.widget.Switch direct = new android.widget.Switch(a);
        boolean on = prefs(a).getBoolean("glasses_direct", true);
        direct.setChecked(on);
        direct.setText(glassesLabel(on));
        direct.setTextColor(Color.WHITE);
        direct.setTextSize(15);
        direct.setPadding(0, dp(a, 8), 0, dp(a, 8));
        direct.setOnCheckedChangeListener((b, checked) -> {
            prefs(a).edit().putBoolean("glasses_direct", checked).apply();
            b.setText(glassesLabel(checked));
        });
        box.addView(direct);
        box.addView(text(a, "Напрямую: G2 Snap сам показывает ответ на очках по Bluetooth — приложение Even должно быть остановлено, подключение цветной кнопкой очков на главном экране. Если очки не подключатся за 10 секунд, ответ уйдёт в Teleprompt. Через Teleprompt: как раньше, через приложение Even.", false));
        return box;
    }

    private static String glassesLabel(boolean direct) {
        return direct ? "Вывод на очки: напрямую" : "Вывод на очки: через Teleprompt";
    }

    public static void save(Activity a) {
        UploadWait wait = a.getWindow().getDecorView().findViewWithTag(WAIT_TAG);
        if (wait == null) return;
        String profile = wait.profile;
        if (!ProviderPolicy.validPackage(profile)) return;
        int n;
        try { n = Integer.parseInt(wait.getText().toString().trim()); }
        catch (NumberFormatException e) { n = -1; }
        prefs(a).edit().putInt(ProviderPolicy.uploadKey(profile), Math.max(-1, Math.min(10000, n))).apply();
    }

    private static void choose(Activity a) {
        new AlertDialog.Builder(a).setTitle("ИИ-приложение")
                .setItems(new String[]{"ChatGPT — официальное приложение", "Claude — официальное приложение", "DeepSeek", "Другие установленные приложения"}, (d, which) -> {
                    if (which == 0) select(a, ProviderPolicy.CHATGPT);
                    else if (which == 1) select(a, ProviderPolicy.CLAUDE);
                    else if (which == 2) select(a, ProviderPolicy.DEEPSEEK);
                    else installed(a);
                }).show();
    }

    private static void installed(Activity a) {
        Intent launch = new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER);
        Map<String, String> apps = new LinkedHashMap<>();
        List<ResolveInfo> infos = a.getPackageManager().queryIntentActivities(launch, 0);
        infos.sort((x, y) -> x.loadLabel(a.getPackageManager()).toString().compareToIgnoreCase(y.loadLabel(a.getPackageManager()).toString()));
        for (ResolveInfo r : infos) {
            String p = r.activityInfo.packageName;
            if (!p.equals(a.getPackageName())) apps.put(p, r.loadLabel(a.getPackageManager()) + "\n" + p);
        }
        List<String> packages = new ArrayList<>(apps.keySet());
        new AlertDialog.Builder(a).setTitle("Выберите приложение с чатом и фото")
                .setItems(apps.values().toArray(new String[0]), (d, which) -> select(a, packages.get(which))).show();
    }

    private static void select(Activity a, String next) {
        if (!ProviderPolicy.validPackage(next)) {
            field(a, "pkgDeepSeek").setError("Введите Android-пакет, например com.openai.chatgpt");
            return;
        }
        // The upload field still belongs to the previous profile until switching finishes.
        UploadWait wait = a.getWindow().getDecorView().findViewWithTag(WAIT_TAG);
        if (wait != null) {
            save(a);
            wait.profile = next;
            wait.setText(String.valueOf(prefs(a).getInt(ProviderPolicy.uploadKey(next), -1)));
        }
        field(a, "pkgDeepSeek").setText(next);
        prefs(a).edit().putString("pkg_deepseek", next).apply();
        Button name = a.getWindow().getDecorView().findViewWithTag(NAME_TAG);
        if (name != null) name.setText("Выбрать приложение: " + ProviderPolicy.displayName(next));
        try {
            Method rebuild = a.getClass().getDeclaredMethod("buildCalibrationList");
            rebuild.setAccessible(true);
            rebuild.invoke(a);
        } catch (ReflectiveOperationException e) { android.util.Log.w("G2SnapFix", "refresh calibration", e); }
        if (a.getPackageManager().getLaunchIntentForPackage(next) == null) {
            Toast.makeText(a, "Выбор сохранён. Приложение " + ProviderPolicy.displayName(next) + " пока не установлено.", Toast.LENGTH_LONG).show();
        }
    }
}
