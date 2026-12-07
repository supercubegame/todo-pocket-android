package com.supercubegame.pockettodo;
import android.database.sqlite.SQLiteDatabase;
import java.io.*;import java.nio.charset.StandardCharsets;import java.nio.file.*;import java.time.Instant;import java.util.*;
/** Product ActivityScheduleStore.page four-argument file-SQLite harness. */
public final class ScheduleTitlePageHarness {
  static void need(boolean ok,String m){if(!ok)throw new AssertionError(m);}
  static List<Long> expected(){List<Long>x=new ArrayList<>();for(long id=100;id<175;id++)if((id-100)%3!=1)x.add(id);need(x.size()==50,"fixture expected 50 matches");return x;}
  static void assertIds(List<Long> got,List<Long> want){need(got.equals(want),"IDs expected="+want+" got="+got);}
  static void rejectVariant(String label,Runnable check){boolean rejected=false;try{check.run();}catch(AssertionError e){rejected=true;System.out.println("JAVA_NEGATIVE "+label+" rejected: "+e.getMessage());}need(rejected,label+" unexpectedly accepted");}
  static String observe(Path observer,Path db)throws Exception{Process p=new ProcessBuilder("python3",observer.toString(),db.toString()).redirectErrorStream(true).start();String out=new String(p.getInputStream().readAllBytes(),StandardCharsets.UTF_8).trim();int rc=p.waitFor();need(rc==0,"observer rc="+rc+" out="+out);System.out.println("JAVA_OBSERVER "+out);return out;}
  static void assertControls(List<Long> good){
    final List<Long> leak=new ArrayList<>(good);leak.remove(24);rejectVariant("leak_page",()->assertIds(leak,good));
    final List<Long> keyset=new ArrayList<>(good);keyset.set(24,good.get(25));rejectVariant("wrong_keyset",()->assertIds(keyset,good));
    final List<Long> filter=new ArrayList<>(good);filter.add(999L);rejectVariant("wrong_filter_ordinary_todo",()->assertIds(filter,good));
  }
  static void fixture(Path f)throws Exception{
    try(SQLiteDatabase db=SQLiteDatabase.openDatabase(f.toString(),null,SQLiteDatabase.OPEN_READWRITE)){
      Schema3Store.createSchema3(db);db.execSQL(Schema4Store.SHORTCUT_DDL);db.execSQL(ActivityScheduleStore.DDL);db.setVersion(5);
      db.execSQL("INSERT INTO categories VALUES(7,'家庭',0),(8,'工作',1)");
      for(long id=100;id<175;id++){String title=((id-100)%3==1)?"另一个标题":"同名日程";db.execSQL("INSERT INTO activities(id,category_id,application_id,title,archived) VALUES(?,?,?,?,0)",new Object[]{id,id%2==0?7:8,null,title});}
      db.execSQL("INSERT INTO todos(id,title,done,position) VALUES('ordinary','同名日程',0,0)");
    }
  }
  public static void main(String[] args)throws Exception{
    need(args.length==2,"usage: ScheduleTitlePageHarness ROOT OBSERVER");Path root=Paths.get(args[0]).toAbsolutePath();Path observer=Paths.get(args[1]).toAbsolutePath();Files.createDirectories(root);Path dir=root.resolve("book");Files.createDirectories(dir);Files.createDirectories(dir.resolve("media"));Path f=dir.resolve("data.db");Files.deleteIfExists(f);fixture(f);
    String before=observe(observer,f);List<Long> got=new ArrayList<>();List<Integer> sizes=new ArrayList<>();long after=0;
    try(ActivityScheduleStore s=ActivityScheduleStore.openOwned(dir,1000000L)){
      for(int page=0;page<10;page++){ActivityScheduleStore.BookPage p=s.page(after,false,Instant.parse("2028-01-01T00:00:00Z"),"同名");sizes.add(p.items.size());for(ActivityScheduleStore.BookRow r:p.items){got.add(r.id);need(r.title.equals("同名日程"),"nonmatching title leaked id="+r.id);need(r.id>=100&&r.id<175&&((r.id-100)%3!=1),"wrong activity/filter leaked id="+r.id);}if(!p.more)break;need(!p.items.isEmpty(),"more without rows");after=p.items.get(p.items.size()-1).id;}
    }
    String afterState=observe(observer,f);need(before.equals(afterState),"independent before/after business observer changed");List<Long> want=expected();assertIds(got,want);need(sizes.equals(Arrays.asList(24,24,2)),"page sizes "+sizes);assertControls(got);
    System.out.println("JAVA_PRODUCT_PAGE PASS pages=24,24,2 ids=50-mixed-cross-category ordinary_todo_excluded readonly_before_after");
  }
}
