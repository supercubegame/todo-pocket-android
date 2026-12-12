package com.supercubegame.pockettodo;

import android.app.Activity;
import android.app.Instrumentation;
import android.os.Bundle;
import android.os.Build;

/**
 * Opt-in instrumentation entrypoint for Task64 only. It is intentionally not
 * installed into the baseline manifest/runner or selected by the six-lane batch.
 */
public final class Task64OptInInstrumentation extends Instrumentation {
    private Bundle args;

    @Override public void onCreate(Bundle arguments) {
        super.onCreate(arguments);
        args = arguments == null ? new Bundle() : new Bundle(arguments);
        start();
    }

    @Override public void onStart() {
        Bundle result = new Bundle();
        StringBuilder log = new StringBuilder();
        try {
            log.append("TASK64_RUNTIME_ID api=").append(Build.VERSION.SDK_INT)
                    .append(" hardware=").append(Build.HARDWARE)
                    .append(" fingerprint=").append(Build.FINGERPRINT)
                    .append(" testPackage=").append(getContext().getPackageName())
                    .append(" targetPackage=").append(getTargetContext().getPackageName())
                    .append(" sourceCommit=").append(args.getString("sourceCommit", ""))
                    .append(" sourceTree=").append(args.getString("sourceTree", ""))
                    .append(" pairNonce=").append(args.getString("pairNonce", ""))
                    .append(" laneNonce=").append(args.getString("nonce", ""))
                    .append(" runId=").append(args.getString("runId", ""))
                    .append(" runAttempt=").append(args.getString("runAttempt", ""))
                    .append("\n");
            Task64OptInPhase.run(this, args, log);
            log.append("TASK64_OPT_IN_RESULT PASS\n");
            result.putString("stream", log.toString());
            finish(Activity.RESULT_OK, result);
        } catch (Throwable error) {
            result.putString("stream", log + "TASK64_OPT_IN_RESULT FAIL\n"
                    + Task64OptInPhase.failure(error));
            finish(Activity.RESULT_CANCELED, result);
        }
    }
}
