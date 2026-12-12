package com.supercubegame.pockettodo;

import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;

import java.io.ByteArrayOutputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/**
 * Explicit Task 71 data-layer candidate. This is not the default AppDatabase,
 * not Schema4Store, and not a release migration. Callers must explicitly open a
 * task71-*.db name after backup support has been approved.
 *
 * Existing v2/v4 files are refused. Existing v3 files are upgraded only when
 * this opt-in helper is deliberately opened; the default pocket-v12.db startup
 * never instantiates this class.
 */
public final class Task71Store extends SQLiteOpenHelper {
    public static final int CANDIDATE_VERSION = 5;
    public static final String ALLOCATION_TABLE = "rebate_allocations";
    public static final String BALANCE_VIEW = "rebate_balances";
    public static final String[] HISTORICAL_TABLES = {
        "revision","categories","applications","activities","paths","tags",
        "batches","ledger","checkins","media","notes","blocks","fields",
        "field_options","field_values","field_notes","todos","legacy_imports"
    };
    public static final String ALLOCATION_DDL =
        "CREATE TABLE rebate_allocations(" +
        "event_id TEXT PRIMARY KEY NOT NULL CHECK(length(trim(event_id))>0)," +
        "owner_activity_id INTEGER NOT NULL REFERENCES activities(id) ON DELETE RESTRICT," +
        "planned_ledger_id TEXT NOT NULL REFERENCES ledger(id) ON DELETE RESTRICT," +
        "income_ledger_id TEXT UNIQUE REFERENCES ledger(id) ON DELETE RESTRICT," +
        "cents INTEGER NOT NULL CHECK(typeof(cents)='integer' AND cents>0)," +
        "CHECK(income_ledger_id IS NULL OR length(trim(income_ledger_id))>0))";
    public static final String INDEX_DDL =
        "CREATE INDEX rebate_allocations_by_plan ON rebate_allocations(planned_ledger_id)";
    public static final String VALIDATE_TRIGGER_DDL =
        "CREATE TRIGGER rebate_allocations_validate BEFORE INSERT ON rebate_allocations BEGIN " +
        "SELECT CASE WHEN EXISTS(SELECT 1 FROM rebate_allocations x WHERE x.event_id=NEW.event_id " +
        "OR (NEW.income_ledger_id IS NOT NULL AND x.income_ledger_id=NEW.income_ledger_id)) " +
        "THEN RAISE(ABORT,'event or income already allocated') END; " +
        "SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM ledger p WHERE p.id=NEW.planned_ledger_id " +
        "AND p.kind='PLANNED' AND p.activity_id=NEW.owner_activity_id " +
        "AND typeof(p.cents)='integer' AND NEW.cents<=p.cents-COALESCE(" +
        "(SELECT SUM(x.cents) FROM rebate_allocations x WHERE x.planned_ledger_id=p.id),0)) " +
        "THEN RAISE(ABORT,'wrong plan or insufficient remaining credit') END; " +
        "SELECT CASE WHEN NEW.income_ledger_id IS NOT NULL AND NOT EXISTS(" +
        "SELECT 1 FROM ledger c WHERE c.id=NEW.income_ledger_id AND c.kind='INCOME' " +
        "AND c.activity_id=NEW.owner_activity_id AND c.cents=NEW.cents) " +
        "THEN RAISE(ABORT,'wrong receipt') END; END";
    public static final String IMMUTABLE_UPDATE_DDL =
        "CREATE TRIGGER rebate_allocations_immutable_update BEFORE UPDATE ON rebate_allocations " +
        "BEGIN SELECT RAISE(ABORT,'immutable allocation'); END";
    public static final String APPEND_ONLY_DELETE_DDL =
        "CREATE TRIGGER rebate_allocations_append_only_delete BEFORE DELETE ON rebate_allocations " +
        "BEGIN SELECT RAISE(ABORT,'append only'); END";
    public static final String PROTECT_LINKED_LEDGER_DDL =
        "CREATE TRIGGER rebate_protect_linked_ledger BEFORE UPDATE OF id,activity_id,cents,kind ON ledger " +
        "WHEN EXISTS(SELECT 1 FROM rebate_allocations x WHERE x.planned_ledger_id=OLD.id " +
        "OR x.income_ledger_id=OLD.id) BEGIN SELECT RAISE(ABORT,'linked ledger entry'); END";
    public static final String BALANCE_VIEW_DDL =
        "CREATE VIEW rebate_balances AS SELECT p.activity_id AS owner_activity_id," +
        "p.id AS planned_ledger_id,p.cents AS planned_cents," +
        "COALESCE((SELECT SUM(x.cents) FROM rebate_allocations x WHERE x.planned_ledger_id=p.id " +
        "AND x.income_ledger_id IS NOT NULL),0) AS received_cents," +
        "COALESCE((SELECT SUM(x.cents) FROM rebate_allocations x WHERE x.planned_ledger_id=p.id " +
        "AND x.income_ledger_id IS NULL),0) AS expired_cents," +
        "p.cents-COALESCE((SELECT SUM(x.cents) FROM rebate_allocations x " +
        "WHERE x.planned_ledger_id=p.id),0) AS pending_cents " +
        "FROM ledger p WHERE p.kind='PLANNED'";

