#!/usr/bin/env python3
"""Host proof for the bounded full envelope and actual BackupArchive transport.
Synthetic bytes are used only as the ordinary-state fixture; Android SQLite
business semantics are intentionally not mirrored here.
"""
from pathlib import Path
import subprocess, tempfile, textwrap, shutil, sys

ROOT = Path(__file__).resolve().parents[1]
if shutil.which("javac") is None:
    print("ACTIVITY_STEP_FULL_ARCHIVE_HOST SKIP NO_JAVAC_SOURCE_LAUNCHER_CANNOT_COMPILE_MULTI_SOURCE_FIXTURE")
    sys.exit(0)
PKG = ROOT / "src/main/java/com/supercubegame/pockettodo"
JAVA = r'''
package com.supercubegame.pockettodo;
import java.nio.file.*;
import java.io.*;
import java.util.*;
public final class FullArchiveHost {
  static void ok(boolean b, String m) { if (!b) throw new AssertionError(m); }
  public static void main(String[] a) throws Exception {
    Path root=Files.createTempDirectory("pt-full-");
    Path mediaDir=Files.createDirectory(root.resolve("media"));
    Path staging=Files.createDirectory(root.resolve("staging"));
    MediaRepository media=new MediaRepository(mediaDir, 1024*1024);
    byte[] photo="synthetic-private-photo".getBytes("UTF-8");
    String id=media.copy(new ByteArrayInputStream(photo));
    ActivityStepBackupCodec.State steps=new ActivityStepBackupCodec.State(7L,
      Arrays.asList(11L,12L), Arrays.asList(
        new ActivityStepBackupCodec.Step(11L,"stable-a",0,"same",ActivityResumeSelector.Completion.UNKNOWN),
        new ActivityStepBackupCodec.Step(11L,"stable-b",1,"same",ActivityResumeSelector.Completion.COMPLETED)));
    byte[] business="PTDB-synthetic-ordinary-state-with-private-ref".getBytes("UTF-8");
    byte[] envelope=ActivityStepFullArchive.encode(business,steps);
    ActivityStepFullArchive.Decoded d=ActivityStepFullArchive.decode(envelope);
    ok(Arrays.equals(business,d.businessState),"business bytes changed");
    ok(Arrays.equals(ActivityStepBackupCodec.encode(steps),d.stepState),"step bytes changed");
    Path archive=root.resolve("working.backup");
    BackupArchive.write(archive,envelope,new HashSet<>(Arrays.asList(id)),media);
    boolean overwrite=false;
    try { BackupArchive.write(archive,envelope,new HashSet<>(Arrays.asList(id)),media); }
    catch (IOException expected) { overwrite=true; }
    ok(overwrite,"working backup was overwritten");
    try (BackupArchive.Snapshot s=BackupArchive.read(archive,staging,4*1024*1024)) {
      ActivityStepFullArchive.Decoded read=ActivityStepFullArchive.decode(s.state());
      ok(Arrays.equals(envelope,s.state()),"transport changed canonical state");
      ok(s.assets().keySet().equals(new HashSet<>(Arrays.asList(id))),"media refs changed");
      ok(Arrays.equals(photo,Files.readAllBytes(s.assets().get(id))),"media bytes changed");
      ok(read.steps.steps.size()==2 && read.steps.activityIds.size()==2,"step fixture lost rows/parents");
    }
    byte[] corrupt=envelope.clone(); corrupt[corrupt.length-1]^=1;
    boolean rejected=false; try { ActivityStepFullArchive.decode(corrupt); } catch (IllegalArgumentException expected) { rejected=true; }
    ok(rejected,"corrupt full envelope accepted");
    byte[] old="old-paths-only-state".getBytes("UTF-8");
    rejected=false; try { ActivityStepFullArchive.decode(old); } catch (IllegalArgumentException expected) { rejected=true; }
    ok(rejected,"older paths-only state accepted as full envelope");
    System.out.println("ACTIVITY_STEP_FULL_ARCHIVE_HOST 10 PASS ACTUAL_BACKUPARCHIVE_READ_WRITE_MEDIA_REPOSITORY_CODEC_IMMUTABLE_NONOVERWRITE_CORRUPT_OLD_REJECT");
  }
}
'''
with tempfile.TemporaryDirectory(prefix="pt-full-compile-") as td:
    td=Path(td); src=td/"FullArchiveHost.java"; src.write_text(JAVA)
    out=td/"classes"; out.mkdir()
    files=[PKG/x for x in ["ActivityResumeSelector.java","ActivityStepBackupCodec.java","ActivityStepFullArchive.java","MediaRepository.java","BackupArchive.java"]]+[src]
    subprocess.run(["javac","-encoding","UTF-8","-d",str(out),*(str(x) for x in files)],check=True)
    subprocess.run(["java","-cp",str(out),"com.supercubegame.pockettodo.FullArchiveHost"],check=True)
