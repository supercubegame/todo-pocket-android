package com.supercubegame.pockettodo;

import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/**
 * Opt-in durable step identity/completion adapter for an existing schema-2 DB.
 *
 * The default AppDatabase does not call this class.  Installing it creates only
 * the candidate table and imports existing paths once.  Legacy paths contain
 * neither stable step IDs nor completion history, so imported completion is
 * UNKNOWN (SQL NULL), never guessed false or true.  Generated IDs are migration
 * identities, not historical claims; after import all edits address step_id.
 */
public final class ActivityStepStore {
    public static final String TABLE = "activity_steps";
    private static final String CREATE =
        "CREATE TABLE activity_steps(" +
        "activity_id INTEGER NOT NULL REFERENCES activities(id) ON DELETE CASCADE," +
        "step_id TEXT NOT NULL CHECK(length(trim(step_id))>0)," +
        "position INTEGER NOT NULL CHECK(position>=0)," +
        "title TEXT NOT NULL CHECK(length(trim(title))>0)," +
        "completed INTEGER CHECK(completed IN(0,1) OR completed IS NULL)," +
        "PRIMARY KEY(activity_id,step_id),UNIQUE(activity_id,position))";
    private ActivityStepStore() {}

    /** One consistent read of revision and the ordered immutable step IDs. */
    public static final class OrderSnapshot {
        public final long activityId;
        public final long revision;
        public final List<String> stepIds;
        private OrderSnapshot(long activityId, long revision, List<String> stepIds) {
            this.activityId = activityId;
            this.revision = revision;
            this.stepIds = Collections.unmodifiableList(new ArrayList<>(stepIds));
        }
    }

    public enum ReorderOutcome {
        CHANGED,
        NO_CHANGE,
        STALE_REFRESH_REQUIRED,
        ORDER_CHANGED_REFRESH_REQUIRED
    }

    public static final class ReorderResult {
        public final ReorderOutcome outcome;
        public final long revision;
        private ReorderResult(ReorderOutcome outcome, long revision) {
            this.outcome = outcome; this.revision = revision;
        }
        public boolean changed() { return outcome == ReorderOutcome.CHANGED; }
        public boolean refreshRequired() {
            return outcome == ReorderOutcome.STALE_REFRESH_REQUIRED ||
                   outcome == ReorderOutcome.ORDER_CHANGED_REFRESH_REQUIRED;
        }
    }

    public static final class Record {
        public final long activityId;
        public final String stepId;
        public final int position;
        public final String title;
        public final ActivityResumeSelector.Completion completion;

        private Record(long activityId, String stepId, int position, String title,
                       ActivityResumeSelector.Completion completion) {
            this.activityId = activityId;
            this.stepId = stepId;
            this.position = position;
            this.title = title;
            this.completion = completion;
        }

        public ActivityResumeSelector.Step selectorStep() {
            return new ActivityResumeSelector.Step(stepId, position, title, completion);
        }
    }

    /** Explicit stable-ID edit; title changes never infer identity from text. */
    public static final class StepEdit {
        public final String stepId;
        public final String title;
        public StepEdit(String stepId, String title) {
            requireId(stepId);
            if (title == null || title.trim().isEmpty()) throw new IllegalArgumentException("step title is blank");
            this.stepId = stepId; this.title = title.trim();
        }
    }

    public static boolean installed(SQLiteDatabase db) {
        requireDb(db); return tableExists(db);
    }

    /**
     * Explicit stable-ID rename plus legacy projection. This is the bridge used
     * by the opt-in AppDatabase API; the default path editor never calls it.
     */
    public static boolean renameAndProject(SQLiteDatabase db, long activityId, String stepId, String title) {
        requireDb(db);requireInstalled(db);requireActivity(activityId);requireId(stepId);
        if (title == null || title.trim().isEmpty()) throw new IllegalArgumentException("step title is blank");
        if (db.inTransaction()) throw new IllegalStateException("step write needs its own transaction");
        db.beginTransaction();
        try {
            List<Record> before = records(db, activityId);
            Record target = find(before, stepId);
            if (target == null) throw new IllegalArgumentException("step does not exist");
            String clean = title.trim();
            if (target.title.equals(clean)) { db.setTransactionSuccessful(); return false; }
            db.execSQL("UPDATE activity_steps SET title=? WHERE activity_id=? AND step_id=?", new Object[]{clean,activityId,stepId});
            projectLegacy(db, activityId, records(db, activityId));
            bumpRevision(db);db.setTransactionSuccessful();return true;
        } finally { db.endTransaction(); }
    }

