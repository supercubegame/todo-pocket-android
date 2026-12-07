package com.supercubegame.pockettodo;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;

/** Isolated native v1.2 workbench. Does not read or overwrite v1.0/v1.1 storage. */
public final class MainActivity extends Activity {
    static final int EXPORT_BACKUP=41, IMPORT_BACKUP=42, PICK_NOTE_IMAGE=43, EXPORT_NOTES=44;
    private TodayScreen screen;
    // In-process instrumentation hook only: no intent, exported component, file flag
    // or persisted preference can enable this. It accepts no caller-selected path.
    static boolean isolatedShortcutTest;
    static volatile boolean isolatedRestoreUndoTest; // fixed synthetic database only, no external entry
    static volatile boolean isolatedScheduleBookTest; // same-process instrumentation only, never read from Intent or preferences
    // Same-process instrumentation only. No intent, external path or preference can select this database.
    // Same-process test observer, no Intent, provider, preference, permission or external path. Normal users retain no references.
    // Fixed, private instrumentation fixture only; never selected by a preference, IPC or Intent extra.
    // Fixed, private instrumentation fixture. No preference, Intent or external path can enable this route.
    static volatile boolean isolatedNoteDeleteTest;
    static final String NOTE_DELETE_DB="note-delete-window-ci.db", NOTE_DELETE_MEDIA="note-delete-window-ci-media";
    static volatile boolean isolatedNoteThumbnailTest;
    static final String THUMB_DB="note-thumbs-ui-ci.db", THUMB_MEDIA="note-thumbs-ui-ci-media";
    static java.nio.file.Path noteDisplayMedia(android.app.Activity owner){if(owner instanceof MainActivity&&isolatedNoteDeleteTest)return owner.getFilesDir().toPath().resolve(NOTE_DELETE_MEDIA).resolve("assets");return owner.getFilesDir().toPath().resolve(owner instanceof MainActivity && isolatedNoteThumbnailTest ? THUMB_MEDIA : "media");}
    static volatile int isolatedDraftFontScale;
    static volatile java.lang.ref.WeakReference<android.app.AlertDialog> draftFontDialog;
    static String draftFontDb(int scale){switch(scale){case 100:return "draft-font-100-ci.db";case 130:return "draft-font-130-ci.db";case 200:return "draft-font-200-ci.db";default:throw new IllegalArgumentException("unknown synthetic font");}}
    static void observeDraftFontDialog(android.app.AlertDialog dialog){if(isolatedDraftFontScale!=0)draftFontDialog=new java.lang.ref.WeakReference<>(dialog);}
    static volatile boolean isolatedCategoryImpactTest; // fixed, private synthetic DB only; never read from an Intent
    static volatile boolean isolatedActivitySearchTest;
    static volatile boolean isolatedActivityTemplateTest;
    static final String ACTIVITY_TEMPLATE_TEST_DB="schema4-activity-template-ci.db";
    static final String ACTIVITY_SEARCH_TEST_DB="schema4-activity-search-ci.db";
    static boolean isolatedStartupTest;
    static boolean isolatedActivationTest;
    TodayScreen shortcutTestScreen(){return screen;}
    private java.util.function.Consumer<Uri> pendingImage;
    private ShareTicket pendingShare;
    private int pendingShareFormat;
    private static final String[] SHARE_FORMATS={"Markdown图片包","PDF","分段PNG图片包"};
    private final java.util.List<android.app.AlertDialog> shareDialogs=new java.util.ArrayList<>();
    private boolean sharing;
    // Identity-guard asynchronous share discovery so an abandoned request cannot
    // clear or open a newer share request.
    private Object shareRequest;
    private final Object sendOwner=new Object();
    private long sendEpoch;
    @Override protected void onPause(){synchronized(sendOwner){sendEpoch++;}super.onPause();}
    @Override public void onCreate(Bundle saved){super.onCreate(saved);if(isolatedRestoreUndoTest){
        screen=new TodayScreen(this,AppDatabase.openSchema4(this,"restore-undo-ui-ci.db"));screen.show(null);
    }else if(isolatedScheduleBookTest){
        screen=new TodayScreen(this,AppDatabase.openSchema3(this,"schedule-book-entry-ci.db"));screen.show(null);
    }else if(isolatedShortcutTest){
        screen=new TodayScreen(this,AppDatabase.openSchema4(this,"schema4-ui.db"));
        Bundle isolated=new Bundle();isolated.putInt("page",1);screen.show(isolated);
    }else if(isolatedNoteDeleteTest){
        screen=new TodayScreen(this,AppDatabase.openSchema3(this,NOTE_DELETE_DB));Bundle isolated=new Bundle();isolated.putInt("page",1);screen.show(isolated);
    }else if(isolatedNoteThumbnailTest){
        screen=new TodayScreen(this,AppDatabase.openSchema4(this,THUMB_DB));Bundle isolated=new Bundle();isolated.putInt("page",1);screen.show(isolated);
    }else if(isolatedDraftFontScale!=0){
        screen=new TodayScreen(this,AppDatabase.openSchema4(this,draftFontDb(isolatedDraftFontScale)));Bundle isolated=new Bundle();isolated.putInt("page",1);screen.show(isolated);
    }else if(isolatedCategoryImpactTest){
        screen=new TodayScreen(this,AppDatabase.openSchema4(this,"category-impact-ui-ci.db"));Bundle isolated=new Bundle();isolated.putInt("page",1);screen.show(isolated);
    }else if(isolatedActivitySearchTest){
        screen=new TodayScreen(this,AppDatabase.openSchema4(this,ACTIVITY_SEARCH_TEST_DB));
        Bundle isolated=new Bundle();isolated.putInt("page",1);screen.show(isolated);
    }else if(isolatedActivityTemplateTest){
        screen=new TodayScreen(this,AppDatabase.openSchema4(this,ACTIVITY_TEMPLATE_TEST_DB));Bundle isolated=new Bundle();isolated.putInt("page",1);screen.show(isolated);
    }else{beginDefaultStartup(saved);}}
    @Override protected void onSaveInstanceState(Bundle out){if(screen!=null)screen.save(out);else if(startupSaved!=null)out.putAll(startupSaved);super.onSaveInstanceState(out);}
    @Override public void onBackPressed(){if(screen==null||!screen.back())super.onBackPressed();}
    @Override protected void onDestroy(){
        startupRefusal=0;
        stopStartup();
        pendingImage=null;shareRequest=null;sharing=false;
        if(pendingShare!=null){pendingShare.close();pendingShare=null;}
        for(android.app.AlertDialog d:new java.util.ArrayList<>(shareDialogs))d.dismiss();
        shareDialogs.clear();
        if(screen!=null)screen.close();super.onDestroy();
    }
    /** In-memory, single-use consent boundary. Not restored after recreation.
     * Full-state equality includes privacy and changes without a revision bump. */
    static final class ShareTicket implements AutoCloseable {
        private byte[] state,zip;
        ShareTicket(byte[] state,byte[] zip){
            if(state==null||zip==null||state.length==0||state.length>8388608||zip.length==0||zip.length>16777216)
                throw new IllegalArgumentException("Share ticket budget");
            this.state=state.clone();this.zip=zip.clone();
        }
        synchronized byte[] take(byte[] current){
            if(state==null)throw new IllegalStateException("Share preview expired");
            try{
                if(!java.util.Arrays.equals(state,current))throw new IllegalStateException("Share content changed");
                return zip.clone();
            }finally{close();}
        }
        @Override public synchronized void close(){state=null;zip=null;}
    }
    // END_SHARE_TICKET
    // BEGIN_STARTUP_DELIVERY
    private final java.util.concurrent.ExecutorService startupIo=java.util.concurrent.Executors.newSingleThreadExecutor();
    private final StartupDelivery startupDelivery=new StartupDelivery();
    private Bundle startupSaved;
    private boolean startupStopped;
    private int startupRefusal;
    /** Owns a background-opened connection until exactly one screen takes it.
     * Cancellation before/after offer is terminal. Close is scheduled by the
     * owner, never performed while holding this monitor or on the UI thread.
     */
    static final class StartupDelivery {
        private AppDatabase value;
        private boolean terminal;
        synchronized boolean offer(AppDatabase opened){
            if(terminal||value!=null)return false;
            value=opened;return true;
        }
        synchronized AppDatabase take(){
            if(terminal||value==null)return null;
            AppDatabase result=value;value=null;terminal=true;return result;
        }
        synchronized AppDatabase cancel(){
            terminal=true;AppDatabase result=value;value=null;return result;
        }
    }
    private void beginDefaultStartup(Bundle saved){
        startupSaved=saved==null?null:new Bundle(saved);
        startupMessage(false);
        final android.content.Context context=getApplicationContext();
        final String startupName=isolatedActivationTest?"schema4-activation-ui.db":isolatedStartupTest?"schema4-startup-ui.db":"pocket-v12.db";
        startupIo.execute(()->{
            try{
                AppDatabase opened=AppDatabase.openForStartup(context,startupName);
                if(!startupDelivery.offer(opened)){opened.close();return;}
                runOnUiThread(this::finishDefaultStartup);
            }catch(Exception e){
                runOnUiThread(()->{if(!startupStopped&&!isDestroyed()&&!isFinishing())startupMessage(true);});
            }
        });
    }
    private void finishDefaultStartup(){
        if(isDestroyed()||isFinishing()){releaseStartup();return;}
        AppDatabase opened=startupDelivery.take();
        if(opened==null)return;
        TodayScreen next=null;
        try{
            next=new TodayScreen(this,opened);
            next.show(startupSaved);
            screen=next;startupSaved=null;
            int refused=startupRefusal;startupRefusal=0;
            if(refused==EXPORT_NOTES)screen.message("页面已重建，请重新选择导出内容",true);
            else if(refused==PICK_NOTE_IMAGE)screen.message("页面已重建，请重新选择图片；笔记未改变",true);
            else if(refused==EXPORT_BACKUP||refused==IMPORT_BACKUP)screen.message("页面已重建，请重新选择备份或恢复操作；本机数据未改变",true);
        }catch(Exception e){
            screen=null;
            if(next!=null)next.close();else startupIo.execute(opened::close);
            startupMessage(true);
        }
    }
    private void releaseStartup(){
        AppDatabase unclaimed=startupDelivery.cancel();
        if(unclaimed!=null)startupIo.execute(unclaimed::close);
    }
    private void stopStartup(){
        if(startupStopped)return;
        startupStopped=true;releaseStartup();startupIo.shutdown();
    }
    // END_STARTUP_DELIVERY
    // BEGIN_ACTIVATION_RESTART
    void restartAfterShortcutActivation(TodayScreen expected){
        if(screen!=expected||isDestroyed()||isFinishing())return;
        Bundle saved=new Bundle();expected.save(saved);
        expected.close();screen=null;startupSaved=saved;
        try{recreate();}catch(Exception failure){activationRestartMessage();}
    }
    void activationNeedsRestart(TodayScreen expected){
        if(screen!=expected||isDestroyed()||isFinishing())return;
        expected.close();screen=null;startupSaved=null;activationRestartMessage();
    }
    private void activationRestartMessage(){
        android.widget.LinearLayout body=new android.widget.LinearLayout(this);body.setOrientation(android.widget.LinearLayout.VERTICAL);
        int pad=Math.round(20*getResources().getDisplayMetrics().density);body.setPadding(pad,pad,pad,pad);
        android.widget.TextView message=new android.widget.TextView(this);message.setTextSize(18);
        message.setText("启用流程未完整结束，请关闭后重新打开。\n数据格式可能已升级，不能断言未变化；请保留应用及内部备份，不要卸载或清除数据。");
        message.setContentDescription("activation-restart-required");body.addView(message);
        android.widget.Button close=new android.widget.Button(this);close.setText("关闭应用");
        close.setMinHeight(Math.round(48*getResources().getDisplayMetrics().density));
        close.setOnClickListener(v->finish());body.addView(close);setContentView(body);
    }
    // END_ACTIVATION_RESTART

