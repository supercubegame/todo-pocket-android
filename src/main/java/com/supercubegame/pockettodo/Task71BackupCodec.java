package com.supercubegame.pockettodo;

import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.*;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

/**
 * Independent #71 backup candidate. Not startup/default migration and not
 * current app support. It extends the R18 PTDB archive with a versioned state
 * header containing all 18 historical tables plus rebate_allocations.
 *
 * SQLite user_version=5 identifies the candidate database schema. The archive
 * state header is separate: PTDB wire=3/schema=5 identifies the serialized
 * archive state. The ZIP transport remains POCKET_TODO_ARCHIVE version 1.
 *
 * The restored candidate is created with Task71Store.createAllocationSchema,
 * which directly executes all seven SQL constants: table, index, four triggers,
 * and view. No copied Python DDL is involved in this Java implementation.
 */
public final class Task71BackupCodec {
    public static final int WIRE_VERSION = 3;
    public static final int STATE_SCHEMA = 5;
    private static final int MAGIC = 0x50544442;
    private static final String ZIP_HEADER = "POCKET_TODO_ARCHIVE\n1\n";
    private static final String[] TABLES = concat(Task71Store.HISTORICAL_TABLES,
                                                   new String[]{Task71Store.ALLOCATION_TABLE});
    private Task71BackupCodec() {}

