package com.supercubegame.pockettodo;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.os.Bundle;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.nio.file.StandardOpenOption;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.Enumeration;
import java.util.List;
import java.util.Set;
import java.util.TreeSet;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

/**
 * Real schema-2 instrumentation contract for the opt-in #09/#51 full archive.
 * It owns isolated databases/media per case and never calls the default backup
 * path. This is intentionally an Instrumentation runner, not a JUnit mirror.
 */
public final class ActivityStepArchiveDeviceTest extends Instrumentation {
    private static final String ROOT_NAME = "task0951-device";
    private static final long BUDGET = 64L * 1024L * 1024L;
    private final StringBuilder stream = new StringBuilder();
    private Bundle launchArguments;
    private int assertions;

    private static final class Fixture implements AutoCloseable {
        final String id;
        final Context context;
        final Path root, sourceMediaRoot, targetMediaRoot, archive;
        final String sourceName, targetName;
        AppDatabase source, target;
        String privateId, sharedId;
        Fixture(Context c, String caseId) throws Exception {
            id = caseId; context = c;
            root = c.getFilesDir().toPath().resolve(ROOT_NAME).resolve(caseId);
            if (Files.exists(root, LinkOption.NOFOLLOW_LINKS)) BackupArchive.deleteTree(root);
            Files.createDirectories(root);
            sourceMediaRoot = Files.createDirectories(root.resolve("source-media"));
            targetMediaRoot = Files.createDirectories(root.resolve("target-media"));
            archive = root.resolve("working.backup");
            sourceName = "task0951-" + caseId.replace('-', '_') + "-source.db";
            targetName = "task0951-" + caseId.replace('-', '_') + "-target.db";
            c.deleteDatabase(sourceName); c.deleteDatabase(targetName);
        }
        @Override public void close() throws Exception {
            if (source != null) source.close();
            if (target != null) target.close();
        }
    }

    @Override public void onCreate(Bundle args) {
        launchArguments = args == null ? new Bundle() : new Bundle(args);
        super.onCreate(args);
        start();
    }

    @Override public void onStart() {
        Bundle result = new Bundle();
        try {
            require(getTargetContext().getPackageName().equals("com.supercubegame.pockettodo.v12.preview"),
                "isolated preview package required");
            boolean all = runAllCases(getTargetContext());
            result.putString("stream", stream.toString());
            if (!all) throw new AssertionError("one or more TASK0951 cases failed");
            finish(Activity.RESULT_OK, result);
        } catch (Throwable error) {
            StringWriter text = new StringWriter();
            error.printStackTrace(new PrintWriter(text));
            result.putString("stream", stream + "TASK0951_FAILED\n" + text);
            finish(Activity.RESULT_CANCELED, result);
        }
    }

    private interface CaseAction { void run() throws Exception; }
    private boolean oneCase(String id, CaseAction action) {
        try { action.run(); return true; }
        catch (Throwable error) {
            stream.append("TASK0951_CASE id=").append(id).append(" result=FAIL failure=")
                .append(error.getClass().getSimpleName()).append("\n");
            StringWriter detail = new StringWriter();
            error.printStackTrace(new PrintWriter(detail));
            for (String line : detail.toString().split("\\r?\\n")) {
                stream.append("TASK0951_DIAGNOSTIC ").append(id).append(" ").append(line).append("\n");
            }
            return false;
        }
    }
    private boolean runAllCases(Context context) throws Exception {
        boolean all = true;
        all &= oneCase("full_roundtrip_populated_schema2", () -> roundTrip(context));
        all &= oneCase("reject_missing_media_preserves_target", () -> rejectDamaged(context, false));
        all &= oneCase("reject_corrupt_media_preserves_target", () -> rejectDamaged(context, true));
        all &= oneCase("reject_stale_target_after_prepare", () -> rejectStale(context));
        Bundle args = launchArguments;
        String commit = args == null ? null : args.getString("task0951SourceCommit", "UNBOUND");
        String tree = args == null ? null : args.getString("task0951SourceTree", "UNBOUND");
        String run = args == null ? null : args.getString("task0951RunId", "UNBOUND");
        String qemu = args == null ? null : args.getString("task0951Qemu", "UNBOUND");
        String nonce = args == null ? null : args.getString("task0951Nonce", run == null ? "UNBOUND" : run);
        String attempt = args == null ? null : args.getString("task0951Attempt", "UNBOUND");
        stream.append("TASK0951_RECEIPT cases=4 assertions=").append(assertions)
            .append(" status=").append(all ? "PASS" : "FAIL")
            .append(" android_api=").append(android.os.Build.VERSION.SDK_INT)
            .append(" sdk=").append(android.os.Build.VERSION.SDK_INT)
            .append(" qemu=").append(qemu == null ? "UNBOUND" : qemu)
            .append(" nonce=").append(nonce == null ? "UNBOUND" : nonce)
            .append(" attempt=").append(attempt == null ? "UNBOUND" : attempt)
            .append(" source_commit=").append(commit == null ? "UNBOUND" : commit)
            .append(" source_tree=").append(tree == null ? "UNBOUND" : tree)
            .append(" run_id=").append(run == null ? "UNBOUND" : run).append("\n");
        return all;
    }

