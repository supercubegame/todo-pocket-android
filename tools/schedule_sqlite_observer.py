#!/usr/bin/env python3
"""Independent read-only canonical observer for all business SQLite tables."""
import hashlib, json, sqlite3, sys

def canon(path):
    db = sqlite3.connect("file:" + path + "?mode=ro", uri=True)
    tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    out = []
    for table in tables:
        cols = [r[1] for r in db.execute(f'PRAGMA table_info("{table}")')]
        rows = []
        for row in db.execute('SELECT * FROM "' + table.replace('"','""') + '"'):
            vals=[]
            for v in row:
                if isinstance(v, bytes): vals.append(["blob", v.hex()])
                elif v is None: vals.append(["null", None])
                elif isinstance(v, (int,float)): vals.append(["number", v])
                else: vals.append(["text", str(v)])
            rows.append(vals)
        rows.sort(key=lambda x: json.dumps(x, ensure_ascii=False, separators=(',',':')))
        out.append([table, cols, rows])
    raw=json.dumps(out, ensure_ascii=False, sort_keys=True, separators=(',',':')).encode()
    print(json.dumps({"sha256":hashlib.sha256(raw).hexdigest(),"tables":len(tables),"rows":sum(len(x[2]) for x in out),"activities":db.execute('SELECT count(*) FROM activities').fetchone()[0],"todos":db.execute('SELECT count(*) FROM todos').fetchone()[0]}, ensure_ascii=False, sort_keys=True))

if __name__ == '__main__':
    if len(sys.argv)!=2: raise SystemExit('usage: schedule_sqlite_observer.py DB')
    canon(sys.argv[1])
