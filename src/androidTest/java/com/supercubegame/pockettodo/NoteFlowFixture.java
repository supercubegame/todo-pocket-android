package com.supercubegame.pockettodo;

import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import java.nio.file.*;
import java.util.*;

/** Disposable schema-4 data plus an independent read-only SQL oracle, not exportState(). */
final class NoteFlowFixture {
    static final String DB=MainActivity.ACTIVITY_TEMPLATE_TEST_DB, OLD="同名笔记", NEW="改名后的标题", SECOND_72="sibling-72-b";
    static final String[] SUFFIX={"-journal","-wal","-shm"};
    static void need(boolean yes,String what){if(!yes)throw new AssertionError("note-owner-ui: "+what);}
    static void reserve(Path path) throws Exception {
        need(path.isAbsolute() && path.normalize().equals(path) && DB.equals(path.getFileName().toString()),"unexpected fixture path");
        Path dir=path.getParent();Files.createDirectories(dir);
        need(Files.isDirectory(dir,LinkOption.NOFOLLOW_LINKS),"private fixture parent unavailable");
        try(DirectoryStream<Path> s=Files.newDirectoryStream(dir,DB+"-*")){need(!s.iterator().hasNext(),"pre-existing sidecar preserved");}
        Files.createFile(path); // CREATE_NEW: no truncation, deletion, or retry of another suite's DB.
    }
    /** Call only after DB/worker are closed and the caller proved original inode identity. Keep the sample, never wipe it. */
    static Path retain(Path path) throws Exception {
        need(path.isAbsolute() && path.normalize().equals(path) && DB.equals(path.getFileName().toString()) && Files.isRegularFile(path,LinkOption.NOFOLLOW_LINKS),"invalid retained fixture");
        Path dir=path.getParent();List<Path> side=new ArrayList<>();
        try(DirectoryStream<Path> all=Files.newDirectoryStream(dir,DB+"-*")){
            for(Path p:all){String suffix=p.getFileName().toString().substring(DB.length());need(Arrays.asList(SUFFIX).contains(suffix)&&Files.isRegularFile(p,LinkOption.NOFOLLOW_LINKS),"unexpected sidecar preserved in place");side.add(p);}
        }
        Path archive=Files.createTempDirectory(dir,"note-owner-evidence-");
        for(Path p:side)Files.move(p,archive.resolve(p.getFileName()));
        return Files.move(path,archive.resolve(DB));
    }
    static void seed(Context c){
        try(AppDatabase db=AppDatabase.openSchema4(c,DB)){
            db.addCategory(7,"同名验收");db.addApplication(9,"示例应用","");db.addActivity(71,7,9,"活动甲");db.addActivity(72,7,9,"活动乙");
            db.defineField("f-active","当前字段","TEXT",Collections.emptyList());db.defineField("f-archived","归档字段","TEXT",Collections.emptyList());
            db.createNote("ordinary-71",71,OLD);db.createNote("sibling-72",72,OLD);db.createNote(SECOND_72,72,OLD);
            db.createFieldNote("active-71",71,"f-active",OLD);db.createFieldNote("archived-71",71,"f-archived",OLD);
            String[] ids={"ordinary-71","sibling-72",SECOND_72,"active-71","archived-71"};String[] body={"普通公开正文","兄弟公开正文","兄弟第二篇普通正文","字段公开正文","归档公开正文"};
            for(int i=0;i<ids.length;i++)db.saveNote(ids[i],Arrays.asList(NoteDocument.Block.text("pub"+i,body[i],false),NoteDocument.Block.text("private"+i,"私有正文"+i,true)));
            db.archiveField("f-archived",true);
        }
    }
    private static String value(Cursor c,int i){
        switch(c.getType(i)){
            case Cursor.FIELD_TYPE_NULL:return "N";
            case Cursor.FIELD_TYPE_INTEGER:return "I"+c.getLong(i);
            case Cursor.FIELD_TYPE_STRING:return "T"+c.getString(i);
            case Cursor.FIELD_TYPE_BLOB:return "B"+Arrays.toString(c.getBlob(i));
            default:throw new AssertionError("unexpected stored type "+c.getType(i));
        }
    }
    static final class Image {
        final Map<String,List<List<String>>> rows=new LinkedHashMap<>();
        final Map<String,List<String>> columns=new LinkedHashMap<>();
        final int version;
        Image(int version){this.version=version;}
        boolean same(Image b){return version==b.version&&columns.equals(b.columns)&&rows.equals(b.rows);}
        List<String> find(String table,String col,String val){
            int ci=columns.get(table).indexOf(col);need(ci>=0,"missing "+table+"."+col);List<String> hit=null;
            for(List<String> r:rows.get(table))if(r.get(ci).equals(val)){need(hit==null,"ambiguous "+table+"."+col);hit=r;}
            need(hit!=null,"missing row "+table+"."+col+"="+val);return hit;
        }
        String field(String table,List<String> row,String col){int i=columns.get(table).indexOf(col);need(i>=0,"column absent: "+col);return row.get(i);}
        void fixture(){
            need(version==4&&rows.get("notes").size()==5&&rows.get("blocks").size()==10&&rows.get("field_notes").size()==2,"nonempty fixture shape");
            String[] ids={"ordinary-71","sibling-72",SECOND_72,"active-71","archived-71"}, bodies={"普通公开正文","兄弟公开正文","兄弟第二篇普通正文","字段公开正文","归档公开正文"};
            for(int i=0;i<ids.length;i++){
                List<String> n=find("notes","id","T"+ids[i]);need(field("notes",n,"title").equals("T"+OLD)&&field("notes",n,"activity_id").equals(i==1||i==2?"I72":"I71"),"same-name owner fixture");
                for(int b=0;b<2;b++){
                    List<String> r=find("blocks","id","T"+(b==0?"pub":"private")+i);need(field("blocks",r,"note_id").equals("T"+ids[i])&&field("blocks",r,"position").equals("I"+b)&&field("blocks",r,"private").equals("I"+b)&&field("blocks",r,"text").equals("T"+(b==0?bodies[i]:"私有正文"+i)),"ordered body fixture");
                }
            }
            for(int i=0;i<2;i++){
                String f=i==0?"f-active":"f-archived",n=i==0?"active-71":"archived-71";
                need(field("field_notes",find("field_notes","note_id","T"+n),"field_id").equals("T"+f)&&field("fields",find("fields","id","T"+f),"archived").equals("I"+i),"link/archived fixture");
            }
        }
        Image expectedRename(){
            fixture();Image e=new Image(version);e.columns.putAll(columns);
            for(Map.Entry<String,List<List<String>>> table:rows.entrySet()){List<List<String>> copy=new ArrayList<>();for(List<String> r:table.getValue())copy.add(new ArrayList<>(r));e.rows.put(table.getKey(),copy);}
            List<String> target=e.find("notes","id","Tsibling-72"),rev=e.find("revision","id","I1");
            target.set(columns.get("notes").indexOf("title"),"T"+NEW);int pos=columns.get("revision").indexOf("value");long before=Long.parseLong(rev.get(pos).substring(1));need(before>0,"nonempty revision");rev.set(pos,"I"+Math.addExact(before,1));return e;
        }
    }
    /** Discover real business tables from SQLite; row IDs, types, column names and every cell are retained. Do not call a product export to construct the oracle. */
    static Image read(Path path) throws Exception {
        need(Files.isRegularFile(path,LinkOption.NOFOLLOW_LINKS),"missing private sample");
        try(SQLiteDatabase db=SQLiteDatabase.openDatabase(path.toString(),null,SQLiteDatabase.OPEN_READONLY)){
            Image out=new Image(db.getVersion());List<String> tables=new ArrayList<>();
            try(Cursor names=db.rawQuery("SELECT name FROM sqlite_master WHERE type='table' AND name NOT GLOB 'sqlite_*' AND name<>'android_metadata' ORDER BY name",null)){while(names.moveToNext())tables.add(names.getString(0));}
            need(tables.containsAll(Arrays.asList("notes","blocks","revision","field_notes","fields","category_shortcuts","ledger","activities")),"incomplete schema, not a schema-4 user DB");
            for(String t:tables){need(t.matches("[a-z][a-z0-9_]*"),"unexpected fixture table");String q=t.equals("category_shortcuts")?"SELECT * FROM category_shortcuts ORDER BY category_id,application_id":"SELECT rowid AS __fixture_rowid__,* FROM \""+t+"\" ORDER BY rowid";
                try(Cursor cur=db.rawQuery(q,null)){out.columns.put(t,Arrays.asList(cur.getColumnNames()));List<List<String>> rows=new ArrayList<>();while(cur.moveToNext()){List<String> row=new ArrayList<>();for(int i=0;i<cur.getColumnCount();i++)row.add(value(cur,i));rows.add(row);}out.rows.put(t,rows);}
            }
            return out;
        }
    }
}