    private void roundTrip(Context c) throws Exception {
        try (Fixture f = fixture(c, "full_roundtrip_populated_schema2")) {
            seedSource(f); seedTarget(f); editAndCopy(f);
            MediaRepository sourceMedia = new MediaRepository(f.sourceMediaRoot, BUDGET);
            f.source.exportActivityStepArchive(f.archive, sourceMedia);
            byte[] archiveBytes = Files.readAllBytes(f.archive);
            ActivityStepFullArchive.Decoded expected;
            try (BackupArchive.Snapshot snapshot = BackupArchive.read(f.archive, f.root.resolve("read-stage"), BUDGET)) {
                expected = ActivityStepFullArchive.decode(snapshot.state());
            }
            String archiveSha = digest(archiveBytes);
            String ordinarySha = digest(expected.businessState);
            String stepSha = digest(expected.stepState);
            byte[] targetBefore = ordinaryState(f.target);
            byte[] targetStepsBefore = stepBytes(f.target);
            require(!Arrays.equals(targetBefore, expected.businessState), "target must be populated and distinct");
            AppDatabase.ActivityStepRestorePlan plan = f.target.prepareActivityStepArchiveRestore(
                f.archive, f.root.resolve("prepare-stage"), BUDGET);
            f.target.confirmActivityStepArchiveRestore(plan,
                new MediaRepository(f.targetMediaRoot, BUDGET));
            f.target.close(); f.target = null;
            f.target = new AppDatabase(c, f.targetName);
            verifyRestored(f, expected);
            byte[] after = ordinaryState(f.target);
            byte[] afterSteps = stepBytes(f.target);
            require(Arrays.equals(after, expected.businessState), "ordinary state changed after reopen");
            require(Arrays.equals(afterSteps, expected.stepState), "step state changed after reopen");
            stream.append("TASK0951_CASE id=").append(f.id).append(" result=PASS")
                .append(" archive_bytes=").append(archiveBytes.length).append(" archive_sha256=").append(archiveSha)
                .append(" ordinary_bytes=").append(expected.businessState.length).append(" ordinary_sha256=").append(ordinarySha)
                .append(" step_bytes=").append(expected.stepState.length).append(" step_sha256=").append(stepSha)
                .append(" target_before_bytes=").append(targetBefore.length).append(" target_before_sha256=").append(digest(targetBefore))
                .append(" target_before_steps_bytes=").append(targetStepsBefore.length).append(" target_before_steps_sha256=").append(digest(targetStepsBefore))
                .append(" target_after_bytes=").append(after.length).append(" target_after_sha256=").append(digest(after))
                .append(" target_after_steps_bytes=").append(afterSteps.length).append(" target_after_steps_sha256=").append(digest(afterSteps))
                .append(" stable_ids=").append(stepIdentitySummary(f.target, 100L)).append("|").append(stepIdentitySummary(f.target, 101L))
                .append(" projections=").append(encodedProjectionSummary(f.target, 100L)).append("|").append(encodedProjectionSummary(f.target, 101L))
                .append(" private_media=").append(f.privateId).append(" shared_media=").append(f.sharedId)
                .append(" private_bytes=").append(Files.size(f.sourceMediaRoot.resolve(f.privateId)))
                .append(" shared_bytes=").append(Files.size(f.sourceMediaRoot.resolve(f.sharedId)))
                .append("\n");
        }
    }

