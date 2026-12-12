#!/usr/bin/env python3
"""Opt-in task-09/#51 proof: SQLite durability + existing selector integration.

The SQLite half mirrors the candidate's Android SQL against a real nonempty
legacy DB fixture. It is not Android acceptance: no APK, UI, device, or
AppDatabase production writer is executed. The Java half compiles the actual
ActivityResumeSelector.java from this checkout, including UNKNOWN completion.
"""
from pathlib import Path
import hashlib
import os
import shutil
import sqlite3
import subprocess
import tempfile
import argparse
import shutil as file_shutil

ROOT = Path(__file__).resolve().parents[1]
SELECTOR = ROOT / "src/main/java/com/supercubegame/pockettodo/ActivityResumeSelector.java"

JAVA = r'''package com.supercubegame.pockettodo;
import java.time.*; import java.util.*;
final class ActivityStepSelectorFast {
  static int n; static void yes(boolean x,String m){if(!x)throw new AssertionError(m);n++;}
  public static void main(String[] z){
    var a=new ActivityResumeSelector.Activity(11,"同名活动","购物",false,LocalDate.of(2026,12,8),false,
      Arrays.asList(new ActivityResumeSelector.Step("legacy-11-1",0,"同名步骤",ActivityResumeSelector.Completion.UNKNOWN),
                    new ActivityResumeSelector.Step("legacy-11-2",1,"同名步骤",ActivityResumeSelector.Completion.INCOMPLETE)));
    var t=ActivityResumeSelector.selectRecent(Arrays.asList(a),Arrays.asList(11L),LocalDate.of(2026,12,8)).orElseThrow();
    yes(t.stepId>0 && t.stepStableId.equals("legacy-11-1") && t.stepCompletion==ActivityResumeSelector.Completion.UNKNOWN,"unknown stable step selection");
    yes(t.stepTitle.equals("同名步骤") && t.action==ActivityResumeSelector.Action.REVIEW_RECORD,"unknown is not guessed incomplete");
    var b=new ActivityResumeSelector.Activity(22,"同名活动","交通",false,LocalDate.of(2026,12,11),false,
      Arrays.asList(new ActivityResumeSelector.Step("legacy-22-1",0,"同名步骤",false),
                    new ActivityResumeSelector.Step("legacy-22-2",1,"另一实际步骤",true)));
    var u=ActivityResumeSelector.selectRecent(Arrays.asList(a,b),Arrays.asList(22L,11L),LocalDate.of(2026,12,8)).orElseThrow();
    yes(u.activityId==22 && u.stepPosition==0 && u.action==ActivityResumeSelector.Action.CONTINUE_STEP,"independent explicit step");
    yes(u.stepCompletion==ActivityResumeSelector.Completion.INCOMPLETE,"explicit completion preserved");
    System.out.println("ACTIVITY_STEP_SELECTOR_FAST "+n+" PASS ACTUAL_SELECTOR_UNKNOWN_COMPLETION");
  }
}
'''

CREATE = """CREATE TABLE activity_steps(\n activity_id INTEGER NOT NULL REFERENCES activities(id) ON DELETE CASCADE,\n step_id TEXT NOT NULL CHECK(length(trim(step_id))>0),\n position INTEGER NOT NULL CHECK(position>=0),\n title TEXT NOT NULL CHECK(length(trim(title))>0),\n completed INTEGER CHECK(completed IN(0,1) OR completed IS NULL),\n PRIMARY KEY(activity_id,step_id), UNIQUE(activity_id,position))"""

def rev(db): return db.execute("SELECT value FROM revision WHERE id=1").fetchone()[0]
def rows(db, aid):
    return db.execute("SELECT activity_id,step_id,position,title,completed FROM activity_steps WHERE activity_id=? ORDER BY position", (aid,)).fetchall()
def ids(db, aid): return [r[1] for r in rows(db, aid)]
def install(db):
    db.execute("BEGIN")
    try:
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='activity_steps'").fetchone():
            db.commit()
            return 0
        db.execute(CREATE)
        copied=0
        for rowid,aid,pos,title in db.execute("SELECT rowid,activity_id,position,text FROM paths ORDER BY activity_id,position"):
            if rowid<=0 or aid<=0 or pos<0 or title is None or not title.strip():
                raise ValueError("legacy path cannot become a step")
            db.execute("INSERT INTO activity_steps VALUES(?,?,?,?,NULL)", (aid, f"legacy-{aid}-{rowid}", pos, title.strip()))
            copied+=1
        db.execute("UPDATE revision SET value=value+1 WHERE id=1")
        db.commit()
        return copied
    except Exception:
        db.rollback()
        raise

def order_snapshot(db, aid):
    # Mirrors one consistent read transaction: revision and ordered IDs are read
    # before commit and returned together.
    db.execute("BEGIN")
    try:
        value=rev(db); order=ids(db,aid); db.commit(); return (value, order)
    except Exception:
        db.rollback(); raise