    /** Explicit completion write. Legacy paths have no completion column; their exact projection is retained. */
    public static boolean completeAndProject(SQLiteDatabase db, long activityId, String stepId, boolean completed) {
        requireDb(db);requireInstalled(db);requireActivity(activityId);requireId(stepId);
        if (db.inTransaction()) throw new IllegalStateException("step write needs its own transaction");
        db.beginTransaction();
        try {
            Record target=find(records(db,activityId),stepId);if(target==null)throw new IllegalArgumentException("step does not exist");
            boolean changed=target.completion==ActivityResumeSelector.Completion.UNKNOWN || target.completion != (completed?ActivityResumeSelector.Completion.COMPLETED:ActivityResumeSelector.Completion.INCOMPLETE);
            if (!changed){db.setTransactionSuccessful();return false;}
            db.execSQL("UPDATE activity_steps SET completed=? WHERE activity_id=? AND step_id=?",new Object[]{completed?1:0,activityId,stepId});
            // No legacy completion representation exists; transaction still binds the canonical write to this projection.
            projectLegacy(db,activityId,records(db,activityId));
            bumpRevision(db);db.setTransactionSuccessful();return true;
        } finally { db.endTransaction(); }
    }

    /** Revision/ID guarded reorder plus canonical and legacy projection in one transaction. */
    public static ReorderResult reorderAndProject(SQLiteDatabase db, OrderSnapshot observed, int from, int to) {
        requireDb(db);requireInstalled(db);if(observed==null)throw new IllegalArgumentException("order snapshot is required");
        requireActivity(observed.activityId);if(observed.stepIds.isEmpty()||from<0||to<0||from>=observed.stepIds.size()||to>=observed.stepIds.size())throw new IllegalArgumentException("invalid step order");
        if(db.inTransaction())throw new IllegalStateException("step write needs its own transaction");db.beginTransaction();
        try { long current=revision(db);if(current!=observed.revision){db.setTransactionSuccessful();return new ReorderResult(ReorderOutcome.STALE_REFRESH_REQUIRED,current);}
            List<String> actual=ids(db,observed.activityId);if(!actual.equals(observed.stepIds)){db.setTransactionSuccessful();return new ReorderResult(ReorderOutcome.ORDER_CHANGED_REFRESH_REQUIRED,current);}
            if(from==to){db.setTransactionSuccessful();return new ReorderResult(ReorderOutcome.NO_CHANGE,current);}
            ArrayList<String>wanted=new ArrayList<>(observed.stepIds);String moved=wanted.remove(from);wanted.add(to,moved);long offset=Math.addExact(wanted.size(),maxPosition(db,observed.activityId)+1L);
            db.execSQL("UPDATE activity_steps SET position=position+? WHERE activity_id=?",new Object[]{offset,observed.activityId});for(int i=0;i<wanted.size();i++)db.execSQL("UPDATE activity_steps SET position=? WHERE activity_id=? AND step_id=?",new Object[]{i,observed.activityId,wanted.get(i)});
            List<Record> now=records(db,observed.activityId);projectLegacy(db,observed.activityId,now);if(!ids(db,observed.activityId).equals(wanted))throw new IllegalStateException("step reorder readback failed");
            long next=bumpRevision(db);db.setTransactionSuccessful();return new ReorderResult(ReorderOutcome.CHANGED,next);
        } finally {db.endTransaction();}
    }

