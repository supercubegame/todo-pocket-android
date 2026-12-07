package com.supercubegame.pockettodo;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.file.*;
import java.util.*;

/**
 * Narrow acceptance gap: the crop/opaque-mask derivative must survive the ordinary
 * backup/export and controlled restore path as the same bytes and decoded pixels.
 * This is a disposable app-private fixture; it does not touch a user picker, public
 * storage, shared media, emulator gate, or a live application database.
 */
final class DerivedBackupRoundTripChecks {
    private DerivedBackupRoundTripChecks() {}
    private static void need(boolean value, String why) { if (!value) throw new AssertionError(why); }

    private static byte[] photo() throws IOException {
        Bitmap b=Bitmap.createBitmap(4,3,Bitmap.Config.ARGB_8888);
        try {
            for(int y=0;y<3;y++) for(int x=0;x<4;x++)
                b.setPixel(x,y,0xff000000|((x+1)*40<<16)|((y+1)*50<<8)|17);
            ByteArrayOutputStream out=new ByteArrayOutputStream();
            need(b.compress(Bitmap.CompressFormat.PNG,100,out),"fixture encode");
            return out.toByteArray();
        } finally { b.recycle(); }
    }

    private static void pixels(byte[] encoded, int width, int height, boolean masked) {
        Bitmap b=BitmapFactory.decodeByteArray(encoded,0,encoded.length);
        need(b!=null,"derived PNG is independently decodable");
        try {
            need(b.getWidth()==width&&b.getHeight()==height,"derived dimensions");
            for(int y=0;y<height;y++) for(int x=0;x<width;x++) {
                int expected=masked&&x==1?0xff000000:
                    0xff000000|((x+2)*40<<16)|((y+1)*50<<8)|17;
                need(b.getPixel(x,y)==expected,"derived pixel "+x+","+y);
            }
        } finally { b.recycle(); }
    }

    private static void empty(Path dir) throws IOException {
        if(Files.notExists(dir,LinkOption.NOFOLLOW_LINKS)) return;
        try(DirectoryStream<Path> s=Files.newDirectoryStream(dir)) { need(!s.iterator().hasNext(),"temporary directory not empty"); }
    }

    private static void shareOnlyDerivative(byte[] original, byte[] output) throws Exception {
        byte[] zip=ShareExporter.markdownZip(
            Arrays.asList(
                new ShareExporter.MarkdownItem("note","source",null,original,"",true),
                new ShareExporter.MarkdownItem("note","photo",null,output,"",false)),
            new LinkedHashSet<>(Arrays.asList("note/source","note/photo")));
        int assets=0;
        try(java.util.zip.ZipInputStream in=new java.util.zip.ZipInputStream(new ByteArrayInputStream(zip))) {
            for(java.util.zip.ZipEntry entry;(entry=in.getNextEntry())!=null;) {
                if(!entry.getName().startsWith("assets/")) continue;
                ByteArrayOutputStream out=new ByteArrayOutputStream();byte[] buf=new byte[1024];int n;
                while((n=in.read(buf))!=-1) out.write(buf,0,n);
                byte[] shared=out.toByteArray();assets++;
                need(!Arrays.equals(original,shared),"private original bytes were shared");
                pixels(shared,3,2,true);
            }
        }
        need(assets==1,"private original was not filtered from share");
    }

    private static void exact(BackupArchive.Snapshot snapshot, String source, String derived,
                              byte[] original, byte[] output) throws Exception {
        need(snapshot.assets().keySet().equals(new TreeSet<>(Arrays.asList(source,derived))),
            "backup asset set omits source or derivative");
        need(Arrays.equals(original,Files.readAllBytes(snapshot.assets().get(source))),
            "backup changed original bytes");
        byte[] restored=Files.readAllBytes(snapshot.assets().get(derived));
        need(Arrays.equals(output,restored),"backup changed derivative bytes");
        pixels(restored,3,2,true);
    }

