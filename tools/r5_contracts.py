"""R5 kickoff. Same SQL used by every test. Isolated fixtures only, never a migration of the live app."""
from pathlib import Path
import json, re, shutil, sqlite3, subprocess, sys, tempfile

ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/'src/main/java/com/supercubegame/pockettodo'
SQL=ROOT/'experiments/v13/rebate-links.sql'

def check(ok,msg):
    if not ok: raise AssertionError(msg)

def define(db):
    # Use the actual five legacy tables, including their FKs and batch positions.
    wanted=['categories','applications','activities','batches','ledger']
    src=(SRC/'AppDatabase.java').read_text()
    for name in wanted:
        hit=re.findall(r'db\.execSQL\("(CREATE TABLE '+name+r'\([^"\n]+)"\);',src)
        check(len(hit)==1,'legacy DDL missing/ambiguous: '+name);db.execute(hit[0])
    db.execute("INSERT INTO categories VALUES(1,'券',0)");db.executemany('INSERT INTO activities VALUES(?,1,NULL,?,0)',[(1,'同名'),(2,'同名')]);db.execute("INSERT INTO batches VALUES('fixture',X'00',1,0)")

def row(db,key,owner,kind,cents,pos):
    db.execute('INSERT INTO ledger VALUES(?,?,?, ?,?,?,?,?)',(key,owner,'2026-12-08',kind,cents,'同额','fixture',pos))

def link(db,key,owner,plan,cash,cents):
    db.execute('INSERT INTO r5_links(event,owner,plan,income,cents) VALUES(?,?,?,?,?)',(key,owner,plan,cash,cents))

def balances(db): return list(db.execute('SELECT owner,plan,planned,received,expired,pending FROM r5_balances ORDER BY owner,plan'))
def snapshot(db): return (list(db.execute('SELECT * FROM ledger ORDER BY id')),list(db.execute('SELECT * FROM r5_links ORDER BY event')),balances(db))

def contract(path,sql):
    def connect():
        db=sqlite3.connect(path);db.execute('PRAGMA foreign_keys=ON');check(db.execute('PRAGMA foreign_keys').fetchone()==(1,),'FKs disabled');return db
    passed=[]
    def yes(test,label): check(test,label);passed.append(label)
    db=connect()
    try:
        define(db)
        for pos,(key,owner,kind,amount) in enumerate([('p1',1,'PLANNED',600),('p2',1,'PLANNED',600),('p3',2,'PLANNED',600),('spend',1,'EXPENSE',2000)]):row(db,key,owner,kind,amount,pos)
        db.commit();db.executescript(sql)
        yes(balances(db)==[(1,'p1',600,0,0,600),(1,'p2',600,0,0,600),(2,'p3',600,0,0,600)],'three independent pending rows')
        with db: row(db,'cash4',1,'INCOME',400,4);link(db,'first',1,'p2','cash4',400)
        target=[(1,'p1',600,0,0,600),(1,'p2',600,400,0,200),(2,'p3',600,0,0,600)]
        yes(balances(db)==target,'only second same-amount plan received 400 cents');db.close();db=connect()
        yes(balances(db)==target,'close and reopen exact persisted rows')
        def cash():return db.execute("SELECT sum(CASE WHEN kind='EXPENSE' THEN -cents WHEN kind IN ('INCOME','REFUND') THEN cents ELSE 0 END) FROM ledger WHERE activity_id=1").fetchone()[0]
        yes(cash()==-1600,'first receipt leaves net cash minus 1600 cents')
        def deny(label,fn):
            before=snapshot(db)
            try:
                with db: fn()
            except sqlite3.IntegrityError: pass
            else: raise AssertionError('not refused: '+label)
            yes(before==snapshot(db),label)
        def attempt(key,owner,plan,cents,posted=None):
            row(db,key,owner,'INCOME',cents if posted is None else posted,100);link(db,key,owner,plan,key,cents)
        deny('overpay rolls back both the cash and link',lambda:attempt('over',1,'p2',201))
        deny('other activity cannot claim this plan',lambda:attempt('wrong-owner',2,'p2',100))
        deny('cash amount mismatch rolls back both rows',lambda:attempt('wrong-cents',1,'p2',30,40))
        deny('one cash row cannot pay two plans',lambda:link(db,'replayed',1,'p1','cash4',400))
        deny('wrong type is not a plan',lambda:link(db,'not-plan',1,'spend',None,25))
        deny('no zero event',lambda:link(db,'zero',1,'p2',None,0))
        deny('no fractional cent',lambda:link(db,'fraction',1,'p2',None,0.5))
        deny('no negative cent',lambda:link(db,'negative',1,'p2',None,-4))
        deny('linked cash amount cannot silently change',lambda:db.execute("UPDATE ledger SET cents=399 WHERE id='cash4'"))
        deny('no silent edit of event',lambda:db.execute("UPDATE r5_links SET cents=1 WHERE event='first'"))
        deny('cannot remove linked plan',lambda:db.execute("DELETE FROM ledger WHERE id='p2'"))
        deny('cannot silently replace event',lambda:db.execute("INSERT OR REPLACE INTO r5_links VALUES('first',1,'p1',NULL,2)"))
        with db: row(db,'cash1',1,'INCOME',100,5);link(db,'second',1,'p2','cash1',100)
        before_expiry=cash()
        with db:link(db,'lapsed',1,'p2',None,100)
        yes(before_expiry==cash()==-1500,'expiry does not change real cash')
        yes(balances(db)==[(1,'p1',600,0,0,600),(1,'p2',600,500,100,0),(2,'p3',600,0,0,600)],'two receipts plus expiration close only target')
        actual=db.execute("SELECT sum(CASE WHEN kind='EXPENSE' THEN -cents WHEN kind IN ('INCOME','REFUND') THEN cents ELSE 0 END) FROM ledger WHERE activity_id=1").fetchone()[0]
        yes(actual==-1500,'cash is minus 1500 not affected by expiration or expectation')
        yes(db.execute('PRAGMA integrity_check').fetchall()==[('ok',)] and not db.execute('PRAGMA foreign_key_check').fetchall(),'SQLite integrity and foreign keys')
        return passed
    finally:db.close()

