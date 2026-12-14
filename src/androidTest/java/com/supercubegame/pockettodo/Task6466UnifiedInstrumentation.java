package com.supercubegame.pockettodo;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.Context;
import android.os.Build;
import android.os.Bundle;

/**
 * Review-only dispatcher for one Task64 + Task66 APK pair.
 *
 * The Gradle property selects this runner once; the suite argument selects one
 * genuine acceptance phase per invocation.  The default, R18, and six-lane
 * runners do not route through this class.
 */
public final class Task6466UnifiedInstrumentation extends Instrumentation {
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
            validateCommon(args);
            String suite = args.getString("suite", "");
            log.append("TASK6466_DISPATCH suite=").append(suite)
                    .append(" api=").append(Build.VERSION.SDK_INT)
                    .append(" pairNonce=").append(args.getString("pairNonce", ""))
                    .append(" sourceCommit=").append(args.getString("sourceCommit", ""))
                    .append(" sourceTree=").append(args.getString("sourceTree", ""))
                    .append("\n");
            if ("linked-guard".equals(suite)||"linked-export".equals(suite)||"linked-restore".equals(suite)) { LinkedBackupPhase.run(getTargetContext(),args); } else if ("task64".equals(suite)) {
                Task64OptInPhase.run(this, args, log);
            } else if ("task66".equals(suite)) {
                Task66SavedViewRepositoryInstrumentation phase =
                        new Task66SavedViewRepositoryInstrumentation();
                Bundle task66Args = new Bundle(args);
                task66Args.putString("task66SourceHead", args.getString("sourceCommit", ""));
                task66Args.putString("task66SourceTree", args.getString("sourceTree", ""));
                task66Args.putString("task66Run", args.getString("runId", ""));
                task66Args.putString("task66Attempt", args.getString("runAttempt", ""));
                task66Args.putString("task66Api", Integer.toString(Build.VERSION.SDK_INT));
                task66Args.putString("task66Fixture", args.getString("fixture", ""));
                phase.runUnified(getTargetContext(), task66Args);
                log.append(phase.unifiedEvidence()).append('\n').append(phase.unifiedStream());
                if (!phase.unifiedPassed()) {
                    throw new AssertionError("Task66 acceptance failed; see TASK66_ANDROID evidence");
                }
            } else {
                throw new AssertionError("suite must be task64 or task66");
            }
            log.append("TASK6466_RESULT suite=").append(suite).append(" PASS\n");
            result.putString("stream", log.toString());
            finish(Activity.RESULT_OK, result);
        } catch (Throwable error) {
            result.putString("stream", log + "TASK6466_RESULT FAIL\n" + failure(error));
            finish(Activity.RESULT_CANCELED, result);
        }
    }

    private void validateCommon(Bundle values) {
        Context test = getContext();
        Context target = getTargetContext();
        need(test != null && target != null, "contexts unavailable");
        need(!test.getPackageName().equals(target.getPackageName()),
                "instrumentation and target contexts were not distinct");
        int api = Build.VERSION.SDK_INT;
        String expectedApi = values.getString("expectedApi", "");
        need((api == 26 || api == 34) && Integer.toString(api).equals(expectedApi),
                "unified campaign requires expected API 26 or 34; actual=" + api + " expected=" + expectedApi);
        need(values.getString("sourceCommit", "").matches("[0-9a-f]{40}"),
                "missing or malformed sealed source commit");
        need(values.getString("sourceTree", "").matches("[0-9a-f]{40}"),
                "missing or malformed sealed source tree");
        need(values.getString("pairNonce", "").matches("[0-9a-f]{32}"),
                "missing or malformed shared pair nonce");
        need(values.getString("runId", "").matches("[0-9]{1,20}"),
                "missing or malformed run identity");
        need(values.getString("runAttempt", "").matches("[1-9][0-9]{0,3}"),
                "missing or malformed attempt identity");
        String suite = values.getString("suite", "");
        need("linked-guard".equals(suite)||"linked-export".equals(suite)||"linked-restore".equals(suite)||"task64".equals(suite) || "task66".equals(suite),
                "suite must be task64 or task66");
        if ("task64".equals(suite)) {
            need(values.getString("nonce", "").matches("[0-9a-f]{32}-" + api),
                    "Task64 lane nonce is not bound to the shared pair/API");
        } else {
            need(values.getString("fixture", "").matches("task66-[A-Za-z0-9_-]+"),
                    "Task66 fixture must be isolated and non-empty");
        }
    }

    private static void need(boolean ok, String why) {
        if (!ok) throw new AssertionError("task6466-dispatch: " + why);
    }

    private static String failure(Throwable error) {
        java.io.StringWriter text = new java.io.StringWriter();
        error.printStackTrace(new java.io.PrintWriter(text));
        return text.toString();
    }
}
