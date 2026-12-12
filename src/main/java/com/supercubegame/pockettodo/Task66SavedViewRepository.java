package com.supercubegame.pockettodo;

import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * Review-only Task 66 metadata adapter.
 *
 * This helper is deliberately separate from AppDatabase and Task71Store.  It
 * only opens an explicitly named task66-*.db file, so normal pocket-v12.db
 * startup and existing users cannot acquire saved-view rows accidentally.
 * Business data is never copied here: query() reads the caller-supplied,
 * already-open Task71 business connection and uses its rebate_balances view.
 *
 * A metadata write is transactional in this helper.  Business mutations must
 * remain in the caller's Task71 transaction; query() is read-only and sees
 * the business database's committed snapshot.  This class does not notify,
 * schedule, migrate, or change activities, ledger rows, or allocations.
 */
public final class Task66SavedViewRepository extends SQLiteOpenHelper {
    public static final int METADATA_VERSION = 1;
    public static final String METADATA_TABLE = "saved_views";

    /** Metadata only: no category display name, activity row, or business copy. */
    public static final String METADATA_DDL =
        "CREATE TABLE saved_views(" +
        "view_id INTEGER PRIMARY KEY CHECK(view_id>0)," +
        "category_id INTEGER NOT NULL CHECK(category_id>0)," +
        "outstanding_only INTEGER NOT NULL CHECK(outstanding_only IN(0,1))," +
        "removed INTEGER NOT NULL DEFAULT 0 CHECK(removed IN(0,1)))";

    /**
     * Category is matched by stable ID.  The EXISTS clause intentionally keeps
     * multiple pending plans for one activity as one activity result; the
     * projected SUM is only a display total and never changes filtering.
     * Archived activities are excluded because the native business schema
     * defines activities.archived.
     */
    public static final String MATCH_QUERY =
        "SELECT a.id,a.category_id,c.name,a.title," +
        "COALESCE((SELECT SUM(b.pending_cents) FROM rebate_balances b " +
        "WHERE b.owner_activity_id=a.id),0) " +
        "FROM activities a JOIN categories c ON c.id=a.category_id " +
        "WHERE a.category_id=CAST(? AS INTEGER) AND a.archived=0 " +
        "AND (?='0' OR EXISTS (SELECT 1 FROM rebate_balances r " +
        "WHERE r.owner_activity_id=a.id AND r.pending_cents>0)) " +
        "ORDER BY a.id";

    private static String validName(String name) {
        if (name == null || !name.matches("task66-[A-Za-z0-9_-]+\\.db"))
            throw new IllegalArgumentException("Task66 review requires an explicit task66-*.db name");
        return name;
    }

    /** Stable metadata, suitable for rendering without reopening business rows. */
    public static final class SavedView {
        public final long viewId, categoryId;
        public final boolean outstandingOnly;
        private SavedView(long viewId,long categoryId,boolean outstandingOnly) {
            this.viewId=positive(viewId,"view ID");
            this.categoryId=positive(categoryId,"category ID");
            this.outstandingOnly=outstandingOnly;
        }
    }

    /** Live business result; categoryName is display data, never a key. */
    public static final class Match {
        public final long activityId, categoryId, pendingCents;
        public final String categoryName, title;
        private Match(Cursor c) {
            activityId=c.getLong(0); categoryId=c.getLong(1);
            categoryName=c.getString(2); title=c.getString(3);
            pendingCents=c.getLong(4);
        }
    }

    public static Task66SavedViewRepository openCandidate(Context context,String name) {
        return new Task66SavedViewRepository(context,validName(name));
    }

    private Task66SavedViewRepository(Context context,String name) {
        super(context.getApplicationContext(),name,null,METADATA_VERSION);
        setWriteAheadLoggingEnabled(true);
    }

    @Override public void onConfigure(SQLiteDatabase db) {
        db.setForeignKeyConstraintsEnabled(true);
    }

    @Override public void onCreate(SQLiteDatabase db) {
        db.execSQL(METADATA_DDL);
    }

    @Override public void onUpgrade(SQLiteDatabase db,int oldVersion,int newVersion) {
        throw new IllegalStateException("Task66 metadata has no implicit migration; preserve review DB");
    }