JAVA=r'''import com.supercubegame.pockettodo.*;import java.nio.file.*;import java.util.*;
public class R5Draft {
 static void need(boolean b,String s){if(!b)throw new AssertionError(s);}
 public static void main(String[] a)throws Exception{
  NoteDraftStore d=new NoteDraftStore(Paths.get(a[1]));String base="a".repeat(64);
  NoteDraftStore.Slot target=new NoteDraftStore.Slot(1,"n",null),other=new NoteDraftStore.Slot(2,"n",null);
  if(a[0].equals("save")){d.save(target,"",base,"活动一 · 半篇草稿 🧾");d.save(other,"",base,"活动二 · 私注");return;}
  NoteDraftStore.Record r=d.read(target);need(r.requireBase(base).equals("活动一 · 半篇草稿 🧾"),"target exact after restart");need(d.read(other).requireBase(base).equals("活动二 · 私注"),"sibling");
  try{r.requireBase("b".repeat(64));throw new AssertionError("stale edit accepted");}catch(IllegalStateException good){}
  var pub=new NoteDocument.ShareBlock("n",NoteDocument.Block.image("rule","current_rule","规则",false));var priv=new NoteDocument.ShareBlock("n",NoteDocument.Block.image("ticket","private_receipt","小票",true));var sibling=new NoteDocument.ShareBlock("other",NoteDocument.Block.image("rule","other_image","同名",false));
  var result=NoteDocument.shareAcrossNotes(List.of(priv,sibling,pub),Set.of(pub.key(),priv.key()));need(result.size()==1 && result.get(0)==pub && result.get(0).block.assetId.equals("current_rule"),"private or unselected image escaped");
  try{NoteDocument.shareAcrossNotes(List.of(priv,sibling,pub),Set.of(priv.key()));throw new AssertionError("private-only accepted");}catch(IllegalArgumentException good){}
  System.out.println("R5_JVM draft_readback sibling_isolation stale_base explicit_selection private_only PASS");
 }}'''

def controls():
    sql=SQL.read_text();mutants=[]
    with tempfile.TemporaryDirectory() as td:
        t=Path(td);good=contract(t/'good.db',sql)
        for i,(a,b,reason) in enumerate([
            ('AND p.activity_id=NEW.owner','', 'other activity cannot claim this plan'),
            ('AND c.cents=NEW.cents','', 'cash amount mismatch'),
            ('p.cents - COALESCE','p.cents + COALESCE','overpay rolls back'),
            ('WHERE l.plan=p.id AND l.income IS NOT NULL','WHERE l.owner=p.activity_id AND l.income IS NOT NULL','only second same-amount'),
            ("RAISE(ABORT,'immutable link')","1",'no silent edit of event')]):
            check(sql.count(a)==1,'mutant anchor: '+a);changed=sql.replace(a,b)
            try:contract(t/('bad%d.db'%i),changed)
            except AssertionError as e:
                check(reason in str(e),'unrelated failure: '+str(e));mutants.append(reason)
            else:raise AssertionError('mutation survived: '+reason)
        j=t/'R5Draft.java';j.write_text(JAVA);cc=['javac'] if shutil.which('javac') else ['java','-m','jdk.compiler/com.sun.tools.javac.Main'];subprocess.run([*cc,*(['--release','17'] if shutil.which('javac') else ['-source','17','-target','17']),'-encoding','UTF-8','-d',td,*[str(SRC/(s+'.java')) for s in ('Ledger','NoteDraftStore','NoteDocument')],str(j)],check=True,timeout=60)
        cmd=['java','-cp',td,'R5Draft'];subprocess.run(cmd+['save',str(t/'draft')],check=True,timeout=30);r=subprocess.check_output(cmd+['read',str(t/'draft')],text=True,timeout=30);check(r.strip()=='R5_JVM draft_readback sibling_isolation stale_base explicit_selection private_only PASS','JVM readback missing')
    return {'sqlite':good,'mutants_killed':mutants,'jvm':r.strip(),'scope':'host native-source Java and SQLite fixture; not a device, UI, migration or final share'}

if __name__=='__main__': print(json.dumps(controls(),ensure_ascii=False,indent=2))