    private interface Txn<T> { T run(SQLiteDatabase db); }

    /** The caller supplies the same stable Ledger.Entry used by AppDatabase. */
    public static final class Receipt {
        public final String eventId;
        public final String batchId;
        public final String plannedLedgerId;
        public final Ledger.Entry income;
        public final long allocationCents;

        public Receipt(String eventId,String batchId,String plannedLedgerId,
                       Ledger.Entry income,long allocationCents) {
            this.eventId=Ledger.identifier(eventId);
            this.batchId=Ledger.identifier(batchId);
            this.plannedLedgerId=Ledger.identifier(plannedLedgerId);
            if(income==null||income.kind!=Ledger.Kind.INCOME||income.cents<=0)
                throw new IllegalArgumentException("Positive INCOME entry required");
            this.income=income;
            if(allocationCents<=0)throw new IllegalArgumentException("Positive allocation required");
            this.allocationCents=allocationCents;
        }
    }

    public static final class Balance {
        public final long ownerActivityId,plannedCents,receivedCents,expiredCents,pendingCents;
        public final String plannedLedgerId;
        private Balance(Cursor c) {
            ownerActivityId=c.getLong(0);plannedLedgerId=c.getString(1);
            plannedCents=c.getLong(2);receivedCents=c.getLong(3);
            expiredCents=c.getLong(4);pendingCents=c.getLong(5);
        }
    }

    private static String validName(String name) {
        if(name==null||!name.matches("task71-[A-Za-z0-9_-]+\\.db"))
            throw new IllegalArgumentException("Task71Store requires an explicit task71-*.db name");
        return name;
    }

    /** Opt-in factory only. It cannot select the default production file. */
    public static Task71Store openCandidate(Context context,String name) {
        return new Task71Store(context,validName(name));
    }

    private Task71Store(Context context,String name) {
        super(context.getApplicationContext(),name,null,CANDIDATE_VERSION);
        setWriteAheadLoggingEnabled(true);
    }

    @Override public void onConfigure(SQLiteDatabase db) {
        db.setForeignKeyConstraintsEnabled(true);
    }

    @Override public void onCreate(SQLiteDatabase db) {
        // Explicitly reuse the frozen v3 schema. This path is only for a new
        // task71-named candidate file, never for the shipped default database.
        Schema3Store.createSchema3(db);
        createAllocationSchema(db);
        validateForeignKeys(db);
    }

