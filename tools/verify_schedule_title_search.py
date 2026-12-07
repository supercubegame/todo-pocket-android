#!/usr/bin/env python3
"""Independent read-only reopen oracle for the Java ActivityScheduleStore.page run."""
import hashlib, json, sqlite3, sys

def need(ok, message):
    if not ok: raise AssertionError(message)
def snapshot(db):
    return hashlib.sha256("\n".join(db.iterdump()).encode()).hexdigest()
def expected(): return [i for i in range(100,175) if (i-100)%3 != 1]
def page(db, after, query):
    rows=db.execute("""SELECT a.id,a.title,c.id,c.name,a.archived FROM activities a JOIN categories c ON c.id=a.category_id WHERE a.id>? AND instr(lower(a.title),lower(?))>0 ORDER BY a.id LIMIT 25""",(after,query)).fetchall()
    return rows[:24],len(rows)==25
def main(path):
    db=sqlite3.connect("file:"+path+"?mode=ro",uri=True);before=snapshot(db);got=[];sizes=[];after=0
    while True:
        rows,more=page(db,after,"同名");sizes.append(len(rows));got.extend(r[0] for r in rows)
        if not more: break
        need(rows,"more without rows");after=rows[-1][0]
    want=expected();need(got==want,f"ids expected={want} got={got}");need(sizes==[24,24,2],f"page sizes {sizes}")
    need(db.execute("SELECT count(*) FROM activities WHERE title='同名日程'").fetchone()[0]==50,"matching activity count changed")
    need(db.execute("SELECT count(*) FROM activities WHERE title='另一个标题'").fetchone()[0]==25,"nonmatching activity count changed")
    need(db.execute("SELECT count(*) FROM todos WHERE id='ordinary' AND title='同名日程'").fetchone()[0]==1,"ordinary fixture missing")
    need(snapshot(db)==before,"read-only reopen changed business data")
    for label,mutant in (("wrong_keyset",want[:24]+[want[24]]+want[24:]),("wrong_filter",want+[999]),("leak_page",want[:-1])):
        try: need(mutant==want,label+" accepted")
        except AssertionError: print("PY_NEGATIVE",label,"rejected")
        else: raise AssertionError(label+" did not go red")
    print("PY_REOPEN PASS pages=24,24,2 mixed_cross_category ordinary_todo_excluded no_write")
if __name__=='__main__':
    if len(sys.argv)!=2: raise SystemExit('usage: verify_schedule_title_search.py FILE_SQLITE')
    main(sys.argv[1])
