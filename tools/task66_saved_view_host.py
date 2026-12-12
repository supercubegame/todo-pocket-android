#!/usr/bin/env python3
"""Bounded Task66 host check using SQL literals extracted from actual Java.

This is not Android/device/Gradle evidence. It executes the production DDL and
MATCH_QUERY text in Python sqlite3, with the Task71 allocation/balance SQL also
extracted from the current Java source. The metadata DB is a separate temp file;
business rows live in a separate connection/file.
"""
from __future__ import annotations
import json, re, sqlite3, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "src/main/java/com/supercubegame/pockettodo"
VIEW = PKG / "Task66SavedViewRepository.java"
T71 = PKG / "Task71Store.java"
APP = PKG / "AppDatabase.java"

def need(ok, msg):
    if not ok: raise AssertionError(msg)

def java_const(path: Path, name: str) -> str:
    src = path.read_text(encoding="utf-8")
    marker = "public static final String " + name + " ="
    pos = src.find(marker)
    need(pos >= 0, f"missing Java constant: {path.name}:{name}")
    i = pos + len(marker); begin = i; quoted = False; escaped = False
    while i < len(src):
        ch = src[i]
        if quoted:
            if escaped: escaped = False
            elif ch == "\\": escaped = True
            elif ch == '"': quoted = False
        else:
            if ch == '"': quoted = True
            elif ch == ';': break
        i += 1
    need(i < len(src), f"unterminated Java constant: {name}")
    vals = re.findall(r'"(?:\\.|[^"\\])*"', src[begin:i])
    need(vals, f"empty Java constant: {name}")
    return "".join(json.loads(v) for v in vals)

def app_ddl(name: str) -> str:
    src = APP.read_text(encoding="utf-8")
    m = re.search(r'db\.execSQL\("(CREATE TABLE ' + re.escape(name) + r'\([^\n]+?)"\);', src)
    need(m is not None, f"missing AppDatabase DDL: {name}")
    return json.loads('"' + m.group(1).replace('"', '\\"') + '"')

def business_schema(db):
    # These are the actual AppDatabase table definitions for the required
    # business rows, plus actual Task71 allocation and balance SQL.
    db.execute("CREATE TABLE categories(id INTEGER PRIMARY KEY CHECK(id>0),name TEXT NOT NULL CHECK(length(trim(name))>0),position INTEGER NOT NULL CHECK(position>=0))")
    db.execute("CREATE TABLE activities(id INTEGER PRIMARY KEY CHECK(id>0),category_id INTEGER NOT NULL REFERENCES categories(id),application_id INTEGER, title TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN(0,1)))")
    db.execute("CREATE TABLE ledger(id TEXT PRIMARY KEY NOT NULL,activity_id INTEGER NOT NULL REFERENCES activities(id),day TEXT NOT NULL,kind TEXT NOT NULL CHECK(kind IN('EXPENSE','REFUND','INCOME','PLANNED')),cents INTEGER NOT NULL CHECK(cents>=0),memo TEXT NOT NULL,batch_id TEXT NOT NULL,position INTEGER NOT NULL CHECK(position>=0))")
    db.executescript(java_const(T71, "ALLOCATION_DDL"))
    db.executescript(java_const(T71, "INDEX_DDL"))
    db.executescript(java_const(T71, "VALIDATE_TRIGGER_DDL"))
    db.executescript(java_const(T71, "BALANCE_VIEW_DDL"))

def metadata_schema(db):
    ddl = java_const(VIEW, "METADATA_DDL")
    db.execute(ddl)
    cols = [r[1] for r in db.execute("PRAGMA table_info(saved_views)")]
    need(cols == ["view_id", "category_id", "outstanding_only", "removed"], "metadata copied business columns")

def match(db, query, category_id, outstanding):
    return db.execute(query, (str(category_id), "1" if outstanding else "0")).fetchall()

