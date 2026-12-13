package com.supercubegame.pockettodo;
import android.app.*;import android.os.*;import android.graphics.Bitmap;import android.graphics.BitmapFactory;import java.util.*;import java.io.*;import java.security.*;import java.nio.file.Files;import java.nio.file.Path;import java.nio.file.StandardOpenOption;
import static com.supercubegame.pockettodo.Task65InkSession.*;
public final class Task65RasterInstrumentation extends Instrumentation {
 private Bundle args;
 public void onCreate(Bundle b){super.onCreate(b);args=b==null?new Bundle():new Bundle(b);start();}
 private static void need(boolean b,String s){if(!b)throw new AssertionError(s);}
 private static byte[] rgbDigest(Bitmap im,int x,int y,int w,int h)throws Exception{MessageDigest d=MessageDigest.getInstance("SHA-256");int[] line=new int[w];for(int i=0;i<h;i++){im.getPixels(line,0,w,x,y+i,w,1);for(int pixel:line){d.update((byte)(pixel>>>24));d.update((byte)(pixel>>>16));d.update((byte)(pixel>>>8));d.update((byte)pixel);}}return d.digest();}
 public void onStart(){Bundle reply=new Bundle();StringBuilder log=new StringBuilder();try{
 String run=args.getString("task65Run"),token=args.getString("task65Nonce");need(run!=null&&run.matches("[0-9]+-[1-9][0-9]*")&&token!=null&&token.matches("[0-9a-f]{32}"),"missing run identity");need(Integer.toString(Build.VERSION.SDK_INT).equals(args.getString("task65Api")),"unexpected API");
 Task65EraserButtonChecks.run(this,log);new Task65TouchChecks(this,log).run();new Task65NoteChecks(this,token,log).run();
 Path dir=getTargetContext().getFilesDir().toPath().resolve("ink65-"+run+"-"+token);Files.createDirectory(dir);Task65PrivateShareChecks.run(getTargetContext(),dir,token,Build.VERSION.SDK_INT,log);Task65ShareHandoffChecks.run(getTargetContext(),dir,Build.VERSION.SDK_INT,token,log);Task65InkSession model=new Task65InkSession(Collections.emptyList());model.zoom(2);model.pan(500,260);
 List<Point> ps=Arrays.asList(model.fromView(100,100),model.fromView(240,100),model.fromView(360,260),model.fromView(520,130));List<Point> direct=Arrays.asList(new Point(300,180),new Point(370,180),new Point(430,260),new Point(510,195));
 for(Task65InkRaster.Paper p:Task65InkRaster.Paper.values())for(Brush b:Brush.values()){
 String k=p.name()+"-"+b.name();model.append(new Stroke(b,0xff184f71,12,ps));Path f=dir.resolve(k+".png");try(OutputStream o=Files.newOutputStream(f,StandardOpenOption.CREATE_NEW)){Task65AndroidPng.write(p,model.snapshot(),o);}Bitmap im=BitmapFactory.decodeFile(f.toString());need(im!=null&&im.getWidth()==W&&im.getHeight()==H,k+" dimensions");int[] read=new int[W*H];im.getPixels(read,0,W,0,0,W,H);need(Arrays.equals(read,Task65InkRaster.render(p,Collections.singletonList(new Stroke(b,0xff184f71,12,direct)))),k+" coordinate mismatch");log.append("INK65_ROW ").append(k).append(" full=").append(android.util.Base64.encodeToString(rgbDigest(im,0,0,W,H),android.util.Base64.NO_WRAP)).append(" bytes=").append(Files.size(f)).append('\n');im.recycle();need(model.undo()&&model.snapshot().isEmpty(),"undo stroke");}
 reply.putString("stream",log+"INK65_PASS api="+Build.VERSION.SDK_INT+" run="+run+" nonce="+token);finish(Activity.RESULT_OK,reply);
 }catch(Throwable t){reply.putString("stream",log+"INK65_FAIL "+android.util.Log.getStackTraceString(t));finish(Activity.RESULT_CANCELED,reply);}}
}
