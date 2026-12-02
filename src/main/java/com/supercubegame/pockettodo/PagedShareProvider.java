package com.supercubegame.pockettodo;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.content.pm.ProviderInfo;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.os.SystemClock;
import android.provider.OpenableColumns;
import java.io.*;
import java.nio.file.*;
import java.nio.channels.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.regex.*;

/** Exact, temporary grants are still enforced by
 * Android: exported=false, grantUriPermissions=true. A private marker additionally limits
 * names and lifetime. A viewer that already copied a file cannot be forced to forget it. */
public final class PagedShareProvider extends ContentProvider {
    // Proposed handoff window, not a measured receiver performance promise.
    static final long WINDOW_MS=30L*60*1000, BYTE_LIMIT=16L*1024*1024;
    static final Pattern SESSION=Pattern.compile("export-[0-9A-Za-z_-]{1,80}");
    static final Pattern PATH=Pattern.compile("/exports/(export-[0-9A-Za-z_-]{1,80})/(PocketTodo-notes\\.pdf|PocketTodo-notes\\.zip|page-[0-9]{3}\\.png)");
    private static final String MARKER=".share-ready";
    static void require(boolean v)throws IOException{if(!v)throw new IOException("Unavailable share output");}
    @Override public void attachInfo(Context c,ProviderInfo p){
        if(p==null||p.exported||!p.grantUriPermissions||!(c.getPackageName()+".exports").equals(p.authority))throw new IllegalStateException("Private export provider configuration required");
        super.attachInfo(c,p);
    }
    @Override public boolean onCreate(){return true;}
    static Path outbox(Context c)throws IOException{
        Path root=c.getCacheDir().toPath().resolve("approved-exports");Files.createDirectories(root);require(Files.isDirectory(root,LinkOption.NOFOLLOW_LINKS));return root;
    }
    // Before staging, remove only directories whose own app-private marker shows
    // both clocks have advanced past the handoff window. Filesystem mtime is advisory
    // and may move independently. Missing, malformed, incomplete, or clock-regressed
    // markers are retained; lookup independently checks each requested attachment.
    private static final class Marker {final long wall,mono;final boolean zip,pdf;final long[] sizes;Marker(long w,long m,boolean z,boolean p,long[] s){wall=w;mono=m;zip=z;pdf=p;sizes=s;}}
    private static Marker marker(Path dir){
        Path marker=dir.resolve(MARKER);if(!Files.isRegularFile(marker,LinkOption.NOFOLLOW_LINKS))return null;
        try{
            if(Files.size(marker)>600L)return null;
            Marker parsed;
            try(DataInputStream in=new DataInputStream(Files.newInputStream(marker,LinkOption.NOFOLLOW_LINKS))){
                int version=in.readInt();long wall=in.readLong(),mono=in.readLong();
                if((version!=1&&version!=2)||wall<=0||mono<0)return null;
                boolean zip=version==2,pdf=!zip&&in.readBoolean();
                int count=in.readInt();if((zip&&count!=1)||(!zip&&(pdf?count!=1:count<1||count>64)))return null;
                long[] sizes=new long[count];long total=0;for(int i=0;i<count;i++){long size=in.readLong();if(size<=0||size>BYTE_LIMIT-total)return null;sizes[i]=size;total+=size;}
                if(in.read()!=-1)return null;parsed=new Marker(wall,mono,zip,pdf,sizes);
            }
            try(DirectoryStream<Path> files=Files.newDirectoryStream(dir)){
                return exactMembers(parsed.zip,parsed.pdf,parsed.sizes,files)?parsed:null;
            }
        }catch(IOException|RuntimeException invalid){return null;}
    }
    // DirectoryStream order is unspecified. Match page names to marker positions, not iteration positions.
    static boolean exactMembers(boolean zip,boolean pdf,long[] sizes,Iterable<Path> files)throws IOException{
        Map<String,Long> expected=new HashMap<>();
        for(int i=0;i<sizes.length;i++)expected.put(zip?"PocketTodo-notes.zip":name(pdf,i),sizes[i]);
        boolean markerSeen=false;
        for(Path file:files){
            String n=file.getFileName().toString();
            if(MARKER.equals(n)){if(markerSeen)return false;markerSeen=true;continue;}
            if(internal(n))continue;
            Long b=expected.remove(n);
            if(b==null||!Files.isRegularFile(file,LinkOption.NOFOLLOW_LINKS)||Files.size(file)!=b.longValue())return false;
        }
        return markerSeen&&expected.isEmpty();
    }
    private static boolean internal(String n){return FinalShareAttachments.OWNER_LOCK.equals(n)||FinalShareAttachments.STAGING.equals(n)||FinalShareAttachments.STAGING_TMP.equals(n)||MARKER.equals(n)||MARKER_TMP.equals(n);}
    private static final String MARKER_TMP=".share-ready.tmp";
    private static final class Stage {final long wall,mono;final int format,count;Stage(long w,long m,int f,int c){wall=w;mono=m;format=f;count=c;}}
    private static Stage staging(Path dir){
        Path p=dir.resolve(FinalShareAttachments.STAGING);if(!Files.isRegularFile(p,LinkOption.NOFOLLOW_LINKS))return null;
        try(DataInputStream in=new DataInputStream(Files.newInputStream(p,LinkOption.NOFOLLOW_LINKS))){
            if(Files.size(p)>128||in.readInt()!=FinalShareAttachments.STAGING_MAGIC||in.readInt()!=1)return null;
            long wall=in.readLong(),mono=in.readLong();int format=in.readInt(),count=in.readInt();
            if(wall<=0||mono<0||format<0||format>2||count<1||count>64||in.read()!=-1)return null;
            return new Stage(wall,mono,format,count);
        }catch(IOException|RuntimeException invalid){return null;}
    }
    private static boolean lockFree(Path dir,FileChannel[] holder)throws IOException{
        Path path=dir.resolve(FinalShareAttachments.OWNER_LOCK);if(!Files.isRegularFile(path,LinkOption.NOFOLLOW_LINKS))return false;
        FileChannel c=FileChannel.open(path,StandardOpenOption.WRITE);FileLock l;try{l=c.tryLock();}catch(OverlappingFileLockException busy){c.close();return false;}
        if(l==null){c.close();return false;}holder[0]=c;return true;
    }
    private static void eraseChildren(Path dir)throws IOException{try(DirectoryStream<Path> files=Files.newDirectoryStream(dir)){for(Path f:files)Files.deleteIfExists(f);}}
    private static boolean sameStage(Stage a,Stage b){return a!=null&&b!=null&&a.wall==b.wall&&a.mono==b.mono&&a.format==b.format&&a.count==b.count;}
    private static boolean stagingMembers(Path dir,Stage s)throws IOException{
        Set<String> expected=new HashSet<>();
        for(int i=0;i<s.count;i++)expected.add(s.format==0?"PocketTodo-notes.zip":s.format==1?"PocketTodo-notes.pdf":name(false,i));
        try(DirectoryStream<Path> ds=Files.newDirectoryStream(dir)){
            for(Path f:ds){String n=f.getFileName().toString();
                if(FinalShareAttachments.OWNER_LOCK.equals(n)||FinalShareAttachments.STAGING.equals(n)||FinalShareAttachments.STAGING_TMP.equals(n))continue;
                if(MARKER.equals(n)||MARKER_TMP.equals(n))return false;
                if(!expected.remove(n)||!Files.isRegularFile(f,LinkOption.NOFOLLOW_LINKS))return false;
            }
        }
        return expected.isEmpty();
    }
    private static boolean expiredStaging(Path dir,long wall,long mono)throws IOException{
        // Claim the owner lock before inspecting the staging marker. Otherwise a publisher
        // can finish between an unlocked expiry read and tryLock, and the old snapshot can
        // delete a newly issued, valid directory.
        FileChannel[] holder=new FileChannel[1];if(!lockFree(dir,holder))return false;
        try{
            if(Files.isRegularFile(dir.resolve(MARKER),LinkOption.NOFOLLOW_LINKS))return false;
            Stage stamp=staging(dir);if(stamp==null||wall<stamp.wall||mono<stamp.mono||wall-stamp.wall<WINDOW_MS||mono-stamp.mono<WINDOW_MS)return false;
            Stage confirm=staging(dir);if(!sameStage(stamp,confirm)||!stagingMembers(dir,confirm))return false;
            if(Files.isRegularFile(dir.resolve(MARKER),LinkOption.NOFOLLOW_LINKS))return false;
            eraseChildren(dir);Files.deleteIfExists(dir);return true;
        }finally{if(holder[0]!=null&&holder[0].isOpen())holder[0].close();}
    }
    private static boolean expiredIssued(Path dir,long wall,long mono)throws IOException{
        Marker stamp=marker(dir);if(stamp==null||wall<stamp.wall||mono<stamp.mono||wall-stamp.wall<WINDOW_MS||mono-stamp.mono<WINDOW_MS)return false;
        Path lock=dir.resolve(FinalShareAttachments.OWNER_LOCK);
        if(Files.exists(lock,LinkOption.NOFOLLOW_LINKS)){FileChannel[] holder=new FileChannel[1];if(!lockFree(dir,holder))return false;try{eraseChildren(dir);}finally{try{holder[0].close();}finally{Files.deleteIfExists(dir);}}return true;}
        eraseChildren(dir);Files.deleteIfExists(dir);return true;
    }
    private static boolean expired(Path dir,long wall,long mono){
        Marker stamp=marker(dir);if(stamp==null)return false;
        return wall>=stamp.wall&&mono>=stamp.mono&&wall-stamp.wall>=WINDOW_MS&&mono-stamp.mono>=WINDOW_MS;
    }
    static void prune(Path root)throws IOException{
        long wall=System.currentTimeMillis(),mono=SystemClock.elapsedRealtime();int retained=0;
        try(DirectoryStream<Path> sessions=Files.newDirectoryStream(root)){
            for(Path dir:sessions){
                require(SESSION.matcher(dir.getFileName().toString()).matches()&&Files.isDirectory(dir,LinkOption.NOFOLLOW_LINKS));
                boolean removed=Files.isRegularFile(dir.resolve(MARKER),LinkOption.NOFOLLOW_LINKS)?expiredIssued(dir,wall,mono):expiredStaging(dir,wall,mono);
                if(!removed)retained++;
            }
        }
        require(retained<4);
    }
    static boolean alive(long thenWall,long thenMono,long wall,long mono){
        return thenWall>0&&thenMono>=0&&wall>=thenWall&&mono>=thenMono&&wall-thenWall<WINDOW_MS&&mono-thenMono<WINDOW_MS;
    }
    static String name(boolean pdf,int index){return pdf?"PocketTodo-notes.pdf":String.format(Locale.ROOT,"page-%03d.png",index+1);}
    static List<Uri> makeReady(Context c,FinalShareAttachments.Batch batch)throws IOException{
        Path root=outbox(c),dir=batch.directory;String session=dir.getFileName().toString();
        require(root.equals(dir.getParent())&&SESSION.matcher(session).matches()&&Files.isDirectory(dir,LinkOption.NOFOLLOW_LINKS));
        FinalShareAttachments.claimOwner(batch);
        boolean pdf="application/pdf".equals(batch.mime),zip="application/zip".equals(batch.mime);int count=batch.files.size();require(((pdf||zip)&&count==1)||("image/png".equals(batch.mime)&&count>0&&count<=64));
        Path marker=dir.resolve(MARKER);List<Uri> uris=new ArrayList<>();long total=0;
        ByteArrayOutputStream sink=new ByteArrayOutputStream();
        try(DataOutputStream m=new DataOutputStream(sink)){
            // Preserve version 1 PDF/PNG markers, including those already granted. Version 2 is exactly one Markdown ZIP.
            m.writeInt(zip?2:1);m.writeLong(System.currentTimeMillis());m.writeLong(SystemClock.elapsedRealtime());if(!zip)m.writeBoolean(pdf);m.writeInt(count);
            for(int i=0;i<count;i++){
                String n=zip?"PocketTodo-notes.zip":name(pdf,i);Path f=dir.resolve(n);require(f.equals(batch.files.get(i))&&Files.isRegularFile(f,LinkOption.NOFOLLOW_LINKS));long b=Files.size(f);require(b>0&&b<=BYTE_LIMIT-total);total+=b;m.writeLong(b);
                uris.add(new Uri.Builder().scheme("content").authority(c.getPackageName()+".exports").appendPath("exports").appendPath(session).appendPath(n).build());
            }
        }
        // Publish only after every payload was checked. The temporary marker is internal,
        // never a provider member; an atomic rename makes issued visibility all-or-nothing.
        require(Files.exists(marker,LinkOption.NOFOLLOW_LINKS)?false:true);
        Path tmp=dir.resolve(MARKER_TMP);Files.deleteIfExists(tmp);
        try(FileChannel cmarker=FileChannel.open(tmp,StandardOpenOption.CREATE_NEW,StandardOpenOption.WRITE);OutputStream out=Channels.newOutputStream(cmarker)){out.write(sink.toByteArray());out.flush();cmarker.force(true);}
        try{Files.move(tmp,marker,StandardCopyOption.ATOMIC_MOVE);}catch(AtomicMoveNotSupportedException e){Files.deleteIfExists(tmp);throw new IOException("Atomic share marker unsupported",e);}
        Files.deleteIfExists(dir.resolve(FinalShareAttachments.STAGING));batch.issued=true;
        return Collections.unmodifiableList(uris);
    }
    static final class FileInfo {final Path path;final String name,mime;final long size; FileInfo(Path p,String n,String m,long s){path=p;name=n;mime=m;size=s;}}
    static FileInfo lookup(Path root,String raw,long wall,long mono)throws IOException{
        require(raw!=null&&Files.isDirectory(root,LinkOption.NOFOLLOW_LINKS));Matcher m=PATH.matcher(raw);require(m.matches());
        String session=m.group(1),target=m.group(2);Path dir=root.resolve(session);require(Files.isDirectory(dir,LinkOption.NOFOLLOW_LINKS));Path marker=dir.resolve(MARKER);
        require(Files.isRegularFile(marker,LinkOption.NOFOLLOW_LINKS)&&Files.size(marker)<=600L);
        FileInfo selected=null;long total=0;
        try(DataInputStream in=new DataInputStream(Files.newInputStream(marker,LinkOption.NOFOLLOW_LINKS))){
            int version=in.readInt();require((version==1||version==2)&&alive(in.readLong(),in.readLong(),wall,mono));boolean zip=version==2,pdf=!zip&&in.readBoolean();int count=in.readInt();require((pdf||zip)?count==1:count>0&&count<=64);
            for(int i=0;i<count;i++){long b=in.readLong();require(b>0&&b<=BYTE_LIMIT-total);total+=b;String n=zip?"PocketTodo-notes.zip":name(pdf,i);if(n.equals(target))selected=new FileInfo(dir.resolve(n),n,zip?"application/zip":pdf?"application/pdf":"image/png",b);}
            require(in.read()==-1);
        }
        require(selected!=null&&Files.isRegularFile(selected.path,LinkOption.NOFOLLOW_LINKS)&&Files.size(selected.path)==selected.size);return selected;
    }
    private FileInfo info(Uri u)throws IOException{
        Context c=getContext();require(c!=null&&u!=null&&"content".equals(u.getScheme())&&(c.getPackageName()+".exports").equals(u.getEncodedAuthority())&&u.getEncodedQuery()==null&&u.getEncodedFragment()==null);
        return lookup(c.getCacheDir().toPath().resolve("approved-exports"),u.getEncodedPath(),System.currentTimeMillis(),SystemClock.elapsedRealtime());
    }
    @Override public String getType(Uri u){try{return info(u).mime;}catch(IOException e){return null;}}
    @Override public ParcelFileDescriptor openFile(Uri u,String mode)throws FileNotFoundException{
        if(!"r".equals(mode))throw new FileNotFoundException("Read only");try{return ParcelFileDescriptor.open(info(u).path.toFile(),ParcelFileDescriptor.MODE_READ_ONLY);}catch(IOException e){throw new FileNotFoundException("Unavailable share output");}
    }
    @Override public Cursor query(Uri u,String[] projection,String selection,String[] args,String order){
        FileInfo f;try{f=info(u);}catch(IOException e){return null;}
        if(selection!=null||args!=null||order!=null)return null;
        String[] requested=projection==null?new String[]{OpenableColumns.DISPLAY_NAME,OpenableColumns.SIZE}:projection;
        List<String> cols=new ArrayList<>();List<Object> vals=new ArrayList<>();for(String col:requested){if(OpenableColumns.DISPLAY_NAME.equals(col)){cols.add(col);vals.add(f.name);}else if(OpenableColumns.SIZE.equals(col)){cols.add(col);vals.add(f.size);}}
        MatrixCursor cursor=new MatrixCursor(cols.toArray(new String[0]),1);cursor.addRow(vals.toArray());return cursor;
    }
    @Override public Uri insert(Uri u,ContentValues v){throw new UnsupportedOperationException("Read only");}
    @Override public int delete(Uri u,String s,String[] args){throw new UnsupportedOperationException("Read only");}
    @Override public int update(Uri u,ContentValues v,String s,String[] args){throw new UnsupportedOperationException("Read only");}
}
