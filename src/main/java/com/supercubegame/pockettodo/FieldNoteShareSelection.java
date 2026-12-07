package com.supercubegame.pockettodo;

import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import java.io.IOException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * One-transaction, stable-ID share read. This is deliberately storage-facing:
 * it does not open a picker, decode media, or grant a URI. The caller must keep
 * its normal exportState() review token from this same transaction.
 */
public final class FieldNoteShareSelection {
    public static final class Result {
        public final String noteId;
        public final List<NoteDocument.Block> publicBlocks;
        private Result(String noteId,List<NoteDocument.Block> publicBlocks){
            this.noteId=noteId;this.publicBlocks=Collections.unmodifiableList(publicBlocks);
        }
    }
    private FieldNoteShareSelection(){}
    public static Result read(SQLiteDatabase db,long activityId,String fieldId,String noteId)throws IOException{
        if(db==null||!db.inTransaction())throw new IOException("Share selection requires one read transaction");
        Ledger.identifier(noteId);
        if(activityId<0)throw new IllegalArgumentException("Invalid activity");
        if(fieldId!=null)Ledger.identifier(fieldId);
        String sql;
        String[] args;
        if(fieldId!=null){
            if(activityId<=0)throw new IllegalArgumentException("Field share requires activity");
            sql="SELECT n.id FROM notes n JOIN activities a ON a.id=n.activity_id " +
                "JOIN field_notes fn ON fn.note_id=n.id JOIN fields f ON f.id=fn.field_id " +
                "WHERE n.id=? AND n.activity_id=? AND fn.field_id=? AND f.archived=0";
            args=new String[]{noteId,Long.toString(activityId),fieldId};
        }else if(activityId>0){
            sql="SELECT n.id FROM notes n JOIN activities a ON a.id=n.activity_id WHERE n.id=? AND n.activity_id=?";
            args=new String[]{noteId,Long.toString(activityId)};
        }else{
            sql="SELECT n.id FROM notes n JOIN activities a ON a.id=n.activity_id WHERE n.id=?";
            args=new String[]{noteId};
        }
        try(Cursor c=db.rawQuery(sql,args)){
            if(!c.moveToFirst()||!noteId.equals(c.getString(0)))throw new IOException("Selected note or field link expired");
        }
        List<NoteDocument.Block> blocks=new ArrayList<>();
        try(Cursor c=db.rawQuery("SELECT id,kind,text,asset_id,caption,private FROM blocks WHERE note_id=? ORDER BY position",new String[]{noteId})){
            while(c.moveToNext()){
                if(c.getInt(5)!=0)continue;
                if(blocks.size()==1000)throw new IOException("Too many selected blocks");
                String kind=c.getString(1);
                if(!"TEXT".equals(kind)&&!"IMAGE".equals(kind))throw new IOException("Unknown note block type");
                blocks.add("TEXT".equals(kind)
                    ?NoteDocument.Block.text(c.getString(0),c.getString(2),false)
                    :NoteDocument.Block.image(c.getString(0),c.getString(3),c.getString(4),false));
            }
        }
        return new Result(noteId,blocks);
    }
}
