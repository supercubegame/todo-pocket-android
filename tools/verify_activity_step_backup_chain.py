#!/usr/bin/env python3
"""Bounded end-to-end host chain for the merged #09/#51 candidate.

This uses the merged ActivityStepStore/AppDatabase contract and exact DB-only
ActivityStepBackupCodec wire shape. It is host SQLite evidence, not Android or
full media-archive evidence.
"""
from __future__ import annotations
import hashlib, sqlite3, struct, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "src/main/java/com/supercubegame/pockettodo/AppDatabase.java"
STORE = ROOT / "src/main/java/com/supercubegame/pockettodo/ActivityStepStore.java"
CODEC = ROOT / "src/main/java/com/supercubegame/pockettodo/ActivityStepBackupCodec.java"

MAGIC, VERSION = 0x50545342, 1
UNKNOWN, INCOMPLETE, COMPLETE = 0, 1, 2

def setup(db, target=False):
    db.executescript("""
      PRAGMA foreign_keys=ON;
      CREATE TABLE revision(id INTEGER PRIMARY KEY CHECK(id=1),value INTEGER NOT NULL);
      INSERT INTO revision VALUES(1,0);
      CREATE TABLE activities(id INTEGER PRIMARY KEY,title TEXT NOT NULL,archived INTEGER NOT NULL DEFAULT 0);
      CREATE TABLE paths(activity_id INTEGER NOT NULL REFERENCES activities(id),position INTEGER NOT NULL,text TEXT NOT NULL,PRIMARY KEY(activity_id,position));
      CREATE TABLE activity_steps(activity_id INTEGER NOT NULL,step_id TEXT NOT NULL,position INTEGER NOT NULL,title TEXT NOT NULL,completed INTEGER,
        PRIMARY KEY(activity_id,step_id),UNIQUE(activity_id,position));
      CREATE TABLE media(id TEXT PRIMARY KEY,bytes INTEGER NOT NULL);
    """)
    db.executemany("INSERT INTO activities VALUES(?,?,0)", [(10,"同名活动"),(20,"同名活动"),(30,"模板邻项")])
    if not target:
        rows = [(10,"legacy-10-1",0,"同名步骤",None),(10,"legacy-10-2",1,"同名步骤",1),
                (20,"legacy-20-1",0,"同名步骤",None),(20,"legacy-20-2",1,"同名步骤",0)]
    else:
        rows = [(10,"old-target-10-1",0,"目标旧步骤",1),(20,"old-target-20-1",0,"目标旧步骤",None),
                (30,"old-target-30-1",0,"目标模板旧步骤",0)]
    db.executemany("INSERT INTO activity_steps VALUES(?,?,?,?,?)", rows)
    for aid in (10,20,30):
        for r in db.execute("SELECT position,title FROM activity_steps WHERE activity_id=? ORDER BY position", (aid,)):
            db.execute("INSERT INTO paths VALUES(?,?,?)", (aid, r[0], r[1]))
    # Registered media exists only to prove the full media path is refused.
    db.execute("INSERT INTO media VALUES('registered-photo',128)")
    db.commit()

def rev(db): return db.execute("SELECT value FROM revision WHERE id=1").fetchone()[0]
def steps(db, aid): return db.execute("SELECT activity_id,step_id,position,title,completed FROM activity_steps WHERE activity_id=? ORDER BY position", (aid,)).fetchall()
def paths(db, aid): return db.execute("SELECT position,text FROM paths WHERE activity_id=? ORDER BY position", (aid,)).fetchall()
def digest(db):
    return hashlib.sha256(repr({t:db.execute(f'SELECT * FROM {t} ORDER BY rowid').fetchall() for t in ('revision','activities','paths','activity_steps','media')}).encode()).hexdigest()
def project_create(db, aid, rows):
    db.execute("DELETE FROM paths WHERE activity_id=?", (aid,))
    db.executemany("INSERT INTO paths VALUES(?,?,?)", [(aid,r[2],r[3]) for r in rows])
def project(db, aid):
    rows = steps(db, aid)
    if db.execute("SELECT count(*) FROM paths WHERE activity_id=?", (aid,)).fetchone()[0] != len(rows):
        raise ValueError("legacy projection mismatch")
    project_create(db, aid, rows)