    /** Copy canonical rows to a new activity with fresh IDs and a matching legacy projection. */
    public static int copyTemplateAndProject(SQLiteDatabase db,long sourceActivity,long newActivity) {
        requireDb(db);requireInstalled(db);requireActivity(sourceActivity);requireActivity(newActivity);if(db.inTransaction())throw new IllegalStateException("template copy needs its own transaction");db.beginTransaction();
        try {int count=copyTemplateAndProjectInTransaction(db,sourceActivity,newActivity);db.setTransactionSuccessful();return count;}finally{db.endTransaction();}
    }
    /** Package bridge for AppDatabase.tx: caller owns the surrounding transaction. */
    static int copyTemplateAndProjectInTransaction(SQLiteDatabase db,long sourceActivity,long newActivity) {
        requireDb(db);requireInstalled(db);requireActivity(sourceActivity);requireActivity(newActivity);if(!db.inTransaction())throw new IllegalStateException("template copy requires transaction");
        List<Record> source=records(db,sourceActivity);int i=0;for(Record row:source){String id="copy-"+newActivity+"-"+(++i);db.execSQL("INSERT INTO activity_steps(activity_id,step_id,position,title,completed) VALUES(?,?,?,?,?)",new Object[]{newActivity,id,row.position,row.title,row.completion==ActivityResumeSelector.Completion.UNKNOWN?null:(row.completion==ActivityResumeSelector.Completion.COMPLETED?1:0)});}projectLegacyCreate(db,newActivity,records(db,newActivity));return i;
    }

    /** Snapshot for the full opt-in archive. This is read-only and includes
     * every activity parent so an empty activity is not silently dropped. */
    static ActivityStepBackupCodec.State readBackupState(SQLiteDatabase db) {
        requireDb(db); requireInstalled(db);
        ArrayList<Long> activities = new ArrayList<>();
        try (Cursor c = db.rawQuery("SELECT id FROM activities ORDER BY id", null)) {
            while (c.moveToNext()) activities.add(c.getLong(0));
        }
        ArrayList<ActivityStepBackupCodec.Step> steps = new ArrayList<>();
        try (Cursor c = db.rawQuery("SELECT activity_id,step_id,position,title,completed " +
                "FROM activity_steps ORDER BY activity_id,position", null)) {
            while (c.moveToNext()) {
                ActivityResumeSelector.Completion completion = c.isNull(4)
                    ? ActivityResumeSelector.Completion.UNKNOWN
                    : c.getInt(4) == 0 ? ActivityResumeSelector.Completion.INCOMPLETE
                    : ActivityResumeSelector.Completion.COMPLETED;
                steps.add(new ActivityStepBackupCodec.Step(c.getLong(0), c.getString(1),
                    c.getInt(2), c.getString(3), completion));
            }
        }
        return new ActivityStepBackupCodec.State(revision(db), activities, steps);
    }

    /** Validate the ordinary paths projection without creating or mutating the
     * candidate table. Used against a validated ordinary archive candidate. */
    static void validateBackupProjection(SQLiteDatabase db, ActivityStepBackupCodec.State state) {
        requireDb(db); if (state == null) throw new IllegalArgumentException("step state required");
        ArrayList<Long> activities = new ArrayList<>();
        try (Cursor c = db.rawQuery("SELECT id FROM activities ORDER BY id", null)) {
            while (c.moveToNext()) activities.add(c.getLong(0));
        }
        if (!activities.equals(state.activityIds)) throw new IllegalArgumentException("step activity parents differ");
        for (Long activity : state.activityIds) {
            ArrayList<ActivityStepBackupCodec.Step> expected = new ArrayList<>();
            for (ActivityStepBackupCodec.Step row : state.steps)
                if (row.activityId == activity) expected.add(row);
            try (Cursor c = db.rawQuery("SELECT position,text FROM paths WHERE activity_id=? ORDER BY position",
                    new String[]{Long.toString(activity)})) {
                if (c.getCount() != expected.size()) throw new IllegalArgumentException("legacy step projection count differs");
                int i = 0;
                while (c.moveToNext()) {
                    ActivityStepBackupCodec.Step row = expected.get(i++);
                    if (c.getInt(0) != row.position || !row.title.equals(c.getString(1)))
                        throw new IllegalArgumentException("legacy step projection differs");
                }
            }
        }
    }