    @Override public void onUpgrade(SQLiteDatabase db,int oldVersion,int newVersion) {
        // No v2->v5 or v4->v5 route: backup coverage is a prerequisite.
        if(oldVersion!=3||newVersion!=CANDIDATE_VERSION)
            throw new IllegalStateException("Task71 candidate requires schema3; preserve database");
        if(db.getVersion()!=3)throw new IllegalStateException("Unexpected source schema; preserve database");
        validateSchema3(db);
        byte[] before=historicalState(db);
        createAllocationSchema(db);
        validateForeignKeys(db);
        if(!Arrays.equals(before,historicalState(db)))
            throw new IllegalStateException("Task71 migration changed historical rows");
    }

    @Override public void onDowngrade(SQLiteDatabase db,int oldVersion,int newVersion) {
        throw new IllegalStateException("Task71 candidate does not support downgrade; preserve database");
    }

    static void createAllocationSchema(SQLiteDatabase db) {
        db.execSQL(ALLOCATION_DDL);db.execSQL(INDEX_DDL);db.execSQL(VALIDATE_TRIGGER_DDL);
        db.execSQL(IMMUTABLE_UPDATE_DDL);db.execSQL(APPEND_ONLY_DELETE_DDL);
        db.execSQL(PROTECT_LINKED_LEDGER_DDL);db.execSQL(BALANCE_VIEW_DDL);
    }

    private static void validateSchema3(SQLiteDatabase db) {
        Set<String> expected=new HashSet<>(Arrays.asList(HISTORICAL_TABLES));
        Set<String> actual=new HashSet<>();
        try(Cursor c=db.rawQuery("SELECT name FROM sqlite_master WHERE type='table'",null)) {
            while(c.moveToNext()) {
                String name=c.getString(0);
                if(!name.startsWith("sqlite_")&&!name.equals("android_metadata"))actual.add(name);
            }
        }
        if(!actual.equals(expected))throw new IllegalStateException("Source is not exact schema3");
        String[] blocks={"note_id","id","position","kind","text","asset_id","caption","private","original_asset_id"};
        try(Cursor c=db.rawQuery("PRAGMA table_info(blocks)",null)) {
            for(String expectedName:blocks) {
                if(!c.moveToNext()||!expectedName.equals(c.getString(1)))
                    throw new IllegalStateException("Source block layout differs");
            }
            if(c.moveToNext())throw new IllegalStateException("Source block layout differs");
        }
        validateForeignKeys(db);
    }

    private static void validateForeignKeys(SQLiteDatabase db) {
        try(Cursor c=db.rawQuery("PRAGMA foreign_key_check",null)) {
            if(c.moveToFirst())throw new IllegalStateException("Foreign-key check failed");
        }
    }

    private static long revision(SQLiteDatabase db) {
        try(Cursor c=db.rawQuery("SELECT value FROM revision WHERE id=1",null)) {
            if(!c.moveToFirst())throw new IllegalStateException("Revision row missing");
            long value=c.getLong(0);
            if(c.moveToNext()||value<0)throw new IllegalStateException("Revision row invalid");
            return value;
        }
    }

    private static long bumpRevision(SQLiteDatabase db) {
        long next=Math.incrementExact(revision(db));
        db.execSQL("UPDATE revision SET value=? WHERE id=1",new Object[]{next});
        return next;
    }

    private static void activeOwner(SQLiteDatabase db,long activity) {
        Ledger.positive(activity);
        try(Cursor c=db.rawQuery("SELECT archived FROM activities WHERE id=?",new String[]{Long.toString(activity)})) {
            if(!c.moveToFirst()||c.getInt(0)!=0)
                throw new IllegalStateException("Activity missing or archived; ledger unchanged");
        }
    }