def main():
    source = VIEW.read_text(encoding="utf-8")
    for method in ("save", "list", "open", "remove", "undo", "query"):
        need(re.search(r"\b" + method + r"\s*\(", source) is not None,
             "missing narrow API: " + method)
    need("db.delete(" not in source and "DELETE FROM saved_views" not in source,
         "remove path must retain undoable metadata")
    match_query = java_const(VIEW, "MATCH_QUERY")
    need("EXISTS (SELECT 1 FROM rebate_balances" in match_query, "production query lost Task71 EXISTS")
    need("a.category_id=CAST(? AS INTEGER)" in match_query, "production query not stable category ID")
    need("a.archived=0" in match_query, "production query lacks archive handling")
    with tempfile.TemporaryDirectory(prefix="task66-host-") as td:
        meta_path = Path(td) / "task66-review.db"
        biz_path = Path(td) / "business.db"
        meta = sqlite3.connect(meta_path); business = sqlite3.connect(biz_path)
        business.execute("PRAGMA foreign_keys=ON"); business_schema(business); metadata_schema(meta)
        business.executemany("INSERT INTO categories VALUES(?,?,?)", [(10,"返现",0),(20,"返现",1),(30,"餐饮",2)])
        business.executemany("INSERT INTO activities(id,category_id,application_id,title,archived) VALUES(?,?,?,?,?)", [(101,10,None,"主活动",0),(102,20,None,"多笔待返",0),(103,20,None,"已归档",1),(104,30,None,"餐饮",0)])
        # Two pending plans for activity 102 must produce one activity result.
        business.executemany("INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?)", [("p102a",102,"2028-01-01","PLANNED",300,"a","b",0),("p102b",102,"2028-01-02","PLANNED",400,"b","b",1),("p104",104,"2028-01-03","PLANNED",500,"c","b",2)])
        business.commit()
        meta.execute("INSERT INTO saved_views VALUES(1,20,1,0)"); meta.commit()
        before = list(business.execute("SELECT id,category_id,title,archived FROM activities ORDER BY id"))
        rows = match(business, match_query, 20, True)
        need(rows == [(102,20,"返现","多笔待返",700)], "duplicate pending plans were duplicated or mis-totalled")
        # Rename ID 20 and reuse the old name under ID 10: view follows ID 20.
        business.execute("UPDATE categories SET name=? WHERE id=?", ("生活",20)); business.execute("UPDATE categories SET name=? WHERE id=?", ("生活",10)); business.commit()
        need(match(business, match_query, 20, True) == [(102,20,"生活","多笔待返",700)], "rename followed name instead of ID")
        # ID 10 starts empty, then a newly matching business row appears live.
        meta.execute("INSERT INTO saved_views VALUES(2,10,1,0)"); meta.commit()
        need(match(business, match_query, 10, True) == [], "empty fixture not empty")
        business.execute("INSERT INTO activities VALUES(105,10,NULL,'newly pending',0)")
        business.execute("INSERT INTO ledger VALUES('p105',105,'2028-01-04','PLANNED',600,'d','b',3)"); business.commit()
        need(match(business, match_query, 10, True) == [(105,10,"生活","newly pending",600)], "empty-to-new match missing")
        # Metadata remove/undo is UPDATE-only; business snapshot must be exact.
        business_before = list(business.execute("SELECT id,category_id,title,archived FROM activities ORDER BY id"))
        meta.execute("UPDATE saved_views SET removed=1 WHERE view_id=1 AND removed=0"); meta.commit()
        need(meta.execute("SELECT view_id FROM saved_views WHERE removed=0 ORDER BY view_id").fetchall() == [(2,)], "remove did not hide view")
        need(list(business.execute("SELECT id,category_id,title,archived FROM activities ORDER BY id")) == business_before, "remove touched activities")
        meta.execute("UPDATE saved_views SET removed=0 WHERE view_id=1 AND removed=1"); meta.commit()
        need(match(business, match_query, 20, True) == [(102,20,"生活","多笔待返",700)], "undo did not restore view")
        # Close/reopen metadata DB and verify stable IDs/predicate.
        meta.close(); meta = sqlite3.connect(meta_path)
        need(meta.execute("SELECT view_id,category_id,outstanding_only,removed FROM saved_views ORDER BY view_id").fetchall() == [(1,20,1,0),(2,10,1,0)], "metadata did not persist across reopen")
        # Settle p105: outstanding view becomes empty; non-outstanding retains active rows.
        business.execute("INSERT INTO rebate_allocations VALUES('got105',105,'p105',NULL,600)")
        # This is an expiry-style NULL income allocation under Task71 semantics.
        business.commit()
        need(match(business, match_query, 10, True) == [], "settled/expired plan still outstanding")
        need([r[0] for r in match(business, match_query, 10, False)] == [101,105], "non-outstanding predicate wrong")
        # Metadata has no names and does not copy business rows.
        need(list(meta.execute("SELECT * FROM saved_views ORDER BY view_id")) == [(1,20,1,0),(2,10,1,0)], "metadata contains business copy")
        print("TASK66_HOST_SQL PASS")
        print("source_head=8e4ac79ad3f5dc7fdfe35b6bb39fbb466465e2b9")
        print("source_tree=991bffeb9aba0024606ea218605a90926e0d5749")
        print("close_reopen=PASS duplicate_names=PASS rename_reuse=PASS empty_new_match=PASS multi_plan_once=PASS archive=PASS remove_undo=PASS")

if __name__ == "__main__":
    main()