    /** Replaces only the opt-in table inside the caller's existing transaction.
     * The legacy projection is rewritten from stable rows and therefore cannot
     * drift from the restored step identity/order. */
    static void replaceBackupStateInTransaction(SQLiteDatabase db, ActivityStepBackupCodec.State state) {
        requireDb(db); requireInstalled(db); validateBackupProjectionWithoutSteps(db, state);
        db.delete(TABLE, null, null);
        for (ActivityStepBackupCodec.Step row : state.steps) {
            Object completion = row.completion == ActivityResumeSelector.Completion.UNKNOWN ? null
                : row.completion == ActivityResumeSelector.Completion.COMPLETED ? 1 : 0;
            db.execSQL("INSERT INTO activity_steps(activity_id,step_id,position,title,completed) VALUES(?,?,?,?,?)",
                new Object[]{row.activityId, row.stepId, row.position, row.title, completion});
        }
        for (Long activity : state.activityIds) {
            ArrayList<Record> rows = new ArrayList<>();
            for (ActivityStepBackupCodec.Step row : state.steps) if (row.activityId == activity)
                rows.add(new Record(row.activityId, row.stepId, row.position, row.title, row.completion));
            projectLegacyCreate(db, activity, rows);
        }
        validateRows(db);
        if (readBackupState(db).revision != state.revision) throw new IllegalArgumentException("step revision differs");
    }

    private static void validateBackupProjectionWithoutSteps(SQLiteDatabase db, ActivityStepBackupCodec.State state) {
        ArrayList<Long> activities = new ArrayList<>();
        try (Cursor c = db.rawQuery("SELECT id FROM activities ORDER BY id", null)) {
            while (c.moveToNext()) activities.add(c.getLong(0));
        }
        if (!activities.equals(state.activityIds)) throw new IllegalArgumentException("step activity parents differ");
        for (Long activity : state.activityIds) {
            int expected = 0;
            for (ActivityStepBackupCodec.Step row : state.steps) if (row.activityId == activity) expected++;
            try (Cursor c = db.rawQuery("SELECT count(*) FROM paths WHERE activity_id=?",
                    new String[]{Long.toString(activity)})) {
                if (!c.moveToFirst() || c.getLong(0) != expected)
                    throw new IllegalArgumentException("legacy step projection count differs");
            }
        }
    }

    private static List<Record> records(SQLiteDatabase db,long activity){ArrayList<Record> out=new ArrayList<>();try(Cursor c=db.rawQuery("SELECT activity_id,step_id,position,title,completed FROM activity_steps WHERE activity_id=? ORDER BY position",new String[]{Long.toString(activity)})){while(c.moveToNext())out.add(record(c));}return out;}
    private static Record find(List<Record> rows,String id){for(Record r:rows)if(r.stepId.equals(id))return r;return null;}
    private static void projectLegacy(SQLiteDatabase db,long activity,List<Record> rows){try(Cursor c=db.rawQuery("SELECT count(*) FROM paths WHERE activity_id=?",new String[]{Long.toString(activity)})){if(!c.moveToFirst()||c.getLong(0)!=rows.size())throw new IllegalStateException("legacy paths do not match candidate steps; refusing projection");}projectLegacyCreate(db,activity,rows);}
    private static void projectLegacyCreate(SQLiteDatabase db,long activity,List<Record> rows){db.delete("paths","activity_id=?",new String[]{Long.toString(activity)});for(Record r:rows)db.execSQL("INSERT INTO paths(activity_id,position,text) VALUES(?,?,?)",new Object[]{activity,r.position,r.title});}

