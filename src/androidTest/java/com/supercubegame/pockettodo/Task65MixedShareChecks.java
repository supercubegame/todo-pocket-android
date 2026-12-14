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
 static byte[] tagged(byte[] original, String marker)throws Exception{
  int pos=original.length-12;
  java.io.ByteArrayOutputStream buf=new java.io.ByteArrayOutputStream();java.io.DataOutputStream out=new java.io.DataOutputStream(buf);
  byte[] type="tEXt".getBytes("US-ASCII"), val=("Comment"+(char)0+marker).getBytes("US-ASCII");java.util.zip.CRC32 crc=new java.util.zip.CRC32();crc.update(type);crc.update(val);
  out.write(original,0,pos);out.writeInt(val.length);out.write(type);out.write(val);out.writeInt((int)crc.getValue());out.write(original,pos,12);out.flush();return buf.toByteArray();
 }
 static void run(Context c,Path d,int api,String token,StringBuilder log)throws Exception{
  byte[] pub=tagged(tile(api,true),"FixtureOnly"+api+token),other=tile(api,false),priv=Files.readAllBytes(d.resolve("share-private.png"));Files.write(d.resolve("tagged-source.png"),pub,StandardOpenOption.CREATE_NEW);List<ShareExporter.MarkdownItem> items=Arrays.asList(new ShareExporter.MarkdownItem("n","text","Chosen"+api+token,null,"",false),new ShareExporter.MarkdownItem("n","private",null,priv,"Private"+token,true),new ShareExporter.MarkdownItem("n","skipped",null,other,"Unselected"+token,false),new ShareExporter.MarkdownItem("n","public",null,pub,"PublicImage"+api+token,false));Set<String>wanted=new HashSet<>(Arrays.asList("n/text","n/private","n/public"));byte[] approved=ShareExporter.markdownZip(items,wanted);Files.write(d.resolve("mixed-reviewed.zip"),approved,StandardOpenOption.CREATE_NEW);
  try(FinalShareAttachments.Batch b=FinalShareAttachments.stage(PagedShareProvider.outbox(c),0,1,approved,FinalShareAttachments.digest(approved))){java.util.List<android.net.Uri> u=PagedShareProvider.makeReady(c,b);if(u.size()!=1)throw new AssertionError("mixed attachment count");byte[] got=Task65ShareHandoffChecks.read(c,u.get(0));if(!Arrays.equals(approved,got))throw new AssertionError("mixed provider bytes");Files.write(d.resolve("mixed-delivered.zip"),got,StandardOpenOption.CREATE_NEW);}
  List<ShareExporter.MarkdownItem> many=Arrays.asList(new ShareExporter.MarkdownItem("n","a",null,pub,"First"+api+token,false),new ShareExporter.MarkdownItem("n","secret",null,pub,"PrivateCaption"+token,true),new ShareExporter.MarkdownItem("n","middle","Between"+token,null,"",false),new ShareExporter.MarkdownItem("n","omitted",null,priv,"NotChosen"+token,false),new ShareExporter.MarkdownItem("n","b",null,other,"Second"+api+token,false),new ShareExporter.MarkdownItem("n","again",null,pub.clone(),"Again"+api+token,false));
  Set<String> reverse=new LinkedHashSet<>(Arrays.asList("n/again","n/b","n/middle","n/secret","n/a"));byte[] multi=ShareExporter.markdownZip(many,reverse);Files.write(d.resolve("ordered-reviewed.zip"),multi,StandardOpenOption.CREATE_NEW);
  Path outbox=PagedShareProvider.outbox(c);byte[] identity=FinalShareAttachments.digest(multi);
  try(FinalShareAttachments.Batch unexpected=FinalShareAttachments.stage(outbox,0,1,multi,identity)){throw new AssertionError("underdeclared image count accepted");}
  catch(java.io.IOException expected){if(!"unreviewed image reference".equals(expected.getMessage()))throw expected;}
  log.append("INK65_COUNT one_refused PASS api="+api+" nonce="+token+"\n");
  try(FinalShareAttachments.Batch batch=FinalShareAttachments.stage(outbox,0,2,multi,identity)){List<android.net.Uri> urls=PagedShareProvider.makeReady(c,batch);if(urls.size()!=1)throw new AssertionError("ordered attachment count");byte[] actual=Task65ShareHandoffChecks.read(c,urls.get(0));if(!Arrays.equals(multi,actual))throw new AssertionError("ordered delivery differs");Files.write(d.resolve("ordered-delivered.zip"),actual,StandardOpenOption.CREATE_NEW);}
  log.append("INK65_ORDER selected_order_dedup PASS api="+api+" nonce="+token+"\n");
  log.append("INK65_MIXED selected_public_image_only PASS api="+api+" nonce="+token+"\n");
 }
}
