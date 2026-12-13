package com.supercubegame.pockettodo;
import java.io.*;import java.util.List;
/** Explicit append only. The transaction repeats the owner and block-snapshot checks. */
final class Task65NoteSave {
 static String append(AppDatabase db,MediaRepository media,long owner,String note,List<NoteDocument.Block> shown,Task65InkRaster.Paper paper,List<Task65InkSession.Stroke> strokes)throws IOException{
  if(note==null||strokes==null||strokes.isEmpty())throw new IllegalArgumentException("请选择已有笔记并先落笔");
  NoteImageImport.preflight(db,owner,note,shown);ByteArrayOutputStream buffer=new ByteArrayOutputStream();Task65AndroidPng.write(paper,strokes,buffer);byte[] png=buffer.toByteArray();String id=media.copy(new ByteArrayInputStream(png));media.verify(id);
  NoteImageImport.append(db,owner,"",note,shown,id,"image/png",png.length,false);return id;
 }
}