    /**
     * Creates the candidate table and imports all current nonempty legacy paths.
     * This is the only migration entry point and is never called by the default
     * constructor/UI.  It is atomic: an invalid legacy row rolls back both DDL
     * and inserts.  Re-running against an installed, validated table is a read-
     * only no-op returning zero.
     */
    public static int installAndMigrate(SQLiteDatabase db) {
        requireDb(db);
        if (db.inTransaction()) throw new IllegalStateException("step migration needs its own transaction");
        db.beginTransaction();
        try {
            if (tableExists(db)) {
                validateLayout(db);
                validateRows(db);
                db.setTransactionSuccessful();
                return 0;
            }
            db.execSQL(CREATE);
            int copied = 0;
            try (Cursor c = db.rawQuery(
                    "SELECT rowid,activity_id,position,text FROM paths ORDER BY activity_id,position", null)) {
                while (c.moveToNext()) {
                    long rowid = c.getLong(0);
                    long activity = c.getLong(1);
                    int position = c.getInt(2);
                    String title = c.getString(3);
                    if (rowid <= 0 || activity <= 0 || position < 0 || title == null || title.trim().isEmpty())
                        throw new IllegalArgumentException("legacy path cannot become a step");
                    String stepId = legacyId(activity, rowid);
                    db.execSQL("INSERT INTO activity_steps(activity_id,step_id,position,title,completed) VALUES(?,?,?,?,NULL)",
                        new Object[]{activity, stepId, position, title.trim()});
                    copied++;
                }
            }
            validateRows(db);
            bumpRevision(db);
            db.setTransactionSuccessful();
            return copied;
        } finally {
            db.endTransaction();
        }
    }

    /**
     * Consistent read for an editor: revision and ordered IDs come from one
     * SQLite read transaction. The transaction is always read-only.
     */
    public static OrderSnapshot readOrder(SQLiteDatabase db, long activityId) {
        requireDb(db);requireInstalled(db);requireActivity(activityId);
        if (db.inTransaction()) throw new IllegalStateException("order snapshot needs its own transaction");
        db.beginTransactionNonExclusive();
        try {
            long revision = revision(db);
            List<String> order = ids(db, activityId);
            db.setTransactionSuccessful();
            return new OrderSnapshot(activityId, revision, order);
        } finally { db.endTransaction(); }
    }

    /** Read-only snapshot. It never creates, repairs, bumps revision, or marks completion. */
    public static List<Record> read(SQLiteDatabase db, long activityId) {
        requireDb(db);requireInstalled(db);
        if (activityId <= 0) throw new IllegalArgumentException("activity ID must be positive");
        ArrayList<Record> out = new ArrayList<>();
        try (Cursor c = db.rawQuery("SELECT activity_id,step_id,position,title,completed " +
                "FROM activity_steps WHERE activity_id=? ORDER BY position",
                new String[]{Long.toString(activityId)})) {
            while (c.moveToNext()) out.add(record(c));
        }
        return Collections.unmodifiableList(out);
    }

    /** Marks exactly one stable step; this is the explicit completion write. */
    public static boolean markCompleted(SQLiteDatabase db, long activityId, String stepId, boolean completed) {
        requireDb(db);requireInstalled(db);requireActivity(activityId);requireId(stepId);
        if (db.inTransaction()) throw new IllegalStateException("step write needs its own transaction");
        db.beginTransaction();
        try {
            Integer old = null;
            try (Cursor c = db.rawQuery("SELECT completed FROM activity_steps WHERE activity_id=? AND step_id=?",
                    new String[]{Long.toString(activityId), stepId})) {
                if (!c.moveToFirst()) throw new IllegalArgumentException("step does not exist");
                if (!c.isNull(0)) old = c.getInt(0);
            }
            boolean changed = old == null || old != (completed ? 1 : 0);
            if (changed) {
                db.execSQL("UPDATE activity_steps SET completed=? WHERE activity_id=? AND step_id=?",
                    new Object[]{completed ? 1 : 0, activityId, stepId});
                bumpRevision(db);
            }
            db.setTransactionSuccessful();
            return changed;
        } finally { db.endTransaction(); }
    }