    private static String[] concat(String[] a,String[] b) {
        String[] out=Arrays.copyOf(a,a.length+b.length);System.arraycopy(b,0,out,a.length,b.length);return out;
    }
    private static void require(boolean ok,String message) { if(!ok)throw new IllegalArgumentException(message); }
    private static void text(DataOutputStream out,String s)throws IOException { byte[] b=s.getBytes(StandardCharsets.UTF_8);out.writeInt(b.length);out.write(b); }
    private static String text(DataInputStream in)throws IOException { int n=in.readInt();require(n>=0&&n<=in.available(),"Invalid text length");byte[] b=new byte[n];in.readFully(b);return new String(b,StandardCharsets.UTF_8); }
    private static void cell(DataOutputStream out,Cursor c,int i)throws IOException {
        int t=c.getType(i);out.writeByte(t);
        if(t==Cursor.FIELD_TYPE_NULL)return;
        if(t==Cursor.FIELD_TYPE_INTEGER){out.writeLong(c.getLong(i));return;}
        if(t==Cursor.FIELD_TYPE_STRING){text(out,c.getString(i));return;}
        if(t==Cursor.FIELD_TYPE_BLOB){byte[] b=c.getBlob(i);out.writeInt(b.length);out.write(b);return;}
        throw new IllegalArgumentException("Unsupported state cell type");
    }
    private static Object readCell(DataInputStream in)throws IOException {
        int t=in.readUnsignedByte();
        if(t==Cursor.FIELD_TYPE_NULL)return null;
        if(t==Cursor.FIELD_TYPE_INTEGER)return in.readLong();
        if(t==Cursor.FIELD_TYPE_STRING)return text(in);
        if(t==Cursor.FIELD_TYPE_BLOB){int n=in.readInt();require(n>=0&&n<=in.available(),"Invalid blob length");byte[] b=new byte[n];in.readFully(b);return b;}
        throw new IllegalArgumentException("Unknown state cell type");
    }
    private static List<String> columns(SQLiteDatabase db,String table) {
        List<String> out=new ArrayList<>();try(Cursor c=db.rawQuery("PRAGMA table_info("+table+")",null)){while(c.moveToNext())out.add(c.getString(1));}return out;
    }
    /** Captures one canonical PTDB wire=3/schema=5 state from a candidate DB. */
    public static byte[] exportState(SQLiteDatabase db) throws IOException {
        require(db!=null&&db.getVersion()==Task71Store.CANDIDATE_VERSION,"Candidate schema version required");
        ByteArrayOutputStream bytes=new ByteArrayOutputStream();DataOutputStream out=new DataOutputStream(bytes);
        out.writeInt(MAGIC);out.writeInt(WIRE_VERSION);out.writeInt(STATE_SCHEMA);out.writeInt(TABLES.length);
        for(String table:TABLES){List<String> cols=columns(db,table);text(out,table);out.writeInt(cols.size());for(String col:cols)text(out,col);
            String sql="SELECT "+String.join(",",cols)+" FROM "+table+" ORDER BY rowid";
            try(Cursor c=db.rawQuery(sql,null)){out.writeInt(c.getCount());while(c.moveToNext())for(int i=0;i<cols.size();i++)cell(out,c,i);}
        }out.flush();return bytes.toByteArray();
    }
    private static void dropAllocationSchema(SQLiteDatabase db) {
        db.execSQL("DROP VIEW IF EXISTS rebate_balances");
        db.execSQL("DROP TRIGGER IF EXISTS rebate_protect_linked_ledger");
        db.execSQL("DROP TRIGGER IF EXISTS rebate_allocations_append_only_delete");
        db.execSQL("DROP TRIGGER IF EXISTS rebate_allocations_immutable_update");
        db.execSQL("DROP TRIGGER IF EXISTS rebate_allocations_validate");
        db.execSQL("DROP INDEX IF EXISTS rebate_allocations_by_plan");
        db.execSQL("DROP TABLE IF EXISTS rebate_allocations");
    }
    private static void clearHistoricalRows(SQLiteDatabase db) { for(int i=Task71Store.HISTORICAL_TABLES.length-1;i>=0;i--)db.delete(Task71Store.HISTORICAL_TABLES[i],null,null); }
    private static void copyRows(SQLiteDatabase from,SQLiteDatabase to) {
        for(String table:TABLES){List<String> cols=columns(from,table);String marks=String.join(",",Collections.nCopies(cols.size(),"?"));String sql="INSERT INTO "+table+"("+String.join(",",cols)+") VALUES("+marks+")";
            try(Cursor c=from.rawQuery("SELECT "+String.join(",",cols)+" FROM "+table+" ORDER BY rowid",null)){while(c.moveToNext()){Object[] values=new Object[cols.size()];for(int i=0;i<values.length;i++){int t=c.getType(i);values[i]=t==Cursor.FIELD_TYPE_NULL?null:t==Cursor.FIELD_TYPE_INTEGER?c.getLong(i):t==Cursor.FIELD_TYPE_STRING?c.getString(i):c.getBlob(i);}to.execSQL(sql,values);}}
        }
    }
    /** Replaces a nonempty target in one transaction after independent validation. */
    public static void replace(SQLiteDatabase target,byte[] state)throws IOException {
        if(target==null||target.getVersion()!=Task71Store.CANDIDATE_VERSION)throw new IllegalArgumentException("Candidate target required");
        // A DB-only replacement cannot safely remove or preserve target media
        // registrations without handling the corresponding private files.
        requireDbOnly(target);
        try(SQLiteDatabase incoming=candidate(state)){
            target.beginTransaction();
            try {
                dropAllocationSchema(target);clearHistoricalRows(target);Task71Store.createAllocationSchema(target);copyRows(incoming,target);
                if(!validate(target))throw new IllegalArgumentException("Restore readback validation failed");
                target.setTransactionSuccessful();
            } finally { target.endTransaction(); }
        }
    }
    /** Builds an independent in-memory candidate and applies all seven constants. */
    public static SQLiteDatabase candidate(byte[] state) throws IOException { return candidate(state,false); }
    private static SQLiteDatabase candidate(byte[] state,boolean allowMedia) throws IOException {
        DataInputStream in=new DataInputStream(new ByteArrayInputStream(state));
        require(in.readInt()==MAGIC&&in.readInt()==WIRE_VERSION&&in.readInt()==STATE_SCHEMA,"Unsupported PTDB state header");
        require(in.readInt()==TABLES.length,"Allocation table omitted from state");
        SQLiteDatabase db=SQLiteDatabase.create(null);boolean ok=false;
        try {
            db.setForeignKeyConstraintsEnabled(true);Schema3Store.createSchema3(db);Task71Store.createAllocationSchema(db);db.setVersion(Task71Store.CANDIDATE_VERSION);
            db.beginTransaction();try {
                clearHistoricalRows(db);
                for(String expected:TABLES){require(expected.equals(text(in)),"State table order differs");int n=in.readInt();List<String> cols=columns(db,expected);require(n==cols.size(),"State columns differ");for(String col:cols)require(col.equals(text(in)),"State column differs");int rows=in.readInt();require(rows>=0,"Invalid row count");String marks=String.join(",",Collections.nCopies(cols.size(),"?"));String sql="INSERT INTO "+expected+"("+String.join(",",cols)+") VALUES("+marks+")";
                    for(int r=0;r<rows;r++){Object[] values=new Object[cols.size()];for(int c=0;c<values.length;c++)values[c]=readCell(in);db.execSQL(sql,values);}}
                require(in.available()==0,"Trailing state bytes");if(!validate(db,allowMedia))throw new IllegalArgumentException("Restored state validation failed");db.setTransactionSuccessful();
            }finally{db.endTransaction();}ok=true;return db;
        }finally{if(!ok)db.close();}
    }
    private static boolean validate(SQLiteDatabase db,boolean allowMedia) {
        try(Cursor c=db.rawQuery("PRAGMA foreign_key_check",null)){if(c.moveToFirst())return false;}
        if(!allowMedia)try(Cursor c=db.rawQuery("SELECT 1 FROM media LIMIT 1",null)){if(c.moveToFirst())return false;}
        try(Cursor c=db.rawQuery("SELECT * FROM rebate_balances",null)){while(c.moveToNext()){} }
        return true;
    }
    private static boolean validate(SQLiteDatabase db) { return validate(db,false); }
    private static Set<String> registeredMedia(SQLiteDatabase db) {
        Set<String> ids=new HashSet<>();
        try(Cursor c=db.rawQuery("SELECT id FROM media ORDER BY id",null)){while(c.moveToNext())ids.add(c.getString(0));}
        return ids;
    }
    private static void requireMediaSet(SQLiteDatabase db,Map<String,java.nio.file.Path> assets) throws IOException {
        Set<String> expected=registeredMedia(db); if(!expected.equals(assets.keySet()))throw new IOException("Full backup media set differs from DB registry");
        for(String id:expected) { try(Cursor c=db.rawQuery("SELECT bytes FROM media WHERE id=?",new String[]{id})){if(!c.moveToFirst()||java.nio.file.Files.size(assets.get(id))!=c.getLong(0))throw new IOException("Full backup media size differs");} }
    }
    private static void requireDbOnly(SQLiteDatabase db) throws IOException {
        try(Cursor c=db.rawQuery("SELECT id FROM media LIMIT 1",null)) {
            if(c.moveToFirst())throw new IOException("DB-only diagnostic refuses registered media; use the explicit opt-in full backup path");
        }
    }
    /** Full candidate over the existing R18 BackupArchive manifest/media transport. */
    public static void writeFullBackup(java.nio.file.Path destination,SQLiteDatabase db,MediaRepository media)throws IOException {
        if(destination==null||db==null||media==null)throw new IllegalArgumentException("Full backup inputs required");
        byte[] state=exportState(db); Set<String> ids=registeredMedia(db);
        for(String id:ids)media.verify(id);
        // BackupArchive performs the manifest hash, exact media entry set, byte
        // hashing, temp-file round trip, and no-overwrite publication.
        BackupArchive.write(destination,state,ids,media);
    }
    /** Validates/stages the R18 archive, publishes immutable media first, then commits DB rows atomically. */
    public static void restoreFullBackup(SQLiteDatabase target,java.nio.file.Path archive,java.nio.file.Path stagingRoot,long byteBudget,MediaRepository media)throws IOException {
        restoreFullBackup(target,archive,stagingRoot,byteBudget,media,false);
    }
    /** Package-private candidate-only test seam; no static production hook. */
    static void restoreFullBackup(SQLiteDatabase target,java.nio.file.Path archive,java.nio.file.Path stagingRoot,long byteBudget,MediaRepository media,boolean failAfterPublish)throws IOException {
        if(target==null||archive==null||stagingRoot==null||media==null)throw new IllegalArgumentException("Full restore inputs required");
        // Full restore may replace a populated target. Existing media files are
        // immutable and are never deleted; DB replacement remains transactional.
        try(BackupArchive.Snapshot snapshot=BackupArchive.read(archive,stagingRoot,byteBudget);
            SQLiteDatabase incoming=candidate(snapshot.state(),true)) {
            requireMediaSet(incoming,snapshot.assets());
            for(Map.Entry<String,java.nio.file.Path> asset:snapshot.assets().entrySet()) {
                try(java.io.InputStream in=java.nio.file.Files.newInputStream(asset.getValue(),java.nio.file.StandardOpenOption.READ,java.nio.file.LinkOption.NOFOLLOW_LINKS)) {
                    if(!asset.getKey().equals(media.copy(in)))throw new IOException("Restored media digest differs");
                }
                media.verify(asset.getKey());
            }
            if(failAfterPublish)throw new IOException("TEST_FAIL_AFTER_MEDIA_PUBLISH");
            byte[] expected=exportState(incoming);
            target.beginTransaction();
            try { dropAllocationSchema(target);clearHistoricalRows(target);Task71Store.createAllocationSchema(target);copyRows(incoming,target);if(!validate(target,true)||!Arrays.equals(expected,exportState(target)))throw new IOException("Full restore DB readback differs");target.setTransactionSuccessful(); }
            finally { target.endTransaction(); }
        }
    }
    /** Explicit diagnostic-only archive. It refuses any registered media. */
    public static void writeDiagnosticStateArchive(File destination,SQLiteDatabase db)throws IOException {
        if(db==null)throw new IllegalArgumentException("Candidate database required");
        requireDbOnly(db);writeStateArchiveInternal(destination,exportState(db));
    }

