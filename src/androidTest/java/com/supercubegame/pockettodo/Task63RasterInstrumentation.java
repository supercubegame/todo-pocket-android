package com.supercubegame.pockettodo;
import android.app.*;import android.os.*;import android.graphics.*;import java.util.*;import java.io.*;import java.security.*;import java.nio.file.*;
import static com.supercubegame.pockettodo.Task63LayoutPreset.*;
public final class Task63RasterInstrumentation extends Instrumentation {
 private Bundle args;
 public void onCreate(Bundle b){super.onCreate(b);args=b==null?new Bundle():new Bundle(b);start();}
 private static void need(boolean b,String s){if(!b)throw new AssertionError(s);}
 private static byte[] rgbDigest(Bitmap im,int x,int y,int w,int h)throws Exception{MessageDigest d=MessageDigest.getInstance("SHA-256");int[] line=new int[w];for(int i=0;i<h;i++){im.getPixels(line,0,w,x,y+i,w,1);for(int pixel:line){d.update((byte)(pixel>>>24));d.update((byte)(pixel>>>16));d.update((byte)(pixel>>>8));d.update((byte)pixel);}}return d.digest();}
 public void onStart(){Bundle reply=new Bundle();StringBuilder log=new StringBuilder();try{
 String run=args.getString("task63Run"),token=args.getString("task63Nonce");need(run!=null&&run.matches("[0-9]+-[1-9][0-9]*")&&token!=null&&token.matches("[0-9a-f]{32}"),"missing run identity");need(Integer.toString(Build.VERSION.SDK_INT).equals(args.getString("task63Api")),"unexpected API");
 Path dir=getTargetContext().getFilesDir().toPath().resolve("card63-"+run+"-"+token);Files.createDirectory(dir);Set<String> art=new HashSet<>();Bitmap tile=Bitmap.createBitmap(48,48,Bitmap.Config.ARGB_8888);tile.eraseColor(0xffaa5038);
 for(Plate p:Plate.values()){Task63LayoutPreset preset=new Task63LayoutPreset(p,Align.LEFT,Palette.LIME,Arrays.asList(Slot.TITLE,Slot.BODY,Slot.IMAGE));Bitmap im=Task63CardRaster.render(preset,"周末市集","出发前核对活动时间、地点与使用条件。",tile);Path f=dir.resolve(p.name()+".png");try(OutputStream o=Files.newOutputStream(f,StandardOpenOption.CREATE_NEW)){need(im.compress(Bitmap.CompressFormat.PNG,100,o),"PNG encode");}Bitmap back=BitmapFactory.decodeFile(f.toString());need(back!=null&&back.getWidth()==900&&back.getHeight()==1200&&im.sameAs(back),"PNG pixel readback "+p);String hash=android.util.Base64.encodeToString(rgbDigest(back,60,500,780,340),android.util.Base64.NO_WRAP);need(art.add(hash),"repeated plate graphic "+p);log.append("CARD63_PLATE ").append(p).append(" art=").append(hash).append(" bytes=").append(Files.size(f)).append('\n');back.recycle();im.recycle();}tile.recycle();need(art.size()==6,"plate count");reply.putString("stream",log+"CARD63_PASS api="+Build.VERSION.SDK_INT+" run="+run+" nonce="+token);finish(Activity.RESULT_OK,reply);
 }catch(Throwable t){reply.putString("stream",log+"CARD63_FAIL "+android.util.Log.getStackTraceString(t));finish(Activity.RESULT_CANCELED,reply);}}
}
