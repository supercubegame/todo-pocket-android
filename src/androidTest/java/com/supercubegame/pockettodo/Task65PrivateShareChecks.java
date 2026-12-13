package com.supercubegame.pockettodo;
import android.content.Context;
import android.database.sqlite.SQLiteDatabase;
import java.nio.file.*;
import java.util.*;
/** Local share preparation only: no Intent, no URI grant, no external recipient. */
final class Task65PrivateShareChecks {
 static void need(boolean v,String s){if(!v)throw new AssertionError(s);}
 static MainActivity.ShareTicket preview(AppDatabase db,String text)throws Exception{
  SQLiteDatabase sql=db.getWritableDatabase();sql.beginTransaction();try{
   FieldNoteShareSelection.Result sel=FieldNoteShareSelection.read(sql,11,null,"share-target");need(sel.publicBlocks.size()==1,"public count");NoteDocument.Block b=sel.publicBlocks.get(0);need(b.id.equals("share-body")&&b.kind==NoteDocument.Kind.TEXT&&text.equals(b.text)&&!b.privateContent,"public selection");
   ShareExporter.MarkdownItem item=new ShareExporter.MarkdownItem(sel.noteId,b.id,b.text,null,"",false);byte[] zip=ShareExporter.markdownZip(Collections.singletonList(item),Collections.singleton(sel.noteId+"/"+b.id));MainActivity.ShareTicket t=new MainActivity.ShareTicket(db.exportState(),zip);sql.setTransactionSuccessful();return t;
  }finally{sql.endTransaction();}
 }
 static void refused(MainActivity.ShareTicket t,byte[] state,String why){try{t.take(state);throw new AssertionError("ticket accepted: "+why);}catch(IllegalStateException ex){need(why.equals(ex.getMessage()),"wrong refusal: "+ex.getMessage());}}
 static void run(Context c,Path dir,String token,int api,StringBuilder log)throws Exception{
  String name="ink65-share-"+token+".db", text="PublicInk"+api+token;AppDatabase db=new AppDatabase(c,name);try{
   db.addCategory(1,"分类");db.addActivity(11,1,0,"同名");db.createNote("share-target",11,"同名");db.saveNote("share-target",Arrays.asList(NoteDocument.Block.text("share-body",text,false),NoteDocument.Block.text("secret-body","PrivateInk"+token,true)));
   MediaRepository media=new MediaRepository(c.getFilesDir().toPath().resolve("share-media-"+token),8L*1024*1024);byte[] before=db.exportState();MainActivity.ShareTicket old=preview(db,text),control=preview(db,text);Files.write(dir.resolve("before.zip"),control.take(before),StandardOpenOption.CREATE_NEW);
   String id=Task65NoteSave.append(db,media,11,"share-target",db.noteBlocks("share-target"),Task65InkRaster.Paper.GRID,Collections.singletonList(new Task65InkSession.Stroke(Task65InkSession.Brush.PEN,0xff184f71,8,Collections.singletonList(new Task65InkSession.Point(210,130)))));db.close();db=new AppDatabase(c,name);byte[] after=db.exportState();need(!Arrays.equals(before,after),"append did not change state");List<NoteDocument.Block> blocks=db.noteBlocks("share-target");need(blocks.size()==3&&blocks.get(2).privateContent&&id.equals(blocks.get(2).assetId),"private appended block");media.verify(id);Files.copy(media.path(id),dir.resolve("share-private.png"));refused(old,after,"Share content changed");refused(old,before,"Share preview expired");MainActivity.ShareTicket fresh=preview(db,text);Files.write(dir.resolve("fresh.zip"),fresh.take(after),StandardOpenOption.CREATE_NEW);refused(fresh,after,"Share preview expired");need(Arrays.equals(after,db.exportState()),"share modified DB");log.append("INK65_SHARE stale_refused consumed fresh_public_only PASS asset="+id+"\n");
  }finally{db.close();c.deleteDatabase(name);}
 }
}