    @Override public void onDowngrade(SQLiteDatabase db,int oldVersion,int newVersion) {
        throw new IllegalStateException("Task66 metadata does not support downgrade");
    }

    public synchronized void save(long viewId,long categoryId,boolean outstandingOnly) {
        positive(viewId,"view ID"); positive(categoryId,"category ID");
        SQLiteDatabase db=getWritableDatabase(); db.beginTransaction();
        try {
            db.execSQL("INSERT INTO saved_views(view_id,category_id,outstanding_only,removed) VALUES(?,?,?,0)",
                       new Object[]{viewId,categoryId,outstandingOnly?1:0});
            db.setTransactionSuccessful();
        } finally { db.endTransaction(); }
    }

    /** Active views only; removed rows remain private metadata for undo(). */
    public synchronized List<SavedView> list() {
        ArrayList<SavedView> out=new ArrayList<>();
        try (Cursor c=getReadableDatabase().rawQuery(
                "SELECT view_id,category_id,outstanding_only FROM saved_views WHERE removed=0 ORDER BY view_id",null)) {
            while(c.moveToNext()) out.add(new SavedView(c.getLong(0),c.getLong(1),c.getInt(2)!=0));
        }
        return Collections.unmodifiableList(out);
    }

    /** Open an active predicate by stable saved-view ID, never by name. */
    public synchronized SavedView open(long viewId) {
        positive(viewId,"view ID");
        try (Cursor c=getReadableDatabase().rawQuery(
                "SELECT view_id,category_id,outstanding_only FROM saved_views WHERE view_id=? AND removed=0",
                new String[]{Long.toString(viewId)})) {
            if(!c.moveToFirst()) throw new IllegalArgumentException("Saved view not found or removed");
            SavedView row = new SavedView(c.getLong(0),c.getLong(1),c.getInt(2)!=0);
            if(c.moveToNext()) throw new IllegalStateException("Saved view ID is not unique");
            return row;
        }
    }

    /** Remove metadata only. The row remains undoable and business rows are untouched. */
    public synchronized boolean remove(long viewId) {
        positive(viewId,"view ID");
        SQLiteDatabase db=getWritableDatabase(); db.beginTransaction();
        try {
            boolean found=false;
            try (Cursor c=db.rawQuery("SELECT 1 FROM saved_views WHERE view_id=? AND removed=0",
                                      new String[]{Long.toString(viewId)})) { found=c.moveToFirst(); }
            // UPDATE only: retain the metadata row so undo() can restore it.
            if(found) db.execSQL("UPDATE saved_views SET removed=1 WHERE view_id=? AND removed=0",
                                 new Object[]{viewId});
            db.setTransactionSuccessful(); return found;
        } finally { db.endTransaction(); }
    }

    /** Restore a removed metadata row; no business write. */
    public synchronized boolean undo(long viewId) {
        positive(viewId,"view ID");
        SQLiteDatabase db=getWritableDatabase(); db.beginTransaction();
        try {
            boolean found=false;
            try (Cursor c=db.rawQuery("SELECT 1 FROM saved_views WHERE view_id=? AND removed=1",
                                      new String[]{Long.toString(viewId)})) { found=c.moveToFirst(); }
            if(found) db.execSQL("UPDATE saved_views SET removed=0 WHERE view_id=? AND removed=1",
                                 new Object[]{viewId});
            db.setTransactionSuccessful(); return found;
        } finally { db.endTransaction(); }
    }

    /**
     * Evaluate against the live Task71 business DB.  This method performs no
     * writes and does not open the default app database.  Callers should make
     * ledger/allocation changes in their normal Task71 transaction, commit,
     * then call this method again for a live result.
     */
    public synchronized List<Match> query(SQLiteDatabase businessDb,long viewId) {
        if(businessDb==null || !businessDb.isOpen()) throw new IllegalArgumentException("Open business DB required");
        SavedView view=open(viewId);
        ArrayList<Match> out=new ArrayList<>();
        try (Cursor c=businessDb.rawQuery(MATCH_QUERY,new String[]{Long.toString(view.categoryId),view.outstandingOnly?"1":"0"})) {
            while(c.moveToNext()) out.add(new Match(c));
        }
        return Collections.unmodifiableList(out);
    }

    private static long positive(long value,String label) {
        if(value<=0) throw new IllegalArgumentException("Invalid "+label);
        return value;
    }
}
