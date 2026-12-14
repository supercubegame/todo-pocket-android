package com.supercubegame.pockettodo;
import android.content.Context;
import android.database.Cursor;
import android.os.Bundle;
import java.nio.file.*;
import org.json.JSONArray;
/** Acceptance only: synthetic UI records, through the ordinary schema-3 backup APIs. */
final class LinkedBackupPhase {
 static void dump(AppDatabase db,Path dir,String name)throws Exception{
  JSONArray rows=new JSONArray();try(Cursor c=db.getReadableDatabase().rawQuery("SELECT id,activity_id,kind,cents,batch_id FROM ledger ORDER BY id",null)){while(c.moveToNext())rows.put(new JSONArray().put(c.getString(0)).put(c.getLong(1)).put(c.getString(2)).put(c.getLong(3)).put(c.getString(4)));}Files.write(dir.resolve(name+".json"),rows.toString().getBytes("UTF-8"));
 }
 static void run(Context c,Bundle args)throws Exception{
  Path dir=c.getFilesDir().toPath().resolve("linked-check-"+args.getString("runId"));Files.createDirectories(dir);Path zip=dir.resolve("partial.zip"),stage=dir.resolve("stage");Files.createDirectories(stage);MediaRepository media=new MediaRepository(c.getFilesDir().toPath().resolve("media"),64L*1024*1024);
  try(AppDatabase db=AppDatabase.openSchema3(c,"pocket-v12.db")){
   if("linked-export".equals(args.getString("suite"))){if(Files.exists(zip))throw new AssertionError("duplicate export");db.exportBackup(zip,media);return;}
   try(AppDatabase.RestorePlan ignored=db.prepareRestore(zip,stage,64L*1024*1024)){}dump(db,dir,"cancel");
   try(AppDatabase.RestorePlan p=db.prepareRestore(zip,stage,64L*1024*1024);AppDatabase.RestoreUndo u=db.confirmRestoreWithUndo(p,media)){
    dump(db,dir,"restored");db.undoRestore(u);dump(db,dir,"undone");try{db.undoRestore(u);throw new AssertionError("duplicate undo accepted");}catch(IllegalStateException expected){}dump(db,dir,"duplicate-rejected");}
  }
 }
}
