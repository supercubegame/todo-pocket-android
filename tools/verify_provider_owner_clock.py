#!/usr/bin/env python3
"""Compile the exact provider/staging classes against explicit Android API doubles.

No Android framework, chooser, recipient, OEM filesystem, or device is exercised.
The Java harness runs bounded cases using the real 30-minute and dual-clock rules.
"""
from pathlib import Path
import shutil, subprocess, tempfile
ROOT=Path(__file__).resolve().parents[1]
JAVAC=shutil.which("javac") or '/home/user/work/r802/env/runtime21-bin/javac'
JAVA=shutil.which("java") or '/home/user/work/r802/env/runtime21-bin/java'
STUBS={
'android/content/Context.java':'package android.content; import java.io.*; public class Context{final File d;final String p;public Context(File d,String p){this.d=d;this.p=p;}public String getPackageName(){return p;}public File getCacheDir(){return d;}}',
'android/content/ContentProvider.java':'package android.content; import android.net.Uri;import android.database.Cursor;import android.os.ParcelFileDescriptor;import android.content.pm.ProviderInfo;public abstract class ContentProvider{Context c;public void attachInfo(Context c,ProviderInfo p){this.c=c;}public Context getContext(){return c;}public abstract boolean onCreate();public abstract String getType(Uri u);public abstract ParcelFileDescriptor openFile(Uri u,String mode)throws java.io.FileNotFoundException;public abstract Cursor query(Uri u,String[]p,String s,String[]a,String o);public abstract Uri insert(Uri u,ContentValues v);public abstract int delete(Uri u,String s,String[]a);public abstract int update(Uri u,ContentValues v,String s,String[]a);}',
'android/content/ContentValues.java':'package android.content;public class ContentValues{}','android/content/pm/ProviderInfo.java':'package android.content.pm;public class ProviderInfo{public boolean exported,grantUriPermissions;public String authority;}','android/database/Cursor.java':'package android.database;public interface Cursor{}','android/database/MatrixCursor.java':'package android.database;public class MatrixCursor implements Cursor{public MatrixCursor(String[]c,int n){}public void addRow(Object[]r){}}','android/net/Uri.java':'package android.net;import java.net.URI;public final class Uri{final URI u;private Uri(String s){u=URI.create(s);}public static Uri parse(String s){return new Uri(s);}public String getScheme(){return u.getScheme();}public String getEncodedAuthority(){return u.getRawAuthority();}public String getEncodedQuery(){return u.getRawQuery();}public String getEncodedFragment(){return u.getRawFragment();}public String getEncodedPath(){return u.getRawPath();}public static final class Builder{String s,a,p="";public Builder scheme(String v){s=v;return this;}public Builder authority(String v){a=v;return this;}public Builder appendPath(String v){p+="/"+v;return this;}public Uri build(){return parse(s+"://"+a+p);}}}','android/os/ParcelFileDescriptor.java':'package android.os;public class ParcelFileDescriptor{public static final int MODE_READ_ONLY=1;public static ParcelFileDescriptor open(java.io.File f,int m)throws java.io.FileNotFoundException{return new ParcelFileDescriptor();}}','android/os/SystemClock.java':'package android.os;public final class SystemClock{public static long elapsedRealtime(){return System.nanoTime()/1000000;}}','android/provider/OpenableColumns.java':'package android.provider;public final class OpenableColumns{public static final String DISPLAY_NAME="_display_name",SIZE="_size";}',}
def main():
 if not JAVAC or not JAVA: raise SystemExit("A JDK (java and javac on PATH) is required")
 with tempfile.TemporaryDirectory(prefix="provider-owner-clock-") as td:
  root=Path(td);out=root/'classes';out.mkdir();inputs=[]
  for n,b in STUBS.items():
   f=root/n;f.parent.mkdir(parents=True,exist_ok=True);f.write_text(b);inputs.append(str(f))
  inputs += [str(ROOT/'src/main/java/com/supercubegame/pockettodo/FinalShareAttachments.java'),str(ROOT/'src/main/java/com/supercubegame/pockettodo/PagedShareProvider.java'),str(ROOT/'tools/ProviderOwnerClockHarness.java')]
  subprocess.run([JAVAC,'-encoding','UTF-8','-d',str(out),*inputs],check=True,timeout=40)
  required={'active':'ACTIVE_OLD_MTIME_RETAIN','expired':'EXPIRED_FUTURE_MTIME_RECLAIM','four-active':'FOUR_ACTIVE_RETAIN','sibling':'SIBLING_ISOLATION','rollback':'CLOCK_ROLLBACK_REJECT','malformed':'MALFORMED_MARKER_RETAIN','expired-pages':'EXPIRED_THREE_PAGES_RECLAIM_AND_NEW_HANDOFF','permutations':'ALL_6_FILE_ORDERS_AND_5_INVALID_SETS'}
  for mode,label in required.items():
   drive=root/('drive-'+mode);drive.mkdir();p=subprocess.run([JAVA,'-cp',str(out),'com.supercubegame.pockettodo.ProviderOwnerClockHarness',str(drive),mode],text=True,capture_output=True,timeout=30)
   print(p.stdout,end='');print(p.stderr,end='')
   if p.returncode: raise SystemExit(p.returncode)
   if p.stdout.splitlines().count(label+" PASS")!=1 or p.stdout.splitlines()[-1:]!=["PROVIDER_OWNER_CLOCK "+mode+" PASS"]: raise SystemExit("Missing exact host receipt: "+mode)
if __name__=='__main__':main()