    private static byte[] payload(Ledger.Entry row) {
        try {
            ByteArrayOutputStream bytes=new ByteArrayOutputStream();DataOutputStream out=new DataOutputStream(bytes);
            out.writeInt(1);text(out,row.id);out.writeLong(row.activityId);text(out,row.date.toString());
            text(out,row.kind.name());out.writeLong(row.cents);text(out,row.memo);out.flush();
            return bytes.toByteArray();
        } catch(IOException e) { throw new IllegalStateException("Cannot encode ledger batch",e); }
    }

    private static void text(DataOutputStream out,String value)throws IOException {
        byte[] bytes=value.getBytes(StandardCharsets.UTF_8);out.writeInt(bytes.length);out.write(bytes);
    }

    private static boolean receiptMatches(SQLiteDatabase db,Receipt receipt,byte[] encoded) {
        try(Cursor b=db.rawQuery("SELECT payload,undone FROM batches WHERE id=?",new String[]{receipt.batchId})) {
            if(!b.moveToFirst())return false;
            if(b.getInt(1)!=0||!Arrays.equals(encoded,b.getBlob(0)))
                throw new IllegalStateException("Batch token already used for another payload");
        }
        try(Cursor i=db.rawQuery("SELECT activity_id,day,kind,cents,memo FROM ledger WHERE id=?",
                                 new String[]{receipt.income.id})) {
            if(!i.moveToFirst()||i.getLong(0)!=receipt.income.activityId||
               !receipt.income.date.toString().equals(i.getString(1))||
               !receipt.income.kind.name().equals(i.getString(2))||i.getLong(3)!=receipt.income.cents||
               !receipt.income.memo.equals(i.getString(4)))return false;
        }
        try(Cursor a=db.rawQuery("SELECT owner_activity_id,planned_ledger_id,income_ledger_id,cents FROM rebate_allocations WHERE event_id=?",
                                 new String[]{receipt.eventId})) {
            return a.moveToFirst()&&a.getLong(0)==receipt.income.activityId&&
                receipt.plannedLedgerId.equals(a.getString(1))&&receipt.income.id.equals(a.getString(2))&&
                a.getLong(3)==receipt.allocationCents&&!a.moveToNext();
        }
    }

    /** Inserts batch + income row + allocation link in one SQLite transaction. */
    public synchronized boolean recordReceipt(final Receipt receipt) {
        if(receipt==null)throw new IllegalArgumentException("Receipt required");
        Ledger.identifier(receipt.income.id);Ledger.positive(receipt.income.activityId);
        final byte[] encoded=payload(receipt.income);
        return transaction(db->{
            if(batchExists(db,receipt.batchId))return receiptMatches(db,receipt,encoded)?false:conflict();
            activeOwner(db,receipt.income.activityId);
            long next=bumpRevision(db);
            db.execSQL("INSERT INTO batches(id,payload,revision,undone) VALUES(?,?,?,0)",
                new Object[]{receipt.batchId,encoded,next});
            db.execSQL("INSERT INTO ledger(id,activity_id,day,kind,cents,memo,batch_id,position) VALUES(?,?,?,?,?,?,?,0)",
                new Object[]{receipt.income.id,receipt.income.activityId,receipt.income.date.toString(),
                             receipt.income.kind.name(),receipt.income.cents,receipt.income.memo,receipt.batchId});
            db.execSQL("INSERT INTO rebate_allocations(event_id,owner_activity_id,planned_ledger_id,income_ledger_id,cents) VALUES(?,?,?,?,?)",
                new Object[]{receipt.eventId,receipt.income.activityId,receipt.plannedLedgerId,receipt.income.id,receipt.allocationCents});
            verifyRevision(db,next);return true;
        });
    }

    private static boolean batchExists(SQLiteDatabase db,String key) {
        try(Cursor c=db.rawQuery("SELECT 1 FROM batches WHERE id=?",new String[]{key})) { return c.moveToFirst(); }
    }
    private static <T> T conflict() { throw new IllegalStateException("Batch token already used for another payload"); }