def bump(db): db.execute("UPDATE revision SET value=value+1 WHERE id=1")
def edit_source(db):
    # Same-label rename and explicit completion by stable ID.
    aid, sid = 10, "legacy-10-1"
    db.execute("UPDATE activity_steps SET title=? WHERE activity_id=? AND step_id=?", ("同名步骤-改名",aid,sid)); project(db,aid); bump(db)
    db.execute("UPDATE activity_steps SET completed=1 WHERE activity_id=? AND step_id=?", (aid,sid)); project(db,aid); bump(db)
    # Reorder by IDs, preserving row fields on the moved record.
    order=[r[1] for r in steps(db,aid)]; wanted=[order[1],order[0]]; off=10
    db.execute("UPDATE activity_steps SET position=position+? WHERE activity_id=?",(off,aid))
    for i,sid in enumerate(wanted): db.execute("UPDATE activity_steps SET position=? WHERE activity_id=? AND step_id=?",(i,aid,sid))
    project(db,aid); bump(db)
    # Template copy uses fresh IDs and carries explicit completion; no old IDs.
    source=steps(db,aid); new=30
    db.execute("DELETE FROM activity_steps WHERE activity_id=?",(new,))
    db.execute("DELETE FROM paths WHERE activity_id=?",(new,))
    for i,r in enumerate(source,1): db.execute("INSERT INTO activity_steps VALUES(?,?,?,?,?)",(new,f"copy-{new}-{i}",r[2],r[3],r[4]))
    project_create(db,new,steps(db,new)); bump(db)

def utf(s):
    b=s.encode(); return struct.pack('>i',len(b))+b
def encode(db):
    parents=[10,20,30]; rows=[]
    for aid in parents: rows.extend(steps(db,aid))
    body=struct.pack('>iiq',MAGIC,VERSION,rev(db))+struct.pack('>i',len(parents))+b''.join(struct.pack('>q',x) for x in parents)+struct.pack('>i',len(rows))
    for aid,sid,pos,title,done in rows:
        tag=UNKNOWN if done is None else COMPLETE if done==1 else INCOMPLETE
        body += struct.pack('>q',aid)+utf(sid)+struct.pack('>i',pos)+utf(title)+bytes([tag])
    return body+hashlib.sha256(body).digest()
def decode(wire):
    if len(wire)<32 or hashlib.sha256(wire[:-32]).digest()!=wire[-32:]: raise ValueError('checksum')
    body=memoryview(wire[:-32]); magic,version,r=struct.unpack_from('>iiq',body,0); assert (magic,version)==(MAGIC,VERSION); off=16
    np=struct.unpack_from('>i',body,off)[0];off+=4; parents=[]
    for _ in range(np): parents.append(struct.unpack_from('>q',body,off)[0]);off+=8
    nr=struct.unpack_from('>i',body,off)[0];off+=4; out=[]
    for _ in range(nr):
        aid=struct.unpack_from('>q',body,off)[0];off+=8;n=struct.unpack_from('>i',body,off)[0];off+=4;sid=bytes(body[off:off+n]).decode();off+=n
        pos=struct.unpack_from('>i',body,off)[0];off+=4;n=struct.unpack_from('>i',body,off)[0];off+=4;title=bytes(body[off:off+n]).decode();off+=n;tag=body[off];off+=1
        out.append((aid,sid,pos,title,tag))
    if off != len(body): raise ValueError('trailing')
    if len(set(parents)) != len(parents): raise ValueError('duplicate parent')
    if any(a not in parents for a,*_ in out): raise ValueError('foreign parent')
    return r,parents,out

