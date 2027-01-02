package com.example.acceptance;

import android.app.Activity;
import android.app.Service;
import android.content.Intent;
import android.os.Bundle;
import android.os.Handler;
import android.os.IBinder;
import android.os.Process;
import android.os.SystemClock;

/** Goes wrong in the way that the extra "how" names. Without it, this is an empty screen. */
public class Crasher extends Activity {
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        String how = getIntent().getStringExtra("how");
        if (how == null) return;
        switch (how) {
            case "main" -> throw new IllegalStateException("the app itself");
            case "native" -> Process.sendSignal(Process.myPid(), 11);
            case "service" -> startService(new Intent(this, InService.class));
            case "named" -> startService(new Intent(this, InNamedProcess.class));
            // After the window is there, so that it can get a key and not answer.
            case "anr" -> new Handler().postDelayed(() -> SystemClock.sleep(120_000), 2_000);
            default -> throw new AssertionError(how);
        }
    }

    public static class InService extends Service {
        @Override
        public void onCreate() {
            throw new IllegalStateException("a service in another process");
        }

        @Override
        public IBinder onBind(Intent intent) {
            return null;
        }
    }

    public static class InNamedProcess extends InService {
    }
}