    private void rejectDamaged(Context c, boolean corrupt) throws Exception {
        String id = corrupt ? "reject_corrupt_media_preserves_target" : "reject_missing_media_preserves_target";
        try (Fixture f = fixture(c, id)) {
            seedSource(f); seedTarget(f); editAndCopy(f);
            MediaRepository media = new MediaRepository(f.sourceMediaRoot, BUDGET);
            f.source.exportActivityStepArchive(f.archive, media);
            if (corrupt) corruptMediaEntry(f.archive, f.privateId);
            else removeMediaEntry(f.archive, f.privateId);
            byte[] before = ordinaryState(f.target), beforeSteps = stepBytes(f.target);
            boolean rejected = false; String failure = "";
            try {
                AppDatabase.ActivityStepRestorePlan plan = f.target.prepareActivityStepArchiveRestore(
                    f.archive, f.root.resolve("prepare-stage"), BUDGET);
                f.target.confirmActivityStepArchiveRestore(plan,
                    new MediaRepository(f.targetMediaRoot, BUDGET));
            } catch (IOException | IllegalArgumentException | IllegalStateException expected) {
                rejected = true; failure = expected.getClass().getSimpleName();
            }
            require(rejected, id + " must reject");
            require(Arrays.equals(before, ordinaryState(f.target)), id + " changed ordinary state");
            require(Arrays.equals(beforeSteps, stepBytes(f.target)), id + " changed step state");
            stream.append("TASK0951_CASE id=").append(id).append(" result=PASS")
                .append(" rejection=").append(failure)
                .append(" archive_bytes=").append(Files.size(f.archive))
                .append(" archive_sha256=").append(digest(Files.readAllBytes(f.archive)))
                .append(" target_before_bytes=").append(before.length)
                .append(" target_before_sha256=").append(digest(before))
                .append(" target_after_bytes=").append(ordinaryState(f.target).length)
                .append(" target_after_sha256=").append(digest(ordinaryState(f.target)))
                .append(" target_before_steps_bytes=").append(beforeSteps.length)
                .append(" target_before_steps_sha256=").append(digest(beforeSteps))
                .append(" target_after_steps_bytes=").append(stepBytes(f.target).length)
                .append(" target_after_steps_sha256=").append(digest(stepBytes(f.target))).append("\n");
        }
    }

    private void rejectStale(Context c) throws Exception {
        String id = "reject_stale_target_after_prepare";
        try (Fixture f = fixture(c, id)) {
            seedSource(f); seedTarget(f); editAndCopy(f);
            f.source.exportActivityStepArchive(f.archive, new MediaRepository(f.sourceMediaRoot, BUDGET));
            byte[] archive = Files.readAllBytes(f.archive);
            AppDatabase.ActivityStepRestorePlan plan = f.target.prepareActivityStepArchiveRestore(
                f.archive, f.root.resolve("prepare-stage"), BUDGET);
            // This is a real post-prepare business write, not a test-only seam.
            ActivityStepStore.OrderSnapshot observed = f.target.readActivityStepOrder(100L);
            List<String> ids = observed.stepIds;
            require(!ids.isEmpty(), "stale target step fixture missing");
            f.target.completeActivityStep(100L, ids.get(0), true);
            byte[] afterStale = ordinaryState(f.target), afterStaleSteps = stepBytes(f.target);
            boolean rejected = false; String failure = "";
            try {
                f.target.confirmActivityStepArchiveRestore(plan,
                    new MediaRepository(f.targetMediaRoot, BUDGET));
            } catch (IllegalArgumentException | IllegalStateException | IOException expected) {
                rejected = true; failure = expected.getClass().getSimpleName();
            }
            require(rejected, "stale target must reject");
            require(Arrays.equals(afterStale, ordinaryState(f.target)), "stale reject lost ordinary state");
            require(Arrays.equals(afterStaleSteps, stepBytes(f.target)), "stale reject lost step state");
            stream.append("TASK0951_CASE id=").append(id).append(" result=PASS")
                .append(" rejection=").append(failure).append(" archive_bytes=").append(archive.length)
                .append(" archive_sha256=").append(digest(archive))
                .append(" target_after_stale_bytes=").append(afterStale.length)
                .append(" target_after_stale_sha256=").append(digest(afterStale))
                .append(" target_after_stale_steps_bytes=").append(afterStaleSteps.length)
                .append(" target_after_stale_steps_sha256=").append(digest(afterStaleSteps)).append("\n");
        }
    }

