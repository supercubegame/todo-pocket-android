package com.supercubegame.pockettodo;
import android.content.Context;import android.net.Uri;
import java.io.*;import java.nio.file.*;import java.util.*;import java.util.zip.*;import java.awt.image.BufferedImage;import javax.imageio.ImageIO;
/** Normal handoff seam: startActivity returns, then the UI explicitly transfers ownership. */
public final class ProviderHandoffLifecycleHarness {
 interface Launch { void start(List<Uri> uris)throws Exception; }
 static final long WINDOW=PagedShareProvider.WINDOW_MS;
 static void need(boolean v,String s){if(!v)throw new AssertionError(s);}
 static int dirs(Path root)throws Exception{try(var s=Files.list(root)){return (int)s.count();}}
 static byte[] png(int seed)throws Exception{BufferedImage image=new BufferedImage(595,842,BufferedImage.TYPE_INT_RGB);for(int y=0;y<842;y++)for(int x=0;x<595;x++)image.setRGB(x,y,(seed+x/23+y/31)&255);ByteArrayOutputStream out=new ByteArrayOutputStream();need(ImageIO.write(image,"png",out),"PNG encoder");return out.toByteArray();}
 static byte[] wire()throws Exception{ByteArrayOutputStream out=new ByteArrayOutputStream();try(ZipOutputStream z=new ZipOutputStream(out)){for(int i=1;i<=3;i++){ZipEntry e=new ZipEntry(String.format(Locale.ROOT,"pages/page-%03d.png",i));z.putNextEntry(e);z.write(png(i));z.closeEntry();}}return out.toByteArray();}
 static void age(Path dir,long wall,long mono)throws Exception{Path m=dir.resolve(".share-ready"),tmp=dir.resolve(".share-ready.tmp");byte[] old=Files.readAllBytes(m);try(DataInputStream in=new DataInputStream(new ByteArrayInputStream(old));DataOutputStream out=new DataOutputStream(Files.newOutputStream(tmp,StandardOpenOption.CREATE_NEW))){int v=in.readInt();in.readLong();in.readLong();out.writeInt(v);out.writeLong(wall);out.writeLong(mono);if(v==1)out.writeBoolean(in.readBoolean());int n=in.readInt();out.writeInt(n);for(int i=0;i<n;i++)out.writeLong(in.readLong());need(in.read()==-1,"marker EOF");}Files.move(tmp,m,StandardCopyOption.ATOMIC_MOVE);}
 static void successfulLaunch(Context c,Path root,byte[] payload,int n,List<FinalShareAttachments.Batch> handed)throws Exception{
  FinalShareAttachments.Batch b=FinalShareAttachments.stage(root,2,3,payload,FinalShareAttachments.digest(payload));boolean launched=false;
  try{List<Uri> u=PagedShareProvider.makeReady(c,b);Launch chooser=uris->{need(uris.size()==3,"chooser page count");};chooser.start(u);launched=true;b.handoff();handed.add(b);System.out.println("SUCCESS_LAUNCH_"+n+" OWNER_RELEASED PASS");}
  finally{if(!launched)b.close();}
 }
 static void failedLaunch(Context c,Path root,byte[] payload)throws Exception{
  FinalShareAttachments.Batch b=FinalShareAttachments.stage(root,2,3,payload,FinalShareAttachments.digest(payload));boolean launched=false;
  try{List<Uri> u=PagedShareProvider.makeReady(c,b);try{((Launch)(ignored)->{throw new IOException("simulated startActivity failure");}).start(u);launched=true;}catch(IOException expected){System.out.println("EXPECTED_REJECT launch-failure "+expected.getMessage());}finally{if(!launched)b.close();}}
  finally{need(!Files.exists(b.directory),"failed launch left published directory");}
  System.out.println("FAILED_LAUNCH_CLOSE_ERASE PASS");
 }
 static void ageStaging(Path dir,long wall,long mono)throws Exception{Path m=dir.resolve(FinalShareAttachments.STAGING),tmp=dir.resolve(FinalShareAttachments.STAGING_TMP);byte[] old=Files.readAllBytes(m);try(DataInputStream in=new DataInputStream(new ByteArrayInputStream(old));DataOutputStream out=new DataOutputStream(Files.newOutputStream(tmp,StandardOpenOption.CREATE_NEW))){need(in.readInt()==FinalShareAttachments.STAGING_MAGIC,"staging magic");need(in.readInt()==1,"staging version");in.readLong();in.readLong();out.writeInt(FinalShareAttachments.STAGING_MAGIC);out.writeInt(1);out.writeLong(wall);out.writeLong(mono);out.writeInt(in.readInt());out.writeInt(in.readInt());need(in.read()==-1,"staging EOF");}Files.move(tmp,m,StandardCopyOption.ATOMIC_MOVE);}
 static void concurrentPruneDuringPublish(Context c,Path root,byte[] payload)throws Exception{
  FinalShareAttachments.Batch b=FinalShareAttachments.stage(root,2,3,payload,FinalShareAttachments.digest(payload));long wall=System.currentTimeMillis()-WINDOW-1000,mono=android.os.SystemClock.elapsedRealtime()-WINDOW-1000;ageStaging(b.directory,wall,mono);
  final Throwable[] failure={null};Thread reclaimer=new Thread(()->{try{for(int i=0;i<200;i++){PagedShareProvider.prune(root);Thread.yield();}}catch(Throwable t){failure[0]=t;}});reclaimer.start();List<Uri> u=PagedShareProvider.makeReady(c,b);b.handoff();reclaimer.join();if(failure[0]!=null)throw new AssertionError("concurrent prune failed",failure[0]);need(Files.isDirectory(b.directory),"concurrent prune deleted published owner");need(PagedShareProvider.lookup(root,u.get(0).getEncodedPath(),System.currentTimeMillis(),android.os.SystemClock.elapsedRealtime()).size==Files.size(b.files.get(0)),"published page unreadable after concurrent prune");b.abort();need(!Files.exists(b.directory),"explicit test abort failed to clean concurrent publication");System.out.println("CONCURRENT_PRUNE_DURING_PUBLISH_RETAIN PASS");
 }
 static void canceledBeforePublish(Context c,Path root,byte[] payload)throws Exception{
  FinalShareAttachments.Batch b=FinalShareAttachments.stage(root,2,3,payload,FinalShareAttachments.digest(payload));b.close();need(!Files.exists(b.directory),"cancel before publish left staging");System.out.println("CANCEL_BEFORE_PUBLISH_CLOSE_ERASE PASS");
 }
 static void canceledAfterPrepare(Context c,Path root,byte[] payload)throws Exception{FinalShareAttachments.Batch b=FinalShareAttachments.stage(root,2,3,payload,FinalShareAttachments.digest(payload));PagedShareProvider.makeReady(c,b);b.close();need(!Files.exists(b.directory),"cancel after prepare left published directory");System.out.println("CANCEL_AFTER_PREPARE_CLOSE_ERASE PASS");}
 static void fourThenFifth(Context c,Path root,byte[] payload)throws Exception{
  List<FinalShareAttachments.Batch> handed=new ArrayList<>();long wall=System.currentTimeMillis(),mono=android.os.SystemClock.elapsedRealtime();for(int i=1;i<=4;i++){successfulLaunch(c,root,payload,i,handed);age(handed.get(i-1).directory,wall-WINDOW-1000,mono-WINDOW-1000);}
  PagedShareProvider.prune(root);need(dirs(root)==0,"four successful grants still occupy capacity after 30m");successfulLaunch(c,root,payload,5,handed);need(dirs(root)==1,"fifth normal share was not published");handed.get(4).close();need(dirs(root)==1,"handoff close erased a published directory");System.out.println("FOUR_SUCCESSFUL_HANDOFFS_THEN_FIFTH_RECLAIM PASS");
 }
 public static void main(String[] a)throws Exception{Path base=Files.createTempDirectory("provider-handoff-lifecycle-");Context c=new Context(base.toFile(),"com.example.fixture");Path root=PagedShareProvider.outbox(c);byte[] payload=wire();failedLaunch(c,root,payload);canceledBeforePublish(c,root,payload);canceledAfterPrepare(c,root,payload);concurrentPruneDuringPublish(c,root,payload);fourThenFifth(c,root,payload);System.out.println("PROVIDER_HANDOFF_LIFECYCLE PASS");}
}
