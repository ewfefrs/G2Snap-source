package io.github.ewfefrs.g2snap.automation;

import android.app.Activity;
import android.os.Bundle;

/**
 * «G2 Lock»: a separate launcher entry that locks the glasses at once, with no
 * screen of its own. Meant for Samsung's side key: Settings -> Advanced
 * features -> Side button -> Double press -> Open app -> G2 Lock.
 */
public final class LockNowActivity extends Activity {
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        LockUi.lockNow(getApplicationContext());
        finish();
    }
}