    private Fixture fixture(Context c, String id) throws Exception { return new Fixture(c, id); }

    private void seedSource(Fixture f) throws Exception {
        f.source = new AppDatabase(f.context, f.sourceName);
        f.source.addCategory(1L, "Archive category");
        f.source.addActivity(100L, 1L, 0L, "Same title activity");
        f.source.savePath(100L, Arrays.asList("Same step", "Same step"));
        SQLiteDatabase raw = f.source.getWritableDatabase();
        require(ActivityStepStore.installAndMigrate(raw) == 2, "source opt-in migration count");
        MediaRepository media = new MediaRepository(f.sourceMediaRoot, BUDGET);
        f.privateId = media.copy(new ByteArrayInputStream("private-source-bytes".getBytes("UTF-8")));
        f.sharedId = media.copy(new ByteArrayInputStream("shared-source-bytes".getBytes("UTF-8")));
        f.source.registerMedia(f.privateId, "application/octet-stream", 20L);
        f.source.registerMedia(f.sharedId, "application/octet-stream", 19L);
        f.source.createNote("private-note", 100L, "Private note");
        f.source.saveNote("private-note", Arrays.asList(
            NoteDocument.Block.text("private-text", "private body", true),
            NoteDocument.Block.image("private-image", f.privateId, "private bytes", true)));
        f.source.createNote("shared-note", 100L, "Shared note");
        f.source.saveNote("shared-note", Collections.singletonList(
            NoteDocument.Block.image("shared-image", f.sharedId, "shared bytes", false)));
    }

    private void seedTarget(Fixture f) throws Exception {
        f.target = new AppDatabase(f.context, f.targetName);
        f.target.addCategory(1L, "Target category");
        f.target.addActivity(100L, 1L, 0L, "Target activity");
        f.target.savePath(100L, Arrays.asList("Target step", "Target step"));
        f.target.addActivity(101L, 1L, 0L, "Target copied activity");
        f.target.savePath(101L, Collections.singletonList("Target copy"));
        SQLiteDatabase raw = f.target.getWritableDatabase();
        require(ActivityStepStore.installAndMigrate(raw) == 3, "target opt-in migration count");
        MediaRepository media = new MediaRepository(f.targetMediaRoot, BUDGET);
        String targetMedia = media.copy(new ByteArrayInputStream("target-only-bytes".getBytes("UTF-8")));
        f.target.registerMedia(targetMedia, "application/octet-stream", 17L);
        f.target.createNote("target-note", 100L, "Target note");
        f.target.saveNote("target-note", Collections.singletonList(
            NoteDocument.Block.text("target-text", "target body", true)));
    }

