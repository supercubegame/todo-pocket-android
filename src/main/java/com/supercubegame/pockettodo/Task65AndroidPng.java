package com.supercubegame.pockettodo;
import android.graphics.Bitmap;
import java.io.IOException;
import java.io.OutputStream;
import java.util.List;
import static com.supercubegame.pockettodo.Task65InkSession.*;
/** Caller owns the stream and chooses a private destination. No gallery or share side effects. */
public final class Task65AndroidPng {
 private Task65AndroidPng(){}
 public static void write(Task65InkRaster.Paper paper,List<Stroke> strokes,OutputStream target)throws IOException{
  Bitmap image=Bitmap.createBitmap(Task65InkRaster.render(paper,strokes),W,H,Bitmap.Config.ARGB_8888);
  try{if(!image.compress(Bitmap.CompressFormat.PNG,100,target))throw new IOException("ink PNG encoding failed");}finally{image.recycle();}
 }
}