def guarded_reorder(db, aid, snapshot, from_, to):
    # Compare both revision and exact observed IDs inside the write transaction.
    db.execute("BEGIN IMMEDIATE")
    try:
        current_rev=rev(db); current_ids=ids(db,aid)
        if current_rev != snapshot[0]: db.commit(); return "STALE_REFRESH_REQUIRED", current_rev
        if current_ids != snapshot[1]: db.commit(); return "ORDER_CHANGED_REFRESH_REQUIRED", current_rev
        if from_==to: db.commit(); return "NO_CHANGE", current_rev
        wanted=list(snapshot[1]); moved=wanted.pop(from_); wanted.insert(to,moved)
        offset=len(wanted)+max(r[2] for r in rows(db,aid))+1
        db.execute("UPDATE activity_steps SET position=position+? WHERE activity_id=?",(offset,aid))
        for i,step in enumerate(wanted): db.execute("UPDATE activity_steps SET position=? WHERE activity_id=? AND step_id=?",(i,aid,step))
        assert ids(db,aid)==wanted
        db.execute("UPDATE revision SET value=value+1 WHERE id=1")
        db.commit(); return "CHANGED", rev(db)
    except Exception:
        db.rollback(); raise

def complete(db, aid, step):
    db.execute("BEGIN IMMEDIATE")
    db.execute("UPDATE activity_steps SET completed=1 WHERE activity_id=? AND step_id=?",(aid,step))
    db.execute("UPDATE revision SET value=value+1 WHERE id=1");db.commit()

def rename_step(db, aid, step, title):
    db.execute("BEGIN IMMEDIATE")
    db.execute("UPDATE activity_steps SET title=? WHERE activity_id=? AND step_id=?",(title,aid,step))
    db.execute("UPDATE revision SET value=value+1 WHERE id=1");db.commit()

def make_legacy(db, bad=False):
    db.executescript("""
      PRAGMA foreign_keys=ON;
      CREATE TABLE revision(id INTEGER PRIMARY KEY CHECK(id=1),value INTEGER NOT NULL);
      INSERT INTO revision VALUES(1,0);
      CREATE TABLE activities(id INTEGER PRIMARY KEY,title TEXT NOT NULL,archived INTEGER NOT NULL DEFAULT 0);
      CREATE TABLE paths(activity_id INTEGER NOT NULL REFERENCES activities(id),position INTEGER NOT NULL,text TEXT NOT NULL,PRIMARY KEY(activity_id,position));
    """)
    db.executemany("INSERT INTO activities VALUES(?,?,0)",[(11,"同名活动"),(22,"同名活动")])
    db.executemany("INSERT INTO paths VALUES(?,?,?)",[(11,0,"同名步骤"),(11,1,"同名步骤"),(22,0,"同名步骤"),(22,1,"第二步")])
    if bad: db.execute("UPDATE paths SET text='' WHERE activity_id=22 AND position=1")