    /** Appends a NULL-income allocation; expiry never writes an income row. */
    public synchronized boolean expire(final String eventId,final long ownerActivityId,
                                       final String plannedLedgerId,final long cents) {
        Ledger.identifier(eventId);Ledger.positive(ownerActivityId);Ledger.identifier(plannedLedgerId);
        if(cents<=0)throw new IllegalArgumentException("Positive expiry required");
        return transaction(db->{
            try(Cursor existing=db.rawQuery("SELECT owner_activity_id,planned_ledger_id,income_ledger_id,cents FROM rebate_allocations WHERE event_id=?",new String[]{eventId})) {
                if(existing.moveToFirst()) {
                    if(existing.getLong(0)==ownerActivityId&&plannedLedgerId.equals(existing.getString(1))&&
                       existing.isNull(2)&&existing.getLong(3)==cents&&!existing.moveToNext())return false;
                    throw new IllegalStateException("Event token already used for another allocation");
                }
            }
            activeOwner(db,ownerActivityId);long next=bumpRevision(db);
            db.execSQL("INSERT INTO rebate_allocations(event_id,owner_activity_id,planned_ledger_id,income_ledger_id,cents) VALUES(?,?,?,?,NULL)",
                new Object[]{eventId,ownerActivityId,plannedLedgerId,cents});
            verifyRevision(db,next);return true;
        });
    }

    public synchronized List<Balance> balances() {
        List<Balance> result=new ArrayList<>();
        try(Cursor c=getReadableDatabase().rawQuery("SELECT owner_activity_id,planned_ledger_id,planned_cents,received_cents,expired_cents,pending_cents FROM rebate_balances ORDER BY planned_ledger_id",null)) {
            while(c.moveToNext())result.add(new Balance(c));
        }
        return Collections.unmodifiableList(result);
    }

    private static void verifyRevision(SQLiteDatabase db,long expected) {
        if(revision(db)!=expected)throw new IllegalStateException("Revision writeback differs");
    }

    private <T> T transaction(Txn<T> operation) {
        SQLiteDatabase db=getWritableDatabase();db.beginTransaction();
        try { T result=operation.run(db);db.setTransactionSuccessful();return result; }
        finally { db.endTransaction(); }
    }

    /** Canonical historical projection used only around the v3->v5 DDL. */
    private static byte[] historicalState(SQLiteDatabase db) {
        try {
            ByteArrayOutputStream bytes=new ByteArrayOutputStream();DataOutputStream out=new DataOutputStream(bytes);
            for(String table:HISTORICAL_TABLES) {
                List<String> columns=new ArrayList<>();
                try(Cursor info=db.rawQuery("PRAGMA table_info("+table+")",null)) {
                    while(info.moveToNext())columns.add(info.getString(1));
                }
                text(out,table);out.writeInt(columns.size());
                for(String column:columns)text(out,column);
                String query="SELECT rowid,"+String.join(",",columns)+" FROM "+table+" ORDER BY rowid";
                try(Cursor rows=db.rawQuery(query,null)) {
                    out.writeInt(rows.getCount());
                    while(rows.moveToNext())for(int i=0;i<rows.getColumnCount();i++)writeCell(out,rows,i);
                }
            }
            out.flush();return bytes.toByteArray();
        } catch(IOException e) { throw new IllegalStateException("Cannot snapshot historical rows",e); }
    }

    private static void writeCell(DataOutputStream out,Cursor c,int index)throws IOException {
        int type=c.getType(index);out.writeByte(type);
        if(type==Cursor.FIELD_TYPE_NULL)return;
        if(type==Cursor.FIELD_TYPE_INTEGER)out.writeLong(c.getLong(index));
        else if(type==Cursor.FIELD_TYPE_STRING)text(out,c.getString(index));
        else if(type==Cursor.FIELD_TYPE_BLOB){byte[] b=c.getBlob(index);out.writeInt(b.length);out.write(b);}
        else throw new IllegalStateException("Unsupported historical SQLite cell type");
    }
}