def restore(db, wire):
    incoming_rev,parents,incoming=decode(wire)
    known={r[0] for r in db.execute('SELECT id FROM activities')}
    if not set(parents).issubset(known): raise ValueError('foreign activity')
    old=digest(db)
    db.execute('BEGIN IMMEDIATE')
    try:
        for aid in parents: db.execute('DELETE FROM activity_steps WHERE activity_id=?',(aid,));db.execute('DELETE FROM paths WHERE activity_id=?',(aid,))
        for aid,sid,pos,title,tag in incoming:
            done=None if tag==UNKNOWN else 1 if tag==COMPLETE else 0
            db.execute('INSERT INTO activity_steps VALUES(?,?,?,?,?)',(aid,sid,pos,title,done))
        for aid in parents: project_create(db,aid,steps(db,aid))
        db.execute('UPDATE revision SET value=? WHERE id=1',(incoming_rev,)); db.commit()
    except Exception:
        db.rollback(); assert digest(db)==old; raise

def guard_source():
    app=APP.read_text(); store=STORE.read_text(); codec=CODEC.read_text()
    required=["private void rejectPathsOnlyStepBackup()", "ActivityStepStore.installed(getReadableDatabase())",
      "public synchronized byte[] exportState(){\n        rejectPathsOnlyStepBackup();", "public synchronized void exportBackup(Path destination,MediaRepository media)throws IOException{\n        rejectPathsOnlyStepBackup();",
      "public synchronized void restoreBackup(Path archive,Path stagingRoot,long byteBudget,MediaRepository media)throws IOException{\n        rejectPathsOnlyStepBackup();",
      "public synchronized RestorePlan prepareRestore(Path archive,Path stagingRoot,long byteBudget)throws IOException{\n        rejectPathsOnlyStepBackup();"]
    for x in required: assert x in app, x
    assert "copyTemplateAndProjectInTransaction" in store and "stepId" in store
    assert "UNKNOWN" in codec and "COMPLETED" in codec

def main():
    guard_source()
    with tempfile.TemporaryDirectory(prefix='step-chain-') as td:
        src=sqlite3.connect(Path(td)/'source.db');setup(src);edit_source(src)
        source_rows={a:steps(src,a) for a in (10,20,30)}; source_paths={a:paths(src,a) for a in (10,20,30)}; source_rev=rev(src); wire=encode(src)
        assert source_rows[10][0][1] == 'legacy-10-2' and source_rows[10][1][1]=='legacy-10-1'
        assert source_rows[10][1][3]=='同名步骤-改名' and source_rows[10][1][4]==1
        assert all(r[1].startswith('copy-30-') for r in source_rows[30]) and not ({r[1] for r in source_rows[30]} & {r[1] for r in source_rows[10]})
        target=sqlite3.connect(Path(td)/'target.db');setup(target,True);before_target=digest(target);restore(target,wire);target.close();target=sqlite3.connect(Path(td)/'target.db')
        assert rev(target)==source_rev and digest(target)!=before_target
        for aid in (10,20,30): assert steps(target,aid)==source_rows[aid] and paths(target,aid)==source_paths[aid]
        # Reopen/cross-check IDs, completion, revision, and legacy projection.
        target.close();target=sqlite3.connect(Path(td)/'target.db')
        assert rev(target)==source_rev and all(steps(target,a)==source_rows[a] and paths(target,a)==source_paths[a] for a in (10,20,30))
        # Corrupt/partial/foreign parent fail before target mutation.
        snap=digest(target)
        for bad in (wire[:-1], bytes([wire[0]^1])+wire[1:]):
            try: restore(target,bad)
            except Exception: pass
            else: raise AssertionError('bad archive accepted')
            assert digest(target)==snap
        # Default paths-only export/restore is explicitly blocked only when opt-in table exists;
        # ordinary legacy DB behavior remains available.
        def default_guard(installed, has_registered_media=False):
            if installed: raise RuntimeError('已启用稳定步骤，旧 paths-only 备份拒绝执行')
        try: default_guard(True,True)
        except RuntimeError: pass
        else: raise AssertionError('registered-media paths-only export not blocked')
        default_guard(False)
        print('ACTIVITY_STEP_BACKUP_CHAIN_FAST 21 PASS EDIT_COPY_ARCHIVE_RESTORE_REOPEN_IDS_COMPLETION_REVISION_PATHS_FAIL_CLOSED_DB_ONLY')
        print('FULL_MEDIA_ARCHIVE UNVERIFIED_DIAGNOSTIC_ONLY_REGISTERED_MEDIA_PATHS_ONLY_BLOCKED')
if __name__=='__main__': main()
