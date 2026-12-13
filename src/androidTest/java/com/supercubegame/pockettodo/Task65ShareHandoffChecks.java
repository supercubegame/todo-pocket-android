package com.supercubegame.pockettodo;
import android.content.*;import android.net.Uri;import android.os.ParcelFileDescriptor;import android.database.Cursor;import android.provider.OpenableColumns;
import java.io.*;import java.nio.file.*;import java.util.*;
/** Prepare the outbound payload but never start the chooser or grant to a recipient. */
final class Task65ShareHandoffChecks {
 static void need(boolean b,String why){if(!b)throw new AssertionError(why);}
 static void clip(Intent i,Uri uri){ClipData c=i.getClipData();need(c!=null&&c.getItemCount()==1&&uri.equals(c.getItemAt(0).getUri())&&c.getItemAt(0).getText()==null&&c.getItemAt(0).getIntent()==null,"single attachment clip");int mask=Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_WRITE_URI_PERMISSION|Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION|Intent.FLAG_GRANT_PREFIX_URI_PERMISSION;need((i.getFlags()&mask)==Intent.FLAG_GRANT_READ_URI_PERMISSION,"URI flags not read-only");}
 static void run(Context ctx,Path dir,int api,String token,StringBuilder log)throws Exception{
  byte[] approved=Files.readAllBytes(dir.resolve("fresh.zip"));ContentResolver cr=ctx.getContentResolver();Uri uri;Path temp;
  try(FinalShareAttachments.Batch batch=FinalShareAttachments.stage(PagedShareProvider.outbox(ctx),0,0,approved,FinalShareAttachments.digest(approved))){
   temp=batch.directory;List<Uri> list=PagedShareProvider.makeReady(ctx,batch);need(list.size()==1,"attachment count");uri=list.get(0);Intent chooser=PagedShareIntent.chooser(ctx.getPackageName(),batch.mime,list);Intent send=chooser.getParcelableExtra(Intent.EXTRA_INTENT);need(Intent.ACTION_CHOOSER.equals(chooser.getAction())&&send!=null&&Intent.ACTION_SEND.equals(send.getAction())&&"application/zip".equals(send.getType())&&uri.equals(send.getParcelableExtra(Intent.EXTRA_STREAM))&&!send.hasExtra(Intent.EXTRA_TEXT),"chooser payload");clip(chooser,uri);clip(send,uri);
   need("application/zip".equals(cr.getType(uri)),"provider MIME");try(Cursor cur=cr.query(uri,new String[]{OpenableColumns.DISPLAY_NAME,OpenableColumns.SIZE},null,null,null)){need(cur!=null&&cur.moveToFirst()&&"PocketTodo-notes.zip".equals(cur.getString(0))&&cur.getLong(1)==approved.length&&!cur.moveToNext(),"provider metadata");}
   try(InputStream in=cr.openInputStream(uri)){need(in!=null,"read returned null");Files.copy(in,dir.resolve("provider.zip"));}need(Arrays.equals(approved,Files.readAllBytes(dir.resolve("provider.zip"))),"provider bytes differ");
   boolean denied=false;try(ParcelFileDescriptor ignored=cr.openFileDescriptor(uri,"rw")){}catch(FileNotFoundException expected){denied=true;}need(denied,"provider accepted write mode");
  }
  need(!Files.exists(temp)&&cr.getType(uri)==null,"aborted attachment remains");boolean gone=false;try(InputStream ignored=cr.openInputStream(uri)){}catch(FileNotFoundException expected){gone=true;}need(gone,"URI still readable after abort");log.append("INK65_HANDOFF readonly_zip aborted_uri PASS api="+api+" nonce="+token+" bytes="+approved.length+"\n");
 }
}
