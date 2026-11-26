package io.github.ewfefrs.g2lock;

import android.app.Activity;
import android.content.ComponentName;
import android.content.Intent;
import android.os.Bundle;
import android.widget.Toast;

/** Separate app so Samsung's side-key "Open app" list shows it: hands over to G2 Snap's lock entry at once. */
public final class LockActivity extends Activity {
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        try {
            Intent i = new Intent(Intent.ACTION_MAIN);
            i.setComponent(new ComponentName("io.github.ewfefrs.g2snap", "io.github.ewfefrs.g2snap.automation.LockNowActivity"));
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_NO_ANIMATION);
            startActivity(i);
        } catch (RuntimeException e) {
            Toast.makeText(this, "G2 Snap не найден", Toast.LENGTH_LONG).show();
        }
        finish();
    }
}
