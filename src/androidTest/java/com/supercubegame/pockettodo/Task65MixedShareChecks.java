package com.supercubegame.pockettodo;
import android.content.Context;
import android.graphics.Bitmap;
import java.io.ByteArrayOutputStream;
import java.nio.file.*;
import java.util.*;
final class Task65MixedShareChecks {
 static byte[] tile(int api,boolean selected)throws Exception{
  Bitmap b=Bitmap.createBitmap(32,24,Bitmap.Config.ARGB_8888);try{for(int y=0;y<24;y++)for(int x=0;x<32;x++)b.setPixel(x,y,0xff000000|((selected?x*7:245)<<16)|((selected?y*9:19)<<8)|api);ByteArrayOutputStream s=new ByteArrayOutputStream();if(!b.compress(Bitmap.CompressFormat.PNG,100,s))throw new AssertionError("test tile");return s.toByteArray();}finally{b.recycle();}
 }
 static void run(Context c,Path d,int api,String token,StringBuilder log)throws Exception{
  byte[] pub=tile(api,true),other=tile(api,false),priv=Files.readAllBytes(d.resolve("share-private.png"));List<ShareExporter.MarkdownItem> items=Arrays.asList(new ShareExporter.MarkdownItem("n","text","Chosen"+api+token,null,"",false),new ShareExporter.MarkdownItem("n","private",null,priv,"Private"+token,true),new ShareExporter.MarkdownItem("n","skipped",null,other,"Unselected"+token,false),new ShareExporter.MarkdownItem("n","public",null,pub,"PublicImage"+api+token,false));Set<String>wanted=new HashSet<>(Arrays.asList("n/text","n/private","n/public"));byte[] approved=ShareExporter.markdownZip(items,wanted);Files.write(d.resolve("mixed-reviewed.zip"),approved,StandardOpenOption.CREATE_NEW);
  try(FinalShareAttachments.Batch b=FinalShareAttachments.stage(PagedShareProvider.outbox(c),0,1,approved,FinalShareAttachments.digest(approved))){java.util.List<android.net.Uri> u=PagedShareProvider.makeReady(c,b);if(u.size()!=1)throw new AssertionError("mixed attachment count");byte[] got=Task65ShareHandoffChecks.read(c,u.get(0));if(!Arrays.equals(approved,got))throw new AssertionError("mixed provider bytes");Files.write(d.resolve("mixed-delivered.zip"),got,StandardOpenOption.CREATE_NEW);}
  log.append("INK65_MIXED selected_public_image_only PASS api="+api+" nonce="+token+"\n");
 }
}
