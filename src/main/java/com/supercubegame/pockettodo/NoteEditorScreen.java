package com.supercubegame.pockettodo;

import android.app.AlertDialog;
import android.database.Cursor;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.RectF;
import android.view.MotionEvent;
import android.view.Gravity;
import android.view.View;
import android.widget.*;
import java.io.IOException;
import java.io.ByteArrayOutputStream;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;

/** Native activity note editor: stable note selection and ordered text/image blocks.
 * SAF-selected PNG/JPEG originals are private immutable copies, with bounded previews.
 * Confirmed primary JPEG orientation is used across previews and exports; crop and opaque redaction
 * run through the guarded derivative backend behind real touch selection.
 * Writes go through validated AppDatabase APIs; UI read queries never mutate raw SQL.
 */
public final class NoteEditorScreen {
    /** Local derivative session. Caller runs prepare/confirm off the UI thread and
     * closes on abandonment. Lock order: Editor then AppDatabase, never reversed.
     * Separate from the pure codec so its compiled mutation controls stay isolated.
     */
    public static final class Editor implements AutoCloseable {
        private static final int MAX_BYTES=8*1024*1024;
        private final AppDatabase app;
        private final MediaRepository media;
        private final android.database.sqlite.SQLiteDatabase connection;
        private final java.util.Set<Preview> previews=new java.util.HashSet<>();
        private boolean closed;
        public Editor(AppDatabase app,MediaRepository media){
            if(app==null||media==null)throw new IllegalArgumentException("Missing editor storage");
            this.app=app;this.media=media;
            synchronized(app){
                connection=app.getWritableDatabase();
                if(connection.getVersion()!=3&&connection.getVersion()!=4)throw new IllegalArgumentException("Editor requires an origin-aware database");
            }
        }
        private void active(){
            if(closed||!connection.isOpen()||app.getWritableDatabase()!=connection)
                throw new IllegalStateException("Editor no longer active");
        }
        private void noOuter(){
            if(connection.inTransaction())throw new IllegalStateException("Editor refuses outer transaction");
        }
        private NoteDocument.ImageEdit target(String note,String block){
            Ledger.identifier(note);Ledger.identifier(block);
            try(Cursor c=connection.rawQuery("SELECT kind,asset_id,caption,private,original_asset_id FROM blocks WHERE note_id=? AND id=?",new String[]{note,block})){
                if(!c.moveToFirst()||!"IMAGE".equals(c.getString(0)))throw new IllegalArgumentException("Image target not found");
                return new NoteDocument.ImageEdit(note,NoteDocument.Block.image(block,c.getString(1),c.getString(2),c.getInt(3)!=0),c.isNull(4)?null:c.getString(4));
            }
        }
        private long registeredSize(String id){
            try(Cursor c=connection.rawQuery("SELECT bytes FROM media WHERE id=?",new String[]{id})){
                if(!c.moveToFirst()||c.getLong(0)<=0||c.getLong(0)>MAX_BYTES)throw new IllegalArgumentException("Image registry size invalid");
                return c.getLong(0);
            }
        }
        private byte[] actual(String id,long expected)throws IOException{
            media.verify(id);Path path=media.path(id);
            if(java.nio.file.Files.size(path)!=expected)throw new IOException("Image registered size differs");
            byte[] bytes=new byte[(int)expected];
            try(java.io.DataInputStream in=new java.io.DataInputStream(java.nio.file.Files.newInputStream(path,java.nio.file.StandardOpenOption.READ,java.nio.file.LinkOption.NOFOLLOW_LINKS))){
                in.readFully(bytes);
                if(in.read()!=-1)throw new IOException("Image grew while reading");
            }
            if(!id.equals(MediaRepository.digest(bytes)))throw new IOException("Image digest differs");
            return bytes;
        }
        private void unchanged(Preview plan){
            active();
            if(!java.util.Arrays.equals(plan.before,app.exportState()))throw new IllegalStateException("Database changed; review image again");
        }
        public synchronized Preview prepare(String note,String block,int left,int top,int right,int bottom,int[][] masks)throws IOException{
            return prepareChecked(note,block,null,left,top,right,bottom,masks);
        }
        synchronized Preview prepareDisplayed(String note,NoteDocument.Block shown,int left,int top,int right,int bottom,int[][] masks)throws IOException{
            if(shown==null||shown.kind!=NoteDocument.Kind.IMAGE)throw new IllegalArgumentException("Displayed image required");
            return prepareChecked(note,shown.id,shown,left,top,right,bottom,masks);
        }
        private Preview prepareChecked(String note,String block,NoteDocument.Block shown,int left,int top,int right,int bottom,int[][] masks)throws IOException{
            synchronized(app){
                active();noOuter();
                byte[] before;NoteDocument.ImageEdit edit;long currentSize,originalSize;
                connection.beginTransaction();
                try{
                    before=app.exportState();edit=target(note,block);
                    if(shown!=null&&(!shown.assetId.equals(edit.revision().assetId)||!shown.caption.equals(edit.caption)||shown.privateContent!=edit.privateContent))throw new IllegalStateException("Database changed; review image again");
                    currentSize=registeredSize(edit.revision().assetId);originalSize=registeredSize(edit.revision().originalAssetId);
                    connection.setTransactionSuccessful();
                }finally{connection.endTransaction();}
                byte[] source=actual(edit.revision().assetId,currentSize);
                if(!edit.revision().assetId.equals(edit.revision().originalAssetId))actual(edit.revision().originalAssetId,originalSize);
                byte[] output=ShareExporter.visualPng(source,left,top,right,bottom,masks,1000000L);
                Preview plan=new Preview(this,before,edit,output,currentSize,originalSize);
                try{
                    connection.beginTransaction();
                    try{unchanged(plan);connection.setTransactionSuccessful();}finally{connection.endTransaction();}
                    previews.add(plan);return plan;
                }catch(RuntimeException failure){plan.clear();throw failure;}
            }
        }
        /** UI consent remains the caller's responsibility. Owner attempts consume
         * the token. Late rollback may leave an immutable orphan: never delete it,
         * because a concurrent writer might already reference the published bytes.
         */
        public synchronized void confirm(Preview plan)throws IOException{
            if(plan==null||plan.owner!=this)throw new IllegalArgumentException("Preview belongs to a different editor");
            synchronized(app){
                if(plan.terminal)throw new IllegalStateException("Preview no longer active");
                plan.terminal=true;
                try{
                    active();noOuter();
                    connection.beginTransaction();
                    try{unchanged(plan);connection.setTransactionSuccessful();}finally{connection.endTransaction();}
                    actual(plan.edit.revision().assetId,plan.currentSize);
                    if(!plan.edit.revision().assetId.equals(plan.edit.revision().originalAssetId))actual(plan.edit.revision().originalAssetId,plan.originalSize);
                    String id=MediaRepository.digest(plan.output);
                    if(!id.equals(media.copy(new java.io.ByteArrayInputStream(plan.output))))throw new IOException("Derivative publication differs");
                    actual(id,plan.output.length);
                    connection.beginTransaction();
                    try{
                        unchanged(plan);
                        try(Cursor c=connection.rawQuery("SELECT mime,bytes FROM media WHERE id=?",new String[]{id})){
                            if(c.moveToFirst()){
                                if(!"image/png".equals(c.getString(0))||c.getLong(1)!=plan.output.length)throw new IllegalStateException("Derivative registry conflict");
                            }else connection.execSQL("INSERT INTO media VALUES(?,?,?)",new Object[]{id,"image/png",plan.output.length});
                        }
                        connection.execSQL("UPDATE blocks SET asset_id=?,original_asset_id=? WHERE note_id=? AND id=?",
                            new Object[]{id,plan.edit.revision().originalAssetId,plan.edit.noteId,plan.edit.blockId});
                        long next;
                        try(Cursor c=connection.rawQuery("SELECT value FROM revision WHERE id=1",null)){
                            if(!c.moveToFirst())throw new IllegalStateException("Missing revision");
                            next=Math.incrementExact(c.getLong(0));
                        }
                        connection.execSQL("UPDATE revision SET value=? WHERE id=1",new Object[]{next});
                        NoteDocument.ImageEdit saved=target(plan.edit.noteId,plan.edit.blockId);
                        if(!saved.revision().assetId.equals(id)||!saved.revision().originalAssetId.equals(plan.edit.revision().originalAssetId)||
                            !saved.caption.equals(plan.edit.caption)||saved.privateContent!=plan.edit.privateContent)
                            throw new IllegalStateException("Derivative readback differs");
                        app.exportState(); // Full semantics and encoded-state budget before commit.
                        connection.setTransactionSuccessful();
                    }finally{connection.endTransaction();}
                }finally{plan.clear();previews.remove(plan);}
            }
        }
        @Override public synchronized void close(){
            closed=true;for(Preview plan:previews)plan.clear();previews.clear();
        }
    }
    /** Owned output only; closing drops the in-memory output and comparison bytes. */
    public static final class Preview implements AutoCloseable {
        private final Editor owner;
        private final NoteDocument.ImageEdit edit;
        private final long currentSize,originalSize;
        private byte[] before,output;
        private boolean terminal;
        private Preview(Editor owner,byte[] before,NoteDocument.ImageEdit edit,byte[] output,long currentSize,long originalSize){
            this.owner=owner;this.before=before;this.edit=edit;this.output=output;this.currentSize=currentSize;this.originalSize=originalSize;
        }
        public byte[] png(){
            synchronized(owner){synchronized(owner.app){
                if(terminal)throw new IllegalStateException("Preview no longer active");
                owner.active();return output.clone();
            }}
        }
        private void clear(){terminal=true;before=null;output=null;}
        @Override public void close(){synchronized(owner){clear();owner.previews.remove(this);}}
    }
    private final TodayScreen host;
    private final long activityId;
    private final String title;
    private final String fieldId;
    private final Runnable back;
    // Selection belongs to this screen instance; a fresh screen defaults to the first note.
    private String selectedNote,displayedNote,displayedTail;private int displayedPage,displayedCount;
    private static final class State {
        String noteId;NoteThumbnailLoad.Page page;
        final List<String> ids=new ArrayList<>(),titles=new ArrayList<>();
        final List<NoteDocument.Block> blocks=new ArrayList<>();
        MediaRepository media;
        final java.util.Map<String,android.graphics.Bitmap> previews=new java.util.HashMap<>();
    }
    NoteEditorScreen(TodayScreen host,long activityId,String title,Runnable back){this(host,activityId,title,null,back);}
    NoteEditorScreen(TodayScreen host,long activityId,String title,String fieldId,Runnable back){
        this.host=host;this.activityId=activityId;this.title=title;
        this.fieldId=fieldId==null?null:Ledger.identifier(fieldId);this.back=back;
    }
    /** Explicit stable-ID entry; missing or foreign notes never fall back to the first. */
    void load(String noteId){
        Ledger.identifier(noteId);
        selectedNote=noteId;
        load();
    }
    /** Select by owner and stable ID before any presentation work. This lookup never decodes media. */
    void load(){
        final String requested=selectedNote;
        host.work(()->{
            State s=new State();
            try(Cursor c=host.db.getReadableDatabase().rawQuery("SELECT id,title FROM notes WHERE activity_id=? ORDER BY rowid",new String[]{Long.toString(activityId)})){while(c.moveToNext()){s.ids.add(c.getString(0));s.titles.add(c.getString(1));}}
            if(requested!=null&&!s.ids.contains(requested))throw new IllegalStateException("所选笔记已不存在，请返回活动重新打开");
            if(!s.ids.isEmpty()){s.noteId=requested==null?s.ids.get(0):requested;s.blocks.addAll(host.db.noteBlocks(s.noteId));}
            return s;
        },this::render,null);
    }
    private void render(State s){
        boolean same=java.util.Objects.equals(displayedNote,s.noteId);int page=same?displayedPage:0;
        if(same&&displayedCount>0&&s.blocks.size()>displayedCount&&java.util.Objects.equals(displayedTail,s.blocks.get(displayedCount-1).id))page=Integer.MAX_VALUE;
        preparePage(s,page,false);
    }
    /** Turn pages on the loaded full-note snapshot. Mutations reload the complete note. Each page owns newly read display buffers. */
    private void preparePage(final State full,final int wanted,final boolean navigation){
        host.readForDisplay(()->{
            State s=new State();s.noteId=full.noteId;s.ids.addAll(full.ids);s.titles.addAll(full.titles);s.blocks.addAll(full.blocks);
            s.media=new MediaRepository(MainActivity.noteDisplayMedia(host.activity),64L*1024*1024);
            s.page=NoteThumbnailLoad.page(s.blocks,wanted);
            s.previews.putAll(NoteThumbnailLoad.read(s.page.blocks,id->displayBitmap(decodePreview(s.media.path(id)))));
            return s;
        },s->{drawPage(s);if(navigation)host.message("已切换预览页，笔记内容未修改。",false);});
    }
    private void drawPage(State s){
        selectedNote=displayedNote=s.noteId;displayedPage=s.page.index;displayedCount=s.blocks.size();displayedTail=displayedCount==0?null:s.blocks.get(displayedCount-1).id;
        LinearLayout body=host.content();
        LinearLayout header=new LinearLayout(host.activity);
        header.addView(host.button("返回活动",back),new LinearLayout.LayoutParams(0,host.dp(48),1));
        header.addView(host.button("新建笔记",this::createNote),new LinearLayout.LayoutParams(0,host.dp(48),1));
        Button choose=host.button("切换笔记",()->chooseNote(s));choose.setEnabled(!s.ids.isEmpty());header.addView(choose,new LinearLayout.LayoutParams(0,host.dp(48),1));
        body.addView(header);
        Button share=host.button("分享此笔记",()->{});share.setTag("note-share-current");share.setContentDescription("分享此笔记");share.setMinHeight(host.dp(48));
        share.setEnabled(s.noteId!=null);share.setOnClickListener(v->{
            if(s.noteId!=null&&s.noteId.equals(selectedNote)&&v.isAttachedToWindow()&&v.isEnabled()){
                if(fieldId==null)((MainActivity)host.activity).openNoteShareForNote(activityId,s.noteId,v);
                else ((MainActivity)host.activity).openFieldNoteShareForNote(activityId,fieldId,s.noteId,v);
            }
        });
        body.addView(share,new LinearLayout.LayoutParams(-1,-2));
        int index=s.ids.indexOf(s.noteId);
        TextView owner=host.text(index<0?title+" · 尚无笔记":s.titles.get(index)+" · "+(index+1)+" / "+s.ids.size(),15,TodayScreen.MUTED);owner.setContentDescription("note-current");owner.setMaxLines(2);owner.setPadding(0,host.dp(4),0,host.dp(10));body.addView(owner);
        TextView identity=host.text(s.noteId==null?"":s.noteId,12,TodayScreen.MUTED);identity.setContentDescription("note-selected-id");body.addView(identity);
        LinearLayout actions=new LinearLayout(host.activity);
        actions.addView(host.button("加入文字",()->editText(s,null)),new LinearLayout.LayoutParams(0,host.dp(48),1));
        actions.addView(host.button("加入图片",()->addImage(s)),new LinearLayout.LayoutParams(0,host.dp(48),1));body.addView(actions);
        if(s.noteId!=null){Button ink=host.button("绘写手记",()->openInk(s));ink.setContentDescription("note-ink-open");body.addView(ink);}
        if(s.page.count>1){LinearLayout pager=new LinearLayout(host.activity);
            Button prev=host.button("上一页",()->{}),next=host.button("下一页",()->{});prev.setContentDescription("note-block-page-prev");next.setContentDescription("note-block-page-next");
            TextView info=host.text("第 "+(s.page.index+1)+" / "+s.page.count+" 页，内容块 "+(s.page.first+1)+" 至 "+s.page.end+"（共 "+s.blocks.size()+"）",14,TodayScreen.MUTED);info.setContentDescription("note-block-page-info");
            pager.addView(prev,new LinearLayout.LayoutParams(-2,-2));pager.addView(info,new LinearLayout.LayoutParams(0,-2,1));pager.addView(next,new LinearLayout.LayoutParams(-2,-2));body.addView(pager);
            prev.setEnabled(s.page.index>0);next.setEnabled(s.page.index+1<s.page.count);prev.setOnClickListener(v->turnPage(s,prev,-1));next.setOnClickListener(v->turnPage(s,next,1));}
        ScrollView scroll=new ScrollView(host.activity);LinearLayout list=host.column();scroll.addView(list);body.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        if(s.blocks.isEmpty()){TextView empty=host.text("写点什么，或加一张图。",18,TodayScreen.MUTED);empty.setPadding(0,host.dp(24),0,0);list.addView(empty);}
        for(NoteDocument.Block b:s.page.blocks){
            if(b.kind==NoteDocument.Kind.TEXT){
                TextView text=host.text(b.text,17,TodayScreen.INK);text.setContentDescription("note-text-"+b.id);text.setPadding(host.dp(10),host.dp(10),host.dp(10),host.dp(10));text.setBackground(host.shape(TodayScreen.WHITE,10));list.addView(text);
                Button edit=host.button("修改文字",()->editText(s,b.id));edit.setContentDescription("note-edit-"+b.id);
                list.addView(edit,new LinearLayout.LayoutParams(-1,host.dp(48)));
            }else{
                LinearLayout row=host.column();row.setPadding(host.dp(10),host.dp(8),host.dp(10),host.dp(8));row.setBackground(host.shape(TodayScreen.WHITE,10));
                LinearLayout meta=new LinearLayout(host.activity);
                TextView privacy=host.text(b.privateContent?"私有图片":"非私有图片",14,TodayScreen.MUTED);privacy.setContentDescription("note-image-privacy-"+b.id);
                meta.addView(privacy,new LinearLayout.LayoutParams(0,-2,1));
                Button edit=host.button("说明 / 私有",()->editImage(s,b));edit.setContentDescription("note-image-edit-"+b.id);meta.addView(edit,new LinearLayout.LayoutParams(-2,host.dp(48)));
                Button derive=host.button("裁剪 / 遮挡",()->deriveImage(s,b));derive.setContentDescription("note-image-derive-"+b.id);meta.addView(derive,new LinearLayout.LayoutParams(-2,host.dp(48)));row.addView(meta);
                if(!b.caption.isEmpty())row.addView(host.text(b.caption,14,TodayScreen.MUTED));
                android.graphics.Bitmap image=s.previews.get(b.id);
                if(image!=null){
                    ImageView view=new ImageView(host.activity);
                    view.setImageBitmap(image);view.setAdjustViewBounds(true);view.setMaxHeight(host.dp(220));
                    view.setContentDescription("note-image-"+b.id);row.addView(view);
                }else{TextView broken=host.text("图片副本不可用或方向无法确认",15,TodayScreen.ERROR);broken.setContentDescription("note-image-"+b.id);row.addView(broken);}
                list.addView(row);
            }
        }
    }
    private void turnPage(State s,Button sender,int step){int dest=s.page.index+step;
        if(!sender.isEnabled()||!sender.isAttachedToWindow()||!java.util.Objects.equals(selectedNote,s.noteId)||displayedPage!=s.page.index||dest<0||dest>=s.page.count)return;
        preparePage(s,dest,true);
    }
    private void chooseNote(State s){
        String[] labels=new String[s.ids.size()];
        for(int i=0;i<labels.length;i++)labels[i]=(i+1)+". "+s.titles.get(i);
        new AlertDialog.Builder(host.activity).setTitle("选择笔记").setItems(labels,(dialog,which)->{
            displayedNote=null;displayedPage=displayedCount=0;displayedTail=null;load(s.ids.get(which));
        }).setNegativeButton("取消",null).show();
    }
    /** Creating an explicitly named empty note is intentional; cancel and blank never write.
     * IDs, not titles, drive selection, so duplicate titles never replace an existing note. */
    private void createNote(){
        LinearLayout body=host.column();body.setPadding(host.dp(20),host.dp(4),host.dp(20),host.dp(8));
        EditText field=host.field("笔记标题",false);body.addView(field,new LinearLayout.LayoutParams(-1,-2));
        TextView validation=host.text("创建后可加入文字和图片；同名笔记会分开保存。",14,TodayScreen.MUTED);body.addView(validation);
        AlertDialog dialog=new AlertDialog.Builder(host.activity).setTitle("新建笔记").setView(body).setNegativeButton("取消",null).setPositiveButton("创建",null).create();
        dialog.setOnShowListener(unused->dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
            String value=field.getText().toString().trim();
            if(value.isEmpty()){validation.setText("笔记标题不能为空");validation.setTextColor(TodayScreen.ERROR);return;}
            String id=UUID.randomUUID().toString();
            dialog.setCancelable(false);dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(false);dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(false);field.setEnabled(false);
            host.work(()->{host.db.createNote(id,activityId,value);return id;},created->{dialog.dismiss();load(created);},()->{
                dialog.setCancelable(true);dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(true);dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(true);field.setEnabled(true);validation.setText("未能创建，请重试");validation.setTextColor(TodayScreen.ERROR);
            });
        }));
        dialog.show();
    }
    private void editText(State s,String existingId){
        // An unnamed first note keeps the existing creation flow. Draft slots need
        // an already persisted note identity; never invent one merely to cancel.
        if(s.noteId==null){if(existingId!=null||!s.blocks.isEmpty())throw new IllegalStateException("首段编辑状态已变化");editFirstText();return;}
        host.work(()->new TextDraftSession(host.db,
            new NoteDraftStore(host.activity.getFilesDir().toPath().resolve("note-drafts")),
            activityId,s.noteId,existingId,s.blocks),session->{
                if(host.activity.isFinishing()||host.activity.isDestroyed()||!s.noteId.equals(selectedNote)){
                    session.close();return;
                }
                showTextDraft(session);
            },()->host.message("文字或草稿读取失败，请重新打开；未覆盖正文或草稿",true));
    }
    private void showTextDraft(TextDraftSession session){
        LinearLayout body=host.column();body.setPadding(host.dp(20),host.dp(4),host.dp(20),host.dp(8));
        EditText field=host.field("文字内容",true);
        // A short draft needn't reserve three double-height blank lines on a narrow phone. Long input still grows to the original six lines and scrolls.
        int widthDp=field.getResources().getConfiguration().screenWidthDp;
        if(widthDp>0&&widthDp<=360&&field.getResources().getConfiguration().fontScale>=2.0f)field.setMinLines(2);
        field.setText(session.initial);
        body.addView(field,new LinearLayout.LayoutParams(-1,-2));
        TextView hint=host.text("草稿仅在点击「存草稿」后保留在本机，不进入完整备份，卸载会丢失。取消不会自动保存或丢弃草稿。",14,TodayScreen.MUTED);
        hint.setContentDescription("note-draft-help");
        TextView validation=host.text("",14,TodayScreen.MUTED);
        validation.setContentDescription("note-draft-status");
        Button save=host.button("存草稿",()->{}),recover=host.button("恢复草稿",()->{}),discard=host.button("丢弃草稿",()->{});
        save.setContentDescription("note-draft-save");recover.setContentDescription("note-draft-recover");discard.setContentDescription("note-draft-discard");
        // Keep the shared 48dp minimum; let the actual text and font metrics set any taller height.
        for(Button b:new Button[]{save,recover,discard})body.addView(b,new LinearLayout.LayoutParams(-1,LinearLayout.LayoutParams.WRAP_CONTENT));
        body.addView(hint); // Keep all privacy/storage guidance, below the primary draft actions.
        // Feedback precedes the input, not the off-screen tail of the actions.
        body.addView(validation,0);
        ScrollView scroll=new ScrollView(host.activity);scroll.addView(body);
        final int editorTheme=host.draftEditorTheme();
        // Keep actual outer actions above the scrollable editor on compact modern windows.
        final int draftApi=android.os.Build.VERSION.SDK_INT;
        final int draftWidthDp=host.activity.getResources().getConfiguration().screenWidthDp;
        // API34+ uses the verified modern top actions. API26 is limited to the narrow compact window;
        // ordinary API26 and all other layouts retain the native AlertDialog buttons.
        final boolean compact=editorTheme!=0&&(draftApi>=34||(draftApi==26&&draftWidthDp>0&&draftWidthDp<=360));
        final Button outerCancel=compact?host.button("取消",()->{}):null;
        final Button outerSave=compact?host.button("保存",()->{}):null;
        if(compact){outerCancel.setTag("note-draft-cancel");outerSave.setTag("note-draft-commit");}
        final LinearLayout dialogRoot=compact?host.column():null;
        if(compact){
            LinearLayout top=new LinearLayout(host.activity);top.setOrientation(LinearLayout.HORIZONTAL);top.setGravity(Gravity.CENTER);
            top.setTag("note-draft-top-actions");
            top.addView(outerCancel,new LinearLayout.LayoutParams(0,LinearLayout.LayoutParams.WRAP_CONTENT,1));
            top.addView(outerSave,new LinearLayout.LayoutParams(0,LinearLayout.LayoutParams.WRAP_CONTENT,1));
            top.setMinimumHeight(host.dp(48));
            dialogRoot.addView(top,new LinearLayout.LayoutParams(-1,LinearLayout.LayoutParams.WRAP_CONTENT));
            dialogRoot.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        }
        AlertDialog.Builder builder=new AlertDialog.Builder(host.activity,editorTheme).setTitle(session.block==null?"加入文字":"修改文字");
        if(compact)builder.setView(dialogRoot);
        else builder.setView(scroll).setNegativeButton("取消",null).setPositiveButton("保存",null);
        AlertDialog dialog=builder.create();
        final boolean[] busy={false};
        Runnable update=()->{
            boolean present=session.record.text!=null;
            recover.setEnabled(!busy[0]&&present);discard.setEnabled(!busy[0]&&present);
            save.setEnabled(!busy[0]);field.setEnabled(!busy[0]);dialog.setCancelable(!busy[0]);
            Button actionSave=compact?outerSave:dialog.getButton(AlertDialog.BUTTON_POSITIVE);
            Button actionCancel=compact?outerCancel:dialog.getButton(AlertDialog.BUTTON_NEGATIVE);
            actionSave.setEnabled(!busy[0]);
            actionCancel.setEnabled(!busy[0]);
        };
        java.util.function.Consumer<Boolean> lock=value->{busy[0]=value;update.run();};
        Runnable failed=()->{
            lock.accept(false);validation.setTextColor(TodayScreen.ERROR);
            validation.setText("操作未完成：正文或草稿可能已变化，请保留输入并重新打开。");
        };
        dialog.setOnDismissListener(unused->session.close());
        dialog.setOnShowListener(unused->{
            final Button actionSave=compact?outerSave:dialog.getButton(AlertDialog.BUTTON_POSITIVE);
            final Button actionCancel=compact?outerCancel:dialog.getButton(AlertDialog.BUTTON_NEGATIVE);
            if(compact)actionCancel.setOnClickListener(v->{if(!dialog.isShowing()||busy[0]||!actionCancel.isEnabled())return;dialog.dismiss();});
            validation.setText(session.record.text==null?"暂无已保存草稿；正文不能为空。":"发现本机草稿，请明确恢复；当前仍显示正文。");
            update.run();
            save.setOnClickListener(v->{
                if(busy[0])return;
                String exact=field.getText().toString();lock.accept(true);
                host.work(()->{session.saveDraft(exact);return true;},ignored->{
                    lock.accept(false);validation.setTextColor(TodayScreen.MUTED);
                    validation.setText("草稿已保存，正文未修改。");
                },failed);
            });
            recover.setOnClickListener(v->{
                if(busy[0])return;
                // Replacing current input is explicit and cancelable.
                new AlertDialog.Builder(host.activity).setTitle("恢复草稿？")
                    .setMessage("会替换当前输入，尚未存草稿的输入将丢失；正文不变。")
                    .setNegativeButton("取消",null).setPositiveButton("恢复",(confirm,which)->{
                        if(!dialog.isShowing()||busy[0])return;lock.accept(true);
                        host.work(session::recover,exact->{
                            field.setText(exact);lock.accept(false);validation.setTextColor(TodayScreen.MUTED);
                            validation.setText("已恢复到输入框；点击保存才会修改正文。");
                        },failed);
                    }).show();
            });
            discard.setOnClickListener(v->{
                if(busy[0])return;
                new AlertDialog.Builder(host.activity).setTitle("丢弃本机草稿？")
                    .setMessage("仅丢弃这篇笔记当前文字位置的已保存草稿，不能撤销。正文和当前输入不变。")
                    .setNegativeButton("取消",null).setPositiveButton("丢弃",(confirm,which)->{
                        if(!dialog.isShowing()||busy[0])return;lock.accept(true);
                        host.work(()->{session.discard();return true;},ignored->{
                            lock.accept(false);validation.setTextColor(TodayScreen.MUTED);
                            validation.setText("草稿已丢弃，正文和当前输入未修改。");
                        },failed);
                    }).show();
            });
            actionSave.setOnClickListener(v->{
                if(!dialog.isShowing()||busy[0]||!actionSave.isEnabled())return;
                String value=field.getText().toString();
                if(value.trim().isEmpty()){validation.setText("内容不能为空");validation.setTextColor(TodayScreen.ERROR);return;}
                lock.accept(true);
                host.work(()->session.commit(value),clean->{
                    dialog.dismiss();load();
                    if(!clean)host.message("正文已保存，但草稿未能清理；请勿重复保存正文，重新打开核对草稿。",true);
                },failed);
            });
        });
        // The taller scrollable editor must resize above the IME, not leave its
        // save/cancel bar behind the keyboard. Keep typing and native touch enabled.
        dialog.getWindow().setSoftInputMode(android.view.WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
        dialog.show();
        if(editorTheme!=0)dialog.getWindow().setLayout(LinearLayout.LayoutParams.MATCH_PARENT,LinearLayout.LayoutParams.MATCH_PARENT);
        MainActivity.observeDraftFontDialog(dialog);
    }
    /** Own dialog, not the shared editor helper: that one intentionally accepts blank
     * multiline input for path clearing, while a note text block must never be blank. */
    private void editFirstText(){
        final String newNote=UUID.randomUUID().toString(),newBlock=UUID.randomUUID().toString();
        LinearLayout body=host.column();body.setPadding(host.dp(20),host.dp(4),host.dp(20),host.dp(8));
        EditText field=host.field("文字内容",true);field.setText("");body.addView(field,new LinearLayout.LayoutParams(-1,-2));
        TextView validation=host.text("文字不能为空，之后可随时修改。",14,TodayScreen.MUTED);body.addView(validation);
        AlertDialog dialog=new AlertDialog.Builder(host.activity).setTitle("加入文字").setView(body).setNegativeButton("取消",null).setPositiveButton("保存",null).create();
        dialog.setOnShowListener(unused->dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
            String value=field.getText().toString().trim();
            if(value.isEmpty()){validation.setText("内容不能为空");validation.setTextColor(TodayScreen.ERROR);return;}
            java.util.concurrent.atomic.AtomicBoolean stale=new java.util.concurrent.atomic.AtomicBoolean();
            dialog.setCancelable(false);dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(false);dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(false);field.setEnabled(false);
            host.work(()->{try{host.db.saveFirstText(activityId,title,newNote,NoteDocument.Block.text(newBlock,value,false));return true;}
                catch(AppDatabase.NoteEditChanged e){stale.set(true);throw e;}},ignored->{dialog.dismiss();load(newNote);},()->{
                dialog.setCancelable(true);dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(!stale.get());dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(true);field.setEnabled(true);validation.setText(stale.get()?"此活动已新增笔记，本次未保存。请复制输入，重新打开后核对。":"未能保存，输入仍在；没有新建空笔记。");validation.setTextColor(TodayScreen.ERROR);
            });
        }));
        dialog.show();
    }
    /** Metadata only: stable block/asset identity and original bytes remain untouched.
     * Private is a note-sharing filter, not encryption or omission from full backups. */
    private void editImage(State s,NoteDocument.Block existing){
        LinearLayout body=host.column();body.setPadding(host.dp(20),host.dp(4),host.dp(20),host.dp(8));
        body.addView(host.text("图片说明（可留空）",14,TodayScreen.MUTED));
        EditText field=host.field("图片说明",true);field.setContentDescription("image-caption");field.setHint("");field.setText(existing.caption);body.addView(field,new LinearLayout.LayoutParams(-1,-2));
        CheckBox privacy=new CheckBox(host.activity);privacy.setText("标记为私有图片");privacy.setContentDescription("image-private");privacy.setChecked(existing.privateContent);body.addView(privacy);
        TextView validation=host.text("标为私有后，这个图片块和说明不会随笔记分享。完整备份仍包含原图；私有标记不是加密。",14,TodayScreen.MUTED);validation.setContentDescription("image-privacy-help");body.addView(validation);
        AlertDialog dialog=new AlertDialog.Builder(host.activity).setTitle("图片说明与私有标记").setView(body).setNegativeButton("取消",null).setPositiveButton("保存",null).create();
        dialog.setOnShowListener(unused->dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
            String caption=field.getText().toString().trim();boolean privateContent=privacy.isChecked();
            dialog.setCancelable(false);dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(false);dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(false);field.setEnabled(false);privacy.setEnabled(false);
            java.util.concurrent.atomic.AtomicBoolean stale=new java.util.concurrent.atomic.AtomicBoolean();
            host.work(()->{try{return host.db.saveImageDetails(activityId,s.noteId,existing,caption,privateContent);}
                catch(AppDatabase.NoteEditChanged e){stale.set(true);throw e;}},ignored->{dialog.dismiss();load();},()->{
                dialog.setCancelable(true);dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(!stale.get());dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(true);field.setEnabled(true);privacy.setEnabled(!stale.get());validation.setText(stale.get()?"这张图片已变化，本次未保存。请复制说明，重新打开后核对。":"未能保存，说明仍在；原图未改动。");validation.setTextColor(TodayScreen.ERROR);
            });
        }));
        dialog.show();
    }
    /** One derivative dialog session; dismissal always closes the owned preview. */
    private static final class Session {
        Editor editor;
        Preview preview;
        void close(){
            if(preview!=null){preview.close();preview=null;}
            if(editor!=null){editor.close();editor=null;}
        }
    }
    /** Real touch selection on the actually decoded preview. View coordinates map
     * through fit-center into source pixels; reports expose the exact mapping. */
    static final class SelectionView extends View {
        private final android.graphics.Bitmap preview;
        private final int srcW,srcH;
        private final Paint frame=new Paint(),dim=new Paint(),mark=new Paint();
        private final ArrayList<Rect> masks=new ArrayList<>();
        private Rect crop;
        private float downX,downY,moveX,moveY;
        private boolean dragging,redact,locked;
        private TextView cropReport,maskReport;
        SelectionView(android.content.Context context,android.graphics.Bitmap preview,int srcW,int srcH){
            super(context);
            this.preview=preview;this.srcW=srcW;this.srcH=srcH;
            frame.setStyle(Paint.Style.STROKE);frame.setStrokeWidth(3);frame.setColor(0xffffffff);
            dim.setColor(0x88203d35);
            mark.setColor(0x99a33743);
        }
        void attach(TextView cropReport,TextView maskReport){this.cropReport=cropReport;this.maskReport=maskReport;}
        void setRedact(boolean value){if(redact!=value)cancelDrag();redact=value;}
        void setLocked(boolean value){if(value)cancelDrag();locked=value;}
        void reset(){if(locked)return;cancelDrag();crop=null;masks.clear();report();invalidate();}
        private void parentGesture(boolean owned){
            if(getParent()!=null)getParent().requestDisallowInterceptTouchEvent(owned);
        }
        private void cancelDrag(){dragging=false;parentGesture(false);invalidate();}
        @Override protected void onDetachedFromWindow(){cancelDrag();super.onDetachedFromWindow();}
        @Override protected void onSizeChanged(int w,int h,int oldw,int oldh){
            if(w!=oldw||h!=oldh)cancelDrag();
            super.onSizeChanged(w,h,oldw,oldh);
        }
        Rect crop(){return crop==null?null:new Rect(crop);}
        List<Rect> masks(){List<Rect> copy=new ArrayList<>();for(Rect m:masks)copy.add(new Rect(m));return copy;}
        private float scale(){return Math.min(getWidth()/(float)preview.getWidth(),getHeight()/(float)preview.getHeight());}
        private float offsetX(){return (getWidth()-preview.getWidth()*scale())/2f;}
        private float offsetY(){return (getHeight()-preview.getHeight()*scale())/2f;}
        private float sourceX(float x){float p=Math.max(0,Math.min(preview.getWidth(),(x-offsetX())/scale()));return p*srcW/preview.getWidth();}
        private float sourceY(float y){float p=Math.max(0,Math.min(preview.getHeight(),(y-offsetY())/scale()));return p*srcH/preview.getHeight();}
        private RectF viewRect(Rect area){
            float s=scale();
            return new RectF(offsetX()+area.left*preview.getWidth()/(float)srcW*s,offsetY()+area.top*preview.getHeight()/(float)srcH*s,
                offsetX()+area.right*preview.getWidth()/(float)srcW*s,offsetY()+area.bottom*preview.getHeight()/(float)srcH*s);
        }
        @Override public boolean onTouchEvent(MotionEvent event){
            if(locked){cancelDrag();return true;}
            // A selection is one pointer stream, never a scroll or a pinch.
            // Cancellation keeps the last committed crop/masks, not the draft.
            if(event.getPointerCount()!=1){cancelDrag();return true;}
            switch(event.getActionMasked()){
                case MotionEvent.ACTION_DOWN:
                    if(getWidth()<=0||getHeight()<=0)return false;
                    // Drawing-only: avoid frame-batched/resampled input for pixel
                    // selection. This request ends with the platform touch stream.
                    requestUnbufferedDispatch(event);parentGesture(true);
                    downX=event.getX();downY=event.getY();moveX=downX;moveY=downY;dragging=true;invalidate();return true;
                case MotionEvent.ACTION_CANCEL:
                case MotionEvent.ACTION_POINTER_DOWN:
                case MotionEvent.ACTION_POINTER_UP:
                    cancelDrag();return true;
                case MotionEvent.ACTION_MOVE:
                    if(dragging){moveX=event.getX();moveY=event.getY();invalidate();}
                    return true;
                case MotionEvent.ACTION_UP:
                    if(!dragging)return true;dragging=false;parentGesture(false);
                    int l=Math.round(Math.min(sourceX(downX),sourceX(event.getX())));
                    int t=Math.round(Math.min(sourceY(downY),sourceY(event.getY())));
                    int r=Math.round(Math.max(sourceX(downX),sourceX(event.getX())));
                    int b=Math.round(Math.max(sourceY(downY),sourceY(event.getY())));
                    Rect area=new Rect(l,t,r,b);
                    if(area.width()>=2&&area.height()>=2){
                        if(redact)masks.add(area);else crop=area;
                        report();
                    }
                    invalidate();return true;
            }
            return true;
        }
        private void report(){
            if(cropReport!=null)cropReport.setText(crop==null?"未选择裁剪区域":"裁剪 "+crop.left+","+crop.top+" → "+crop.right+","+crop.bottom);
            if(maskReport!=null){
                StringBuilder text=new StringBuilder("遮挡 ").append(masks.size()).append(" 处");
                for(Rect m:masks)text.append("：").append(m.left).append(",").append(m.top).append(" → ").append(m.right).append(",").append(m.bottom);
                maskReport.setText(text);
            }
        }
        @Override protected void onDraw(Canvas canvas){
            canvas.drawColor(0xff203d35);
            float s=scale(),ox=offsetX(),oy=offsetY(),dw=preview.getWidth()*s,dh=preview.getHeight()*s;
            canvas.drawBitmap(preview,null,new RectF(ox,oy,ox+dw,oy+dh),null);
            if(crop!=null){
                RectF area=viewRect(crop);
                canvas.drawRect(ox,oy,ox+dw,area.top,dim);
                canvas.drawRect(ox,area.bottom,ox+dw,oy+dh,dim);
                canvas.drawRect(ox,area.top,area.left,area.bottom,dim);
                canvas.drawRect(area.right,area.top,ox+dw,area.bottom,dim);
                canvas.drawRect(area,frame);
            }
            for(Rect m:masks){RectF area=viewRect(m);canvas.drawRect(area,mark);canvas.drawRect(area,frame);}
            if(dragging)canvas.drawRect(Math.min(downX,moveX),Math.min(downY,moveY),Math.max(downX,moveX),Math.max(downY,moveY),frame);
        }
    }
    /** Accurate user text for derivative refusals. Unknown failures stay generic and never claim a state change; refusals happen before any write. */
    static String derivativeFailure(Throwable failure,boolean saving){
        String m=failure==null||failure.getMessage()==null?"":failure.getMessage();
        if(m.contains("Only PNG/JPEG up to 1 million pixels"))return "原图过大或格式不支持：裁剪/遮挡仅支持不超过 100 万像素、单边 2048 的 PNG/JPEG；原图未改动";
        if(m.contains("must be normalized"))return "原图带旋转或 EXIF 方向信息，需先在相册里转正并另存，暂不支持裁剪或遮挡；原图未改动";
        if(m.contains("EXIF")||m.contains("orientation"))return "无法确认原图的 EXIF 方向，暂不支持裁剪或遮挡；原图未改动";
        if(m.contains("Database changed"))return "笔记已在别处变化，请关闭后重新选择；原图未改动";
        return saving?"保存未完成：笔记和原图未改动，请重新打开后再试":"预览失败：原图可能已变化，请重新选择";
    }
    /** Touch selection feeding the accepted guarded backend. Original bytes, caption,
     * privacy and siblings stay untouched; abandoned previews never write. */
    private void deriveImage(State s,NoteDocument.Block block){
        final android.graphics.Bitmap shown=s.previews.get(block.id);
        if(shown==null){host.message("图片无法解码或方向不明，无法裁剪；原图未改动",true);return;}
        host.work(()->{
            return visualSize(s.media.path(block.assetId));
        },size->showDerive(s,block,shown,size[0],size[1]),null);
    }
    private void showDerive(State s,NoteDocument.Block block,android.graphics.Bitmap shown,int srcW,int srcH){
        LinearLayout body=host.column();body.setPadding(host.dp(12),host.dp(4),host.dp(12),host.dp(4));
        final SelectionView view=new SelectionView(host.activity,shown,srcW,srcH);
        view.setContentDescription("derive-canvas");body.addView(view,new LinearLayout.LayoutParams(-1,host.dp(240)));
        TextView source=host.text("原图 "+srcW+" × "+srcH+" · 预览 "+shown.getWidth()+" × "+shown.getHeight(),14,TodayScreen.MUTED);source.setContentDescription("derive-source");body.addView(source);
        TextView crop=host.text("未选择裁剪区域",14,TodayScreen.INK);crop.setContentDescription("derive-crop");body.addView(crop);
        TextView masks=host.text("遮挡 0 处",14,TodayScreen.MUTED);masks.setContentDescription("derive-masks");body.addView(masks);
        view.attach(crop,masks);
        LinearLayout modes=new LinearLayout(host.activity);
        modes.addView(host.button("裁剪模式",()->view.setRedact(false)),new LinearLayout.LayoutParams(0,host.dp(48),1));
        modes.addView(host.button("遮挡模式",()->view.setRedact(true)),new LinearLayout.LayoutParams(0,host.dp(48),1));
        body.addView(modes);
        body.addView(host.button("重置选区",view::reset),new LinearLayout.LayoutParams(-1,host.dp(48)));
        TextView output=host.text("",14,TodayScreen.INK);output.setContentDescription("derive-output");body.addView(output);
        TextView validation=host.text("拖拽选择裁剪区域；遮挡模式可叠加多处。保存生成新图，原图保留。",14,TodayScreen.MUTED);body.addView(validation);
        ScrollView scroll=new ScrollView(host.activity);scroll.addView(body);
        final AlertDialog dialog=new AlertDialog.Builder(host.activity).setTitle("裁剪 / 遮挡").setView(scroll).setNegativeButton("取消",null).setPositiveButton("预览",null).create();
        final Session session=new Session();
        dialog.setOnDismissListener(unused->session.close());
        dialog.setOnShowListener(unused->dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
            if(session.preview!=null){
                dialog.setCancelable(false);dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(false);dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(false);
                final java.util.concurrent.atomic.AtomicReference<Throwable> saveFailure=new java.util.concurrent.atomic.AtomicReference<>();
                host.work(()->{try{session.editor.confirm(session.preview);return true;}catch(IOException|RuntimeException failure){saveFailure.set(failure);throw failure;}},ignored->{dialog.dismiss();load();},()->{dialog.dismiss();load();host.message(derivativeFailure(saveFailure.get(),true),true);});
                return;
            }
            Rect area=view.crop();
            List<Rect> drawn=view.masks();
            if(area==null&&drawn.isEmpty()){validation.setText("尚未选择：请拖出裁剪区域，或在遮挡模式涂抹");validation.setTextColor(TodayScreen.ERROR);return;}
            if(area==null)area=new Rect(0,0,srcW,srcH);
            if((long)area.width()*area.height()>1000000L){validation.setText("选区过大：派生图最多 100 万像素");validation.setTextColor(TodayScreen.ERROR);return;}
            if(area.width()<2||area.height()<2){validation.setText("选区过小");validation.setTextColor(TodayScreen.ERROR);return;}
            if(area.equals(new Rect(0,0,srcW,srcH))&&drawn.isEmpty()){validation.setText("未做任何修改");validation.setTextColor(TodayScreen.ERROR);return;}
            ArrayList<int[]> translated=new ArrayList<>();
            for(Rect m:drawn){
                int l=Math.max(m.left,area.left),t=Math.max(m.top,area.top),r=Math.min(m.right,area.right),b=Math.min(m.bottom,area.bottom);
                if(l<r&&t<b)translated.add(new int[]{l-area.left,t-area.top,r-area.left,b-area.top});
            }
            final Rect target=area;
            final int[][] maskArray=translated.toArray(new int[0][]);
            dialog.setCancelable(false);dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(false);dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(false);view.setLocked(true);
            final java.util.concurrent.atomic.AtomicReference<Throwable> prepareFailure=new java.util.concurrent.atomic.AtomicReference<>();
            host.work(()->{
                try{
                    session.editor=new Editor(host.db,s.media);
                    session.preview=session.editor.prepareDisplayed(s.noteId,block,target.left,target.top,target.right,target.bottom,maskArray);
                    byte[] png=session.preview.png();
                    android.graphics.Bitmap decoded=android.graphics.BitmapFactory.decodeByteArray(png,0,png.length);
                    if(decoded==null)throw new IOException("派生预览解码失败");
                    return decoded;
                }catch(IOException|RuntimeException failure){prepareFailure.set(failure);throw failure;}
            },decoded->{
                dialog.setCancelable(true);dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(true);
                output.setText("派生预览 "+decoded.getWidth()+" × "+decoded.getHeight());
                ImageView image=new ImageView(host.activity);
                image.setImageBitmap(decoded);image.setAdjustViewBounds(true);image.setMaxHeight(host.dp(160));image.setContentDescription("derive-result");
                body.addView(image,0,new LinearLayout.LayoutParams(-1,-2));
                Button positive=dialog.getButton(AlertDialog.BUTTON_POSITIVE);positive.setText("保存");positive.setEnabled(true);
            },()->{
                dialog.setCancelable(true);dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(true);dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(true);view.setLocked(false);
                session.close();
                validation.setText(derivativeFailure(prepareFailure.get(),false));validation.setTextColor(TodayScreen.ERROR);
            });
        }));
        dialog.show();
    }
    /** Resource policy, not a measured capacity promise. Per-image limits do not bound a whole note. */
    private static final long IMAGE_BYTES=8L*1024*1024, IMAGE_PIXELS=20000000;
    private static final int IMAGE_EDGE=16384, PREVIEW_EDGE=1024;
    private static android.graphics.BitmapFactory.Options bounds(Path path)throws IOException{
        if(java.nio.file.Files.size(path)<=0||java.nio.file.Files.size(path)>IMAGE_BYTES)throw new NoteImageImport.Problem(NoteImageImport.Reason.FORMAT);
        android.graphics.BitmapFactory.Options o=new android.graphics.BitmapFactory.Options();o.inJustDecodeBounds=true;
        android.graphics.BitmapFactory.decodeFile(path.toString(),o);
        if(o.outWidth<=0||o.outHeight<=0||o.outWidth>IMAGE_EDGE||o.outHeight>IMAGE_EDGE||
            (long)o.outWidth*o.outHeight>IMAGE_PIXELS||!("image/png".equals(o.outMimeType)||"image/jpeg".equals(o.outMimeType)))throw new NoteImageImport.Problem(NoteImageImport.Reason.FORMAT);
        return o;
    }
    private static int displayDirection(Path path,android.graphics.BitmapFactory.Options header)throws IOException{
        long len=java.nio.file.Files.size(path);if(len<1||len>IMAGE_BYTES)throw new NoteImageImport.Problem(NoteImageImport.Reason.FORMAT);
        byte[] source=new byte[(int)len];
        try(java.io.DataInputStream in=new java.io.DataInputStream(java.nio.file.Files.newInputStream(path,java.nio.file.StandardOpenOption.READ,java.nio.file.LinkOption.NOFOLLOW_LINKS))){in.readFully(source);if(in.read()!=-1)throw new IOException("图片长度已变化");}
        return ShareExporter.visualOrientation(source,header.outMimeType);
    }
    static int[] visualSize(Path path)throws IOException{
        android.graphics.BitmapFactory.Options header=bounds(path);int o=displayDirection(path,header);
        return new int[]{ShareExporter.visualWidth(header.outWidth,header.outHeight,o),ShareExporter.visualHeight(header.outWidth,header.outHeight,o)};
    }
    /** A decoded display buffer may be reused by multiple rows. Do not publish or recycle a mutable bitmap held by a row. */
    static android.graphics.Bitmap displayBitmap(android.graphics.Bitmap decoded)throws IOException{
        if(decoded==null||decoded.isRecycled())throw new IOException("缩略图不可用");
        if(!decoded.isMutable())return decoded;
        try{android.graphics.Bitmap copy=decoded.copy(android.graphics.Bitmap.Config.ARGB_8888,false);
            if(copy==null||copy==decoded)throw new IOException("无法生成只读缩略图");
            if(copy.isMutable()||copy.getWidth()!=decoded.getWidth()||copy.getHeight()!=decoded.getHeight()||copy.getAllocationByteCount()>4*PREVIEW_EDGE*PREVIEW_EDGE){copy.recycle();throw new IOException("缩略图超出显示预算");}return copy;
        }finally{decoded.recycle();}
    }
    static android.graphics.Bitmap decodePreview(Path path)throws IOException{
        android.graphics.BitmapFactory.Options header=bounds(path);int direction=displayDirection(path,header);
        android.graphics.Bitmap raw=rawPreview(path,header);if(direction==1)return raw;
        try{return ShareExporter.uprightPreview(raw,direction);}finally{raw.recycle();}
    }
    private static android.graphics.Bitmap rawPreview(Path path,android.graphics.BitmapFactory.Options header)throws IOException{
        android.graphics.BitmapFactory.Options o=new android.graphics.BitmapFactory.Options();o.inScaled=false;
        o.inSampleSize=1;o.inPreferredConfig=android.graphics.Bitmap.Config.ARGB_8888;
        while((header.outWidth+o.inSampleSize-1)/o.inSampleSize>PREVIEW_EDGE||(header.outHeight+o.inSampleSize-1)/o.inSampleSize>PREVIEW_EDGE)o.inSampleSize*=2;
        android.graphics.Bitmap image=android.graphics.BitmapFactory.decodeFile(path.toString(),o);
        if(image==null)throw new NoteImageImport.Problem(NoteImageImport.Reason.FORMAT);
        if(image.getWidth()>PREVIEW_EDGE||image.getHeight()>PREVIEW_EDGE||image.getAllocationByteCount()>4*PREVIEW_EDGE*PREVIEW_EDGE){image.recycle();throw new NoteImageImport.Problem(NoteImageImport.Reason.FORMAT);}
        return image;
    }
    static String checkedImageMime(Path staged)throws IOException{
        android.graphics.BitmapFactory.Options checked=bounds(staged);android.graphics.Bitmap probe=rawPreview(staged,checked);
        probe.recycle();return checked.outMimeType;
    }
    private void openInk(State s){
        Task65NoteSheet.show(host.activity, (paper,strokes)->{
            final java.util.concurrent.atomic.AtomicReference<Throwable> failure=new java.util.concurrent.atomic.AtomicReference<>();
            host.work(()->{try{Task65NoteSave.append(host.db,s.media,activityId,s.noteId,s.blocks,paper,strokes);return true;}
                catch(IOException|RuntimeException e){failure.set(e);throw e;}},ignored->load(),()->host.message(NoteImageImport.feedback(failure.get()),true));
        });
    }
    private void importImage(State s,android.net.Uri uri,boolean allowShare){
        if(uri==null){host.message("已取消选图，没有改变笔记",false);return;}
        final java.util.concurrent.atomic.AtomicReference<Throwable> failure=new java.util.concurrent.atomic.AtomicReference<>();
        host.work(()->{try{
            NoteImageImport.preflight(host.db,activityId,s.noteId,s.blocks);
            NoteImageImport.Stored file=NoteImageImport.stage(host.activity.getCacheDir().toPath(),()->host.activity.getContentResolver().openInputStream(uri),NoteEditorScreen::checkedImageMime,s.media,IMAGE_BYTES);
            String assetId=file.id,mime=file.mime;long size=file.size;
            NoteImageImport.append(host.db,activityId,title,s.noteId,s.blocks,assetId,mime,size,allowShare);return true;
        }catch(IOException|RuntimeException e){failure.set(e);throw e;}},ignored->load(),()->host.message(NoteImageImport.feedback(failure.get()),true));
    }
    /** One choice per picked file. Capture it before opening SAF, never from a previous pick. */
    private void addImage(State s){
        final CheckBox share=new CheckBox(host.activity);
        share.setText("允许这张文件图片用于分享");share.setChecked(false);share.setMinHeight(host.dp(48));
        AlertDialog pick=new AlertDialog.Builder(host.activity).setTitle("加入图片").setMessage("小票默认不参与分享。要分享规则图，可勾选下方选项；不会自动发送。完整备份仍包含原图和元数据，私密不是加密。\n支持 PNG/JPEG，最大 8 MiB、2000 万像素、单边 16384。方向不明时不裁剪或分享。「加入合成图」只生成可分享的示例。")
            .setView(share).setNegativeButton("取消",null).setNeutralButton("从文件选择",(dialog,which)->{
                final boolean allowShare=share.isChecked();
                ((MainActivity)host.activity).chooseNoteImage(uri->importImage(s,uri,allowShare));
            })
            .setPositiveButton("加入合成图",null).create();
        pick.setOnShowListener(unused->pick.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
            pick.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(false);
            final java.util.concurrent.atomic.AtomicReference<Throwable> failure=new java.util.concurrent.atomic.AtomicReference<>();
            host.work(()->{try{
                NoteImageImport.preflight(host.db,activityId,s.noteId,s.blocks);
                android.graphics.Bitmap image=android.graphics.Bitmap.createBitmap(96,96,android.graphics.Bitmap.Config.ARGB_8888);byte[] bytes;
                try{image.eraseColor(Color.parseColor("#21785f"));ByteArrayOutputStream out=new ByteArrayOutputStream();
                    if(!image.compress(android.graphics.Bitmap.CompressFormat.PNG,100,out))throw new NoteImageImport.Problem(NoteImageImport.Reason.GENERATED);bytes=out.toByteArray();
                }finally{image.recycle();}
                String assetId;try{assetId=s.media.copy(new java.io.ByteArrayInputStream(bytes));}catch(IOException|SecurityException e){throw new NoteImageImport.Problem(NoteImageImport.Reason.STORE,e);}
                NoteImageImport.append(host.db,activityId,title,s.noteId,s.blocks,assetId,"image/png",bytes.length,true);return true;
            }catch(IOException|RuntimeException e){failure.set(e);throw e;}},ignored->{pick.dismiss();load();},()->{pick.dismiss();load();host.message(NoteImageImport.feedback(failure.get()),true);});
        }));
        pick.show();
    }
    /** One explicit text dialog. DB comparisons and the canonical write share a
     * transaction; draft-file cleanup is deliberately AFTER a successful DB commit.
     * Lock order: session, AppDatabase, draft store. No autosave, LMK or power-loss claim.
     */
    static final class TextDraftSession implements AutoCloseable {
        final AppDatabase app;
        final NoteDraftStore store;
        final NoteDraftStore.Slot slot;
        final android.database.sqlite.SQLiteDatabase connection;
        final String note,block,base,initial,persistedBase;
        final List<NoteDocument.Block> blocks;
        NoteDraftStore.Record record;
        private boolean terminal,usingDraft;
        TextDraftSession(AppDatabase app,NoteDraftStore store,long owner,String note,String block,List<NoteDocument.Block> shown)throws IOException{
            this.app=app;this.store=store;this.note=note;this.block=block;
            slot=new NoteDraftStore.Slot(owner,note,block);
            synchronized(app){
                connection=app.getWritableDatabase();noOuter();connection.beginTransaction();
                try{
                    try(Cursor c=connection.rawQuery("SELECT activity_id FROM notes WHERE id=?",new String[]{note})){
                        if(!c.moveToFirst()||c.getLong(0)!=owner)throw new IllegalStateException("笔记已不存在或所属活动已变化");
                    }
                    blocks=new ArrayList<>(app.noteBlocks(note));
                    if(!sameBlocks(blocks,shown))throw new IllegalStateException("笔记内容已变化，请重新打开");
                    NoteDocument.Block target=null;
                    for(NoteDocument.Block b:blocks)if(b.id.equals(block))target=b;
                    if(block!=null&&(target==null||target.kind!=NoteDocument.Kind.TEXT))throw new IllegalStateException("文字块已不存在");
                    initial=target==null?"":target.text;
                    base=MediaRepository.digest(app.exportState());
                    persistedBase=target==null?base:ordinaryTextBase(owner,target);
                    record=store.read(slot);
                    connection.setTransactionSuccessful();
                }finally{connection.endTransaction();}
            }
        }
        // Separate the persisted recovery anchor from the full-state, open-dialog transaction guard.
        // This exception is ONLY for an existing text block of an active ordinary note.
        // No text draft restores a photo, sharing consent, accounting fact or another block's old snapshot.
        private String ordinaryTextBase(long owner,NoteDocument.Block target)throws IOException{
            String select="SELECT n.title FROM notes n JOIN activities a ON a.id=n.activity_id WHERE n.id=? AND n.activity_id=? AND a.archived=0 AND NOT EXISTS(SELECT 1 FROM field_notes f WHERE f.note_id=n.id)";
            try(Cursor c=connection.rawQuery(select,new String[]{note,Long.toString(owner)})){
                if(!c.moveToFirst())return base;
                ByteArrayOutputStream bytes=new ByteArrayOutputStream();
                try(java.io.DataOutputStream out=new java.io.DataOutputStream(bytes)){
                    out.writeUTF("pocket/ordinary-text-draft/1");out.writeLong(owner);
                    anchorString(out,note);anchorString(out,c.getString(0));anchorString(out,target.id);
                    out.writeBoolean(target.privateContent);anchorString(out,target.text);
                }
                return MediaRepository.digest(bytes.toByteArray());
            }
        }
        private static void anchorString(java.io.DataOutputStream out,String text)throws IOException{
            // Length-framed UTF-16 code units: exact even for long text; no separator or modified-UTF limit.
            out.writeInt(text.length());out.writeChars(text);
        }
        private static boolean sameBlocks(List<NoteDocument.Block> a,List<NoteDocument.Block> b){
            if(b==null||a.size()!=b.size())return false;
            for(int i=0;i<a.size();i++){
                NoteDocument.Block x=a.get(i),y=b.get(i);
                if(y==null||!x.id.equals(y.id)||x.kind!=y.kind||!x.text.equals(y.text)||
                    !java.util.Objects.equals(x.assetId,y.assetId)||!x.caption.equals(y.caption)||x.privateContent!=y.privateContent)return false;
            }
            return true;
        }
        private void noOuter(){
            if(connection.inTransaction())throw new IllegalStateException("请在当前操作完成后重开文字编辑");
        }
        private void active(){
            if(terminal||!connection.isOpen()||app.getWritableDatabase()!=connection)
                throw new IllegalStateException("文字编辑已失效，请重新打开");
        }
        private void unchanged(){
            active();
            if(!base.equals(MediaRepository.digest(app.exportState())))throw new IllegalStateException("本机内容已变化；草稿保留，请重新打开核对");
        }
        private void currentDraft()throws IOException{
            if(!record.token.equals(store.read(slot).token))throw new IOException("草稿已有新版本，请重新打开");
        }
        synchronized void saveDraft(String text)throws IOException{
            synchronized(app){
                active();noOuter();connection.beginTransaction();
                try{
                    unchanged();
                    record=store.save(slot,record.token,persistedBase,text);usingDraft=true;
                    connection.setTransactionSuccessful();
                }finally{connection.endTransaction();}
            }
        }
        synchronized String recover()throws IOException{
            synchronized(app){
                active();noOuter();connection.beginTransaction();
                try{
                    unchanged();currentDraft();
                    // Old drafts stored the whole database digest. Accept those only against that exact state.
                    record.requireBase(base.equals(record.base)?base:persistedBase);
                    usingDraft=true;connection.setTransactionSuccessful();return record.text;
                }finally{connection.endTransaction();}
            }
        }
        synchronized void discard()throws IOException{
            synchronized(app){active();noOuter();record=store.clear(slot,record.token);usingDraft=false;}
        }
        /** False means the body DID commit but cleanup failed; caller must not retry
         * the body write. A newer draft is retained by expected-token comparison.
         * An existing draft not explicitly recovered/saved by this dialog is retained.
         */
        synchronized boolean commit(String raw)throws IOException{
            if(raw==null||raw.trim().isEmpty())throw new IllegalStateException("内容不能为空");
            synchronized(app){
                active();noOuter();connection.beginTransaction();
                try{
                    unchanged();currentDraft();
                    String id=block==null?UUID.randomUUID().toString():block;
                    List<NoteDocument.Block> next=new ArrayList<>(blocks);
                    boolean privacy=false;
                    if(block!=null)for(NoteDocument.Block b:blocks)if(b.id.equals(block))privacy=b.privateContent;
                    NoteDocument.Block value=NoteDocument.Block.text(id,raw.trim(),privacy);
                    if(block==null)next.add(value);
                    else for(int i=0;i<next.size();i++)if(next.get(i).id.equals(block)){next.set(i,value);break;}
                    app.saveNote(note,next);
                    connection.setTransactionSuccessful();
                }finally{connection.endTransaction();}
                terminal=true;
                if(usingDraft&&record.text!=null){
                    try{record=store.clear(slot,record.token);}
                    catch(IOException|RuntimeException cleanup){return false;}
                }
                return true;
            }
        }
        @Override public synchronized void close(){terminal=true;}
    }
}
