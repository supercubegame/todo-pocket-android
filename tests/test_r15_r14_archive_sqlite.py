#!/usr/bin/env python3
"""Positive integration guard for replay row shape using real R14 archives.

This does not fabricate an R15 pass: it only proves that the changed-body
replay's `_target` and revision indexing agree with the actual API26/API34 R14
SQLite observations. R15 UI/draft conflict semantics remain unrun.
"""
from __future__ import annotations
import sqlite3, sys, tempfile, zipfile, types
mod=types.ModuleType("r5_import_control"); mod.APP="com.supercubegame.pockettodo.v12.preview"; sys.modules["r5_import_control"]=mod
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))
# R14 tool imports are available in a complete clone; this test only imports
# the replay building block, not a replacement replay implementation.
from r15_changed_body_replay import _target


def load(path: Path):
    with zipfile.ZipFile(path) as z, tempfile.TemporaryDirectory() as td:
        names=[n for n in z.namelist() if n.endswith("photo/daily-draft/pocket-v12.db") or n.endswith("photo/daily-ledger/pocket-v12.db") or n.endswith("photo/saved/pocket-v12.db")]
        assert names, f"no R14 SQLite observations in {path}"
        out=[]
        for name in sorted(names):
            f=Path(td)/Path(name).name; f.write_bytes(z.read(name))
            db=sqlite3.connect(f)
            rows=db.execute("SELECT note_id,id,position,kind,text,asset_id,caption,private,original_asset_id FROM blocks ORDER BY rowid").fetchall()
            rev=db.execute("SELECT id,value FROM revision ORDER BY id").fetchall()
            notes=db.execute("SELECT id,activity_id,title FROM notes ORDER BY rowid").fetchall()
            assert rev and rev[0][0]==1 and isinstance(rev[0][1],int)
            # Exercise the actual replay selector against the actual archived row shape.
            note, block = rows[-1][0], rows[-1][1]
            selected=_target({"blocks":rows},note,block)
            assert selected[0]==note and selected[1]==block and selected[4]==rows[-1][4]
            assert any(n[0]==note for n in notes)
            out.append((name,rev[0][1],selected[4]))
            db.close()
        return out

if __name__ == "__main__":
    args=sys.argv[1:]
    if len(args)!=2: raise SystemExit("usage: test_r15_r14_archive_sqlite.py r14d26.zip r14d34.zip")
    results=[load(Path(x)) for x in args]
    assert all(results), "empty archive integration result"
    print("PASS: R14 archived API26/API34 SQLite row shape + _target/revision integration")