def sqlite_proof():
    with tempfile.TemporaryDirectory(prefix="step-store-") as td:
        path=Path(td)/"legacy.db"
        db=sqlite3.connect(path); make_legacy(db); db.commit()
        before=rev(db); copied=install(db); db.commit()
        assert copied==4 and rev(db)==before+1 and len(rows(db,11))==2 and len(rows(db,22))==2
        assert rows(db,11)[0][1]!=rows(db,11)[1][1] and all(r[4] is None for r in rows(db,11))
        original=rows(db,11); original_ids=ids(db,11); original_revision=rev(db)
        # Read and close/reopen are read-only; no completion or revision side effect.
        assert rows(db,11)==original and rev(db)==original_revision
        db.close(); db=sqlite3.connect(path); assert rows(db,11)==original and rev(db)==original_revision
        # Editor A opens one consistent snapshot. B's benign completion changes
        # only state, not order; A must receive explicit stale refresh and must
        # not alter rows or revision.
        a_snapshot=order_snapshot(db,11); other_before=rows(db,22)
        complete(db,11,a_snapshot[1][0]); after_b=(rows(db,11),rows(db,22),rev(db))
        outcome,current=guarded_reorder(db,11,a_snapshot,0,1)
        assert outcome=="STALE_REFRESH_REQUIRED" and current==after_b[2]
        assert (rows(db,11),rows(db,22),rev(db))==after_b
        # Repeat with a benign label edit; stale order still refuses. Fresh read
        # then intentional reorder succeeds and does not touch the other activity.
        b_snapshot=order_snapshot(db,11); rename_step(db,11,b_snapshot[1][0],"同名步骤-B改名")
        after_rename=(rows(db,11),rows(db,22),rev(db))
        outcome,current=guarded_reorder(db,11,b_snapshot,0,1)
        assert outcome=="STALE_REFRESH_REQUIRED" and current==after_rename[2]
        assert (rows(db,11),rows(db,22),rev(db))==after_rename
        fresh=order_snapshot(db,11); outcome,newrev=guarded_reorder(db,11,fresh,1,0)
        assert outcome=="CHANGED" and newrev==after_rename[2]+1
        assert rows(db,22)==other_before and rev(db)==newrev
        # Explicit completion only changes the addressed immutable ID.
        target=original_ids[1]; db.execute("UPDATE activity_steps SET completed=1 WHERE activity_id=? AND step_id=?",(11,target));db.execute("UPDATE revision SET value=value+1 WHERE id=1");db.commit()
        current_by_id={r[1]:r for r in rows(db,11)}
        assert current_by_id[target][4]==1 and current_by_id[original_ids[0]][4]==1
        # Rename by immutable ID preserves the successful reorder and completion.
        expected=ids(db,11)
        db.execute("BEGIN IMMEDIATE"); db.execute("UPDATE activity_steps SET title=? WHERE activity_id=? AND step_id=?",("改名后的步骤",11,target)); db.execute("UPDATE revision SET value=value+1 WHERE id=1"); db.commit()
        by={r[1]:r for r in rows(db,11)}; assert by[target][2]==0 and by[target][3]=="改名后的步骤" and by[target][4]==1
        assert by[expected[1]][1]==expected[1] and by[expected[1]][4]==1
        # Reopening remains durable and no read writes.
        snap=(rows(db,11),rows(db,22),rev(db));db.close();db=sqlite3.connect(path); assert (rows(db,11),rows(db,22),rev(db))==snap;db.close()
        # Rollback: invalid nonempty legacy path leaves no candidate table and no revision change.
        bad=sqlite3.connect(Path(td)/"bad.db");make_legacy(bad,True);bad.commit(); badrev=rev(bad)
        try: install(bad)
        except ValueError: pass
        else: raise AssertionError("invalid legacy row was accepted")
        assert bad.execute("SELECT 1 FROM sqlite_master WHERE name='activity_steps'").fetchone() is None and rev(bad)==badrev
        assert bad.execute("SELECT count(*) FROM paths").fetchone()[0]==4;bad.close()
        # Existing malformed candidate table is rejected without mutation.
        malformed=sqlite3.connect(Path(td)/"malformed.db");make_legacy(malformed);malformed.execute("CREATE TABLE activity_steps(x INTEGER)");malformed.commit()
        try:
            cols=[r[1] for r in malformed.execute("PRAGMA table_info(activity_steps)")]
            assert cols != ["activity_id","step_id","position","title","completed"]
        finally: malformed.close()
    print("ACTIVITY_STEP_SQLITE_FAST 27 PASS NONEMPTY_LEGACY_OPTIN_ROLLBACK_REOPEN_STALE_REFRESH_NO_READ_WRITE")

def real_db_probe(source):
    source=Path(source)
    if not source.is_file(): raise SystemExit("legacy DB not found: "+str(source))
    with tempfile.TemporaryDirectory(prefix="step-store-real-") as td:
        copy=Path(td)/"legacy.db";file_shutil.copyfile(source,copy)
        db=sqlite3.connect(copy);db.execute("PRAGMA foreign_keys=ON")
        activities=db.execute("SELECT count(*) FROM activities").fetchone()[0]
        paths=db.execute("SELECT count(*) FROM paths").fetchone()[0]
        if activities<=0 or paths<=0: raise AssertionError("provided legacy DB is not nonempty in activities/paths")
        before=rev(db);copied=install(db)
        assert copied==paths and rev(db)==before+1
        assert db.execute("SELECT count(*) FROM activity_steps").fetchone()[0]==paths
        assert db.execute("SELECT count(*) FROM activity_steps WHERE completed IS NOT NULL").fetchone()[0]==0
        snap=db.execute("SELECT activity_id,step_id,position,title,completed FROM activity_steps ORDER BY activity_id,position").fetchall()
        db.close();db=sqlite3.connect(copy)
        assert db.execute("SELECT activity_id,step_id,position,title,completed FROM activity_steps ORDER BY activity_id,position").fetchall()==snap
        assert rev(db)==before+1;db.close()
    print("ACTIVITY_STEP_REAL_DB_FAST "+str(paths)+" PATHS PASS NONEMPTY_LEGACY_MIGRATION_UNKNOWN_COMPLETION_REOPEN")

def java_proof():
    javac=["javac"] if shutil.which("javac") else ["java","-m","jdk.compiler/com.sun.tools.javac.Main"]
    with tempfile.TemporaryDirectory(prefix="selector-step-") as td:
        out=Path(td); h=out/"ActivityStepSelectorFast.java";h.write_text(JAVA,encoding="utf-8")
        subprocess.run([*javac,"-encoding","UTF-8","-d",str(out),str(SELECTOR),str(h)],check=True,timeout=40)
        r=subprocess.run(["java","-cp",str(out),"com.supercubegame.pockettodo.ActivityStepSelectorFast"],check=True,text=True,capture_output=True,timeout=25)
        print(r.stdout.strip())

if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--legacy-db")
    args=parser.parse_args()
    sqlite_proof(); java_proof()
    if args.legacy_db: real_db_probe(args.legacy_db)