    private static void reserveTestDatabase(Context context,String name)throws IOException {
        if(!name.matches("derived-backup-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(-(cancel|restore))?\\.db"))throw new IOException("unexpected fixture path");
        Path file=context.getDatabasePath(name).toPath(),dir=file.getParent();Files.createDirectories(dir);
        try(DirectoryStream<Path> family=Files.newDirectoryStream(dir,name+"-*")) {
            if(family.iterator().hasNext())throw new IOException("preserving existing fixture sidecar");
        }
        Files.createFile(file); // An existing DB is never removed or truncated.
    }
    static void run(Context context, StringBuilder log) throws Exception {
        Path root=context.getFilesDir().toPath();
        String stem="derived-backup-"+UUID.randomUUID();
        reserveTestDatabase(context,stem+".db");
        Path sourceDir=Files.createDirectory(root.resolve(stem+"-media"));
        Path archive=root.resolve(stem+".zip");
        Path stage=Files.createDirectories(context.getCacheDir().toPath().resolve(stem+"-stage"));
        Path reference=Files.createDirectories(context.getCacheDir().toPath().resolve(stem+"-reference"));
        MediaRepository media=new MediaRepository(sourceDir,1000000);
        byte[] original=photo();
        String source=media.copy(new ByteArrayInputStream(original));
        byte[] output;
        String derived;
        byte[] sourceState;
        try(AppDatabase app=AppDatabase.openSchema3(context,stem+".db");
            NoteEditorScreen.Editor editor=new NoteEditorScreen.Editor(app,media)) {
            app.addCategory(1,"图片"); app.addActivity(1,1,0,"导出"); app.createNote("note",1,"导出");
            app.registerMedia(source,"image/png",original.length);
            app.saveNote("note",Collections.singletonList(NoteDocument.Block.image("photo",source,"原图",false)));
            sourceState=app.exportState();
            try(NoteEditorScreen.Preview preview=editor.prepare("note","photo",1,0,4,2,new int[][]{{1,0,2,2}})) {
                output=preview.png(); pixels(output,3,2,true); derived=MediaRepository.digest(output);
                need(!derived.equals(source)&&!Files.exists(sourceDir.resolve(derived)),"preview published before consent");
                editor.confirm(preview);
            }
            need(Arrays.equals(original,Files.readAllBytes(media.path(source))),"source modified by derivative");
            need(Arrays.equals(output,Files.readAllBytes(media.path(derived))),"saved derivative bytes");
            media.verify(source); media.verify(derived); pixels(Files.readAllBytes(media.path(derived)),3,2,true);
            shareOnlyDerivative(original,output);
            app.exportBackup(archive,media);
            try(BackupArchive.Snapshot snapshot=BackupArchive.read(archive,reference,1000000)) {
                exact(snapshot,source,derived,original,output);
                try(android.database.sqlite.SQLiteDatabase candidate=Schema3Store.archiveCandidate(snapshot)) {
                    need(Arrays.equals(sourceState,app.exportState())==false,"derivative save did not advance state");
                    need(candidate!=null,"validated backup candidate");
                }
            }
            need(Arrays.equals(original,Files.readAllBytes(media.path(source))),"source changed after backup");
        }
        // Cancellation is a separate fresh database and media root: no DB or blob write.
        String cancelName=stem+"-cancel.db"; reserveTestDatabase(context,cancelName);
        Path cancelMediaDir=Files.createDirectory(root.resolve(stem+"-cancel-media"));
        MediaRepository cancelMedia=new MediaRepository(cancelMediaDir,1000000);
        String cancelSentinel=cancelMedia.copy(new ByteArrayInputStream(original));
        byte[] cancelBefore;
        try(AppDatabase cancel=AppDatabase.openSchema3(context,cancelName)) {
            cancelBefore=cancel.exportState();
            AppDatabase.RestorePlan plan=cancel.prepareRestore(archive,stage,1000000);
            plan.close(); plan.close();
            need(Arrays.equals(cancelBefore,cancel.exportState()),"cancelled restore changed database");
            cancelMedia.verify(cancelSentinel);
            Path cancelledSource=cancelMedia.path(cancelSentinel);
            need(Files.isRegularFile(cancelledSource,LinkOption.NOFOLLOW_LINKS),
                "cancelled restore lost the pre-existing candidate media path");
            need(!Files.exists(cancelMediaDir.resolve(derived),LinkOption.NOFOLLOW_LINKS),
                "cancelled restore wrote a derivative into the untouched media root");
        }
        // prepare/cancel has no media argument; the sentinel check proves only that this
        // untouched candidate root was not touched, not that a production media object ran.
        empty(stage);
        // A controlled restore must retain both original and real derivative bytes.
        String restoreName=stem+"-restore.db"; reserveTestDatabase(context,restoreName);
        Path restoreMediaDir=Files.createDirectory(root.resolve(stem+"-restore-media"));
        MediaRepository restoredMedia=new MediaRepository(restoreMediaDir,1000000);
        try(AppDatabase restored=AppDatabase.openSchema3(context,restoreName)) {
            AppDatabase.RestorePlan plan=restored.prepareRestore(archive,stage,1000000);
            restored.confirmRestore(plan,restoredMedia);
            NoteDocument.Block block=restored.noteBlocks("note").get(0);
            need(block.assetId.equals(derived),"restore selected wrong current derivative");
            try(android.database.Cursor c=restored.getReadableDatabase().rawQuery(
                    "SELECT asset_id,original_asset_id FROM blocks WHERE note_id=? AND id=?",
                    new String[]{"note","photo"})) {
                need(c.moveToFirst()&&derived.equals(c.getString(0))&&source.equals(c.getString(1)),
                    "restore lost current/original asset lineage");
            }
            Path restoredOriginal=restoredMedia.path(source),restoredDerivative=restoredMedia.path(derived);
            need(restoredOriginal!=null&&restoredDerivative!=null,"restore omitted source or derivative");
            need(Arrays.equals(original,Files.readAllBytes(restoredOriginal)),"restore changed original bytes");
            byte[] restoredOutput=Files.readAllBytes(restoredDerivative);
            need(Arrays.equals(output,restoredOutput),"restore changed derivative bytes");
            pixels(restoredOutput,3,2,true); restoredMedia.verify(source); restoredMedia.verify(derived);
        }
        empty(stage);
        log.append("ORIENTED_PHOTO_NATIVE derived_backup_export_controlled_restore_pixels_bytes_original_cancel_zero_write PASS\n");
    }
}