    /**
     * Reorders only from an editor snapshot. Revision and exact observed IDs
     * are checked inside the write transaction before any position update.
     * Stale/order conflicts return an explicit refresh outcome and commit no
     * row or revision change.
     */
    public static ReorderResult reorder(SQLiteDatabase db, OrderSnapshot observed, int from, int to) {
        requireDb(db);requireInstalled(db);
        if (observed == null) throw new IllegalArgumentException("order snapshot is required");
        requireActivity(observed.activityId);
        if (observed.stepIds.isEmpty() || from < 0 || to < 0 ||
                from >= observed.stepIds.size() || to >= observed.stepIds.size())
            throw new IllegalArgumentException("invalid step order");
        if (db.inTransaction()) throw new IllegalStateException("step write needs its own transaction");
        db.beginTransaction();
        try {
            long currentRevision = revision(db);
            if (currentRevision != observed.revision) {
                db.setTransactionSuccessful();
                return new ReorderResult(ReorderOutcome.STALE_REFRESH_REQUIRED, currentRevision);
            }
            List<String> current = ids(db, observed.activityId);
            if (!current.equals(observed.stepIds)) {
                db.setTransactionSuccessful();
                return new ReorderResult(ReorderOutcome.ORDER_CHANGED_REFRESH_REQUIRED, currentRevision);
            }
            if (from == to) {
                db.setTransactionSuccessful();
                return new ReorderResult(ReorderOutcome.NO_CHANGE, currentRevision);
            }
            ArrayList<String> wanted = new ArrayList<>(observed.stepIds);
            String moved = wanted.remove(from);wanted.add(to, moved);
            long offset = Math.addExact(wanted.size(), maxPosition(db, observed.activityId) + 1L);
            db.execSQL("UPDATE activity_steps SET position=position+? WHERE activity_id=?",
                new Object[]{offset, observed.activityId});
            for (int i = 0; i < wanted.size(); i++) {
                db.execSQL("UPDATE activity_steps SET position=? WHERE activity_id=? AND step_id=?",
                    new Object[]{i, observed.activityId, wanted.get(i)});
            }
            if (!ids(db, observed.activityId).equals(wanted)) throw new IllegalStateException("step reorder readback failed");
            long next = bumpRevision(db);
            db.setTransactionSuccessful();
            return new ReorderResult(ReorderOutcome.CHANGED, next);
        } finally { db.endTransaction(); }
    }

    /** Renames one stable step without changing position, ID, or completion. */
    public static boolean rename(SQLiteDatabase db, long activityId, String stepId, String title) {
        requireDb(db);requireInstalled(db);requireActivity(activityId);requireId(stepId);
        String clean = title == null ? "" : title.trim();
        if (clean.isEmpty()) throw new IllegalArgumentException("step title is blank");
        if (db.inTransaction()) throw new IllegalStateException("step write needs its own transaction");
        db.beginTransaction();
        try {
            Record before = null;
            try (Cursor c = db.rawQuery("SELECT activity_id,step_id,position,title,completed FROM activity_steps " +
                    "WHERE activity_id=? AND step_id=?", new String[]{Long.toString(activityId), stepId})) {
                if (c.moveToFirst()) before = record(c);
            }
            if (before == null) throw new IllegalArgumentException("step does not exist");
            if (before.title.equals(clean)) { db.setTransactionSuccessful();return false; }
            db.execSQL("UPDATE activity_steps SET title=? WHERE activity_id=? AND step_id=?",
                new Object[]{clean, activityId, stepId});
            Record after = read(db, activityId).stream().filter(x -> x.stepId.equals(stepId)).findFirst().orElse(null);
            if (after == null || !after.stepId.equals(before.stepId) || after.position != before.position ||
                    after.completion != before.completion || !after.title.equals(clean))
                throw new IllegalStateException("step rename readback failed");
            bumpRevision(db);db.setTransactionSuccessful();return true;
        } finally { db.endTransaction(); }
    }

