package com.supercubegame.pockettodo;

import android.app.Instrumentation;
import android.content.Context;
import android.os.Bundle;
import java.io.InputStream;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.util.concurrent.FutureTask;

/**
 * Dedicated opt-in phase. It is not registered as the default instrumentation
 * runner and does not touch the ordinary editor or six-lane candidate.
 *
 * Instrumentation APK assets come from getContext(); the target application
 * context is used only to construct the test EditText and its input connection.
 */
final class Task64OptInPhase {
    private Task64OptInPhase() {}

    static void run(Instrumentation instrumentation, Bundle args, StringBuilder log)
            throws Exception {
        Context assetContext = instrumentation.getContext();
        Context targetActivityContext = instrumentation.getTargetContext();
        need(assetContext != null && targetActivityContext != null, "contexts unavailable");
        need(!assetContext.getPackageName().equals(targetActivityContext.getPackageName()),
                "instrumentation and target contexts were not distinct");
        int api = android.os.Build.VERSION.SDK_INT;
        String expectedApi = args.getString("expectedApi", "");
        String sourceCommit = args.getString("sourceCommit", "");
        String sourceTree = args.getString("sourceTree", "");
        String pairNonce = args.getString("pairNonce", "");
        String laneNonce = args.getString("nonce", "");
        String runId = args.getString("runId", "");
        String runAttempt = args.getString("runAttempt", "");
        need((api == 26 || api == 34) && Integer.toString(api).equals(expectedApi),
                "Task64 requires expected API 26 or 34; actual=" + api + " expected=" + expectedApi);
        need("ranchu".equals(android.os.Build.HARDWARE),
                "Task64 requires the disposable ranchu emulator");
        need(sourceCommit.matches("[0-9a-f]{40}") && sourceTree.matches("[0-9a-f]{40}"),
                "missing or malformed sealed source identity");
        need(pairNonce.matches("[0-9a-f]{32}") && laneNonce.matches("[0-9a-f]{32}-" + api),
                "missing or malformed lane nonce");
        need(runId.matches("[0-9]{1,20}") && runAttempt.matches("[1-9][0-9]{0,3}"),
                "missing or malformed run/attempt identity");
        verifyPackagedAssets(assetContext);
        log.append("TASK64_DEVICE_SCOPE api=").append(api).append(" expectedApi=").append(expectedApi)
                .append(" hardware=").append(android.os.Build.HARDWARE)
                .append(" sourceCommit=").append(sourceCommit).append(" sourceTree=").append(sourceTree)
                .append(" pairNonce=").append(pairNonce).append(" laneNonce=").append(laneNonce)
                .append(" runId=").append(runId).append(" runAttempt=").append(runAttempt)
                .append(" asset_context=test_apk target_context=activity\n");

        FutureTask<Void> uiPhase = new FutureTask<>(() -> {
            need(android.os.Looper.myLooper() == android.os.Looper.getMainLooper(),
                    "phase did not run on Android UI thread");
            // Existing helper reads manifest/vector assets from the test APK.
            Task64AndroidGraphemeChecks.run(assetContext, log);
            // Adapter uses target activity context, real Editable, and real
            // InputConnection APIs. Both helpers are invoked in this UI phase.
            Task64InputConnectionChecks.run(targetActivityContext, log);
            return null;
        });
        instrumentation.runOnMainSync(uiPhase);
        uiPhase.get();
        log.append("TASK64_PHASE asset_context=test_apk target_context=activity ui_thread=true PASS\n");
        log.append("TASK64_DEVICE_RESULT PASS\n");
    }

    private static void verifyPackagedAssets(Context assetContext) throws Exception {
        String[] required = {"task64-v2/manifest.txt", "task64-v2/normal.txt", "task64-v2/normal.hex"};
        for (String path : required) {
            try (InputStream in = assetContext.getAssets().open(path)) {
                need(in.read() >= 0, "empty packaged asset " + path);
            }
        }
    }

    private static void need(boolean ok, String why) {
        if (!ok) throw new AssertionError("task64-phase: " + why);
    }

    static String failure(Throwable error) {
        StringWriter text = new StringWriter();
        error.printStackTrace(new PrintWriter(text));
        return text.toString();
    }
}