    private static byte[] readBounded(InputStream in,long max)throws IOException { ByteArrayOutputStream out=new ByteArrayOutputStream(); byte[] buf=new byte[4096]; int n; long total=0; while((n=in.read(buf))!=-1){ total+=n; if(total>max)throw new IOException("stream exceeds bound"); out.write(buf,0,n); } return out.toByteArray(); }
    private static String sha(byte[] b)throws IOException {try{byte[] d=MessageDigest.getInstance("SHA-256").digest(b);StringBuilder s=new StringBuilder();for(byte x:d)s.append(String.format(Locale.ROOT,"%02x",x&255));return s.toString();}catch(Exception e){throw new IOException(e);}}
    /** DB-state-only ZIP writer. Media transport is deliberately not claimed here. */
    public static void writeStateArchive(File destination,byte[] state)throws IOException {
        throw new IOException("DB-only diagnostic archive requires writeDiagnosticStateArchive; full backup is not implemented");
    }
    private static void writeStateArchiveInternal(File destination,byte[] state)throws IOException {
        require(!destination.exists(),"Refusing destructive overwrite");File parent=destination.getAbsoluteFile().getParentFile();require(parent!=null&&parent.isDirectory(),"Archive parent missing");
        File temp=File.createTempFile(".task71-", ".part", parent);boolean ok=false;try(ZipOutputStream z=new ZipOutputStream(new FileOutputStream(temp))){
            z.putNextEntry(new ZipEntry("manifest.txt"));String m=ZIP_HEADER+sha(state)+" "+state.length+"\n";z.write(m.getBytes(StandardCharsets.US_ASCII));z.closeEntry();z.putNextEntry(new ZipEntry("state.bin"));z.write(state);z.closeEntry();z.close();if(!temp.renameTo(destination))throw new IOException("Archive publish failed");ok=true;
        }finally{if(!ok)temp.delete();}}
    public static byte[] readStateArchive(File archive)throws IOException {
        try(ZipFile z=new ZipFile(archive)){ZipEntry m=z.getEntry("manifest.txt"),s=z.getEntry("state.bin");if(m==null||s==null)throw new IOException("Archive missing state");String manifest=new String(readBounded(z.getInputStream(m),8L*1024*1024),StandardCharsets.US_ASCII);if(!manifest.startsWith(ZIP_HEADER))throw new IOException("Archive version unsupported");byte[] state=readBounded(z.getInputStream(s),8L*1024*1024);String[] line=manifest.substring(ZIP_HEADER.length()).trim().split(" ");if(line.length!=2||!line[0].equals(sha(state))||Integer.parseInt(line[1])!=state.length)throw new IOException("Archive state digest mismatch");try(SQLiteDatabase checked=candidate(state)){}return state;}
    }
}