    private void editAndCopy(Fixture f) throws Exception {
        ActivityStepStore.OrderSnapshot first = f.source.readActivityStepOrder(100L);
        require(first.stepIds.size() == 2, "same-title source has two stable steps");
        String firstId = first.stepIds.get(0), secondId = first.stepIds.get(1);
        require(f.source.renameActivityStep(100L, firstId, "Renamed same-title step"), "stable rename did not write");
        ActivityStepStore.OrderSnapshot renamed = f.source.readActivityStepOrder(100L);
        ActivityStepStore.ReorderResult moved = f.source.reorderActivitySteps(renamed, 0, 1);
        require(moved.changed(), "stable reorder did not write");
        require(f.source.completeActivityStep(100L, secondId, true), "stable completion did not write");
        List<ActivityStepStore.Record> sourceRows = ActivityStepStore.read(f.source.getReadableDatabase(), 100L);
        require(sourceRows.get(0).stepId.equals(secondId) && sourceRows.get(0).completion == ActivityResumeSelector.Completion.COMPLETED,
            "edited second step lost stable identity/completion");
        require(sourceRows.get(1).stepId.equals(firstId) && sourceRows.get(1).completion == ActivityResumeSelector.Completion.UNKNOWN,
            "renamed first step lost UNKNOWN state");
        require(f.source.path(100L).equals(Arrays.asList("Same step", "Renamed same-title step")),
            "legacy projection failed after reorder/rename");
        try (AppDatabase.ActivityTemplatePlan plan = f.source.prepareActivityTemplate(100L)) {
            long copy = f.source.confirmActivityTemplate(plan, "Copied same-title activity");
            require(copy == 101L, "template copy id is not deterministic fixture id");
        }
        List<ActivityStepStore.Record> copied = ActivityStepStore.read(f.source.getReadableDatabase(), 101L);
        require(copied.size() == 2 && !copied.get(0).stepId.equals(sourceRows.get(0).stepId) &&
            copied.get(0).completion == ActivityResumeSelector.Completion.COMPLETED &&
            copied.get(1).completion == ActivityResumeSelector.Completion.UNKNOWN,
            "template copy did not use fresh stable IDs/tri-state");
        require(f.source.path(101L).equals(Arrays.asList("Same step", "Renamed same-title step")),
            "template copy legacy projection differs");
        assertions += 12;
    }

    private void verifyRestored(Fixture f, ActivityStepFullArchive.Decoded expected) throws Exception {
        List<ActivityStepStore.Record> first = ActivityStepStore.read(f.target.getReadableDatabase(), 100L);
        List<ActivityStepStore.Record> copy = ActivityStepStore.read(f.target.getReadableDatabase(), 101L);
        require(first.size() == 2 && copy.size() == 2, "reopened restored rows missing");
        require(first.get(0).completion == ActivityResumeSelector.Completion.COMPLETED &&
            first.get(1).completion == ActivityResumeSelector.Completion.UNKNOWN,
            "reopened source tri-state differs");
        require(first.get(0).stepId.startsWith("legacy-") && first.get(1).stepId.startsWith("legacy-"),
            "reopened source stable IDs differ");
        require(copy.get(0).stepId.startsWith("copy-101-") && copy.get(1).stepId.startsWith("copy-101-"),
            "reopened copied IDs differ");
        require(f.target.path(100L).equals(Arrays.asList("Same step", "Renamed same-title step")) &&
            f.target.path(101L).equals(Arrays.asList("Same step", "Renamed same-title step")),
            "reopened legacy projection differs");
        try (Cursor c = f.target.getReadableDatabase().rawQuery("SELECT id,bytes FROM media ORDER BY id", null)) {
            MediaRepository media = new MediaRepository(f.targetMediaRoot, BUDGET);
            Set<String> ids = new TreeSet<>();
            while (c.moveToNext()) {
                String mediaId = c.getString(0); ids.add(mediaId); media.verify(mediaId);
                require(Files.size(media.path(mediaId)) == c.getLong(1), "reopened media size differs");
            }
            require(ids.contains(f.privateId) && ids.contains(f.sharedId), "restored private/shared media refs missing");
            require(Arrays.equals(Files.readAllBytes(media.path(f.privateId)), "private-source-bytes".getBytes("UTF-8")),
                "restored private media bytes differ");
            require(Arrays.equals(Files.readAllBytes(media.path(f.sharedId)), "shared-source-bytes".getBytes("UTF-8")),
                "restored shared media bytes differ");
        }
        List<NoteDocument.Block> privateBlocks = f.target.noteBlocks("private-note");
        require(privateBlocks.size() == 2 && privateBlocks.get(0).privateContent && privateBlocks.get(1).privateContent,
            "restored private note refs/privacy differ");
        require(privateBlocks.get(1).assetId.equals(f.privateId), "restored private media ref differs");
        List<NoteDocument.Block> sharedBlocks = f.target.noteBlocks("shared-note");
        require(sharedBlocks.size() == 1 && !sharedBlocks.get(0).privateContent && sharedBlocks.get(0).assetId.equals(f.sharedId),
            "restored shared media ref/privacy differs");
        require(expected.steps.steps.size() == 4 && expected.steps.activityIds.equals(Arrays.asList(100L, 101L)),
            "archive step payload differs");
        assertions += 11;
    }

