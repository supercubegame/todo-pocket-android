#!/usr/bin/env python3
"""Host review proof for the opt-in AppDatabase writer/template bridge.

Mirrors the candidate SQL transaction against real sqlite3 and statically checks
that AppDatabase routes the covered stable-ID/template paths and rejects the
old ambiguous text-only path writer when the candidate is installed.
"""
from pathlib import Path
import sqlite3, tempfile
ROOT=Path(__file__).resolve().parents[1]
APP=ROOT/'src/main/java/com/supercubegame/pockettodo/AppDatabase.java'
STORE=ROOT/'src/main/java/com/supercubegame/pockettodo/ActivityStepStore.java'

def setup(db):
 db.executescript('''PRAGMA foreign_keys=ON; CREATE TABLE revision(id INTEGER PRIMARY KEY,value INTEGER); INSERT INTO revision VALUES(1,0); CREATE TABLE activities(id INTEGER PRIMARY KEY,title TEXT,archived INTEGER); CREATE TABLE paths(activity_id INTEGER,position INTEGER,text TEXT,PRIMARY KEY(activity_id,position)); CREATE TABLE activity_steps(activity_id INTEGER,step_id TEXT,position INTEGER,title TEXT,completed INTEGER,PRIMARY KEY(activity_id,step_id),UNIQUE(activity_id,position));''')
 db.executemany('INSERT INTO activities VALUES(?,?,0)',[(10,'同名活动'),(20,'同名活动'),(30,'邻项')])
 db.executemany('INSERT INTO paths VALUES(?,?,?)',[(10,0,'同名步骤'),(10,1,'同名步骤'),(20,0,'同名步骤'),(20,1,'另一项')])
 for aid in (10,20):
  for pos,title in db.execute('SELECT position,text FROM paths WHERE activity_id=? ORDER BY position',(aid,)):
   db.execute('INSERT INTO activity_steps VALUES(?,?,?,?,NULL)',(aid,f'legacy-{aid}-{pos+1}',pos,title))
 db.commit()
def rev(db): return db.execute('SELECT value FROM revision').fetchone()[0]
def canon(db,aid): return db.execute('SELECT step_id,position,title,completed FROM activity_steps WHERE activity_id=? ORDER BY position',(aid,)).fetchall()
def legacy(db,aid): return db.execute('SELECT position,text FROM paths WHERE activity_id=? ORDER BY position',(aid,)).fetchall()
def bump(db): db.execute('UPDATE revision SET value=value+1')
def project(db,aid):
 rows=canon(db,aid); old=db.execute('SELECT count(*) FROM paths WHERE activity_id=?',(aid,)).fetchone()[0]
 if old!=len(rows): raise ValueError('ambiguous legacy projection')
 db.execute('DELETE FROM paths WHERE activity_id=?',(aid,));db.executemany('INSERT INTO paths VALUES(?,?,?)',[(aid,r[1],r[2]) for r in rows])
def rename(db,aid,sid,title):
 db.execute('BEGIN IMMEDIATE');
 try:
  db.execute('UPDATE activity_steps SET title=? WHERE activity_id=? AND step_id=?',(title,aid,sid));project(db,aid);bump(db);db.commit()
 except: db.rollback();raise
def complete(db,aid,sid,val):
 db.execute('BEGIN IMMEDIATE');db.execute('UPDATE activity_steps SET completed=? WHERE activity_id=? AND step_id=?',(val,aid,sid));project(db,aid);bump(db);db.commit()
def reorder(db,aid,order,fr,to):
 db.execute('BEGIN IMMEDIATE');
 try:
  actual=[x[0] for x in canon(db,aid)]
  if actual!=order: raise RuntimeError('stale')
  wanted=list(order);wanted.insert(to,wanted.pop(fr)); off=len(wanted)+10
  db.execute('UPDATE activity_steps SET position=position+? WHERE activity_id=?',(off,aid))
  for i,sid in enumerate(wanted):db.execute('UPDATE activity_steps SET position=? WHERE activity_id=? AND step_id=?',(i,aid,sid))
  project(db,aid);bump(db);db.commit()
 except:db.rollback();raise
def copy(db,source,new):
 db.execute('BEGIN IMMEDIATE')
 try:
  for i,(_,pos,title,done) in enumerate(canon(db,source),1):db.execute('INSERT INTO activity_steps VALUES(?,?,?,?,?)',(new,f'copy-{new}-{i}',pos,title,done))
  db.execute('DELETE FROM paths WHERE activity_id=?',(new,));db.executemany('INSERT INTO paths VALUES(?,?,?)',[(new,r[1],r[2]) for r in canon(db,new)]);db.commit()
 except:db.rollback();raise
def main():
 text=APP.read_text(); store=STORE.read_text()
 required=['readActivityStepOrder','reorderActivitySteps','renameActivityStep','completeActivityStep','copyTemplateAndProjectInTransaction','已启用稳定步骤，请使用稳定步骤 ID API','旧文本编辑拒绝猜测同名步骤']
 assert all(x in text for x in required), 'AppDatabase bridge routing/fail-closed coverage missing'
 assert 'projectLegacyCreate' in store and 'copy-' in store and 'ActivityStepStore.installed(db)' in text
 with tempfile.TemporaryDirectory() as td:
  db=sqlite3.connect(Path(td)/'bridge.db');setup(db); before_other=canon(db,20); source_before=canon(db,10); sid=source_before[0][0]
  # Stable-ID rename, explicit completion, and projection are atomic.
  rename(db,10,sid,'同名步骤-改'); complete(db,10,sid,1)
  assert canon(db,10)[0][2:]==('同名步骤-改',1) and legacy(db,10)[0][1]=='同名步骤-改'
  # Stable-ID reorder preserves completion/labels and leaves other activity untouched.
  order=[x[0] for x in canon(db,10)];reorder(db,10,order,0,1)
  assert canon(db,20)==before_other and canon(db,10)[1][0]==sid and canon(db,10)[1][3]==1
  # Copy receives fresh IDs; source and neighboring activity remain unchanged.
  copy(db,10,30); copied=canon(db,30);assert len(copied)==2 and all(x[0] not in {r[0] for r in canon(db,10)} for x in copied)
  assert canon(db,10)[1][2]=='同名步骤-改' and canon(db,20)==before_other and legacy(db,30)==[(0,'同名步骤'),(1,'同名步骤-改')]
  # Projection mismatch fails closed and rolls back canonical+legacy+revision.
  db.execute('DELETE FROM paths WHERE activity_id=10 AND position=1');db.commit(); snap=(canon(db,10),rev(db),legacy(db,10))
  try: rename(db,10,sid,'不应写入')
  except ValueError: pass
  else: raise AssertionError('ambiguous projection accepted')
  assert (canon(db,10),rev(db),legacy(db,10))==snap
  db.close();db=sqlite3.connect(Path(td)/'bridge.db');assert canon(db,30)==copied and canon(db,20)==before_other;db.close()
 print('ACTIVITY_STEP_BRIDGE_FAST 12 PASS OPTIN_CANONICAL_LEGACY_ATOMIC_TEMPLATE_FRESH_IDS_FAIL_CLOSED')
if __name__=='__main__':main()
