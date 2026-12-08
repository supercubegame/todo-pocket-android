package com.supercubegame.pockettodo;

import android.app.Activity;
import android.content.pm.ProviderInfo;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.net.Uri;
import android.os.Build;
import android.os.Process;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.StandardOpenOption;
import java.security.MessageDigest;
import java.util.Locale;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;
import org.json.JSONObject;

/** Test-APK-only observer; called AFTER the existing receiver has actually read the granted stream. */
public final class R5PhotoEvidence {
    private static void require(boolean v, String reason) throws IOException {
        if (!v) throw new IOException(reason);
    }
    private static String hash(byte[] data) throws Exception {
        StringBuilder s = new StringBuilder();
        for (byte b : MessageDigest.getInstance("SHA-256").digest(data)) s.append(String.format(Locale.ROOT,"%02x",b&255));
        return s.toString();
    }
    private static byte[] member(ZipInputStream zip, String name) throws IOException {
        ZipEntry z=zip.getNextEntry(); require(z!=null && name.equals(z.getName()) && !z.isDirectory(), "wrong selected member");
        ByteArrayOutputStream out=new ByteArrayOutputStream(); byte[] buf=new byte[1024]; int n;
        while ((n=zip.read(buf))!=-1) { require(n>0 && n<=65536-out.size(),"member budget"); out.write(buf,0,n); }
        zip.closeEntry(); return out.toByteArray();
    }
    private R5PhotoEvidence() {}
    public static void keep(Activity a, Uri uri, JSONObject e, byte[] wire, JSONObject out) throws Exception {
        String sender="com.supercubegame.pockettodo.v12.preview";
        require((sender+".test").equals(a.getPackageName()) && sender.equals(e.getString("sender")) &&
                "ranchu".equals(Build.HARDWARE) && (Build.VERSION.SDK_INT==26 || Build.VERSION.SDK_INT==34), "outside disposable R5 test APK");
        ProviderInfo p=a.getPackageManager().resolveContentProvider(uri.getAuthority(),0);
        require(p!=null && sender.equals(p.packageName) && p.applicationInfo.uid==e.getInt("sender_uid") &&
                Process.myUid()==e.getInt("receiver_uid") && Process.myUid()!=p.applicationInfo.uid, "provider/receiver UID");
        require(wire.length>0 && wire.length<=65536 && "application/zip".equals(a.getIntent().getType()), "wrong picked archive");
        JSONObject expected=e.getJSONObject("r5_photo"); byte[] doc,png;
        try(ZipInputStream zip=new ZipInputStream(new ByteArrayInputStream(wire))) {
            doc=member(zip,"notes.md"); png=member(zip,"assets/image-1.png"); require(zip.getNextEntry()==null,"extra received member");
        }
        require(hash(doc).equals(expected.getString("doc_sha256")),"unexpected public text");
        BitmapFactory.Options opt=new BitmapFactory.Options(); opt.inScaled=false;
        Bitmap pic=BitmapFactory.decodeByteArray(png,0,png.length,opt); require(pic!=null,"not a decoded PNG");
        byte[] rgba=new byte[36*28*4];
        try {
            require(pic.getWidth()==36 && pic.getHeight()==28,"wrong picked image dimensions");
            int i=0; for(int y=0;y<28;y++) for(int x=0;x<36;x++) {int c=pic.getPixel(x,y); rgba[i++]=(byte)(c>>>16);rgba[i++]=(byte)(c>>>8);rgba[i++]=(byte)c;rgba[i++]=(byte)(c>>>24);}
        } finally {pic.recycle();}
        String raster=hash(rgba); require(raster.equals(expected.getString("rgba_sha256")),"wrong selected pixels");
        Files.write(a.getFilesDir().toPath().resolve("r5-received.zip"),wire,StandardOpenOption.CREATE_NEW,StandardOpenOption.WRITE);
        out.put("sender_uid",p.applicationInfo.uid).put("receiver_package",a.getPackageName()).put("authority",uri.getAuthority())
           .put("action",a.getIntent().getAction()).put("mime",a.getIntent().getType()).put("readonly_exact",true)
           .put("r5_manifest",expected.getString("manifest")).put("r5_tree",expected.getString("tree"))
           .put("doc_sha256",hash(doc)).put("rgba_sha256",raster);
    }
}