    private static String stepIdentitySummary(AppDatabase db, long activity) {
        List<ActivityStepStore.Record> rows = ActivityStepStore.read(db.getReadableDatabase(), activity);
        StringBuilder out = new StringBuilder();
        for (int i = 0; i < rows.size(); i++) {
            if (i > 0) out.append(',');
            ActivityStepStore.Record row = rows.get(i);
            out.append(row.stepId).append(':').append(row.position).append(':').append(row.completion.name());
        }
        return out.toString();
    }

    private static String projectionSummary(AppDatabase db, long activity) {
        List<String> rows = db.path(activity);
        return String.join(",", rows);
    }
    private static String encodedProjectionSummary(AppDatabase db, long activity) {
        return projectionSummary(db, activity).replace(" ", "%20");
    }

    private static byte[] ordinaryState(AppDatabase db) throws Exception {
        Method method = AppDatabase.class.getDeclaredMethod("stepArchiveOrdinaryState", SQLiteDatabase.class);
        method.setAccessible(true);
        try { return ((byte[]) method.invoke(null, db.getReadableDatabase())).clone(); }
        catch (InvocationTargetException e) {
            Throwable cause = e.getCause(); if (cause instanceof Exception) throw (Exception) cause; throw e;
        }
    }

    private static byte[] stepBytes(AppDatabase db) {
        return ActivityStepBackupCodec.encode(ActivityStepStore.readBackupState(db.getReadableDatabase()));
    }

    private static String digest(byte[] bytes) throws Exception {
        MessageDigest hash = MessageDigest.getInstance("SHA-256");
        byte[] value = hash.digest(bytes); StringBuilder out = new StringBuilder(64);
        for (byte b : value) out.append(Character.forDigit((b >>> 4) & 15, 16)).append(Character.forDigit(b & 15, 16));
        return out.toString();
    }

    private static void removeMediaEntry(Path archive, String id) throws Exception {
        rewriteArchive(archive, "media/" + id, null);
    }

    private static void corruptMediaEntry(Path archive, String id) throws Exception {
        rewriteArchive(archive, "media/" + id, new byte[]{0x55, 0x66, 0x77});
    }

    private static void rewriteArchive(Path archive, String removed, byte[] replacement) throws Exception {
        Path temporary = archive.resolveSibling(".test-mutated.part");
        try (ZipFile zip = new ZipFile(archive.toFile());
             ZipOutputStream out = new ZipOutputStream(Files.newOutputStream(temporary,
                 StandardOpenOption.CREATE, StandardOpenOption.TRUNCATE_EXISTING, StandardOpenOption.WRITE))) {
            Enumeration<? extends ZipEntry> entries = zip.entries();
            while (entries.hasMoreElements()) {
                ZipEntry input = entries.nextElement();
                if (input.getName().equals(removed) && replacement == null) continue;
                ZipEntry output = new ZipEntry(input.getName()); out.putNextEntry(output);
                if (input.getName().equals(removed) && replacement != null) out.write(replacement);
                else try (java.io.InputStream in = zip.getInputStream(input)) {
                    byte[] buffer = new byte[8192]; int n;
                    while ((n = in.read(buffer)) != -1) out.write(buffer, 0, n);
                }
                out.closeEntry();
            }
        }
        Files.move(temporary, archive, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
    }

    private static void require(boolean value, String message) {
        if (!value) throw new AssertionError(message);
    }
}