    private void startupMessage(boolean failed){
        android.widget.LinearLayout body=new android.widget.LinearLayout(this);
        body.setOrientation(android.widget.LinearLayout.VERTICAL);
        int pad=Math.round(24*getResources().getDisplayMetrics().density);
        body.setPadding(pad,pad,pad,pad);body.setBackgroundColor(TodayScreen.BG);
        android.widget.TextView title=new android.widget.TextView(this);
        title.setText(failed?"暂时无法打开本机数据":"正在打开口袋待办");
        title.setTextSize(22);title.setTextColor(TodayScreen.INK);
        title.setContentDescription(failed?"startup-error":"startup-loading");body.addView(title);
        android.widget.TextView hint=new android.widget.TextView(this);
        hint.setText(failed?"为保护现有数据，已停止打开。没有执行清空或重建；请保留原安装，不要清除数据或卸载。":"首次打开可能需要稍等。旧数据不会自动启用快捷入口。");
        hint.setTextSize(16);hint.setTextColor(TodayScreen.MUTED);
        hint.setAccessibilityLiveRegion(android.view.View.ACCESSIBILITY_LIVE_REGION_POLITE);body.addView(hint);
        if(failed){
            android.widget.Button exit=new android.widget.Button(this);exit.setText("关闭");
            exit.setMinHeight(Math.round(48*getResources().getDisplayMetrics().density));
            exit.setOnClickListener(v->finish());body.addView(exit);
        }
        setContentView(body);
    }

