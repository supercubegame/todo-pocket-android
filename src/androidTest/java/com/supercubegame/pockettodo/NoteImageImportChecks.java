package com.supercubegame.pockettodo;

import android.content.Context;
import android.graphics.Bitmap;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.os.Build;
import java.io.*;
import java.nio.file.*;
import java.util.*;

/** Isolated app-private fixtures; no external picker, user photo, live DB or low-disk simulation. */
final class NoteImageImportChecks {
    private NoteImageImportChecks(){}
    private static void need(boolean b,String why){if(!b)throw new AssertionError(why);}
    private static byte[] png(int color)throws IOException{Bitmap b=Bitmap.createBitmap(12,8,Bitmap.Config.ARGB_8888);try{b.eraseColor(color);ByteArrayOutputStream o=new ByteArrayOutputStream();if(!b.compress(Bitmap.CompressFormat.PNG,100,o))throw new IOException("fixture");return o.toByteArray();}finally{b.recycle();}}
    interface Operation{void go()throws Exception;}
    private static void refused(NoteImageImport.Reason reason,Operation op)throws Exception{try{op.go();}catch(NoteImageImport.Problem p){need(p.reason==reason,"wrong refusal, not a witness");return;}throw new AssertionError("missing refusal");}
    private static void empty(Path dir)throws IOException{try(DirectoryStream<Path>s=Files.newDirectoryStream(dir)){need(!s.iterator().hasNext(),"staging residue");}}
    private static void fixtureVersion(Context c,int v,String nonce,NoteImageImport.Stored a,NoteImageImport.Stored b)throws Exception{
        String n="ci-attach-"+nonce+"-v"+v+".db";File path=c.getDatabasePath(n);
        need(!path.exists()&&!new File(path+"-wal").exists()&&!new File(path+"-shm").exists()&&!new File(path+"-journal").exists(),"preserve preexisting fixture");
        byte[] finalState;try(AppDatabase db=open(c,v,n)){
            db.addCategory(1,"fixtures");db.addActivity(11,1,0,"first");db.addActivity(12,1,0,"second");db.addActivity(13,1,0,"empty");
            db.createNote("n",11,"same");db.createNote("other",12,"same");db.registerMedia(a.id,a.mime,a.size);
            db.saveNote("n",Collections.singletonList(NoteDocument.Block.text("old","text",false)));db.saveNote("other",Collections.singletonList(NoteDocument.Block.image("shared",a.id,"unchanged",true)));
            byte[] before;List<NoteDocument.Block> old=db.noteBlocks("n");List<NoteDocument.Block> latest=Arrays.asList(NoteDocument.Block.text("old","text",true),NoteDocument.Block.text("new","later",false));db.saveNote("n",latest);before=db.exportState();
            refused(NoteImageImport.Reason.STALE,()->NoteImageImport.append(db,11,"same","n",old,b.id,b.mime,b.size));need(Arrays.equals(before,db.exportState()),"stale contents overwritten");
            refused(NoteImageImport.Reason.STALE,()->NoteImageImport.append(db,11,"same","other",db.noteBlocks("other"),b.id,b.mime,b.size));need(Arrays.equals(before,db.exportState()),"foreign owner changed");
            NoteImageImport.preflight(db,13,null,Collections.emptyList());db.createNote("new-first",13,"same");before=db.exportState();refused(NoteImageImport.Reason.STALE,()->NoteImageImport.append(db,13,"same",null,Collections.emptyList(),b.id,b.mime,b.size));need(Arrays.equals(before,db.exportState()),"duplicate first note");
            db.addActivity(14,1,0,"rollback-first");SQLiteDatabase s=db.getWritableDatabase();s.execSQL("CREATE TEMP TRIGGER attach_fail BEFORE INSERT ON blocks WHEN NEW.kind='IMAGE' AND NEW.note_id<>'other' BEGIN SELECT RAISE(ABORT,'synthetic-attach-late'); END");
            try{for(boolean initiallyEmpty:new boolean[]{false,true}){byte[] pre=db.exportState();boolean rejection=false;try{NoteImageImport.append(db,initiallyEmpty?14:11,"same",initiallyEmpty?null:"n",initiallyEmpty?Collections.emptyList():latest,b.id,b.mime,b.size);}catch(RuntimeException controlled){for(Throwable x=controlled;x!=null;x=x.getCause())if(x.getMessage()!=null&&x.getMessage().contains("synthetic-attach-late"))rejection=true;}
                need(rejection&&Arrays.equals(pre,db.exportState()),"late failure either not reached or changed DB");}}
            finally{s.execSQL("DROP TRIGGER attach_fail");}
            NoteImageImport.append(db,11,"same","n",latest,a.id,a.mime,a.size);List<NoteDocument.Block> now=db.noteBlocks("n");need(now.size()==3&&now.get(0).privateContent&&now.get(1).id.equals("new")&&now.get(2).assetId.equals(a.id)&&db.count("media")==1,"current note/shared asset");
            NoteImageImport.append(db,14,"new",null,Collections.emptyList(),b.id,b.mime,b.size);need(db.count("media")==2&&db.count("notes")==4,"first note or registration missing");finalState=db.exportState();}
        try(AppDatabase reopened=open(c,v,n)){need(Arrays.equals(finalState,reopened.exportState()),"independent reopen");List<NoteDocument.Block> sib=reopened.noteBlocks("other");need(sib.size()==1&&sib.get(0).assetId.equals(a.id)&&sib.get(0).privateContent&&sib.get(0).caption.equals("unchanged"),"sibling changed");}
    }
    private static long scalar(AppDatabase db,String query){try(Cursor c=db.getReadableDatabase().rawQuery(query,null)){need(c.moveToFirst(),"missing scalar");return c.getLong(0);}}
    /** Normalized fixture rows including rowid and every column (including the v3/v4 origin). */
    private static Map<String,List<String>> blockRows(AppDatabase db){Map<String,List<String>> rows=new LinkedHashMap<>();
        try(Cursor c=db.getReadableDatabase().rawQuery("SELECT rowid AS marker,* FROM blocks ORDER BY rowid",null)){
            while(c.moveToNext()){List<String> values=new ArrayList<>();for(int i=0;i<c.getColumnCount();i++)values.add(c.isNull(i)?null:c.getString(i));
                need(rows.put(c.getString(c.getColumnIndexOrThrow("note_id"))+"/"+c.getString(c.getColumnIndexOrThrow("id")),values)==null,"duplicate fixture ID");}
        }return rows;
    }
    private static void stale(Operation action)throws Exception{try{action.go();}catch(AppDatabase.NoteEditChanged expected){return;}throw new AssertionError("missing stale-note refusal");}
    private static void late(Operation action,String marker)throws Exception{try{action.go();}catch(RuntimeException error){for(Throwable t=error;t!=null;t=t.getCause())if(t.getMessage()!=null&&t.getMessage().contains(marker))return;throw error;}throw new AssertionError("missing controlled SQL refusal");}
    private static void editVersion(Context c,int v,String nonce,NoteImageImport.Stored a,NoteImageImport.Stored b,StringBuilder log)throws Exception{
        String n="ci-note-edit-"+nonce+"-v"+v+".db";File path=c.getDatabasePath(n);for(String suffix:new String[]{"","-wal","-shm","-journal"})need(!new File(path+suffix).exists(),"preexisting metadata fixture");
        byte[] end;Map<String,List<String>> finalRows;
        try(AppDatabase first=open(c,v,n)){
            first.addCategory(1,"synthetic");for(long owner:new long[]{21,22,23,24})first.addActivity(owner,1,0,"same");
            first.createNote("n",21,"same");first.createNote("s",22,"same");first.registerMedia(a.id,a.mime,a.size);first.registerMedia(b.id,b.mime,b.size);
            List<NoteDocument.Block> seed=new ArrayList<>();seed.add(NoteDocument.Block.image("target",a.id,"before",false));
            for(int i=0;i<32;i++)seed.add(NoteDocument.Block.text("t"+i,"text"+i,false));seed.add(NoteDocument.Block.image("other",a.id,"retained",false));
            first.saveNote("n",seed);first.saveNote("s",Collections.singletonList(NoteDocument.Block.image("target",a.id,"sibling",true)));
            if(v>=3)first.getWritableDatabase().execSQL("UPDATE blocks SET original_asset_id=? WHERE note_id='n' AND id='target'",new Object[]{b.id});
            NoteDocument.Block shown=first.noteBlocks("n").get(0);
            try(AppDatabase second=open(c,v,n)){
                List<NoteDocument.Block> next=new ArrayList<>(second.noteBlocks("n"));int last=next.size()-1;
                next.set(last,NoteDocument.Block.image("other",a.id,"retained",true));next.add(NoteDocument.Block.text("appended","after open",false));second.saveNote("n",next);
                Map<String,List<String>> expected=blockRows(second);List<String> row=expected.get("n/target");
                try(Cursor columns=second.getReadableDatabase().rawQuery("SELECT rowid AS marker,* FROM blocks LIMIT 0",null)){row.set(columns.getColumnIndexOrThrow("caption"),"only this caption");row.set(columns.getColumnIndexOrThrow("private"),"1");}
                long prior=scalar(second,"SELECT value FROM revision WHERE id=1");need(first.saveImageDetails(21,"n",shown,"only this caption",true),"no target write");
                need(expected.equals(blockRows(second))&&scalar(second,"SELECT value FROM revision WHERE id=1")==prior+1,"sibling, origin, rowid, ordering, or revision changed");
                byte[] now=second.exportState();NoteDocument.Block current=first.noteBlocks("n").get(0);
                need(!first.saveImageDetails(21,"n",current,current.caption,current.privateContent),"no-op returned changed");
                stale(()->first.saveImageDetails(21,"n",shown,"outdated",false));stale(()->first.saveImageDetails(22,"n",current,"foreign",false));
                need(Arrays.equals(now,second.exportState())&&expected.equals(blockRows(second)),"stale or no-op wrote");
                SQLiteDatabase sql=first.getWritableDatabase();sql.execSQL("CREATE TEMP TRIGGER note_meta_late BEFORE UPDATE ON revision BEGIN SELECT RAISE(ABORT,'note_meta_late_fault'); END");
                try{late(()->first.saveImageDetails(21,"n",current,"not committed",false),"note_meta_late_fault");}finally{sql.execSQL("DROP TRIGGER note_meta_late");}
                need(Arrays.equals(now,second.exportState())&&expected.equals(blockRows(second)),"partial metadata update");
                log.append("ATTACH_NATIVE v").append(v).append("_metadata_exact_target_concurrent_sibling_privacy_and_rollback PASS\n");
                NoteDocument.Block text=NoteDocument.Block.text("first","first text",false);
                sql.execSQL("CREATE TEMP TRIGGER note_text_late BEFORE INSERT ON blocks WHEN NEW.id='first' BEGIN SELECT RAISE(ABORT,'note_first_text_late_fault'); END");
                try{late(()->first.saveFirstText(23,"same","new-first",text),"note_first_text_late_fault");}finally{sql.execSQL("DROP TRIGGER note_text_late");}
                need(Arrays.equals(now,second.exportState())&&expected.equals(blockRows(second))&&scalar(second,"SELECT count(*) FROM notes WHERE activity_id=23")==0,"empty first note survived rollback");
                second.createNote("someone-first",24,"same");byte[] concurrent=second.exportState();stale(()->first.saveFirstText(24,"same","not-new",text));
                need(Arrays.equals(concurrent,second.exportState()),"stale empty editor created a note");long rev=scalar(second,"SELECT value FROM revision WHERE id=1");first.saveFirstText(23,"same","new-first",text);
                List<NoteDocument.Block> saved=second.noteBlocks("new-first");need(saved.size()==1&&saved.get(0).id.equals(text.id)&&saved.get(0).text.equals(text.text)&&!saved.get(0).privateContent&&scalar(second,"SELECT value FROM revision WHERE id=1")==rev+2,"first text not exact");
                end=second.exportState();finalRows=blockRows(second);
            }
        }
        try(AppDatabase reopened=open(c,v,n)){need(Arrays.equals(end,reopened.exportState())&&finalRows.equals(blockRows(reopened)),"independent reopen differs");}
        log.append("ATTACH_NATIVE v").append(v).append("_first_text_atomic_empty_guard_and_reopen PASS\n");
    }
    private static AppDatabase open(Context c,int v,String n){return v==2?new AppDatabase(c,n):v==3?AppDatabase.openSchema3(c,n):AppDatabase.openSchema4(c,n);}
    static void run(Context c,int api,String nonce,StringBuilder log)throws Exception{
        need((api==26||api==34)&&Build.VERSION.SDK_INT==api&&"ranchu".equals(Build.HARDWARE)&&"com.supercubegame.pockettodo.v12.preview".equals(c.getPackageName())&&nonce!=null&&nonce.matches("[0-9]{1,20}-[1-9][0-9]{0,3}-"+api),"owned disposable emulator only");
        Path root=Files.createDirectory(c.getFilesDir().toPath().resolve("ci-img-attach-"+nonce)),cache=Files.createDirectory(root.resolve("stage"));MediaRepository media=new MediaRepository(root.resolve("media"),1048576);byte[] A=png(0xff057135),B=png(0xffbfc9ee);log.append("ATTACH_SCOPE api=").append(api).append(" nonce=").append(nonce).append(" package=").append(c.getPackageName()).append(" hardware=ranchu synthetic=true\n");
        NoteImageImport.Stored a=NoteImageImport.stage(cache,()->new ByteArrayInputStream(A),NoteEditorScreen::checkedImageMime,media,8388608),b=NoteImageImport.stage(cache,()->new ByteArrayInputStream(B),NoteEditorScreen::checkedImageMime,media,8388608);need(!a.id.equals(b.id)&&a.id.equals(MediaRepository.digest(A))&&b.id.equals(MediaRepository.digest(B)),"distinct source samples");empty(cache);
        refused(NoteImageImport.Reason.READ,()->NoteImageImport.stage(cache,()->new InputStream(){int i;public int read(byte[] dst,int off,int len)throws IOException{if(i++!=0)throw new IOException("controlled source read");dst[off]=1;return 1;}public int read(){throw new AssertionError();}},NoteEditorScreen::checkedImageMime,media,8388608));empty(cache);
        refused(NoteImageImport.Reason.FORMAT,()->NoteImageImport.stage(cache,()->new ByteArrayInputStream(A),NoteEditorScreen::checkedImageMime,media,2));refused(NoteImageImport.Reason.FORMAT,()->NoteImageImport.stage(cache,()->new ByteArrayInputStream(new byte[]{1,2,3}),NoteEditorScreen::checkedImageMime,media,8388608));empty(cache);
        Path blocked=Files.createFile(root.resolve("not-directory"));refused(NoteImageImport.Reason.STORE,()->NoteImageImport.stage(blocked,()->{throw new AssertionError("source after refused staging");},NoteEditorScreen::checkedImageMime,media,8388608));need(Files.size(blocked)==0,"sentinel changed");
        log.append("ATTACH_NATIVE original_bytes_picker_read_format_and_local_staging_failures PASS\n");
        for(int v:new int[]{2,3,4}){fixtureVersion(c,v,nonce,a,b);media.verify(a.id);media.verify(b.id);need(Arrays.equals(A,Files.readAllBytes(media.path(a.id)))&&Arrays.equals(B,Files.readAllBytes(media.path(b.id))),"file altered");log.append("ATTACH_NATIVE v").append(v).append("_stale_owner_first_note_late_rollback_and_reopen PASS\n");}
        for(int v:new int[]{2,3,4}){editVersion(c,v,nonce,a,b,log);media.verify(a.id);media.verify(b.id);need(Arrays.equals(A,Files.readAllBytes(media.path(a.id)))&&Arrays.equals(B,Files.readAllBytes(media.path(b.id))),"metadata altered original media");}
    }
}
