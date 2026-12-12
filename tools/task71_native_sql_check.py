#!/usr/bin/env python3
"""Extract Task71Store Java SQL constants and exercise them on a nonempty SQLite fixture.
This is a host SQL-path check, not a replacement for Android Java/device testing.
"""
import json, re, sqlite3, tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
JAVA=ROOT/'src/main/java/com/supercubegame/pockettodo/Task71Store.java'
NAMES=['ALLOCATION_DDL','INDEX_DDL','VALIDATE_TRIGGER_DDL','IMMUTABLE_UPDATE_DDL','APPEND_ONLY_DELETE_DDL','PROTECT_LINKED_LEDGER_DDL','BALANCE_VIEW_DDL']

def java_string_literals(text):
    out=[]; i=0
    while i<len(text):
        if text[i]=='"':
            i+=1; buf=[]
            while i<len(text):
                if text[i]=='"': i+=1; break
                if text[i]=='\\':
                    i+=1
                    if i>=len(text): raise AssertionError('unterminated Java escape')
                    esc=text[i]; buf.append({'n':'\n','r':'\r','t':'\t'}.get(esc,esc)); i+=1
                else: buf.append(text[i]); i+=1
            out.append(''.join(buf))
        else: i+=1
    return out

def extract(name):
    source=JAVA.read_text()
    marker=f'public static final String {name} ='
    start=source.index(marker)+len(marker); end=start; quote=False; escaped=False
    while end<len(source):
        ch=source[end]
        if quote and escaped: escaped=False
        elif quote and ch=='\\': escaped=True
        elif ch=='"': quote=not quote
        elif ch==';' and not quote: break
        end+=1
    return ''.join(java_string_literals(source[start:end]))

def main():
    ddl={name:extract(name) for name in NAMES}
    db=sqlite3.connect(':memory:'); db.execute('PRAGMA foreign_keys=ON')
    # Nonempty v1.2-shaped ledger fixture: historical rows exist before the
    # extracted candidate SQL is applied.
    db.executescript('''
      CREATE TABLE activities(id INTEGER PRIMARY KEY, archived INTEGER NOT NULL);
      CREATE TABLE batches(id TEXT PRIMARY KEY,payload BLOB,revision INTEGER,undone INTEGER);
      CREATE TABLE ledger(id TEXT PRIMARY KEY,activity_id INTEGER,day TEXT,kind TEXT,cents INTEGER,memo TEXT,batch_id TEXT,position INTEGER,FOREIGN KEY(activity_id) REFERENCES activities(id));
      INSERT INTO activities VALUES(100,0),(200,0);
      INSERT INTO batches VALUES('seed-a',x'01',1,0),('seed-b',x'02',1,0);
      INSERT INTO ledger VALUES('plan-a1',100,'2024-01-01','PLANNED',600,'six','seed-a',0);
      INSERT INTO ledger VALUES('plan-a2',100,'2024-01-01','PLANNED',600,'six','seed-a',1);
      INSERT INTO ledger VALUES('plan-b',200,'2024-01-01','PLANNED',600,'six','seed-b',0);
    ''')
    for name in NAMES: db.execute(ddl[name])
    db.execute("INSERT INTO batches VALUES('cash-a',x'03',2,0)")
    db.execute("INSERT INTO ledger VALUES('income-a',100,'2024-02-01','INCOME',400,'receipt','cash-a',0)")
    db.execute("INSERT INTO rebate_allocations VALUES('event-a',100,'plan-a2','income-a',400)")
    db.execute("INSERT INTO rebate_allocations VALUES('expiry-a',100,'plan-a2',NULL,100)")
    balances=db.execute('SELECT * FROM rebate_balances ORDER BY planned_ledger_id').fetchall()
    assert balances==[(100,'plan-a1',600,0,0,600),(100,'plan-a2',600,400,100,100),(200,'plan-b',600,0,0,600)], balances
    db.commit()
    before=db.execute('SELECT count(*) FROM ledger').fetchone()[0]
    db.execute('BEGIN')
    try:
        db.execute("INSERT INTO batches VALUES('bad',x'04',3,0)")
        db.execute("INSERT INTO ledger VALUES('bad-income',200,'2024-02-01','INCOME',101,'bad','bad',0)")
        db.execute("INSERT INTO rebate_allocations VALUES('bad-event',200,'plan-a2','bad-income',101)")
    except sqlite3.IntegrityError: db.rollback()
    else: raise AssertionError('cross-owner/over-credit SQL accepted')
    assert db.execute('SELECT count(*) FROM ledger').fetchone()[0]==before
    assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    print(json.dumps({'java_source':str(JAVA),'extracted_constants':NAMES,'fixture_nonempty':True,'balances':balances,'rollback_ledger_count':before,'integrity':'ok'},indent=2))

if __name__=='__main__': main()