    /** Stream completion is not provider atomicity: failures may leave partial files.
     * Factories are opened once, only after the caller has consumed valid consent.
     * Closing output must succeed BEFORE readback; every byte and EOF must match.
     */
    static final class VerifiedShareWrite {
        interface Output { java.io.OutputStream open() throws IOException; }
        interface Input { InputStream open() throws IOException; }
        static void write(byte[] bytes,Output output,Input input)throws IOException{
            if(bytes==null||bytes.length==0||bytes.length>16777216)throw new IOException("Share output budget");
            try(java.io.OutputStream out=output.open()){
                if(out==null)throw new IOException("No output stream");
                for(int offset=0;offset<bytes.length;){
                    int count=Math.min(16384,bytes.length-offset);
                    out.write(bytes,offset,count);offset+=count;
                }
            }
            try(InputStream in=input.open()){
                if(in==null)throw new IOException("No output readback");
                byte[] chunk=new byte[16384];int offset=0,n;
                while((n=in.read(chunk))!=-1){
                    if(n==0)throw new IOException("Output read made no progress");
                    if(n<0||n>chunk.length||n>bytes.length-offset)throw new IOException("Output length differs");
                    for(int i=0;i<n;i++)if(chunk[i]!=bytes[offset+i])throw new IOException("Output bytes differ");
                    offset+=n;
                }
                if(offset!=bytes.length)throw new IOException("Output truncated");
            }
        }
    }
    // END_VERIFIED_SHARE_WRITE
    private static final class ShareChoice {
        byte[] state;String note;
        final java.util.List<NoteDocument.Block> blocks=new java.util.ArrayList<>();
        java.util.List<NoteDocument.ShareBlock> batch;
        final java.util.Map<String,String> noteLabels=new java.util.LinkedHashMap<>();
        java.util.List<NoteDocument.ShareBlock> candidates(){
            if(batch!=null)return batch;
            java.util.List<NoteDocument.ShareBlock> result=new java.util.ArrayList<>();
            for(NoteDocument.Block b:blocks)result.add(new NoteDocument.ShareBlock(note,b));
            return result;
        }
        String selectionKey(NoteDocument.ShareBlock entry){return batch==null?entry.block.id:entry.key();}
        java.util.Set<String> qualified(java.util.Set<String> selected)throws IOException{
            if(selected==null)throw new IOException("Explicit selection required");
            java.util.Set<String> result=new java.util.LinkedHashSet<>();
            for(String key:selected){
                if(key==null)throw new IOException("Missing selection identity");
                result.add(batch==null?note+"/"+key:key);
            }
            return result;
        }
    }
    /** Open sharing for the exact note selected by FieldScreen/NoteEditor.
     * Validation and public-block read happen in one SQLite transaction.
     */
    void openNoteShareForNote(long activityId,String noteId,android.view.View anchor){
        Ledger.positive(activityId);Ledger.identifier(noteId);
        if(sharing||pendingShare!=null||!screen.workAvailable())return;
        if(anchor!=null)loadShareChoice(activityId,null,noteId,anchor);
    }

    /** Field-note entry point: the field/activity/note join, archive check and
     * public-block snapshot are one transaction; no second async lookup exists.
     */
    void openFieldNoteShareForNote(long activityId,String fieldId,String noteId,android.view.View anchor){
        Ledger.positive(activityId);Ledger.identifier(fieldId);Ledger.identifier(noteId);
        if(sharing||pendingShare!=null||!screen.workAvailable())return;
        if(anchor!=null)loadShareChoice(activityId,fieldId,noteId,anchor);
    }