    private static Record record(Cursor c) {
        ActivityResumeSelector.Completion completion = c.isNull(4) ?
            ActivityResumeSelector.Completion.UNKNOWN :
            (c.getInt(4) == 1 ? ActivityResumeSelector.Completion.COMPLETED :
                ActivityResumeSelector.Completion.INCOMPLETE);
        return new Record(c.getLong(0), c.getString(1), c.getInt(2), c.getString(3), completion);
    }
    private static String legacyId(long activity, long rowid) { return "legacy-" + activity + "-" + rowid; }
    private static void requireDb(SQLiteDatabase db) { if (db == null || !db.isOpen()) throw new IllegalArgumentException("database is closed"); }
    private static void requireActivity(long id) { if (id <= 0) throw new IllegalArgumentException("activity ID must be positive"); }
    private static void requireId(String id) { if (id == null || id.trim().isEmpty()) throw new IllegalArgumentException("step ID is blank"); }
    private static void requireInstalled(SQLiteDatabase db) {
        if (!tableExists(db)) throw new IllegalStateException("activity step candidate is not installed");
    }
    private static boolean tableExists(SQLiteDatabase db) {
        try (Cursor c = db.rawQuery("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", new String[]{TABLE})) {
            return c.moveToFirst();
        }
    }
    private static void validateLayout(SQLiteDatabase db) {
        String[] expected = {"activity_id", "step_id", "position", "title", "completed"};
        ArrayList<String> actual = new ArrayList<>();
        try (Cursor c = db.rawQuery("PRAGMA table_info(activity_steps)", null)) {
            while (c.moveToNext()) actual.add(c.getString(1));
        }
        if (!actual.equals(java.util.Arrays.asList(expected))) throw new IllegalStateException("activity_steps layout mismatch");
    }
    private static void validateRows(SQLiteDatabase db) {
        Set<String> keys = new HashSet<>();Set<String> positions = new HashSet<>();long previousActivity = -1;int expectedPosition = 0;
        try (Cursor c = db.rawQuery("SELECT activity_id,step_id,position,title,completed FROM activity_steps ORDER BY activity_id,position", null)) {
            while (c.moveToNext()) {
                long activity = c.getLong(0);String id = c.getString(1);int position = c.getInt(2);String title = c.getString(3);
                if (activity <= 0 || id == null || id.trim().isEmpty() || title == null || title.trim().isEmpty() || position < 0 ||
                    (!c.isNull(4) && c.getInt(4) != 0 && c.getInt(4) != 1)) throw new IllegalStateException("invalid activity step row");
                if (activity != previousActivity) { previousActivity = activity;expectedPosition = 0; }
                if (position != expectedPosition++) throw new IllegalStateException("activity step order is not contiguous");
                if (!keys.add(activity + "" + id) || !positions.add(activity + "" + position))
                    throw new IllegalStateException("duplicate activity step identity/order");
            }
        }
    }
    private static List<String> ids(SQLiteDatabase db, long activity) {
        ArrayList<String> out = new ArrayList<>();
        try (Cursor c = db.rawQuery("SELECT step_id FROM activity_steps WHERE activity_id=? ORDER BY position", new String[]{Long.toString(activity)})) {
            while (c.moveToNext()) out.add(c.getString(0));
        }
        return out;
    }
    private static long maxPosition(SQLiteDatabase db, long activity) {
        try (Cursor c = db.rawQuery("SELECT COALESCE(MAX(position),-1) FROM activity_steps WHERE activity_id=?", new String[]{Long.toString(activity)})) {
            if (!c.moveToFirst()) throw new IllegalStateException("cannot read step positions");return c.getLong(0);
        }
    }
    private static long revision(SQLiteDatabase db) {
        try (Cursor c = db.rawQuery("SELECT value FROM revision WHERE id=1", null)) {
            if (!c.moveToFirst()) throw new IllegalStateException("revision row missing");
            return c.getLong(0);
        }
    }
    private static long bumpRevision(SQLiteDatabase db) {
        long next = Math.incrementExact(revision(db));
        db.execSQL("UPDATE revision SET value=? WHERE id=1", new Object[]{next});
        return next;
    }
}