    /** Explicit note/block selection; no ledger, backup or origin assets are selected. */
    void openNoteShare(){
        if(sharing||pendingShare!=null||!screen.workAvailable())return;
        sharing=true;
        final Object request=new Object();shareRequest=request;
        screen.work(()->{
            java.util.List<String[]> notes=new java.util.ArrayList<>();
            try(android.database.Cursor c=screen.db.getReadableDatabase().rawQuery(
                "SELECT n.id,n.title,a.title FROM notes n JOIN activities a ON a.id=n.activity_id ORDER BY n.rowid",null)){
                while(c.moveToNext()){
                    if(notes.size()==1000)throw new IOException("Too many notes");
                    notes.add(new String[]{c.getString(0),c.getString(1),c.getString(2)});
                }
            }
            return notes;
        },notes->{
            if(shareRequest!=request)return;
            shareRequest=null;sharing=false;
            if(notes.isEmpty()){screen.message("没有可导出的笔记",false);return;}
            String[] labels=new String[notes.size()];
            for(int i=0;i<labels.length;i++)labels[i]=(i+1)+". "+shortLabel(notes.get(i)[2])+" / "+shortLabel(notes.get(i)[1]);
            android.app.AlertDialog d=new android.app.AlertDialog.Builder(this).setTitle("导出哪篇笔记？")
                .setItems(labels,(dialog,which)->loadShareChoice(0,null,notes.get(which)[0],null))
                .setNeutralButton("批量选择",(dialog,which)->selectShareNotes(notes,labels))
                .setNegativeButton("取消",null).create();
            showShareDialog(d);
        },()->{
            if(shareRequest!=request)return;
            shareRequest=null;sharing=false;
            screen.message("无法读取笔记列表；超过1000篇时请先缩小数据范围",true);
        },ignored->{
            if(shareRequest==request){shareRequest=null;sharing=false;}
        });
    }
    private static String shortLabel(String value){return value.length()>80?value.substring(0,80)+"…":value;}
    private void showShareDialog(android.app.AlertDialog d){
        shareDialogs.add(d);d.setOnDismissListener(unused->shareDialogs.remove(d));d.show();
    }
    private void selectShareNotes(java.util.List<String[]> notes,String[] labels){
        boolean[] checked=new boolean[notes.size()];
        android.app.AlertDialog d=new android.app.AlertDialog.Builder(this).setTitle("勾选笔记（下一步逐项选择内容）")
            .setMultiChoiceItems(labels,checked,(dialog,which,value)->checked[which]=value)
            .setNegativeButton("取消",null).setPositiveButton("选择内容",null).create();
        d.setOnShowListener(unused->d.getButton(android.app.AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
            java.util.List<String> selected=new java.util.ArrayList<>();
            for(int i=0;i<checked.length;i++)if(checked[i])selected.add(notes.get(i)[0]);
            if(selected.isEmpty()){screen.message("请至少勾选一篇笔记；不会默认导出全部",true);return;}
            d.dismiss();loadBatchShareChoice(selected);
        }));
        showShareDialog(d);
    }
    private void loadBatchShareChoice(java.util.List<String> notes){
        final java.util.List<String> requested=new java.util.ArrayList<>(notes);
        screen.work(()->{
            if(requested.isEmpty()||requested.size()>1000||new java.util.HashSet<>(requested).size()!=requested.size())
                throw new IOException("Explicit unique note selection required");
            synchronized(screen.db){
                android.database.sqlite.SQLiteDatabase sql=screen.db.getWritableDatabase();sql.beginTransaction();
                try{
                    ShareChoice choice=new ShareChoice();choice.batch=new java.util.ArrayList<>();choice.state=screen.db.exportState();
                    for(String note:requested){
                        try(android.database.Cursor c=sql.rawQuery(
                            "SELECT n.title,a.title FROM notes n JOIN activities a ON a.id=n.activity_id WHERE n.id=?",new String[]{note})){
                            if(!c.moveToFirst())throw new IOException("Selected note disappeared");
                            choice.noteLabels.put(note,shortLabel(c.getString(1))+" / "+shortLabel(c.getString(0)));
                        }
                        for(NoteDocument.Block b:screen.db.noteBlocks(note)){
                            if(b.privateContent)continue; // Filter before any media access, across every selected note.
                            if(choice.batch.size()==1000)throw new IOException("Too many selected blocks");
                            choice.batch.add(new NoteDocument.ShareBlock(note,b));
                        }
                    }
                    sql.setTransactionSuccessful();return choice;
                }finally{sql.endTransaction();}
            }
        },this::selectShareBlocks,()->screen.message("无法读取所选笔记：内容可能已变化或超过1000项；请减少范围后重选",true));
    }
    private boolean shareSurfaceCurrent(android.view.View anchor){
        return !isFinishing()&&!isDestroyed()&&(anchor==null||anchor.isAttachedToWindow()&&anchor.isShown());
    }
    private boolean finishShareRead(Object request){
        if(shareRequest!=request)return false;
        shareRequest=null;sharing=false;return true;
    }
    private void loadShareChoice(long activityId,String fieldId,String note,android.view.View anchor){
        if(sharing||pendingShare!=null||!screen.workAvailable()||!shareSurfaceCurrent(anchor))return;
        final Object request=new Object();shareRequest=request;sharing=true;
        screen.work(()->{
            synchronized(screen.db){
                android.database.sqlite.SQLiteDatabase sql=screen.db.getWritableDatabase();sql.beginTransaction();
                try{
                    FieldNoteShareSelection.Result selected=FieldNoteShareSelection.read(sql,activityId,fieldId,note);
                    ShareChoice choice=new ShareChoice();choice.note=selected.noteId;
                    choice.state=screen.db.exportState();
                    choice.blocks.addAll(selected.publicBlocks);
                    sql.setTransactionSuccessful();return choice;
                }finally{sql.endTransaction();}
            }
        },choice->{if(finishShareRead(request)&&shareSurfaceCurrent(anchor))selectShareBlocks(choice);},()->{
            if(finishShareRead(request)&&shareSurfaceCurrent(anchor))screen.message("笔记已变更或字段关联已失效，请重新选择",true);
        },ignored->finishShareRead(request));
    }
    private void selectShareBlocks(ShareChoice choice){
        java.util.List<NoteDocument.ShareBlock> candidates=choice.candidates();
        if(candidates.isEmpty()){screen.message(choice.batch==null?"这篇笔记没有非私有内容可导出":"所选笔记没有非私有内容可导出",false);return;}
        String[] labels=new String[candidates.size()];boolean[] checked=new boolean[labels.length];
        final int[] format={0};
        for(int i=0;i<labels.length;i++){
            NoteDocument.ShareBlock entry=candidates.get(i);NoteDocument.Block b=entry.block;
            String owner=choice.batch==null?"":"["+choice.noteLabels.get(entry.noteId)+"] ";
            labels[i]=(i+1)+". "+owner+(b.kind==NoteDocument.Kind.TEXT?"文字："+shortLabel(b.text):"图片："+shortLabel(b.caption));
        }
        android.app.AlertDialog d=new android.app.AlertDialog.Builder(this).setTitle("勾选内容（私有项已排除）")
            .setMultiChoiceItems(labels,checked,(dialog,which,value)->checked[which]=value)
            .setNeutralButton("格式：Markdown",null)
            .setNegativeButton("取消",null).setPositiveButton("生成预览",null).create();
        d.setOnShowListener(unused->{
          d.getButton(android.app.AlertDialog.BUTTON_NEUTRAL).setOnClickListener(v->{
            android.app.AlertDialog picker=new android.app.AlertDialog.Builder(this).setTitle("选择导出格式")
                .setItems(SHARE_FORMATS,(dialog,which)->{
                    format[0]=which;
                    d.getButton(android.app.AlertDialog.BUTTON_NEUTRAL).setText("格式："+SHARE_FORMATS[which]);
                }).setNegativeButton("取消",null).create();
            showShareDialog(picker);
          });
          d.getButton(android.app.AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
            java.util.Set<String> selected=new java.util.LinkedHashSet<>();
            for(int i=0;i<checked.length;i++)if(checked[i])selected.add(choice.selectionKey(candidates.get(i)));
            if(selected.isEmpty()){screen.message("请至少勾选一项；空选不会导出全部内容",true);return;}
            final int chosen=format[0];
            d.dismiss();screen.work(()->prepareShare(choice,selected,chosen),prepared->previewShare(prepared,chosen),
                ()->screen.message("导出预览失败：内容可能已变化，或图片超出处理限制；请重新选择",true));
          });
        });
        showShareDialog(d);
    }
    private byte[][] prepareShare(ShareChoice choice,java.util.Set<String> selected)throws IOException{
        return prepareShare(choice,selected,0);
    }
    private byte[][] prepareShare(ShareChoice choice,java.util.Set<String> selected,int format)throws IOException{
        if(format<0||format>=SHARE_FORMATS.length)throw new IOException("Unknown share format");
        synchronized(screen.db){
            android.database.sqlite.SQLiteDatabase sql=screen.db.getWritableDatabase();sql.beginTransaction();
            try{
                if(!java.util.Arrays.equals(choice.state,screen.db.exportState()))throw new IOException("Selection changed");
                MediaRepository media=new MediaRepository(getFilesDir().toPath().resolve("media"),64L*1024*1024);
                java.util.List<ShareExporter.MarkdownItem> items=new java.util.ArrayList<>();
                java.util.List<PagedNoteRenderer.Block> pages=new java.util.ArrayList<>();
                java.util.Set<String> keys=new java.util.LinkedHashSet<>();long bytes=0;
                for(NoteDocument.ShareBlock entry:NoteDocument.shareAcrossNotes(choice.candidates(),choice.qualified(selected))){
                    NoteDocument.Block b=entry.block;
                    byte[] image=null;
                    if(b.kind==NoteDocument.Kind.IMAGE){
                        long size;
                        try(android.database.Cursor c=sql.rawQuery("SELECT bytes,mime FROM media WHERE id=?",new String[]{b.assetId})){
                            if(!c.moveToFirst()||!("image/png".equals(c.getString(1))||"image/jpeg".equals(c.getString(1))))throw new IOException("Missing image");
                            size=c.getLong(0);
                        }
                        if(size<=0||size>8388608||size>16777216-bytes)throw new IOException("Selected image byte budget");
                        bytes+=size;media.verify(b.assetId);
                        Path path=media.path(b.assetId);if(Files.size(path)!=size)throw new IOException("Image size changed");
                        image=new byte[(int)size];
                        try(java.io.DataInputStream in=new java.io.DataInputStream(Files.newInputStream(path,java.nio.file.LinkOption.NOFOLLOW_LINKS))){
                            in.readFully(image);if(in.read()!=-1)throw new IOException("Image grew");
                        }
                        if(!b.assetId.equals(MediaRepository.digest(image)))throw new IOException("Image changed");
                    }
                    if(format==0)items.add(new ShareExporter.MarkdownItem(entry.noteId,b.id,b.kind==NoteDocument.Kind.TEXT?b.text:null,image,b.caption,false));
                    else pages.add(new PagedNoteRenderer.Block(entry.noteId,b.id,b.kind==NoteDocument.Kind.TEXT?b.text:null,image,b.caption,false));
                    keys.add(entry.key());
                }
                if(keys.size()!=selected.size())throw new IOException("Unknown selection");
                byte[] zip=format==0?ShareExporter.markdownZip(items,keys):
                    PagedNoteRenderer.render(pages,keys,format==1?PagedNoteRenderer.Format.PDF:PagedNoteRenderer.Format.PNG_ZIP).bytes();
                sql.setTransactionSuccessful();return new byte[][]{choice.state,zip};
            }finally{sql.endTransaction();}
        }
    }
    /** Preview the actual ZIP text and newly encoded PNGs, never source/origin files. */
    private void previewShare(byte[][] prepared){
        previewShare(prepared,0);
    }
    /** Only our bounded generated PDF is accepted here, not an external PDF viewer.
     * Android 8's PdfRenderer may retain a native error after malformed input.
     * Reject wrong containers and structural damage before touching that renderer.
     * This is not a general sanitizer or proof that every PDFium failure is isolated.
     */
    private static void validatePdfPreview(byte[] payload)throws IOException{
        if(payload.length<8||payload[0]!='%'||payload[1]!='P'||payload[2]!='D'||
                payload[3]!='F'||payload[4]!='-')throw new IOException("Invalid PDF signature");
        try(com.tom_roush.pdfbox.io.RandomAccessBuffer input=new com.tom_roush.pdfbox.io.RandomAccessBuffer(payload)){
            com.tom_roush.pdfbox.pdfparser.PDFParser parser=new com.tom_roush.pdfbox.pdfparser.PDFParser(input);
            parser.setLenient(false);
            parser.parse();
            try(com.tom_roush.pdfbox.pdmodel.PDDocument parsed=parser.getPDDocument()){
                int pages=parsed.getNumberOfPages();
                if(parsed.isEncrypted()||pages<1||pages>PagedNoteRenderer.MAX_PAGES)
                    throw new IOException("Invalid preview PDF structure");
            }
        }
    }
    /** Decode the final export bytes, not a second render of the selected source.
     * All physical pages are shown as bounded thumbnails. No original asset access.
     * PDF requires a seekable descriptor; unlink its private cache file before decoding.
     */
    private static java.util.List<android.graphics.Bitmap> decodePagedPreview(
            android.content.Context context,byte[] payload,int format)throws IOException{
        if(payload==null||payload.length==0||payload.length>16777216||(format!=1&&format!=2))
            throw new IOException("Invalid paged preview");
        java.util.List<android.graphics.Bitmap> images=new java.util.ArrayList<>();
        boolean success=false;
        try{
            if(format==1){
                validatePdfPreview(payload);
                Path temp=Files.createTempFile(context.getCacheDir().toPath(),"share-preview-",".pdf");
                try{
                    Files.write(temp,payload);
                    try(android.os.ParcelFileDescriptor fd=android.os.ParcelFileDescriptor.open(
                            temp.toFile(),android.os.ParcelFileDescriptor.MODE_READ_ONLY)){
                        Files.delete(temp);
                        try(android.graphics.pdf.PdfRenderer renderer=new android.graphics.pdf.PdfRenderer(fd)){
                            int count=renderer.getPageCount();
                            if(count<1||count>PagedNoteRenderer.MAX_PAGES)throw new IOException("Preview page budget");
                            for(int i=0;i<count;i++){
                                try(android.graphics.pdf.PdfRenderer.Page page=renderer.openPage(i)){
                                    if(page.getWidth()!=PagedNoteRenderer.WIDTH||page.getHeight()!=PagedNoteRenderer.HEIGHT)
                                        throw new IOException("Unexpected PDF page");
                                    android.graphics.Bitmap bitmap=android.graphics.Bitmap.createBitmap(181,256,android.graphics.Bitmap.Config.ARGB_8888);
                                    images.add(bitmap);bitmap.eraseColor(android.graphics.Color.WHITE);
                                    page.render(bitmap,null,null,android.graphics.pdf.PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY);
                                }
                            }
                        }
                    }
                }finally{Files.deleteIfExists(temp);}
            }else{
                try(java.util.zip.ZipInputStream zip=new java.util.zip.ZipInputStream(new java.io.ByteArrayInputStream(payload))){
                    java.util.zip.ZipEntry entry;long expanded=0;
                    while((entry=zip.getNextEntry())!=null){
                        String expected=String.format(java.util.Locale.ROOT,"pages/page-%03d.png",images.size()+1);
                        if(images.size()>=PagedNoteRenderer.MAX_PAGES||entry.isDirectory()||!expected.equals(entry.getName()))
                            throw new IOException("Unexpected PNG page order");
                        java.io.ByteArrayOutputStream out=new java.io.ByteArrayOutputStream();byte[] chunk=new byte[16384];int n;
                        while((n=zip.read(chunk))!=-1){
                            if(n==0||n>16777216-expanded)throw new IOException("Preview expanded budget");
                            expanded+=n;out.write(chunk,0,n);
                        }
                        byte[] data=out.toByteArray();
                        android.graphics.BitmapFactory.Options options=new android.graphics.BitmapFactory.Options();
                        options.inJustDecodeBounds=true;android.graphics.BitmapFactory.decodeByteArray(data,0,data.length,options);
                        if(options.outWidth!=PagedNoteRenderer.WIDTH||options.outHeight!=PagedNoteRenderer.HEIGHT)
                            throw new IOException("Unexpected PNG page");
                        options.inJustDecodeBounds=false;options.inSampleSize=4;
                        android.graphics.Bitmap bitmap=android.graphics.BitmapFactory.decodeByteArray(data,0,data.length,options);
                        if(bitmap==null)throw new IOException("Invalid PNG page");
                        images.add(bitmap);
                    }
                }
                if(images.isEmpty())throw new IOException("Empty PNG preview");
            }
            success=true;return images;
        }finally{if(!success)for(android.graphics.Bitmap bitmap:images)bitmap.recycle();}
    }
    private void previewShare(byte[][] prepared,int format){
        if(format<0||format>=SHARE_FORMATS.length){screen.message("未知导出格式，未导出",true);return;}
        ShareTicket ticket=new ShareTicket(prepared[0],prepared[1]);
        android.widget.LinearLayout body=screen.column();
        final java.util.List<android.graphics.Bitmap> images=new java.util.ArrayList<>();
        try{
          if(format!=0){
            images.addAll(decodePagedPreview(this,prepared[1],format));
            for(int i=0;i<images.size();i++){
                body.addView(screen.text("第 "+(i+1)+" / "+images.size()+" 页",14,TodayScreen.MUTED));
                android.widget.ImageView view=new android.widget.ImageView(this);view.setImageBitmap(images.get(i));
                view.setAdjustViewBounds(true);view.setContentDescription("导出第"+(i+1)+"页");body.addView(view);
            }
          }else try(java.util.zip.ZipInputStream zip=new java.util.zip.ZipInputStream(new java.io.ByteArrayInputStream(prepared[1]))){
            java.util.zip.ZipEntry entry;long expanded=0,pixels=0;
            while((entry=zip.getNextEntry())!=null){
                java.io.ByteArrayOutputStream buffer=new java.io.ByteArrayOutputStream();byte[] chunk=new byte[16384];int n;
                while((n=zip.read(chunk))!=-1){if(n==0||n>16777216-expanded)throw new IOException("Preview budget");expanded+=n;buffer.write(chunk,0,n);}
                byte[] data=buffer.toByteArray();
                if("notes.md".equals(entry.getName()))body.addView(screen.text(new String(data,java.nio.charset.StandardCharsets.UTF_8),16,TodayScreen.INK));
                else{
                    android.graphics.BitmapFactory.Options o=new android.graphics.BitmapFactory.Options();o.inJustDecodeBounds=true;
                    android.graphics.BitmapFactory.decodeByteArray(data,0,data.length,o);o.inJustDecodeBounds=false;o.inSampleSize=1;
                    if(o.outWidth<=0||o.outHeight<=0)throw new IOException("Invalid preview");
                    while(o.outWidth/o.inSampleSize>256||o.outHeight/o.inSampleSize>256)o.inSampleSize*=2;
                    android.graphics.Bitmap image=android.graphics.BitmapFactory.decodeByteArray(data,0,data.length,o);
                    if(image==null)throw new IOException("Invalid PNG preview");
                    images.add(image);pixels+=(long)image.getWidth()*image.getHeight();
                    if(pixels>4194304)throw new IOException("Preview image budget");
                    body.addView(screen.text(entry.getName(),14,TodayScreen.MUTED));
                    android.widget.ImageView view=new android.widget.ImageView(this);view.setImageBitmap(image);view.setAdjustViewBounds(true);body.addView(view);
                }
            }
          }
        }catch(Exception e){ticket.close();for(android.graphics.Bitmap b:images)b.recycle();screen.message("预览无法完整显示，未导出；请减少选项",true);return;}
        body.addView(screen.text(format==0?"以上是实际包内Markdown源码和图片缩略图。仅导出所选非私有内容；图片重新编码不等于自动脱敏。完整备份、账目和原图文件不在包内。":
            "以上是实际导出文件的全部分页缩略图，不是重新生成的示意图。仅含所选非私有内容；请核对遮挡效果。完整备份、账目和原图文件不在其中。",14,TodayScreen.MUTED));
        android.widget.CheckBox consent=new android.widget.CheckBox(this);consent.setText(format==0?"我已核对内容与图片，接下来由我选择保存或发送":"我已核对预览，接下来由我选择保存或发送");body.addView(consent);
        final int pages=images.size();
        final boolean[] sending={false};
        body.addView(screen.text("发送会打开系统分享面板。附件以临时只读方式提供，接收方可保留副本。",14,TodayScreen.MUTED));
        android.widget.Button send=new android.widget.Button(this);send.setText(format==0?"发送 Markdown 图片包":format==1?"发送 PDF":"按页发送图片");body.addView(send);
        android.widget.ScrollView scroll=new android.widget.ScrollView(this);scroll.addView(body);
        android.app.AlertDialog d=new android.app.AlertDialog.Builder(this).setTitle(SHARE_FORMATS[format]+"预览").setView(scroll)
            .setNegativeButton("取消",null).setPositiveButton("选择保存位置",null).create();
        shareDialogs.add(d);
        send.setOnClickListener(view->{
            if(!consent.isChecked()){screen.message("请先核对并勾选确认",true);return;}
            if(sending[0]||pendingShare!=null)return;
            sending[0]=true;long epoch; synchronized(sendOwner){epoch=sendEpoch;}
            d.dismiss();
            screen.work(()->{
                FinalShareAttachments.Batch batch=null;boolean launched=false;
                try{
                    synchronized(screen.db){
                        android.database.sqlite.SQLiteDatabase sql=screen.db.getWritableDatabase();sql.beginTransaction();
                        try{
                            byte[] bytes=ticket.take(screen.db.exportState());
                            Path root=PagedShareProvider.outbox(this);PagedShareProvider.prune(root);
                            batch=FinalShareAttachments.stage(root,format,pages,bytes,FinalShareAttachments.digest(prepared[1]));
                            Intent chooser=PagedShareIntent.chooser(getPackageName(),batch.mime,PagedShareProvider.makeReady(this,batch));
                            synchronized(sendOwner){
                                if(epoch!=sendEpoch||isFinishing()||isDestroyed())throw new IOException("Share owner expired");
                                startActivity(chooser);launched=true;batch.handoff();
                            }
                            sql.setTransactionSuccessful();
                        }finally{sql.endTransaction();}
                    }
                    return true;
                }finally{ticket.close();if(!launched&&batch!=null)batch.close();}
            },ignored->screen.message("已打开系统分享面板，是否发送由你决定",false),
                ()->screen.message("未能完成分享，请重新核对预览后再试",true));
        });
        d.setOnDismissListener(unused->{shareDialogs.remove(d);if(!sending[0]&&pendingShare!=ticket)ticket.close();for(android.graphics.Bitmap b:images)b.recycle();});
        d.setOnShowListener(unused->d.getButton(android.app.AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
            if(!consent.isChecked()){screen.message("请先核对并勾选确认",true);return;}
            if(pendingShare!=null)return;
            pendingShare=ticket;
            pendingShareFormat=format;
            Intent intent=new Intent(Intent.ACTION_CREATE_DOCUMENT).setType(format==1?"application/pdf":"application/zip").addCategory(Intent.CATEGORY_OPENABLE);
            intent.putExtra(Intent.EXTRA_TITLE,format==1?"PocketTodo-notes.pdf":format==2?"PocketTodo-pages.zip":"PocketTodo-notes.zip");
            try{startActivityForResult(intent,EXPORT_NOTES);d.dismiss();}
            catch(android.content.ActivityNotFoundException e){pendingShare=null;ticket.close();d.dismiss();screen.message("系统保存入口不可用，未导出",true);}
        }));d.show();
    }
    private void finishShare(int result,Intent data){
        final ShareTicket ticket=pendingShare;pendingShare=null;
        final int format=pendingShareFormat;pendingShareFormat=0;
        if(ticket==null){screen.message("页面已重建，请重新选择导出内容",true);return;}
        if(result!=RESULT_OK||data==null||data.getData()==null){ticket.close();screen.message("已取消导出，本机笔记未改变",false);return;}
        final Uri uri=data.getData();
        screen.work(()->{
            try{
                synchronized(screen.db){
                    android.database.sqlite.SQLiteDatabase sql=screen.db.getWritableDatabase();sql.beginTransaction();
                    try{
                        byte[] bytes=ticket.take(screen.db.exportState());
                        if(isDestroyed()||!"content".equals(uri.getScheme()))throw new IOException("Export owner/destination invalid");
                        // Hold the read snapshot's write lock through publication: another
                        // connection cannot alter privacy between validation and output.
                        VerifiedShareWrite.write(bytes,()->openDestination(uri),
                            ()->getContentResolver().openInputStream(uri));
                        sql.setTransactionSuccessful();
                    }finally{sql.endTransaction();}
                }
                return true;
            }finally{ticket.close();}
        },ignored->screen.message(SHARE_FORMATS[format]+"已保存，逐字节回读一致",false),
            ()->screen.message("导出未完成：预览过期或保存失败；本机笔记未改。目标可能留有空文件或部分文件，请检查",true));
    }
    /** Deliberately not restored across Activity recreation: never attach to a new owner.
     * The user selects again after recreation; no persistent URI grant or storage permission.
     */
    void chooseNoteImage(java.util.function.Consumer<Uri> callback){
        if(pendingImage!=null)return;
        pendingImage=callback;
        Intent intent=new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("image/*").addCategory(Intent.CATEGORY_OPENABLE);
        intent.putExtra(Intent.EXTRA_MIME_TYPES,new String[]{"image/png","image/jpeg"});
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        try{startActivityForResult(intent,PICK_NOTE_IMAGE);}
        catch(android.content.ActivityNotFoundException e){pendingImage=null;screen.message("系统文件选择器不可用，笔记未改变",true);}
    }
    /** SAF only supplies the URI. Copying to private storage freezes the user's choice;
     * replacing/deleting the original later cannot change the preview being reviewed.
     * This is not crash/lifecycle cleanup for an abandoned preview.
     */
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(isDestroyed()||isFinishing())return;
        if(screen==null){
            // Only a bounded notice identity survives startup, never data/URI/consent.
            if(request==EXPORT_NOTES||request==PICK_NOTE_IMAGE||request==EXPORT_BACKUP||request==IMPORT_BACKUP)
                startupRefusal=request;
            pendingImage=null;
            if(pendingShare!=null){pendingShare.close();pendingShare=null;}
            return;
        }
        if(request==EXPORT_NOTES){finishShare(result,data);return;}
        if(request==PICK_NOTE_IMAGE){
            java.util.function.Consumer<Uri> callback=pendingImage;pendingImage=null;
            if(callback==null){screen.message("页面已重建，请重新选择图片；笔记未改变",true);return;}
            callback.accept(result==RESULT_OK&&data!=null?data.getData():null);return;
        }
        if(request!=EXPORT_BACKUP&&request!=IMPORT_BACKUP)return;
        if(result!=RESULT_OK||data==null||data.getData()==null){screen.backupCancelled();return;}
        Uri uri=data.getData();
        try{
            if(request==EXPORT_BACKUP){
                final TodayScreen owner=screen;
                owner.runBackupExport(()->{writeVerifiedBackup(owner,uri);return true;});
            }else if(request==IMPORT_BACKUP){
                if(!"content".equals(uri.getScheme()))throw new IOException("无效的备份来源");
                screen.previewRestore(()->getContentResolver().openInputStream(uri));
            }
        }catch(Exception e){screen.backupFailed(e);}
    }
    /** Check the actual SAF file after closing its writer. Never buffer the entire backup,
     * delete an external destination, or confuse a provider acknowledgement with byte identity. */
    private void writeVerifiedBackup(TodayScreen owner,Uri uri)throws IOException{
        if(uri==null||!"content".equals(uri.getScheme()))throw new IOException("Invalid backup destination");
        Path dir=Files.createTempDirectory(getCacheDir().toPath(),"export-");
        Path staged=dir.resolve("backup.zip");
        try(java.io.Closeable cleanup=()->{try{Files.deleteIfExists(staged);}finally{Files.deleteIfExists(dir);}}){
            owner.exportBackup(staged);
            if(Files.size(staged)==0)throw new IOException("Empty staged backup");
            byte[] left=new byte[16384],right=new byte[16384];
            try(InputStream src=Files.newInputStream(staged);java.io.OutputStream out=openDestination(uri)){
                int n;while((n=src.read(left))!=-1){if(n<=0)throw new IOException("Backup copy stalled");out.write(left,0,n);}
            }
            try(InputStream src=Files.newInputStream(staged);InputStream got=getContentResolver().openInputStream(uri)){
                if(got==null)throw new IOException("Backup readback unavailable");
                int n;while((n=src.read(left))!=-1){
                    if(n<=0)throw new IOException("Staged backup stalled");
                    for(int at=0;at<n;){
                        int count=got.read(right,0,n-at);
                        if(count<=0||count>n-at)throw new IOException("Backup readback truncated or stalled");
                        for(int i=0;i<count;i++)if(left[at+i]!=right[i])throw new IOException("Backup readback differs");
                        at+=count;
                    }
                }
                if(got.read()!=-1)throw new IOException("Backup destination has trailing bytes");
            }
        }
    }
    private java.io.OutputStream openDestination(Uri uri)throws IOException{
        java.io.OutputStream out=getContentResolver().openOutputStream(uri,"wt");
        if(out==null)throw new IOException("无法写入所选位置");return out;
    }
}
