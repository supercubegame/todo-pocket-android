#!/usr/bin/env python3
"""Synthetic native multi-note export. No receiver, OCR, real photos or LMK claim."""
import ast
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import time
import xml.etree.ElementTree as ET
import zipfile
import verify_note_management as note_management

SCOPE = "NATIVE_TWO_NOTE_TEXT_SAF_NOT_OCR_RECEIVER_OR_PROCESS_LOSS"
FORMATS = (("MARKDOWN", "Markdown图片包", "PocketTodo-notes.zip"),
           ("PDF", "PDF", "PocketTodo-notes.pdf"),
           ("PNG_ZIP", "分段PNG图片包", "PocketTodo-pages.zip"))
STEPS = ["ui_created_second_note", "empty_note_selection_blocked",
         "note_cancel_preserves_state", "content_cancel_preserves_state"]
PER_FORMAT = ["explicit_reverse_clicks_private_excluded", "empty_content_blocked",
              "unchecked_save_blocked", "picker_cancel_preserves_state", "saved_and_independently_read",
              "all_tables_media_unchanged", "same_revision_second_note_privacy",
              "stale_publication_refused", "stale_refusal_preserves_state", "privacy_fixture_restored"]
LABELS = STEPS + [step + "_" + kind for kind, _, _ in FORMATS for step in PER_FORMAT]
EXPECTED = "# Pocket Todo\n\nSecond edited\n\nBatchsecond\n\n"
SUMMARY_LABELS = ["all_same_title_and_empty_notes", "second_activity_isolated",
                  "restart_all_notes", "restart_second_activity",
                  "same_revision_privacy", "newly_private_text_hidden",
                  "privacy_fixture_restored", "all_tables_media_unchanged"]
RENAME_LABELS = ["cancel_readonly", "blank_blocked_readonly", "same_title_noop",
                 "same_title_target_only", "restart_title_persisted", "duplicate_title_allowed"]
DELETE_UI_LABELS = ["preview_exact_identity_counts", "cancel_readonly", "unchecked_blocked_readonly",
                    "process_loss_readonly", "fresh_preview_unchecked", "same_title_target_only",
                    "all_media_preserved", "restart_deletion_and_sibling_persisted"]
DELETE_UI_SCOPE = "NATIVE_NOTE_DELETE_EXACT_ID_CONSENT_FORCE_STOP_RESTART_NOT_LMK"
ORDER_UI_LABELS = ["boundary_controls", "singleton_disabled_readonly",
                   "same_title_up_exact_state", "restart_up_summary_order",
                   "same_title_down_exact_state", "restart_down_summary_order",
                   "original_order_restored_two_revisions", "all_media_preserved"]
ORDER_UI_SCOPE = "NATIVE_NOTE_ORDER_STABLE_ID_FORCE_STOP_RESTART_NOT_LMK"

EDITOR_ORDER_LABELS = ["up_fresh_default_first", "up_picker_order_cancel_readonly",
                       "up_same_title_identity_readonly", "down_fresh_default_first",
                       "down_picker_order_cancel_readonly", "down_same_title_identity_readonly"]
EDITOR_ORDER_SCOPE = "NATIVE_REORDER_EDITOR_INDEXED_PICKER_DISTINCT_BODY_WITNESS_NOT_LMK"


def editor_picker_check(rows, actual):
    assert rows and len({r[0] for r in rows}) == len(rows)
    expected = [str(i+1)+". "+row[2] for i, row in enumerate(rows)]
    assert actual == expected, "editor picker order, membership or duplicate entry differs"


def editor_selection_check(data, owner, note, observed):
    # This is a discriminating visible body witness, not exhaustive/offscreen body validation.
    rows = [r for r in data["notes"] if r[1] == owner]
    ids = [r[0] for r in rows]
    assert note in ids and len(ids) == len(set(ids))
    index = ids.index(note)
    expected_header = rows[index][2]+" · "+str(index+1)+" / "+str(len(rows))
    headers = [n.get("text") for n in observed if n.get("content-desc") == "note-current"]
    assert headers == [expected_header], "editor selected title/index differs"
    blocks = sorted((r for r in data["blocks"] if r[0] == note), key=lambda r: r[2])
    empty = [n for n in observed if n.get("text") == "写点什么，或加一张图。"]
    if not blocks:
        assert len(empty) == 1
        assert not any(n.get("content-desc", "").startswith(("note-text-", "note-image-")) for n in observed)
        return
    assert not empty
    texts = [r for r in blocks if r[3] == "TEXT" and r[4]]
    assert texts, "selected fixture has no visible text identity witness"
    witness = texts[0]; key, text = "note-text-"+witness[1], witness[4]
    assert {r[0] for r in data["blocks"] if r[3] == "TEXT" and r[1] == witness[1] and r[4] == text} == {note}, "body witness not unique across notes"
    matches = [n.get("text") for n in observed if n.get("content-desc") == key]
    assert matches == [text], "selected note body identity differs"


def editor_order_receipt(value, api, source, run, apk, owner, note, sibling):
    return isinstance(value, dict) and (
        value.get("status") == "PASS" and value.get("scope") == EDITOR_ORDER_SCOPE and
        type(value.get("api")) is int and value["api"] == api and
        value.get("commit") == source and value.get("run_id") == run and
        isinstance(apk, str) and re.fullmatch("[0-9a-f]{64}", apk) is not None and
        value.get("apk_sha256") == apk and
        value.get("labels") == EDITOR_ORDER_LABELS and type(value.get("checks")) is int and
        value["checks"] == 6 and value.get("release_ready") is False and
        type(value.get("owner")) is int and value["owner"] == owner and owner > 0 and
        isinstance(note, str) and bool(note.strip()) and isinstance(sibling, str) and bool(sibling.strip()) and
        note != sibling and value.get("note_id") == note and value.get("sibling_id") == sibling and
        value.get("state") == "BROWSING_CANCEL_SELECTION_ALL_TABLES_REVISION_MEDIA_UNCHANGED")


def editor_order_sample():
    return {"status": "PASS", "scope": EDITOR_ORDER_SCOPE, "api": 26,
            "commit": "source", "run_id": "run", "apk_sha256": "a"*64,
            "labels": EDITOR_ORDER_LABELS[:], "checks": 6, "release_ready": False,
            "owner": 1, "note_id": "b", "sibling_id": "a",
            "state": "BROWSING_CANCEL_SELECTION_ALL_TABLES_REVISION_MEDIA_UNCHANGED"}


def editor_order_selftest():
    rows = [("first", 1, "First"), ("empty", 1, "Same"), ("filled", 1, "Same")]
    data = {"notes": rows + [("other", 2, "Other")],
            "blocks": [("first", "t1", 0, "TEXT", "First body", None, "", 0, None),
                       ("filled", "t2", 0, "TEXT", "Unique body", None, "", 0, None),
                       ("filled", "im", 1, "IMAGE", "", "asset", "", 0, None),
                       ("other", "t2", 0, "TEXT", "Wrong owner", None, "", 0, None)]}
    labels = ["1. First", "2. Same", "3. Same"]
    editor_picker_check(rows, labels)
    picker_bad = [[], labels[::-1], labels[:-1], labels + ["4. Other"],
                  ["1. First", "2. Same", "2. Same"], ["1. First", "2. Wrong", "3. Same"]]
    for bad in picker_bad:
        try: editor_picker_check(rows, bad)
        except AssertionError: pass
        else: raise AssertionError("editor picker negative survived")
    empty = [{"content-desc": "note-current", "text": "Same · 2 / 3"},
             {"text": "写点什么，或加一张图。"}]
    filled = [{"content-desc": "note-current", "text": "Same · 3 / 3"},
              {"content-desc": "note-text-t2", "text": "Unique body"}]
    editor_selection_check(data, 1, "empty", empty)
    editor_selection_check(data, 1, "filled", filled)
    bads = [("empty", filled), ("filled", empty),
            ("filled", [dict(filled[0])]), ("empty", [dict(empty[0])])]
    for note, good in (("empty", empty), ("filled", filled)):
        for key, value in (("text", "Same · 1 / 3"), ("content-desc", "wrong")):
            bad = copy.deepcopy(good); bad[0][key] = value; bads.append((note, bad))
        bads.append((note, good + [dict(good[0])]))
    bads.extend([
        ("filled", [filled[0], {"content-desc": "note-text-t2", "text": "Wrong owner"}]),
        ("filled", [filled[0], {"content-desc": "note-text-wrong", "text": "Unique body"}]),
        ("filled", filled + [dict(filled[1])]),
        ("empty", empty + [{"content-desc": "note-image-im", "text": ""}]),
        ("filled", filled + [{"text": "写点什么，或加一张图。"}]),
    ])
    for note, bad in bads:
        try: editor_selection_check(data, 1, note, bad)
        except AssertionError: pass
        else: raise AssertionError("editor selected-note negative survived")
    ambiguous = copy.deepcopy(data)
    ambiguous["blocks"].append(("empty", "t2", 0, "TEXT", "Unique body", None, "", 0, None))
    try: editor_selection_check(ambiguous, 1, "filled", filled)
    except AssertionError: pass
    else: raise AssertionError("ambiguous selected-note witness accepted")
    good = editor_order_sample()
    assert editor_order_receipt(good, 26, "source", "run", "a"*64, 1, "b", "a")
    bad_receipts = [None, {}]
    for key in good:
        bad = copy.deepcopy(good); del bad[key]; bad_receipts.append(bad)
    for key, value in (("status", "FAIL"), ("scope", "HOST_ONLY"), ("api", True),
                       ("api", 34), ("commit", "old"), ("run_id", "old"),
                       ("apk_sha256", "b"*64), ("checks", True), ("checks", 5),
                       ("owner", True), ("owner", 2), ("note_id", "a"), ("sibling_id", "b"),
                       ("release_ready", 0), ("labels", EDITOR_ORDER_LABELS[::-1]),
                       ("state", "NOT_VERIFIED")):
        bad = copy.deepcopy(good); bad[key] = value; bad_receipts.append(bad)
    for index in range(6):
        bad = copy.deepcopy(good); bad["labels"].pop(index); bad["checks"] -= 1; bad_receipts.append(bad)
    for bad in bad_receipts:
        assert not editor_order_receipt(bad, 26, "source", "run", "a"*64, 1, "b", "a")
    parent = order_ui_sample()
    for bad in bad_receipts:
        invalid = copy.deepcopy(parent); invalid["editor_ui"] = bad
        assert not order_ui_receipt(invalid, 26, "source", "run", "a"*64)
    import inspect
    mutants = [
        (editor_picker_check, "actual == expected", "True",
         lambda f: f(rows, labels[::-1])),
        (editor_selection_check, 'headers == [expected_header]', "True",
         lambda f: f(data, 1, "filled", [dict(filled[0], text="Same · 2 / 3"), filled[1]])),
        (editor_selection_check, 'matches == [text]', "True",
         lambda f: f(data, 1, "filled", [filled[0], dict(filled[1], text="Wrong owner")])),
        (editor_order_receipt, 'value.get("apk_sha256") == apk', "True", None),
    ]
    for fn, old, new, call in mutants:
        source = inspect.getsource(fn); assert source.count(old) == 1
        namespace = dict(globals()); exec(source.replace(old, new), namespace)
        mutated = namespace[fn.__name__]
        if call is not None: call(mutated)
        else:
            assert mutated(dict(good, apk_sha256="b"*64), 26, "source", "run", "a"*64, 1, "b", "a")
    print("EDITOR_ORDER_HOST picker=1_positive_"+str(len(picker_bad))+
          "_negative selection=2_positive_"+str(len(bads)+1)+
          "_negative receipt=1_positive_"+str(len(bad_receipts))+
          "_negative parent="+str(len(bad_receipts))+
          "_negative 4_mutations_exposed HOST_ONLY", flush=True)


def order_expected(before, note, owner, direction):
    assert type(owner) is int and owner > 0 and type(direction) is int and direction in (-1, 1)
    expected = copy.deepcopy(before)
    rows = expected[0]["notes"]
    assert all(len(row) == 3 for row in rows) and len({row[0] for row in rows}) == len(rows)
    slots = [i for i, row in enumerate(rows) if row[1] == owner]
    ids = [rows[i][0] for i in slots]
    assert note in ids
    at = ids.index(note); to = at + direction
    assert 0 <= to < len(slots)
    rows[slots[at]], rows[slots[to]] = rows[slots[to]], rows[slots[at]]
    revision = expected[0]["revision"]
    assert len(revision) == 1 and revision[0][0] == 1 and type(revision[0][1]) is int
    assert revision[0][1] < 9223372036854775807
    expected[0]["revision"] = [(1, revision[0][1] + 1)]
    return expected


def order_readback(before, actual, note, owner, direction):
    assert actual == order_expected(before, note, owner, direction), "order changed wrong IDs, owner slots, revision, tables or media"


def order_ui_receipt(value, api, source, run, apk):
    return isinstance(value, dict) and (
        editor_order_receipt(value.get("editor_ui"), api, source, run, apk,
                             value.get("owner"), value.get("note_id"), value.get("sibling_id")) and
        value.get("status") == "PASS" and value.get("scope") == ORDER_UI_SCOPE and
        type(value.get("api")) is int and value["api"] == api and
        value.get("commit") == source and value.get("run_id") == run and
        isinstance(apk, str) and re.fullmatch("[0-9a-f]{64}", apk) is not None and value.get("apk_sha256") == apk and
        value.get("labels") == ORDER_UI_LABELS and type(value.get("checks")) is int and
        value["checks"] == 8 and value.get("release_ready") is False and
        type(value.get("owner")) is int and value["owner"] > 0 and
        isinstance(value.get("note_id"), str) and bool(value["note_id"].strip()) and
        isinstance(value.get("sibling_id"), str) and bool(value["sibling_id"].strip()) and
        value["note_id"] != value["sibling_id"] and
        value.get("state") == "EXACT_OWNER_SLOT_SWAP_PER_MOVE_TWO_REVISIONS_ALL_OTHER_TABLES_MEDIA_UNCHANGED")


def order_ui_sample():
    return {"status": "PASS", "scope": ORDER_UI_SCOPE, "api": 26, "commit": "source", "run_id": "run",
            "editor_ui": editor_order_sample(),
            "apk_sha256": "a"*64, "labels": ORDER_UI_LABELS[:], "checks": 8, "release_ready": False,
            "owner": 1, "note_id": "b", "sibling_id": "a",
            "state": "EXACT_OWNER_SLOT_SWAP_PER_MOVE_TWO_REVISIONS_ALL_OTHER_TABLES_MEDIA_UNCHANGED"}


def order_ui_selftest():
    before = ({"notes": [("a", 1, "Same"), ("x", 2, "Other"),
                         ("b", 1, "Same"), ("c", 1, "Empty")],
               "revision": [(1, 10)], "blocks": [("a", "image", "private")],
               "field_notes": [("b", 3)], "media": [("asset", 8)]},
              {"asset": "digest"}, {1: "Owner", 2: "Other"})
    expected = copy.deepcopy(before)
    expected[0]["notes"] = [("b", 1, "Same"), ("x", 2, "Other"),
                             ("a", 1, "Same"), ("c", 1, "Empty")]
    expected[0]["revision"] = [(1, 11)]
    assert order_expected(before, "b", 1, -1) == expected
    order_readback(before, expected, "b", 1, -1)
    restored = copy.deepcopy(before); restored[0]["revision"] = [(1, 12)]
    assert order_expected(expected, "b", 1, 1) == restored
    bads = [copy.deepcopy(before)]
    for table in expected[0]:
        bad = copy.deepcopy(expected); bad[0][table] = []; bads.append(bad)
    for table, value in (("revision", [(1, 12)]),
                          ("notes", [("b", 1, "Same"), ("a", 1, "Same"), ("x", 2, "Other"), ("c", 1, "Empty")])):
        bad = copy.deepcopy(expected); bad[0][table] = value; bads.append(bad)
    for side in (1, 2):
        bad = copy.deepcopy(expected); bad[side].clear(); bads.append(bad)
    for bad in bads:
        try: order_readback(before, bad, "b", 1, -1)
        except AssertionError: pass
        else: raise AssertionError("order readback negative survived")
    for note, owner, direction in (("a", 1, -1), ("c", 1, 1), ("b", 2, -1),
                                   ("missing", 1, 1), ("b", True, 1), ("b", 1, True), ("b", 1, 0)):
        try: order_expected(before, note, owner, direction)
        except AssertionError: pass
        else: raise AssertionError("order identity or boundary negative survived")
    sample = order_ui_sample()
    assert order_ui_receipt(sample, 26, "source", "run", "a"*64)
    invalid = [None, {}]
    for key in sample:
        bad = copy.deepcopy(sample); del bad[key]; invalid.append(bad)
    for key, value in (("status", "FAIL"), ("api", True), ("api", 34),
                       ("commit", "old"), ("run_id", "old"), ("apk_sha256", "b"*64),
                       ("checks", True), ("labels", ORDER_UI_LABELS[::-1]),
                       ("scope", "HOST_ONLY"), ("owner", True), ("note_id", ""),
                       ("sibling_id", "b"), ("release_ready", True), ("state", "NOT_VERIFIED")):
        bad = copy.deepcopy(sample); bad[key] = value; invalid.append(bad)
    for index in range(len(ORDER_UI_LABELS)):
        bad = copy.deepcopy(sample); bad["labels"].pop(index); bad["checks"] -= 1; invalid.append(bad)
    for bad in invalid:
        assert not order_ui_receipt(bad, 26, "source", "run", "a"*64)
    import inspect
    for function, mutations in (
        (order_expected, [("revision[0][1] + 1", "revision[0][1] + 2"),
                          ("if row[1] == owner", "if True")]),
        (order_ui_receipt, [("value.get(\"labels\") == ORDER_UI_LABELS", "True"),
                            ("value.get(\"apk_sha256\") == apk", "True")])):
        source = inspect.getsource(function)
        for old, new in mutations:
            assert source.count(old) == 1
            namespace = dict(globals())
            exec(source.replace(old, new), namespace)
            if function is order_expected:
                assert namespace["order_expected"](before, "b", 1, -1) != expected
            else:
                assert any(namespace["order_ui_receipt"](bad, 26, "source", "run", "a"*64) for bad in invalid)
    print("ORDER_UI_HOST readback=2_positive_"+str(len(bads)+7)+
          "_negative receipt=1_positive_"+str(len(invalid))+"_negative 4_mutations_exposed HOST_ONLY", flush=True)


def deletion_expected(before, note, owner):
    expected = copy.deepcopy(before)
    data = expected[0]
    targets = [row for row in data["notes"] if row[0] == note and row[1] == owner]
    assert len(targets) == 1 and len(targets[0]) == 3, "delete target identity"
    assert sum(row[0] == note for row in data["notes"]) == 1
    for table in ("field_notes", "blocks", "notes"):
        data[table] = [row for row in data[table] if row[0] != note]
    rev = data["revision"]
    assert len(rev) == 1 and rev[0][0] == 1 and type(rev[0][1]) is int
    assert rev[0][1] < 9223372036854775807
    data["revision"] = [(1, rev[0][1]+1)]
    return expected


def deletion_readback_check(before, actual, note, owner):
    assert actual == deletion_expected(before, note, owner), "delete changed wrong note, order, revision, fields or media"


def deletion_ui_receipt(value, api, source, run, apk):
    return isinstance(value, dict) and (
        value.get("status") == "PASS" and value.get("scope") == DELETE_UI_SCOPE and
        type(value.get("api")) is int and value["api"] == api and
        (api!=26 or (value.get("api26_surface")=="OWNED_ACTIVITY_REVIEW_VISIBLE" and
                     value.get("api26_system_back")=="CHECKED_PREVIEW_CANCELLED_ALL_TABLES_MEDIA_EXACT")) and
        value.get("commit") == source and value.get("run_id") == run and
        isinstance(apk, str) and re.fullmatch("[0-9a-f]{64}", apk) is not None and
        value.get("apk_sha256") == apk and value.get("labels") == DELETE_UI_LABELS and
        type(value.get("checks")) is int and value["checks"] == len(DELETE_UI_LABELS) and
        value.get("release_ready") is False and
        isinstance(value.get("note_id"), str) and bool(value["note_id"]) and
        isinstance(value.get("sibling_id"), str) and bool(value["sibling_id"]) and
        value["note_id"] != value["sibling_id"] and
        type(value.get("owner")) is int and value["owner"] > 0 and
        type(value.get("deleted_blocks")) is int and value["deleted_blocks"] > 0 and
        value.get("state") == "EXACT_TARGET_ROWS_ONE_REVISION_ALL_MEDIA_PRESERVED")


def deletion_ui_sample():
    return {"status": "PASS", "scope": DELETE_UI_SCOPE, "api": 26, "commit": "source",
            "api26_surface":"OWNED_ACTIVITY_REVIEW_VISIBLE","api26_system_back":"CHECKED_PREVIEW_CANCELLED_ALL_TABLES_MEDIA_EXACT",
            "run_id": "run", "apk_sha256": "a"*64, "labels": DELETE_UI_LABELS[:],
            "checks": len(DELETE_UI_LABELS), "release_ready": False,
            "note_id": "b", "sibling_id": "a", "owner": 1, "deleted_blocks": 2,
            "state": "EXACT_TARGET_ROWS_ONE_REVISION_ALL_MEDIA_PRESERVED"}


# Read-only observations for exactly one synthetic note confirmation. Never reopen the stopped app.
_NOTE_DIAG_PKG='com.supercubegame.pockettodo.v12.preview'

def _delete_command(adb,serial):
    def read(args,cap,seconds):
        import tempfile
        if not 0<seconds<=6:raise ValueError('no diagnostic time')
        with tempfile.TemporaryFile() as f,tempfile.TemporaryFile() as e:
            c=subprocess.run([str(adb),'-s',serial,*args],stdin=subprocess.DEVNULL,stdout=f,stderr=e,timeout=seconds)
            if f.tell()>cap or e.tell():raise ValueError('incomplete diagnostic response')
            f.seek(0);return c.returncode,f.read()
    return read

def _note_diag_bind(read,api,serial,pkg,ci,clock=time.monotonic,metadata=None):
    if (api,serial,pkg,ci)!=(26,'emulator-5554',_NOTE_DIAG_PKG,True):return None
    meta={} if metadata is None else metadata;end=clock()+5
    def get(stage,*args,cap=256):
        meta.update(bind_stage=stage,bind_rc=None);rc,b=read(list(args),cap,min(2,end-clock()));meta['bind_rc']=rc;assert rc==0;return b
    assert get('emulator','shell','getprop','ro.kernel.qemu').strip()==b'1'
    pid=get('pid','shell','pidof',pkg).strip();assert re.fullmatch(b'[1-9][0-9]{0,6}',pid);n=pid.decode()
    uid=get('uid','shell','run-as',pkg,'id','-u').strip();assert uid.isdigit() and int(uid)>=10000
    cmd=get('cmdline','exec-out','run-as',pkg,'cat','/proc/'+n+'/cmdline',cap=1024);assert cmd.startswith(pkg.encode()+b'\0') and not cmd[len(pkg):].strip(b'\0')
    status=get('proc_uid','exec-out','run-as',pkg,'cat','/proc/'+n+'/status',cap=16384);ids=[v.split()[1:] for v in status.splitlines() if v.startswith(b'Uid:')];assert ids==[[uid]*4]
    return dict(pid=n,uid=int(uid),armed_at=clock(),end=end)

def _note_clock(read,clock,deadline,meta,stage):
    # Android 8 toybox date delegates formatting to strftime: %s is portable, %N is not.
    meta.update(clock_stage=stage,clock_rc=None);rc,b=read(['shell','date','+%s'],64,min(2,deadline-clock()));meta['clock_rc']=rc
    assert rc==0 and re.fullmatch(rb'[0-9]{10}\n?',b);return b.strip().decode('ascii')+'.000000000'

def _note_crash_args(pid,start):
    return ['logcat','-b','crash','-d','--pid='+pid,'-v','epoch','-T',start,'AndroidRuntime:E','*:S']

def _note_crash_frames(raw,pid,start,end):
    # A PID by itself is not ownership. Require a single contiguous AndroidRuntime fatal block
    # with the exact package/PID header, within the device-clock window. Never publish free text.
    from decimal import Decimal
    lo,hi=map(Decimal,(start,end));assert 0<=hi-lo<=70
    pattern=re.compile(r'^\s*([0-9]{10}\.[0-9]+)\s+(\d+)\s+(\d+)\s+E\s+AndroidRuntime\s*:\s?(.*)$');owned=[]
    for line in raw.decode('utf-8','strict').splitlines():
        m=pattern.fullmatch(line)
        if m and lo<=Decimal(m[1]) and Decimal(m[1])<=hi and m[2]==pid:owned.append((m[3],m[4]))
    starts=[i for i,(_,s) in enumerate(owned) if s.startswith('FATAL EXCEPTION:')]
    if len(starts)!=1:return {'status':'NO_UNIQUE_OWNED_FATAL'}
    tid=owned[starts[0]][0];lines=[s.strip() for t,s in owned[starts[0]+1:] if t==tid]
    if [s for s in lines if s.startswith('Process: ')]!=['Process: '+_NOTE_DIAG_PKG+', PID: '+pid]:return {'status':'NO_UNIQUE_OWNED_FATAL'}
    if not lines or lines[0]!='Process: '+_NOTE_DIAG_PKG+', PID: '+pid:return {'status':'NO_UNIQUE_OWNED_FATAL'}
    name=r'(?:java|android|androidx|com\.supercubegame\.pockettodo)(?:\.[A-Za-z_$][A-Za-z0-9_$]*)+';classes=[];frames=[]
    for s in lines[1:]:
        m=re.fullmatch(r'(?:Caused by:\s*)?('+name+r')(?::.*)?',s)
        if m and len(classes)<4:classes.append(m[1])
        m=re.fullmatch(r'at ('+name+r')\(([A-Za-z_$][A-Za-z0-9_$]*\.java:[0-9]{1,6}|Native Method|Unknown Source)\)',s)
        if m and len(frames)<16:frames.append(m[1]+'('+m[2]+')')
    return {'status':'OWNED_FATAL_HEADER','exception_types':classes,'frames':frames}

def _note_rename_frames(raw,pid,start,end):
    # A PID by itself is not ownership. Require one contiguous AndroidRuntime fatal block,
    # exact package/PID, one root exception plus optional Caused-by chain, and usable frames.
    from decimal import Decimal
    lo,hi=map(Decimal,(start,end));assert 0<=hi-lo<=70
    pattern=re.compile(r'^\s*([0-9]{10}\.[0-9]+)\s+(\d+)\s+(\d+)\s+E\s+AndroidRuntime\s*:\s?(.*)$');owned=[]
    for line in raw.decode('utf-8','strict').splitlines():
        m=pattern.fullmatch(line)
        if m and lo<=Decimal(m[1]) and Decimal(m[1])<=hi and m[2]==pid:owned.append((m[3],m[4]))
    starts=[i for i,(_,s) in enumerate(owned) if s.startswith('FATAL EXCEPTION:')]
    if len(starts)!=1:return {'status':'NO_UNIQUE_OWNED_FATAL'}
    tid=owned[starts[0]][0];lines=[s.strip() for t,s in owned[starts[0]+1:] if t==tid]
    if not lines or lines[0]!='Process: '+_NOTE_DIAG_PKG+', PID: '+pid:return {'status':'NO_UNIQUE_OWNED_FATAL'}
    if [s for s in lines if s.startswith('Process: ')]!=['Process: '+_NOTE_DIAG_PKG+', PID: '+pid]:return {'status':'NO_UNIQUE_OWNED_FATAL'}
    name=r'(?:java|android|androidx|com\.supercubegame\.pockettodo)(?:\.[A-Za-z_$][A-Za-z0-9_$]*)+'
    declaration=re.compile(r'('+name+r')(?::.*)?$');frame_re=re.compile(r'at ('+name+r')\(([A-Za-z_$][A-Za-z0-9_$]*\.java:[0-9]{1,6}|Native Method|Unknown Source)\)')
    classes=[];frames=[];frames_for_class=[];current=None
    for s in lines[1:]:
        caused=s.startswith('Caused by: ');candidate=s[11:] if caused else s
        m=declaration.fullmatch(candidate)
        if m:
            if (current is None and caused) or (current is not None and (not frames_for_class or not caused)):
                return {'status':'NO_UNIQUE_OWNED_FATAL'}
            current=m[1];classes.append(current);frames_for_class=[];continue
        m=frame_re.fullmatch(s)
        if m:
            if current is None:return {'status':'NO_UNIQUE_OWNED_FATAL'}
            frames_for_class.append(m[1]+'('+m[2]+')');frames.append(m[1]+'('+m[2]+')');continue
        # Keep diagnostics metadata-only: any unparsed exception-looking line makes the
        # block incomplete rather than allowing a private message to leak or deciding it.
        if s.startswith(('Exception in thread','Suppressed:','Caused by:')):return {'status':'NO_UNIQUE_OWNED_FATAL'}
    if current is None or not frames_for_class or not frames or len(classes)>4:
        return {'status':'NO_UNIQUE_OWNED_FATAL'}
    # Long legitimate Android stacks are common; cap retained metadata, not acceptance.
    return {'status':'OWNED_FATAL_HEADER','exception_types':classes,'frames':frames[:16],
            'frame_count':len(frames),'frames_truncated':len(frames)>16}


def _note_database_identity(gate,prior,source,run_id,run_attempt):
    # The diagnostic is opt-in only for the actual database matrix, not merely any CI run.
    env=os.environ
    owner='supercubegame/todo-pocket-android'
    if not (env.get('GITHUB_ACTIONS')=='true' and env.get('GITHUB_REPOSITORY')==owner and
            env.get('GITHUB_JOB')=='database' and env.get('GITHUB_EVENT_NAME') in ('push','workflow_dispatch') and
            env.get('GITHUB_REF','').startswith('refs/heads/') and
            env.get('GITHUB_WORKFLOW_REF')==owner+'/.github/workflows/android.yml@'+env.get('GITHUB_REF','') and
            (env.get('GITHUB_SHA'),env.get('GITHUB_RUN_ID'),env.get('GITHUB_RUN_ATTEMPT'))==(source,run_id,run_attempt) and
            re.fullmatch(r'[0-9a-f]{40}',source or '') and re.fullmatch(r'[1-9][0-9]{0,19}',run_id or '') and
            re.fullmatch(r'[1-9][0-9]{0,3}',run_attempt or '') and type(gate.API) is int and gate.API==26 and
            gate.PKG==_NOTE_DIAG_PKG and gate.SERIAL=='emulator-5554'):
        return None
    try:
        checkout=subprocess.check_output(['git','rev-parse','HEAD'],cwd=Path(__file__).resolve().parents[1],text=True,timeout=5).strip()
        observer=prior['full_native_observer'];receipt=observer['receipt'];phase=observer['phase']
        expected=(source,run_id,run_attempt,26)
        actual=(receipt['commit'],receipt['run_id'],receipt['run_attempt'],receipt['api'])
        nonce,dex=receipt['nonce'],receipt['dex_sha256']
        if (checkout!=source or actual!=expected or not re.fullmatch('[0-9a-f]{32}',nonce) or
                not re.fullmatch('[0-9a-f]{64}',dex) or phase.get('binding')!=[*expected,nonce,dex] or
                receipt.get('scope')!='CI_PERSISTENT_READONLY_UI_NOT_PRODUCT_OR_ROOT_CAUSE_PROOF' or
                phase.get('scope')!='ORIGINAL_NATIVE_PHASE_OBSERVER_LIFECYCLE_NOT_PRODUCT_ACCEPTANCE' or
                not (receipt.get('status')=='CLOSED' and receipt.get('last_response')=='BYE' and
                     receipt.get('exit_code')==0 and phase.get('close_before_return') is True and phase.get('status')=='PASS')):return None
    except Exception:return None
    return {'commit':source,'run_id':run_id,'run_attempt':run_attempt,'api':26,
            'native_receipt_scope':receipt.get('scope',''),'native_phase':'PASS'}


def _note_rename_save_once(tap_save,ready,proof,adb,serial,api,pkg,job_identity,*,reader=None,clock=time.monotonic):
    """Run the original same-title save once; observe only a returned-tap ready failure."""
    d={'scope':'DISPOSABLE_API26_RENAME_CRASH_OBSERVATION_NOT_ACCEPTANCE',
       'status':'NOT_OBSERVED','attribution':'NOT_ROOT_CAUSE'}
    proof['same_title_noop_diagnostic']=d
    if not (isinstance(job_identity,dict) and job_identity.get('api')==26 and
            type(api) is int and api==26 and pkg==_NOTE_DIAG_PKG and serial=='emulator-5554'):
        d['reason']='DATABASE_JOB_IDENTITY_NOT_VERIFIED'
        tap_save();ready();return
    d.update(job_identity)
    read=reader or _delete_command(adb,serial)
    binding=None;start=None
    try:
        binding=_note_diag_bind(read,api,serial,pkg,True,clock,d)
        d.update(status='NOT_OBSERVED',pid=binding['pid'],uid=binding['uid'])
        stamp=_note_clock(read,clock,binding['end'],d,'before')
        rc,prior=read(_note_crash_args(binding['pid'],stamp),32768,min(2,binding['end']-clock()))
        d['clock_rc']=rc
        assert rc==0 and all(line.strip() in (b'',b'--------- beginning of crash') for line in prior.splitlines())
        # The empty pre-buffer is not enough: confirm the same PID and run-as UID immediately
        # before the one original tap. A changed/ambiguous process makes observation ineligible.
        d.update(bind_stage='pre_tap_same_pid_uid',bind_rc=None)
        rc,p=read(['shell','pidof',pkg],256,min(2,binding['end']-clock()));d['bind_rc']=rc
        assert rc==0 and p.strip()==binding['pid'].encode()
        rc,u=read(['shell','run-as',pkg,'id','-u'],256,min(2,binding['end']-clock()));d['uid_rc']=rc
        assert rc==0 and u.strip()==str(binding['uid']).encode() and clock()<=binding['end']
        start=stamp;d['clock_status']='ARMED_EMPTY_PRIOR'
    except Exception as ex:
        d.update(status='NOT_OBSERVED',reason='IDENTITY_TIME_OR_NEAR_BIND_NOT_VERIFIED',diagnostic_error=type(ex).__name__)
    try:
        # This is deliberately the original single tap. Do not inspect crash logs if the tap itself fails.
        tap_save()
    except Exception:
        d.update(status='NOT_OBSERVED',reason='TAP_FAILED_NO_POST_TAP_OBSERVATION')
        raise
    try:
        ready()
    except Exception:
        if binding is None or start is None:
            d.update(status='NOT_OBSERVED',reason=d.get('reason','NO_CLEAN_CLOCK_WINDOW'))
        else:
            try:
                deadline=clock()+12
                assert clock()-binding['armed_at']<=70
                stop=_note_clock(read,clock,deadline,d,'after')
                assert 0<=int(stop[:10])-int(start[:10])<=70
                rc,raw=read(_note_crash_args(binding['pid'],start),32768,min(5,deadline-clock()))
                assert rc==0
                frame=_note_rename_frames(raw,binding['pid'],start,stop)
                if frame.get('status')=='OWNED_FATAL_HEADER' and frame.get('exception_types') and frame.get('frames'):
                    d.update(status='OBSERVED',crash=frame)
                else:
                    d.update(status='NOT_OBSERVED',reason=frame.get('status','NO_UNIQUE_OWNED_EXCEPTION'))
            except Exception as diagnostic:
                d.update(status='NOT_OBSERVED',reason='CRASH_BUFFER_NOT_OBSERVED',diagnostic_error=type(diagnostic).__name__)
        raise
    else:
        d.update(status='NOT_OBSERVED',reason='ACTION_RETURNED')


def _note_rename_diagnostic_selftest():
    p=_NOTE_DIAG_PKG;pid='5371';t='1795650000.000000000';t2='1795650002.000000000'
    boot=b'Uid:\t10077\t10077\t10077\t10077\n'
    fatal=b'\n'.join((b'1795650001.350  5371  5371 E AndroidRuntime: '+line) for line in [
        b'FATAL EXCEPTION: main',b'Process: '+p.encode()+b', PID: 5371',
        b'java.lang.IllegalStateException: synthetic only',
        b'    at com.supercubegame.pockettodo.Example.finish(Example.java:91)'])
    def reader_factory(mode):
        calls=[];dates=0;pids=0;logs=0
        def read(args,cap,seconds):
            nonlocal dates,pids,logs
            calls.append(args);assert 0<seconds<=6
            word=' '.join(args)
            if word=='shell getprop ro.kernel.qemu':return 0,b'1'
            if word=='shell pidof '+p:
                pids+=1
                if pids==1:return 0,pid.encode()
                return (0,(b'9999' if mode=='changed_pid' else pid.encode()))
            if word=='shell run-as '+p+' id -u':return 0,b'10077'
            if args[-1]=='/proc/5371/cmdline':return 0,p.encode()+b'\0'
            if args[-1]=='/proc/5371/status':return 0,boot
            if word=='shell date +%s':
                dates+=1
                if mode=='clock_denied':return 17,b''
                return 0,(t if dates==1 else t2)[:10].encode()+b'\n'
            if args[0]=='logcat':
                logs+=1;assert args==_note_crash_args(pid,t)
                return 0,b'--------- beginning of crash\n' if logs==1 else (
                    b'' if mode=='empty' else fatal if mode=='good' else
                    (fatal.replace(p.encode(),b'other.sample') if mode=='old_identity' else
                     fatal.split(b'\n',3)[0]+b'\n'+fatal.split(b'\n',3)[1] if mode=='nostack' else
                     fatal+b'\n'+b'1795650001.350  5371  5371 E AndroidRuntime: Caused by: java.lang.IllegalArgumentException: hidden' +
                     b'\n1795650001.350  5371  5371 E AndroidRuntime:     at com.supercubegame.pockettodo.Example.parse(Example.java:42)' if mode=='caused' else fatal+b'\n'+fatal))
            raise AssertionError('unexpected diagnostic read '+word)
        return read,calls
    sentinel=RuntimeError('original ready failure')
    # Trimmed from the real #805 last XML: the Android stop dialog has no app status node.
    failure_xml=ET.fromstring('<hierarchy><node package="android" resource-id="android:id/alertTitle" text="口袋待办·预览 has stopped"/><node package="android" text="Open app again"/></hierarchy>')
    failure_nodes=list(failure_xml.iter('node'))
    assert any(n.get('package')=='android' and n.get('text')=='口袋待办·预览 has stopped' for n in failure_nodes)
    assert any(n.get('package')=='android' and n.get('text')=='Open app again' for n in failure_nodes)
    assert not any(n.get('content-desc')=='v12-status' and n.get('text')=='已保存到本机' for n in failure_nodes)
    for mode,expected in [('good','OBSERVED'),('caused','OBSERVED'),('empty','NOT_OBSERVED'),('duplicate','NOT_OBSERVED'),
                          ('nostack','NOT_OBSERVED'),('old_identity','NOT_OBSERVED'),
                          ('changed_pid','NOT_OBSERVED'),('clock_denied','NOT_OBSERVED')]:
        reader,calls=reader_factory(mode);proof={};events=[]
        def tap_save():events.append('tap')
        def ready():events.append('ready');raise sentinel
        try:_note_rename_save_once(tap_save,ready,proof,'adb','emulator-5554',26,p,{'api':26,'commit':'a'*40,'run_id':'12','run_attempt':'1'},reader=reader,clock=lambda:0.)
        except RuntimeError as ex:assert ex is sentinel
        else:raise AssertionError('rename original failure swallowed')
        assert events==['tap','ready'] and proof['same_title_noop_diagnostic']['status']==expected
        assert 'synthetic only' not in repr(proof) and 'hidden' not in repr(proof)
        if mode=='good':assert proof['same_title_noop_diagnostic']['crash']['exception_types']==['java.lang.IllegalStateException']
        if mode=='caused':assert proof['same_title_noop_diagnostic']['crash']['exception_types']==['java.lang.IllegalStateException','java.lang.IllegalArgumentException']
    reader,calls=reader_factory('good');proof={};events=[]
    _note_rename_save_once(lambda:events.append('tap'),lambda:events.append('ready'),proof,
                           'adb','emulator-5554',34,p,{'api':34},reader=reader,clock=lambda:0.)
    assert events==['tap','ready'] and calls==[] and proof['same_title_noop_diagnostic']['reason']=='DATABASE_JOB_IDENTITY_NOT_VERIFIED'
    reader,calls=reader_factory('good');proof={};events=[]
    _note_rename_save_once(lambda:events.append('tap'),lambda:events.append('ready'),proof,
                           'adb','emulator-5554',26,p,None,reader=reader,clock=lambda:0.)
    assert events==['tap','ready'] and calls==[]
    # A failed tap is not a returned tap: only the pre-buffer query may exist; no post-tap log read.
    reader,calls=reader_factory('good');proof={};tap_error=RuntimeError('tap transport failure')
    try:_note_rename_save_once(lambda:(_ for _ in ()).throw(tap_error),lambda:None,proof,
                               'adb','emulator-5554',26,p,{'api':26},reader=reader,clock=lambda:0.)
    except RuntimeError as ex:assert ex is tap_error
    else:raise AssertionError('tap failure swallowed')
    assert proof['same_title_noop_diagnostic']['reason']=='TAP_FAILED_NO_POST_TAP_OBSERVATION'
    assert sum(a[0]=='logcat' for a in calls)==1
    # Identity negatives: wrong job/repo/run/attempt/receipt/event never arm a reader.
    import tempfile
    from types import SimpleNamespace
    from unittest.mock import patch
    src='a'*40;run='12';att='1';env=dict(GITHUB_ACTIONS='true',GITHUB_REPOSITORY='supercubegame/todo-pocket-android',GITHUB_JOB='database',GITHUB_EVENT_NAME='push',GITHUB_REF='refs/heads/main',GITHUB_WORKFLOW_REF='supercubegame/todo-pocket-android/.github/workflows/android.yml@refs/heads/main')
    base_prior={'full_native_observer':{'receipt':{'commit':src,'run_id':run,'run_attempt':att,'api':26,'status':'CLOSED','scope':'CI_PERSISTENT_READONLY_UI_NOT_PRODUCT_OR_ROOT_CAUSE_PROOF','nonce':'a'*32,'dex_sha256':'b'*64,'last_response':'BYE','exit_code':0},'phase':{'status':'PASS','binding':[src,run,att,26,'a'*32,'b'*64],'close_before_return':True,'scope':'ORIGINAL_NATIVE_PHASE_OBSERVER_LIFECYCLE_NOT_PRODUCT_ACCEPTANCE'}}}
    gate=SimpleNamespace(API=26,PKG=p,SERIAL='emulator-5554')
    with patch.dict(os.environ,dict(env,GITHUB_SHA=src,GITHUB_RUN_ID=run,GITHUB_RUN_ATTEMPT=att),clear=False), patch('subprocess.check_output',return_value=src+'\n'):
        assert _note_database_identity(gate,base_prior,src,run,att)['api']==26
        for key,value in [('GITHUB_JOB','export_probe'),('GITHUB_REPOSITORY','other/repo'),('GITHUB_RUN_ID','99'),('GITHUB_RUN_ATTEMPT','2'),('GITHUB_EVENT_NAME','pull_request'),('GITHUB_REF','refs/heads/wrong')]:
            bad=dict(env,GITHUB_SHA=src,GITHUB_RUN_ID=run,GITHUB_RUN_ATTEMPT=att);bad[key]=value
            with patch.dict(os.environ,bad,clear=False):assert _note_database_identity(gate,base_prior,src,run,att) is None
        bad_prior={'full_native_observer':{'receipt':dict(base_prior['full_native_observer']['receipt'],run_id='99'),'phase':{'status':'PASS'}}}
        assert _note_database_identity(gate,bad_prior,src,run,att) is None
        for bad_prior in (
                {'full_native_observer':{'receipt':dict(base_prior['full_native_observer']['receipt'],status='ACTIVE'),'phase':{'status':'PASS'}}},
                {'full_native_observer':{'receipt':dict(base_prior['full_native_observer']['receipt']),'phase':{'status':'FAIL'}}},
                {'full_native_observer':{'receipt':dict(base_prior['full_native_observer']['receipt'],api=34),'phase':{'status':'PASS'}}}):
            assert _note_database_identity(gate,bad_prior,src,run,att) is None
        import copy
        swapped=copy.deepcopy(base_prior);swapped['full_native_observer']['phase']['binding'][1]='99'
        assert _note_database_identity(gate,swapped,src,run,att) is None
        badnonce=copy.deepcopy(base_prior);badnonce['full_native_observer']['receipt']['nonce']='c'*32
        assert _note_database_identity(gate,badnonce,src,run,att) is None
    # Same fake source still looked green for short stacks. Exercise realistic lengths with the same parser.
    lead=b'1795650001.350  5371  5371 E AndroidRuntime: '
    long=fatal+b''.join(b'\n'+lead+('    at android.view.View.f%d(View.java:91)'%i).encode() for i in range(24))
    got=_note_rename_frames(long,pid,t,t2);assert got['frame_count']==25 and got['frames_truncated'] is True and len(got['frames'])==16
    old=_note_crash_frames(long,pid,t,t2);assert old['status']=='OWNED_FATAL_HEADER' and len(old['frames'])==16
    bad=fatal.replace(b'java.lang.IllegalStateException: synthetic only',b'Caused by: java.lang.IllegalStateException: synthetic only');assert bad!=fatal and _note_rename_frames(bad,pid,t,t2)=={'status':'NO_UNIQUE_OWNED_FATAL'}
    print('RENAME_DIAGNOSTIC_HOST tap_failure_no_post_read; current Git and observer phase/PID/UID binding; long stack bounded; old deletion unchanged; HOST ONLY',flush=True)


def _note_rename_wiring_selftest():
    import ast
    def wiring(text):
        native=next(n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef) and n.name=='native')
        rename=next(n for n in native.body if isinstance(n,ast.FunctionDef) and n.name=='rename_ui')
        statements=[ast.unparse(n) for n in rename.body]
        bound=[n for n in ast.walk(rename) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='_note_rename_save_once'];assert len(bound)==1
        call=bound[0];assert [ast.unparse(v) for v in call.args]==["lambda: tap('保存标题')",'ready','proof','adb','gate.SERIAL','gate.API','gate.PKG','diagnostic_identity']
        at=statements.index(ast.unparse(call));assert statements[at-2:at]==["passed('blank_blocked_readonly')",'form(original)'] and statements[at+1:at+4]==['stop()','assert state() == baseline',"passed('same_title_noop')"]
        assert "result['rename_ui'] = proof" in statements
        outer=next(n for n in native.body if isinstance(n,ast.Try) and any(isinstance(i,ast.For) for i in n.finalbody));actual=[ast.unparse(v) for v in outer.body]
        assert actual.index('diagnostic_identity = _note_database_identity(gate, prior, source, run_id, run_attempt)')<actual.index('rename_ui()')<actual.index('order_ui()')
        cleanup=ast.unparse(ast.Module(body=outer.finalbody,type_ignores=[]));assert "'batch-result.json'" in cleanup and "('native-result.json', 'codec-result.json')" in cleanup and "parent['batch_ui'] = result" in cleanup
    text=Path(__file__).read_text();wiring(text)
    for before,after in [('lambda:tap("保存标题")','lambda:tap("重开")'),('gate.PKG,\n                                               diagnostic_identity)','gate.PKG,\n                                               None)'),('parent["batch_ui"] = result','parent["batch_ui"] = {}')]:
        # Mutate only the native handler, not the self-test's own literals.
        prefix,native=text.split('def native(adb, gate):',1);assert native.count(before)==1
        mutated=prefix+'def native(adb, gate):'+native.replace(before,after,1);assert mutated!=text
        try:wiring(mutated)
        except (ValueError,AssertionError):pass
        else:raise AssertionError('inactive rename-wiring guard')
    print('RENAME_DIAGNOSTIC_WIRING_HOST original call, original readback and same final JSON checker; rejected=3 HOST_ONLY',flush=True)


def _note_db_state(read,clock,end,pkg,initial,note,sibling,owner,stages=None):
    # Two byte-identical DB/WAL reads bracketed by positive observations of no live package PID.
    # Offline query only, no SQLite opens on the device. Do not infer physical media integrity.
    import tempfile
    trace={} if stages is None else stages
    def stage(name):trace.update(stage=name,command_rc=None)
    def obs(args,cap=512):
        rc,b=read(args,cap,min(2,end-clock()));trace['command_rc']=rc;return rc,b
    def get(args,cap):
        rc,b=obs(args,cap);assert rc==0;return b
    def stopped(name):
        stage(name);rc,b=obs(['shell','pidof',pkg]);absent=(rc,b)==(1,b'')
        trace['process']='absent' if absent else 'present' if rc==0 and re.fullmatch(rb'[0-9]+(?: +[0-9]+)*',b.strip()) else 'unknown'
        return absent
    prefix=['exec-out','run-as',pkg];base='pocket-v12.db';assert stopped('before_pid');caps={base:4194304,base+'-wal':8388608}
    def image(which):
        stage(which+'_names');ns=get(prefix+['ls','-1','databases'],8192).decode('ascii').splitlines();assert base in ns and base+'-journal' not in ns
        files={}
        for n,cap in caps.items():
            if n in ns:
                stage(which+('_db' if n==base else '_wal'));files[n]=get(prefix+['cat','databases/'+n],cap)
        stage(which+'_db_length');assert len(files[base])>=100;return files
    x=image('first');y=image('second');stage('same_images');assert x==y and stopped('after_pid');stage('time');assert clock()<end
    with tempfile.TemporaryDirectory(prefix='pocket-note-state-') as t:
        path=Path(t)/base
        for n,b in x.items():(Path(t)/n).write_bytes(b)
        stage('open_copy')
        with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as con:
            stage('quick_check');con.execute('PRAGMA query_only=ON');assert con.execute('PRAGMA quick_check').fetchall()==[('ok',)]
            stage('table_set')
            names=[v[0] for v in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")];assert set(names)==set(initial) and all(re.fullmatch('[A-Za-z0-9_]+',i) for i in names)
            stage('all_rows');data={i:con.execute('SELECT * FROM "'+i+'" ORDER BY rowid').fetchall() for i in names}
    stage('original_pair');assert sum(r[0]==note and r[1]==owner for r in initial['notes'])==sum(r[0]==sibling and r[1]==owner for r in initial['notes'])==1 and note!=sibling
    expected=deletion_expected((initial,{},{}),note,owner)[0]
    return {'status':('DB_EXACT_BEFORE' if data==initial else 'DB_EXACT_ONE_DELETION' if data==expected else 'DB_OTHER_OBSERVED'),'target_rows':sum(r[0]==note for r in data['notes']),'sibling_rows':sum(r[0]==sibling for r in data['notes']),'physical_media':'NOT_OBSERVED','wal':base+'-wal' in x}

def _note_confirm_once(tap_confirm,ready,output,adb,serial,api,pkg,ci,initial,note,sibling,owner,*,reader=None,clock=time.monotonic):
    if (api,serial,pkg,ci)!=(26,'emulator-5554',_NOTE_DIAG_PKG,True):tap_confirm();ready();return
    read=reader or _delete_command(adb,serial);d={'scope':'SYNTHETIC_NOTE_CONFIRM_OBSERVATION_NOT_ACCEPTANCE','status':'NOT_BOUND'};output['confirm_diagnostic']=d;binding=None;start=None
    try:binding=_note_diag_bind(read,api,serial,pkg,ci,clock,d);d.update(status='BOUND',pid=binding['pid'],uid=binding['uid'])
    except Exception as ex:d['bind_error']=type(ex).__name__
    if binding is not None:
        try:
            # Refuse any prior output for this exact PID/tag in the starting second, and reconfirm
            # the same live PID. Never use a past fatal block as evidence for this one click.
            stamp=_note_clock(read,clock,binding['end'],d,'before');d.update(clock_stage='pre_crash_buffer',clock_rc=None)
            rc,prior=read(_note_crash_args(binding['pid'],stamp),32768,min(2,binding['end']-clock()));d['clock_rc']=rc
            assert rc==0 and all(line.strip() in (b'',b'--------- beginning of crash') for line in prior.splitlines())
            start=stamp;d['clock_status']='ARMED_EMPTY_PRIOR'
        except Exception as ex:d.update(clock_status='NOT_ARMED',clock_error=type(ex).__name__)
        # Revalidate even when the independent clock/log channel failed. A changed or
        # unverifiable process must not receive our synthetic confirmation or post-state read.
        try:
            d.update(bind_stage='same_live_pid',bind_rc=None);rc,p=read(['shell','pidof',pkg],256,min(2,binding['end']-clock()));d['bind_rc']=rc
            assert rc==0 and p.strip()==binding['pid'].encode() and clock()<=binding['end']
        except Exception as ex:
            d.update(status='NOT_BOUND',bind_error=type(ex).__name__,confirm_action='REFUSED_PROCESS_CHANGED_OR_UNKNOWN')
            raise AssertionError('synthetic confirmation not sent: bound process changed or could not be rechecked') from None
    try:tap_confirm();ready()
    except Exception:
        if binding is not None:
            deadline=clock()+12
            if start is None:d['crash']={'status':'NOT_OBSERVED','reason':'NO_CLEAN_CLOCK_WINDOW'}
            else:
                try:
                    assert clock()-binding['armed_at']<=70;stop=_note_clock(read,clock,deadline,d,'after');assert 0<=int(stop[:10])-int(start[:10])<=70
                    # Close at the observed whole second, not at a fabricated end-of-second.
                    rc,raw=read(_note_crash_args(binding['pid'],start),32768,min(5,deadline-clock()));assert rc==0;d['crash']=_note_crash_frames(raw,binding['pid'],start,stop)
                except Exception as ex:d['crash']={'status':'NOT_OBSERVED','reason':type(ex).__name__}
            try:
                # A clock-format/log refusal is not a database result. The independent read still
                # requires the exact bound app, a stopped process and two identical DB/WAL images.
                dbtrace={'stage':'time_since_bind','command_rc':None};assert clock()-binding['armed_at']<=70
                d['database']=_note_db_state(read,clock,deadline,pkg,initial,note,sibling,owner,dbtrace)
            except Exception as ex:d['database']={'status':'NOT_VERIFIED','reason':type(ex).__name__,**dbtrace}
        raise
    else:d['returned_to_app']=True

def _note_diag_selftest():
    import tempfile
    p=_NOTE_DIAG_PKG;pid='5371';t='1795650000.000000000';t2='1795650002.000000000';boot=b'Name:\tapp\nUid:\t10077\t10077\t10077\t10077\n';first=b'1795650001.350  5371  5371 E AndroidRuntime: ';fatal=b'\n'.join(first+s for s in [b'FATAL EXCEPTION: main',b'Process: '+p.encode()+b', PID: 5371',b'java.lang.IllegalStateException: never publish private fixture message',b'    at com.supercubegame.pockettodo.Example.finish(Example.java:91)']);scope=(26,'emulator-5554',p,True);seen={};
    with tempfile.TemporaryDirectory() as directory:
        path=Path(directory)/'pocket-v12.db';db=sqlite3.connect(path);db.executescript('CREATE TABLE notes(id,owner,title);CREATE TABLE blocks(id,data);CREATE TABLE field_notes(id,field);CREATE TABLE revision(id,value);CREATE TABLE other(id,value);INSERT INTO notes VALUES("a",1,"same"),("b",1,"same");INSERT INTO blocks VALUES("a","one"),("b","two");INSERT INTO field_notes VALUES("a",2);INSERT INTO revision VALUES(1,11);INSERT INTO other VALUES(1,"unchanged");');db.commit();before={q:db.execute('select * from '+q+' order by rowid').fetchall() for q in ['notes','blocks','field_notes','revision','other']};plain=path.read_bytes();assert db.execute('pragma journal_mode=wal').fetchone()==('wal',);db.execute('pragma wal_autocheckpoint=0');db.execute('delete from notes where id="a"');db.execute('delete from blocks where id="a"');db.execute('delete from field_notes where id="a"');db.execute('update revision set value=12');db.commit();base=path.read_bytes();wal=Path(str(path)+'-wal').read_bytes();assert wal;db.execute('update other set value="wrong"');db.commit();altered=Path(str(path)+'-wal').read_bytes();db.close()
        def check(mode,api=26,serial='emulator-5554',owner=p,ci=True,success=False):
            calls=[];events=[];proof={};dates=0;pids=0;logs=0;dbreads=0;now=[0.];err=RuntimeError('original ready failure');bound=(api,serial,owner,ci)==scope
            def read(args,cap,seconds):
                nonlocal dates,pids,logs,dbreads
                calls.append(args);assert bound and 0<seconds<=6;word=' '.join(args)
                if word=='shell getprop ro.kernel.qemu':return 0,(b'0' if mode=='outside' else b'1')
                if word=='shell pidof '+p:
                    pids+=1
                    if pids==1:return 0,(b'5371 77' if mode=='multipid' else pid.encode())
                    if pids==2:return (255,b'') if mode=='recheck_unreachable' else (0,b'66') if mode=='changed_pid' else (0,b'5371 5384') if mode=='recheck_ambiguous' else (0,pid.encode())
                    return ((255,b'') if mode=='unreachable' else (0,b'5371') if mode=='still_running' else (1,b''))
                if word=='shell run-as '+p+' id -u':return 0,b'10077'
                if args[-1]=='/proc/5371/cmdline':return 0,(b'other\0' if mode=='other_cmd' else p.encode()+b'\0\0')
                if args[-1]=='/proc/5371/status':return 0,boot if mode!='other_uid' else boot.replace(b'10077',b'10079')
                if word=='shell date +%s':
                    dates+=1;return (17,b'') if mode=='clock_denied' else (0,b'not-a-clock') if mode=='clock_invalid' else (0,(t if dates==1 else t2)[:10].encode()+b'\n')
                if args[0]=='logcat':
                    assert args==['logcat','-b','crash','-d','--pid=5371','-v','epoch','-T',t,'AndroidRuntime:E','*:S'];logs+=1
                    if logs==1:return (0,b'private previous sample' if mode=='prior_log' else b'--------- beginning of crash\n')
                    return (0,(b'' if mode=='empty' else fatal.replace(p.encode(),b'other') if mode=='wrong_header' else fatal))
                if word=='exec-out run-as '+p+' ls -1 databases':return 0,b'pocket-v12.db\npocket-v12.db-journal' if mode=='journal' else b'pocket-v12.db' if mode=='unchanged' else b'pocket-v12.db\npocket-v12.db-wal'
                if args[-1]=='databases/pocket-v12.db':
                    dbreads+=1;return (0,plain if mode=='unchanged' else (base+b'!' if mode=='changing' and dbreads==2 else base))
                if args[-1]=='databases/pocket-v12.db-wal':return 0,(altered if mode=='sibling_changed' else wal)
                raise AssertionError('unexpected read '+word)
            def tap():events.append('tap')
            def ready():
                events.append('ready')
                if not success:raise err
            try:_note_confirm_once(tap,ready,proof,'adb',serial,api,owner,ci,before,'a','b',1,reader=read,clock=lambda:now[0])
            except Exception as ex:
                if mode in ('changed_pid','recheck_unreachable','recheck_ambiguous'):
                    assert not events and isinstance(ex,AssertionError) and 'synthetic confirmation not sent' in str(ex)
                    d=proof['confirm_diagnostic'];assert d['status']=='NOT_BOUND' and d['bind_stage']=='same_live_pid' and d['confirm_action']=='REFUSED_PROCESS_CHANGED_OR_UNKNOWN' and 'database' not in d and 'crash' not in d and not dbreads and logs<=1
                    seen[mode]=1;return
                assert not success and ex is err
            else:assert success
            assert events==['tap','ready'];assert 'private fixture message' not in str(proof);assert all(a[0] in ('shell','exec-out','logcat') for a in calls);d=proof.get('confirm_diagnostic',{})
            if not bound:assert not calls and not d
            elif mode in ('outside','multipid','other_cmd','other_uid'):assert d['status']=='NOT_BOUND' and 'database' not in d and not any(a[0]=='logcat' for a in calls)
            elif success:assert d.get('returned_to_app') is True and logs==1 and not any(a[-1].startswith('databases/') for a in calls)
            elif mode in ('clock_invalid','clock_denied','prior_log'):
                assert d['clock_status']=='NOT_ARMED' and d['crash']=={'status':'NOT_OBSERVED','reason':'NO_CLEAN_CLOCK_WINDOW'} and logs<=1 and 'private previous sample' not in str(proof);assert d['database']['status']=='DB_EXACT_ONE_DELETION'
                if mode=='clock_denied':assert d['clock_rc']==17 and d['clock_stage']=='before'
            else:
                assert d['status']=='BOUND';dbstat=d['database']['status'];log=d['crash']['status'];assert dbstat==('NOT_VERIFIED' if mode in ('still_running','unreachable','changing','journal') else 'DB_OTHER_OBSERVED' if mode=='sibling_changed' else 'DB_EXACT_BEFORE' if mode=='unchanged' else 'DB_EXACT_ONE_DELETION'),(mode,d)
                if dbstat!='NOT_VERIFIED':assert d['database']['physical_media']=='NOT_OBSERVED'
                else:
                    trace=d['database'];assert trace['stage']=={'still_running':'before_pid','unreachable':'before_pid','changing':'same_images','journal':'first_names'}[mode]
                    if mode in ('still_running','unreachable'):assert (trace['process'],trace['command_rc'])==(('present',0) if mode=='still_running' else ('unknown',255))
                assert log==('NO_UNIQUE_OWNED_FATAL' if mode in ('empty','wrong_header') else 'OWNED_FATAL_HEADER')
                if log=='OWNED_FATAL_HEADER':assert d['crash']['exception_types']==['java.lang.IllegalStateException'] and d['crash']['frames']==['com.supercubegame.pockettodo.Example.finish(Example.java:91)']
            seen[mode+str(api)+serial+owner+str(ci)+str(success)]=1
        for mode in ['exact','unchanged','sibling_changed','changing','journal','unreachable','still_running','empty','wrong_header','outside','multipid','other_cmd','other_uid','clock_invalid','clock_denied','prior_log','changed_pid','recheck_unreachable','recheck_ambiguous']:check(mode)
        check('success',success=True);check('other_api',api=34);check('phone',serial='phone');check('off_ci',ci=False);check('other_pkg',owner='example')
    for bad in [fatal.replace(b'1795650001.350',b'1795600000.000'),fatal.replace(b'1795650001.350',b'1795655000.000'),fatal.replace(b'  5371  5371',b'  9991  5371'),fatal+b'\n'+fatal,fatal.replace(b'Process: ',b'NOT A PROCESS: '),fatal.replace(b'E AndroidRuntime:',b'I AndroidRuntime:')]:
        assert _note_crash_frames(bad,pid,t,t2)=={'status':'NO_UNIQUE_OWNED_FATAL'}
    assert len(seen)==24;print('NOTE_CONFIRM_OBSERVATION_HOST 24 delivery/binding/state cases, real SQLite WAL and 6 log negatives; no Android root cause inferred',flush=True)


def deletion_ui_selftest():
    _note_diag_selftest()
    before = ({"notes": [("a", 1, "Same"), ("b", 1, "Same"), ("c", 2, "Same")],
        "blocks": [("a", "image", 0, "IMAGE", None, "asset", "", 0, None),
                   ("b", "image", 0, "IMAGE", None, "asset", "", 0, None),
                   ("b", "private", 1, "TEXT", "PRIVATE", None, "", 1, None)],
        "field_notes": [("b", 8), ("c", 8)], "fields": [(8, "LONG_TEXT")],
        "field_values": [(8, 1, "keep")], "revision": [(1, 9)], "media": [("asset",)]},
        {"asset": "bytes"}, {1: "First", 2: "Second"})
    good = ({"notes": [("a", 1, "Same"), ("c", 2, "Same")],
        "blocks": [("a", "image", 0, "IMAGE", None, "asset", "", 0, None)],
        "field_notes": [("c", 8)], "fields": [(8, "LONG_TEXT")],
        "field_values": [(8, 1, "keep")], "revision": [(1, 10)], "media": [("asset",)]},
        {"asset": "bytes"}, {1: "First", 2: "Second"})
    deletion_readback_check(before, good, "b", 1)
    bads = [copy.deepcopy(before)]
    for table in good[0]:
        bad = copy.deepcopy(good); bad[0][table] = []; bads.append(bad)
    bad = copy.deepcopy(good); bad[1].clear(); bads.append(bad)
    bad = copy.deepcopy(good); bad[2][1] = "Changed"; bads.append(bad)
    bad = copy.deepcopy(good); bad[0]["notes"].reverse(); bads.append(bad)
    bad = copy.deepcopy(good); bad[0]["revision"] = [(1, 11)]; bads.append(bad)
    for bad in bads:
        try: deletion_readback_check(before, bad, "b", 1)
        except AssertionError: continue
        raise AssertionError("delete readback negative survived")
    for note, owner in (("missing", 1), ("b", 2)):
        try: deletion_expected(before, note, owner)
        except AssertionError: continue
        raise AssertionError("delete wrong identity accepted")
    receipt_good = deletion_ui_sample()
    assert deletion_ui_receipt(receipt_good, 26, "source", "run", "a"*64)
    invalid = [None, {}]
    for key in receipt_good:
        bad = copy.deepcopy(receipt_good); del bad[key]; invalid.append(bad)
    for key, value in (("status", "FAIL"), ("api", True), ("api", 34), ("commit", "old"),
            ("run_id", "old"), ("apk_sha256", "b"*64), ("labels", DELETE_UI_LABELS[::-1]),
            ("checks", True), ("scope", "HOST_ONLY"), ("release_ready", True),
            ("note_id", ""), ("sibling_id", "b"), ("owner", True), ("owner", 0),
            ("deleted_blocks", True), ("deleted_blocks", 0), ("state", "NOT_VERIFIED")):
        bad = copy.deepcopy(receipt_good); bad[key] = value; invalid.append(bad)
    for index in range(len(DELETE_UI_LABELS)):
        bad = copy.deepcopy(receipt_good); bad["labels"].pop(index); bad["checks"] -= 1; invalid.append(bad)
    for bad in invalid:
        assert not deletion_ui_receipt(bad, 26, "source", "run", "a"*64), "delete receipt negative survived"
    print("DELETE_UI_HOST_CONTROLS readback=1_positive_"+str(len(bads)+2)+
          "_negative receipt=1_positive_"+str(len(invalid))+"_negative HOST_ONLY", flush=True)


def rename_expected(before, note, owner, title):
    expected = copy.deepcopy(before)
    rows = expected[0]["notes"]
    indexes = [i for i, row in enumerate(rows) if row[0] == note and row[1] == owner]
    assert len(indexes) == 1 and isinstance(title, str) and title.strip()
    index = indexes[0]
    assert len(rows[index]) == 3 and expected[0]["revision"][0][0] == 1
    if title != rows[index][2]:
        rows[index] = (note, owner, title)
        rev = expected[0]["revision"]
        assert len(rev) == 1 and type(rev[0][1]) is int and rev[0][1] < 9223372036854775807
        rev[0] = (1, rev[0][1]+1)
    return expected


def rename_readback_check(before, actual, note, owner, title):
    assert actual == rename_expected(before, note, owner, title), "rename changed wrong note, order, revision, content or media"


def rename_selftest():
    before = ({"notes": [("a", 1, "Same"), ("b", 1, "Same"), ("c", 2, "Same")],
               "revision": [(1, 9)], "blocks": [("b", "t", "private")]},
              {"asset": "bytes"}, {1: "First", 2: "Second"})
    good = copy.deepcopy(before)
    good[0]["notes"][1] = ("b", 1, "Renamed")
    good[0]["revision"] = [(1, 10)]
    rename_readback_check(before, good, "b", 1, "Renamed")
    rename_readback_check(before, copy.deepcopy(before), "b", 1, "Same")
    reverted = copy.deepcopy(before); reverted[0]["revision"] = [(1, 11)]
    rename_readback_check(good, reverted, "b", 1, "Same")
    bads = [copy.deepcopy(before)]
    for mode in range(8):
        bad = copy.deepcopy(good)
        if mode == 0: bad[0]["notes"][0] = ("a", 1, "Renamed")
        if mode == 1: bad[0]["notes"][2] = ("c", 2, "Renamed")
        if mode == 2: bad[0]["notes"].reverse()
        if mode == 3: bad[0]["notes"][1] = ("b", 2, "Renamed")
        if mode == 4: bad[0]["revision"] = [(1, 11)]
        if mode == 5: bad[0]["blocks"] = []
        if mode == 6: bad[1]["asset"] = "changed"
        if mode == 7: bad[2][1] = "changed"
        bads.append(bad)
    for bad in bads:
        try: rename_readback_check(before, bad, "b", 1, "Renamed")
        except AssertionError: continue
        raise AssertionError("rename negative survived")
    print("RENAME_HOST_CONTROLS 3_positive_9_negative HOST_ONLY", flush=True)


def summary_expected(data, owner):
    notes = [r for r in data["notes"] if r[1] == owner]
    result = {"note-count-"+str(owner): "笔记 · "+str(len(notes))+" 篇"}
    trim = "".join(chr(i) for i in range(33))
    for index, note in enumerate(notes):
        blocks = sorted((r for r in data["blocks"] if r[0] == note[0]), key=lambda r: r[2])
        texts = [r[4].strip(trim) for r in blocks if r[7] == 0 and r[3] == "TEXT" and r[4].strip(trim)]
        if texts:
            preview = texts[0][:80] + ("…" if len(texts[0]) > 80 else "")
        elif any(r[7] == 0 and r[3] == "IMAGE" for r in blocks):
            preview = "图片笔记"
        else:
            preview = "私有内容（摘要已隐藏）" if any(r[7] == 1 for r in blocks) else "空笔记"
        result["note-title-"+note[0]] = str(index+1)+". "+note[2]
        result["note-activity-"+str(owner) if index == 0 else "note-summary-"+note[0]] = preview
    return result


def summary_ui_check(expected, actual, order):
    assert actual == expected, "summary UI missing, extra, private, wrong-owner or wrong-text row"
    assert order == [key for key in expected if key.startswith("note-title-")], "summary display order differs"


def summary_selftest():
    data = {"notes": [("n1", 1, "Same"), ("n2", 1, "Same"), ("n3", 2, "Other")],
            "blocks": [("n1", "t", 0, "TEXT", "PRIVATE", None, "", 1, None),
                       ("n1", "u", 1, "TEXT", "Public", None, "", 0, None),
                       ("n3", "v", 0, "TEXT", "OTHER_OWNER", None, "", 0, None)]}
    expected = {"note-count-1": "笔记 · 2 篇", "note-title-n1": "1. Same",
                "note-activity-1": "Public", "note-title-n2": "2. Same", "note-summary-n2": "空笔记"}
    assert summary_expected(data, 1) == expected
    assert summary_expected(data, 99) == {"note-count-99": "笔记 · 0 篇"}
    summary_ui_check(expected, dict(expected), ["note-title-n1", "note-title-n2"])
    bads = []
    for key in expected:
        bad = dict(expected); del bad[key]; bads.append((bad, ["note-title-n1", "note-title-n2"]))
    for key, value in (("note-activity-1", "PRIVATE"), ("note-summary-n2", "OTHER_OWNER"),
                       ("note-count-1", "笔记 · 1 篇"), ("note-title-n2", "1. Same"),
                       ("note-summary-n3", "OTHER_OWNER")):
        bad = dict(expected); bad[key] = value; bads.append((bad, ["note-title-n1", "note-title-n2"]))
    bads.append((dict(expected), ["note-title-n2", "note-title-n1"]))
    for actual, order in bads:
        try: summary_ui_check(expected, actual, order)
        except AssertionError: continue
        raise AssertionError("summary UI negative survived")
    hidden = copy.deepcopy(data); hidden["blocks"][1] = ("n1", "u", 1, "TEXT", "Public", None, "", 1, None)
    assert summary_expected(hidden, 1)["note-activity-1"] == "私有内容（摘要已隐藏）"
    print("SUMMARY_UI_HOST_CONTROLS projection=3 observer=1_positive_11_negative HOST_ONLY", flush=True)


def markdown_check(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        assert z.namelist() == ["notes.md"], "batch ZIP membership"
        assert z.getinfo("notes.md").file_size == len(EXPECTED.encode())
        assert z.read("notes.md").decode("utf-8") == EXPECTED, "batch text/order/privacy"


def pdf_text_check(text):
    assert "".join(text.split()) == "SecondeditedBatchsecond", "batch PDF text/order/privacy"


def cancel_readback_check(before_paths, after_paths, filename, baseline, actual):
    # Download directory membership, not arbitrary-provider atomicity or file-content proof.
    assert "/sdcard/Download/"+filename not in before_paths, "cancel target already exists"
    assert after_paths == before_paths, "cancel changed Download file membership"
    assert actual == baseline, "cancel changed database or private media"


def privacy_readback_check(baseline, actual, note, block):
    rows = baseline[0]["blocks"]
    matches = [i for i, row in enumerate(rows) if row[0] == note and row[1] == block]
    assert len(matches) == 1, "privacy target must be one exact composite identity"
    index = matches[0]
    assert len(rows[index]) == 9 and rows[index][3] == "TEXT" and rows[index][7] == 0
    expected = copy.deepcopy(baseline)
    changed = list(rows[index]); changed[7] = 1
    expected[0]["blocks"][index] = tuple(changed)
    assert actual == expected, "privacy injection changed more than target flag or bumped revision"


def stale_output_check(paths, filename, raw):
    assert (paths == [] and raw is None) or (
        paths == ["/sdcard/Download/"+filename] and type(raw) is bytes and raw == b""
    ), "stale batch output must be absent or exactly empty"


def receipt(value, api, source, run, apk):
    if not isinstance(value, dict):
        return False
    if not order_ui_receipt(value.get("order_ui"), api, source, run, apk):
        return False
    if not note_management.accepted(value.get("note_management"), api, source, run, apk):
        return False
    if not deletion_ui_receipt(value.get("deletion_ui"), api, source, run, apk):
        return False
    if not (value.get("status") == "PASS" and value.get("scope") == SCOPE and
            type(value.get("api")) is int and value["api"] == api and
            value.get("commit") == source and value.get("run_id") == run and
            isinstance(apk, str) and re.fullmatch("[0-9a-f]{64}", apk) and
            value.get("apk_sha256") == apk and value.get("labels") == LABELS and
            type(value.get("checks")) is int and value["checks"] == len(LABELS) and
            value.get("release_ready") is False):
        return False
    summary = value.get("summary_ui")
    rename = value.get("rename_ui")
    if not isinstance(rename, dict) or not (
            rename.get("status") == "PASS" and rename.get("labels") == RENAME_LABELS and
            type(rename.get("checks")) is int and rename["checks"] == len(RENAME_LABELS) and
            type(rename.get("api")) is int and rename["api"] == api and
            rename.get("commit") == source and rename.get("run_id") == run and
            rename.get("apk_sha256") == apk and rename.get("release_ready") is False and
            rename.get("scope") == "NATIVE_NOTE_RENAME_EXACT_ID_RESTART_NOT_LMK"):
        return False
    if not isinstance(summary, dict) or not (
            summary.get("status") == "PASS" and summary.get("labels") == SUMMARY_LABELS and
            type(summary.get("checks")) is int and summary["checks"] == len(SUMMARY_LABELS) and
            type(summary.get("api")) is int and summary["api"] == api and
            summary.get("commit") == source and summary.get("run_id") == run and
            summary.get("apk_sha256") == apk and summary.get("release_ready") is False and
            summary.get("scope") == "NATIVE_ACTIVITY_SUMMARIES_SYNTHETIC_RESTART_NOT_LMK"):
        return False
    outputs = value.get("outputs")
    if not isinstance(outputs, dict) or set(outputs) != {x[0] for x in FORMATS}:
        return False
    stale = value.get("stale_privacy")
    if not isinstance(stale, dict) or set(stale) != {x[0] for x in FORMATS}:
        return False
    for kind, _, _ in FORMATS:
        proof = stale[kind]
        if not isinstance(proof, dict) or not (
                isinstance(proof.get("note_id"), str) and proof["note_id"] and
                isinstance(proof.get("block_id"), str) and proof["block_id"] and
                isinstance(proof.get("helper_sha256"), str) and re.fullmatch("[0-9a-f]{64}", proof["helper_sha256"]) and
                proof.get("scope") == "SAME_REVISION_SECOND_NOTE_ONE_PRIVATE_FLAG" and
                proof.get("publication") in ("EMPTY", "ABSENT") and
                type(proof.get("published_bytes")) is int and proof["published_bytes"] == 0 and
                proof.get("state") == "EXACT_CHANGED_STATE_THEN_EXACT_BASELINE_RESTORED"):
            return False
        o = outputs[kind]
        if not isinstance(o, dict):
            return False
        if not (type(o.get("bytes")) is int and 0 < o["bytes"] <= 16777216 and
                isinstance(o.get("sha256"), str) and re.fullmatch("[0-9a-f]{64}", o["sha256"]) and
                o.get("state") == "ALL_TABLES_AND_ALL_MEDIA_UNCHANGED" and
                o.get("observer") == ("EXACT_MEMBERS_UTF8" if kind == "MARKDOWN" else
                                     "EXACT_PDF_TEXT" if kind == "PDF" else "TWO_TEXT_BANDS_NOT_OCR")):
            return False
    return True


PAGE_CHECK = r'''
import java.awt.image.BufferedImage;
import javax.imageio.ImageIO;
import java.io.File;
public class BatchPageCheck {
 static void check(BufferedImage p) {
  if(p==null||p.getWidth()!=595||p.getHeight()!=842)throw new AssertionError("dimensions");
  boolean[] rows=new boolean[842];
  for(int y=0;y<842;y++)for(int x=0;x<595;x++){
   int v=p.getRGB(x,y);
   if(v!=0xffffffff){
    if((v>>>24)!=255||x<36||x>=260||y<36||y>=130)throw new AssertionError("outside text region");
    rows[y]=true;
   }
  }
  int bands=0;boolean before=false;
  for(boolean row:rows){if(row&&!before)bands++;before=row;}
  if(bands!=2)throw new AssertionError("exactly two text bands");
 }
 static BufferedImage blank(){
  BufferedImage p=new BufferedImage(595,842,2);
  for(int y=0;y<842;y++)for(int x=0;x<595;x++)p.setRGB(x,y,0xffffffff);
  return p;
 }
 public static void main(String[] args)throws Exception{
  if(args[0].equals("--selftest")){
   BufferedImage good=blank();good.setRGB(40,42,0xff000000);good.setRGB(40,82,0xff000000);check(good);
   for(int mode=0;mode<5;mode++){
    BufferedImage bad=blank();
    if(mode>0)bad.setRGB(40,42,0xff000000);
    if(mode>1)bad.setRGB(40,82,0xff000000);
    if(mode==2)bad.setRGB(40,102,0xff000000);
    if(mode==3)bad.setRGB(300,200,0xff000000);
    if(mode==4)bad.setRGB(40,42,0x80000000);
    try{check(bad);}catch(AssertionError expected){continue;}
    throw new AssertionError("negative pixel control survived "+mode);
   }
   System.out.println("BATCH_PAGE_CONTROLS 1 positive 5 negatives");return;
  }
  check(ImageIO.read(new File(args[0])));System.out.println("BATCH_PAGE_PASS");
 }
}
'''


def scan_batch_summaries(read_nodes, swipe, expected, package, records,
                         viewport_for, gesture_for):
    """25 observations, at most 24 useful gestures; never retry wrong content.

    Bounds describe observed UI geometry, not Android touch/scroll physics.
    The caller owns records before entry so failures cannot discard them.
    """
    actual, order, frames = {}, [], []
    previous = None
    for attempt in range(25):
        record = {"attempt": attempt, "status": "READING"}
        records.append(record)
        try:
            current = list(read_nodes())
            signature = hashlib.sha256(json.dumps(
                [sorted(n.attrib.items()) for n in current],
                ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
            record.update(frame_sha256=signature,
                          changed_from_previous=None if previous is None else signature != previous)
            previous = signature
            viewport = viewport_for(current, package)
            record["viewport"] = list(viewport)
            frame, seen = [], set()
            record["rows"] = frame
            for node in current:
                key = node.get("content-desc", "")
                if not key.startswith(("note-count-", "note-title-", "note-activity-", "note-summary-")):
                    continue
                value = node.get("text", "")
                frame.append({"id": key, "text": value, "bounds": node.get("bounds")})
                assert key not in seen, "duplicate summary identity in frame"
                seen.add(key)
                assert node.get("package") == package, "summary belongs to another package"
                match = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", node.get("bounds", ""))
                assert match, "summary has malformed bounds"
                x1, y1, x2, y2 = map(int, match.groups())
                left, top, right, bottom = viewport
                assert left <= x1 < x2 <= right and top <= y1 < y2 <= bottom, "summary outside observed viewport"
                assert key in expected, "unexpected summary identity"
                assert value == expected[key], "summary text differs"
                assert key not in actual or actual[key] == value, "summary changed while scrolling"
                if key.startswith("note-title-") and key not in actual:
                    order.append(key)
                actual[key] = value
            frames.append(frame)
            record["missing"] = sorted(set(expected) - set(actual))
            if set(expected) <= set(actual):
                summary_ui_check(expected, actual, order)
                record["status"] = "EXACT_SUMMARIES_FOUND"
                return frames
            if attempt < 24:
                coordinates = gesture_for(viewport)
                record.update(gesture=list(coordinates), duration_ms=350, status="SWIPE_REQUESTED")
                swipe(*coordinates)
            else:
                record["status"] = "ABSENT_AT_BOUND"
        except Exception as exc:
            record.update(status="FAILED", error=repr(exc))
            raise
    raise AssertionError("summary rows unreachable: " + repr(set(expected) - set(actual)))


def batch_scroll_selftest():
    # Run the actual scanner and shared geometry, not an alternative implementation.
    import inspect
    import ast
    # Importing emulator_gate changes cwd and requires Android runner variables.
    # Compile only its two pure geometry functions for this host-only control.
    geometry_source = Path(__file__).with_name("emulator_gate.py").read_text()
    geometry_tree = ast.parse(geometry_source)
    names = {"summary_viewport", "summary_gesture"}
    functions = [node for node in geometry_tree.body
                 if isinstance(node, ast.FunctionDef) and node.name in names]
    assert len(functions) == 2 and {node.name for node in functions} == names
    geometry = {"re": re}
    exec(compile(ast.Module(body=functions, type_ignores=[]), "<actual-shared-geometry>", "exec"), geometry)
    summary_viewport, summary_gesture = geometry["summary_viewport"], geometry["summary_gesture"]
    package = "test.package"
    viewport = (18, 293, 302, 578)
    expected = {"note-count-1": "笔记 · 2 篇", "note-title-a": "1. Same",
                "note-activity-1": "Public", "note-title-b": "2. Same",
                "note-summary-b": "空笔记"}

    def bounds(box):
        return "[%d,%d][%d,%d]" % box

    def frame(keys, box=viewport):
        left, top, right, bottom = box
        nodes = [ET.Element("node", {"content-desc": "activity-details-scroll",
                 "package": package, "class": "android.widget.ScrollView",
                 "enabled": "true", "bounds": bounds(box)})]
        for key in keys:
            nodes.append(ET.Element("node", {"content-desc": key, "text": expected[key],
                         "package": package, "bounds": bounds((left, top+1, right, top+2))}))
        return nodes

    def exercise(fn, frames, want_failure=None, want_swipes=None):
        receipts, gestures, observations = [], [], []
        def read():
            at = len(observations)
            result = frames[min(at, len(frames)-1)]
            observations.append(result)
            return result
        def swipe(x1, y1, x2, y2):
            left, top, right, bottom = summary_viewport(observations[-1], package)
            assert left < x1 == x2 < right and top < y2 < y1 < bottom, "gesture outside viewport"
            assert (x1, y1, x2, y2) == summary_gesture((left, top, right, bottom)), "gesture is not half viewport"
            gestures.append((x1, y1, x2, y2))
        try:
            result = fn(read, swipe, expected, package, receipts, summary_viewport, summary_gesture)
        except AssertionError as exc:
            assert want_failure is not None and want_failure in str(exc), (want_failure, str(exc))
            result = None
        else:
            assert want_failure is None, "negative accepted: "+str(want_failure)
        assert len(receipts) == len(observations), "missing frame receipt"
        for i, record in enumerate(receipts):
            assert record["attempt"] == i
            assert re.fullmatch("[0-9a-f]{64}", record["frame_sha256"])
            assert record["changed_from_previous"] is (None if i == 0 else
                record["frame_sha256"] != receipts[i-1]["frame_sha256"])
        if want_swipes is not None:
            assert len(gestures) == want_swipes, "gesture budget changed"
        if want_failure is None:
            assert receipts[-1]["status"] == "EXACT_SUMMARIES_FOUND"
            assert receipts[-1]["missing"] == []
            assert result and all(isinstance(f, list) for f in result)
        elif want_failure == "summary rows unreachable":
            assert len(receipts) == 25 and receipts[-1]["status"] == "ABSENT_AT_BOUND"
            assert receipts[-1]["missing"] == sorted(expected)
        else:
            assert receipts[-1]["status"] == "FAILED" and receipts[-1]["error"]
        for record, gesture in zip(receipts, gestures):
            assert record["gesture"] == list(gesture), "missing gesture receipt"
            assert record["duration_ms"] == 350
        return receipts

    all_keys = list(expected)
    exercise(scan_batch_summaries, [frame(all_keys)], want_swipes=0)
    # Changed viewport on the second observation: never reuse stale geometry.
    shifted = (31, 117, 391, 617)
    exercise(scan_batch_summaries, [frame(all_keys[:2]), frame(all_keys[2:4], shifted),
                                   frame(all_keys[4:], shifted)], want_swipes=2)
    for box in ((18, 293, 302, 578), (18, 281, 302, 578), (0, 0, 1080, 1920), (1, 1, 5, 5)):
        exercise(scan_batch_summaries, [frame([], box), frame(all_keys, box)], want_swipes=1)
    exercise(scan_batch_summaries, [frame([])]*24+[frame(all_keys)], want_swipes=24)
    exercise(scan_batch_summaries, [frame([])], "summary rows unreachable", 24)
    negatives = []
    for key, value, message in (
        ("package", "other", "another package"), ("class", "wrong", "invalid summary viewport"),
        ("enabled", "false", "invalid summary viewport"), ("bounds", "bad", "malformed bounds"),
        ("bounds", "[18,293][18,578]", "too small"),
        ("bounds", "[-1,293][302,578]", "malformed bounds")):
        bad = frame(all_keys); bad[0].set(key, value); negatives.append((bad, message))
    negatives.extend([(frame(all_keys)[1:], "missing or duplicate"),
                      (frame(all_keys)+[frame([])[0]], "missing or duplicate")])
    for key, value, message in (
        ("package", "other", "another package"), ("text", "PRIVATE", "summary text differs"),
        ("content-desc", "note-summary-other-owner", "unexpected summary identity"),
        ("bounds", "bad", "malformed bounds"),
        ("bounds", "[18,292][302,300]", "outside observed viewport"),
        ("bounds", "[18,300][18,310]", "outside observed viewport")):
        bad = frame(all_keys); bad[1].set(key, value); negatives.append((bad, message))
    negatives.append((frame(all_keys)+[frame(all_keys)[1]], "duplicate summary identity"))
    negatives.append((frame([all_keys[0], all_keys[3], all_keys[4], all_keys[1], all_keys[2]]),
                      "summary display order differs"))
    for bad, message in negatives:
        exercise(scan_batch_summaries, [bad], message, 0)
    # Wrong content must fail now, not wait until all other expected rows are found.
    partial = frame([all_keys[0]]); partial[1].set("text", "wrong")
    exercise(scan_batch_summaries, [partial], "summary text differs", 0)
    # Exceptions from transport are preserved, not retried; incomplete receipt remains reachable.
    sentinel = OSError("transport sentinel")
    receipts = []
    def broken(): raise sentinel
    try:
        scan_batch_summaries(broken, None, expected, package, receipts, summary_viewport, summary_gesture)
    except OSError as exc:
        assert exc is sentinel and len(receipts) == 1 and receipts[0]["status"] == "FAILED"
    else:
        raise AssertionError("transport failure swallowed")
    # Demonstrate each mutant preserves an ordinary fully-visible case, then is killed
    # by the same checker used above. This is not a replay of original touch physics.
    original = inspect.getsource(scan_batch_summaries)
    mutants = [
        ("coordinates = gesture_for(viewport)", "coordinates = (160, 440, 160, 190)",
         [frame([]), frame(all_keys)], None, 1),
        ("range(25)", "range(24)", [frame([])]*24+[frame(all_keys)], None, 24),
        ("gesture=list(coordinates)", "gesture=[]", [frame([]), frame(all_keys)], None, 1),
        ("assert value == expected[key]", "assert True", [partial], "summary text differs", 0),
        ('assert key not in seen, "duplicate summary identity in frame"',
         'assert True, "duplicate summary identity in frame"',
         [frame(all_keys)+[frame(all_keys)[1]]], "duplicate summary identity", 0),
        ("summary_ui_check(expected, actual, order)", "pass",
         [negatives[-1][0]], "summary display order differs", 0),
    ]
    for old, new, frames, failure, swipes in mutants:
        assert original.count(old) == 1, "mutation anchor drift"
        namespace = dict(globals()); exec(original.replace(old, new), namespace)
        mutated = namespace["scan_batch_summaries"]
        exercise(mutated, [frame(all_keys)], want_swipes=0)
        try:
            exercise(mutated, frames, failure, swipes)
        except AssertionError:
            pass
        else:
            raise AssertionError("batch scroll mutant survived: "+old)
    print("BATCH_SCROLL_HOST positive=7 negative="+str(len(negatives)+3)+
          " witnessed_mutants="+str(len(mutants))+" HOST_ONLY_NOT_ANDROID_PHYSICS", flush=True)


def batch_scroll_wiring_selftest():
    import ast
    import inspect
    def check(source):
        tree = ast.parse(source)
        native_node = tree.body[0]
        summary = next(n for n in native_node.body if isinstance(n, ast.FunctionDef) and n.name == "summary_ui")
        observe = next(n for n in summary.body if isinstance(n, ast.FunctionDef) and n.name == "observe")
        required = ast.parse(
            'navigation = {"label": label, "owner": owner, "frames": []}\n'
            'proof.setdefault("navigation", []).append(navigation)\n'
            'def bounded_swipe(x1, y1, x2, y2):\n'
            '    shell("input", "swipe", str(x1), str(y1), str(x2), str(y2), "350")\n'
            'frames = scan_batch_summaries(nodes, bounded_swipe, expected, gate.PKG, '
            'navigation["frames"], gate.summary_viewport, gate.summary_gesture)\n').body
        wanted = [ast.dump(n) for n in required]
        actual = [ast.dump(n) for n in observe.body]
        assert sum(actual[i:i+len(wanted)] == wanted for i in range(len(actual))) == 1, "batch navigation wiring missing"
        # The caller may no longer contain its old fixed-coordinate scan loop.
        assert not any(isinstance(n, ast.For) for n in observe.body
                       if any(isinstance(a, ast.Constant) and a.value == 25 for a in ast.walk(n))), "old scanner retained"
    source = inspect.getsource(native)
    check(source)
    # Mutation anchors belong to summary_ui, not unrelated detail navigators.
    native_node = ast.parse(source).body[0]
    summary_node = next(n for n in native_node.body
                        if isinstance(n, ast.FunctionDef) and n.name == "summary_ui")
    lines = source.splitlines(keepends=True)
    source = lines[0] + "".join(lines[summary_node.lineno-1:summary_node.end_lineno])
    check(source)
    mutants = [
        ('proof.setdefault("navigation", []).append(navigation)', 'pass'),
        ('navigation["frames"],', '[],'),
        ('gate.summary_gesture)', 'gate.wrong_gesture)'),
    ]
    for old, new in mutants:
        assert source.count(old) == 1, "wiring mutation anchor drift"
        try:
            check(source.replace(old, new))
        except AssertionError as exc:
            assert str(exc) == "batch navigation wiring missing"
        else:
            raise AssertionError("batch navigation wiring mutation survived")
    print("BATCH_SCROLL_WIRING positive=1 negative=3 ACTUAL_NATIVE_AST_NOT_DEVICE", flush=True)


def scan_detail_navigation(read_nodes, swipe, package, records, viewport_for,
                           gesture_for, expected, buttons, forbidden, target=None):
    """Read at most 25 frames; gestures use each frame's measured detail viewport.

    target mode locates one actionable detail control. Scan mode verifies every
    summary and boundary button; disabled boundary buttons are valid evidence.
    Neither mode navigates activity lists or confirmation dialogs.
    """
    actual, order, controls = {}, [], {}
    previous = None
    for attempt in range(25):
        record = {"attempt": attempt, "status": "READING"}
        records.append(record)
        try:
            frame = list(read_nodes())
            signature = hashlib.sha256(json.dumps(
                [sorted(n.attrib.items()) for n in frame],
                ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
            record.update(frame_sha256=signature,
                          changed_from_previous=None if previous is None else signature != previous)
            previous = signature
            viewport = viewport_for(frame, package)
            record["viewport"] = list(viewport)
            record["rows"] = []
            seen = set()
            found = None
            for node in frame:
                key = node.get("content-desc", "")
                assert key not in forbidden, "deleted identity still visible"
                summary = key.startswith(("note-count-", "note-title-", "note-activity-", "note-summary-"))
                button = key.startswith(("note-up-", "note-down-"))
                relevant = key == target if target is not None else summary or (button and buttons is not None)
                if not relevant:
                    continue
                record["rows"].append(dict(id=key, text=node.get("text", ""),
                                           bounds=node.get("bounds"), enabled=node.get("enabled")))
                assert key not in seen, "duplicate detail identity"
                seen.add(key)
                assert node.get("package") == package, "detail belongs to another package"
                match = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", node.get("bounds", ""))
                assert match, "detail has malformed bounds"
                x1, y1, x2, y2 = map(int, match.groups())
                left, top, right, bottom = viewport
                assert left <= x1 < x2 <= right and top <= y1 < y2 <= bottom, "detail outside viewport"
                if target is not None:
                    assert node.get("class") == "android.widget.Button", "detail control class differs"
                    assert node.get("enabled") == "true", "detail target disabled"
                    found = node
                elif summary:
                    assert key in expected, "unexpected detail summary identity"
                    text = node.get("text", "")
                    assert text == expected[key], "detail summary text differs"
                    assert key not in actual or actual[key] == text, "detail summary changed"
                    if key.startswith("note-title-") and key not in actual:
                        order.append(key)
                    actual[key] = text
                elif buttons is not None:
                    assert key in buttons, "unexpected order control identity"
                    assert node.get("class") == "android.widget.Button", "order control class differs"
                    assert node.get("enabled") == buttons[key], "wrong order boundary " + key
                    controls[key] = node.get("enabled")
            record["missing_summaries"] = sorted(set(expected) - set(actual))
            record["missing_controls"] = sorted(set(buttons or {}) - set(controls))
            if target is not None and found is not None:
                record["status"] = "EXACT_CONTROL_FOUND"
                return found
            if target is None and set(expected) <= set(actual) and set(buttons or {}) <= set(controls):
                summary_ui_check(expected, actual, order)
                record["status"] = "EXACT_DETAIL_FOUND"
                return None
            if attempt < 24:
                coordinates = gesture_for(viewport)
                record.update(gesture=list(coordinates), duration_ms=350, status="SWIPE_REQUESTED")
                swipe(*coordinates)
            else:
                record["status"] = "ABSENT_AT_BOUND"
        except Exception as exc:
            record.update(status="FAILED", error=repr(exc))
            raise
    if target is not None:
        raise AssertionError("detail control unreachable " + target)
    raise AssertionError("detail summary/control coverage incomplete")


def detail_navigation_selftest():
    import ast
    import inspect
    source = Path(__file__).with_name("emulator_gate.py").read_text()
    functions = [n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef)
                 and n.name in {"summary_viewport", "summary_gesture"}]
    assert len(functions) == 2
    scope = {"re": re}
    exec(compile(ast.Module(body=functions, type_ignores=[]), "<actual-detail-geometry>", "exec"), scope)
    viewport_for, gesture_for = scope["summary_viewport"], scope["summary_gesture"]
    package = "test.package"
    expected = {"note-count-1": "2", "note-title-a": "1. Same", "note-activity-1": "Public",
                "note-title-b": "2. Same", "note-summary-b": "Empty"}
    buttons = {"note-up-a": "false", "note-down-a": "true",
               "note-up-b": "true", "note-down-b": "false"}
    forbidden = ("note-title-deleted", "note-delete-deleted", "note-summary-deleted")
    keys = list(expected) + list(buttons)
    def frame(keys, box=(18,293,302,578)):
        l,t,r,b = box
        bounds = lambda rect: "[%d,%d][%d,%d]" % rect
        out = [ET.Element("node", {"content-desc":"activity-details-scroll", "package":package,
                "class":"android.widget.ScrollView", "enabled":"true", "bounds":bounds(box)})]
        for key in keys:
            out.append(ET.Element("node", {"content-desc":key, "package":package,
                "class":"android.widget.Button" if key.startswith(("note-up-","note-down-","note-delete-")) else "android.widget.TextView",
                "text":expected.get(key,""), "enabled":buttons.get(key,"true"),
                "bounds":bounds((l,t+1,r,t+2))}))
        return out
    def exercise(fn, frames, target=None, failure=None, swipes=0, boundary=True):
        records, calls, observed = [], [], []
        def read():
            f = frames[min(len(observed), len(frames)-1)]
            observed.append(f)
            return f
        def swipe(*coords):
            rect = viewport_for(observed[-1], package)
            assert coords == gesture_for(rect), "wrong measured gesture"
            calls.append(coords)
        try:
            result = fn(read, swipe, package, records, viewport_for, gesture_for,
                        expected if target is None else {}, buttons if boundary and target is None else None,
                        forbidden, target)
        except AssertionError as exc:
            assert failure and failure in str(exc), (failure, str(exc))
            result = None
        else:
            assert failure is None, "negative input accepted"
        assert len(records) == len(observed), "frame receipt missing"
        assert len(calls) == swipes, "observation/gesture budget changed"
        for i, rec in enumerate(records):
            assert rec["attempt"] == i
            assert re.fullmatch("[0-9a-f]{64}", rec["frame_sha256"])
            assert rec["changed_from_previous"] is (None if i==0 else rec["frame_sha256"] != records[i-1]["frame_sha256"])
        for rec, coords in zip(records, calls):
            assert rec["gesture"] == list(coords) and rec["duration_ms"] == 350, "gesture receipt missing"
        if failure:
            assert records[-1]["status"] == ("ABSENT_AT_BOUND" if "coverage incomplete" in failure or "unreachable" in failure else "FAILED")
        else:
            assert records[-1]["status"] == ("EXACT_CONTROL_FOUND" if target else "EXACT_DETAIL_FOUND")
            if target: assert result.get("content-desc") == target
            else: assert records[-1]["missing_summaries"] == records[-1]["missing_controls"] == []
        return records
    positives = [
        ([frame(keys)], None, 0, True),
        ([frame(keys[:2]),frame(keys[2:],(31,117,391,617))],None,1,True),
        ([frame([])]*24+[frame(keys)],None,24,True),
        ([frame(list(expected))],None,0,False),
        ([frame(["note-up-b"])],"note-up-b",0,True),
        ([frame([]),frame(["note-delete-b"])],"note-delete-b",1,False),
        ([frame([])]*24+[frame(["note-down-a"])],"note-down-a",24,True),
    ]
    for frames,target,swipes,boundary in positives:
        exercise(scan_detail_navigation,frames,target,swipes=swipes,boundary=boundary)
    negatives=[]
    for index,field,value,message in [
        (1,"text","PRIVATE","summary text differs"),
        (1,"package","other","another package"),
        (1,"bounds","bad","malformed bounds"),
        (1,"bounds","[18,292][302,300]","outside viewport"),
        (1,"content-desc","note-title-other","unexpected detail summary"),
        (6,"enabled","true","wrong order boundary"),
        (6,"class","android.widget.TextView","control class differs"),
        (6,"content-desc","note-up-other","unexpected order control"),
        (0,"enabled","false","invalid summary viewport"),
        (0,"bounds","bad","malformed bounds"),
        (0,"package","other","another package"),
    ]:
        bad=frame(keys);bad[index].set(field,value)
        negatives.append((bad,None,message,True))
    negatives += [
        (frame(keys)+[frame(["note-title-a"])[1]],None,"duplicate detail identity",True),
        (frame(keys)+[frame(["note-delete-deleted"])[1]],None,"deleted identity still visible",True),
        (frame([keys[0],keys[3],keys[4],keys[1],keys[2]]+list(buttons)),None,"summary display order differs",True),
        (frame(keys)[1:],None,"missing or duplicate",True),
        (frame(keys)+[frame([])[0]],None,"missing or duplicate",True),
    ]
    for field,value,message in [
        ("enabled","false","target disabled"),
        ("class","android.widget.TextView","control class differs"),
        ("package","other","another package"),
        ("bounds","[0,0][1,1]","outside viewport"),
    ]:
        bad=frame(["note-up-b"]);bad[1].set(field,value)
        negatives.append((bad,"note-up-b",message,True))
    for frames,target,message,boundary in negatives:
        exercise(scan_detail_navigation,[frames],target,message,boundary=boundary)
    exercise(scan_detail_navigation,[frame([])],failure="coverage incomplete",swipes=24)
    exercise(scan_detail_navigation,[frame([])],"note-up-b","unreachable",24)
    # Original transport exception must survive, with a retained FAILED record.
    records=[];sentinel=OSError("original transport")
    def broken(): raise sentinel
    try:scan_detail_navigation(broken,None,package,records,viewport_for,gesture_for,{},None,())
    except OSError as exc:assert exc is sentinel and records[0]["status"]=="FAILED"
    else:raise AssertionError("transport swallowed")
    mutants=[
        ("coordinates = gesture_for(viewport)","coordinates = (160,440,160,190)",
         lambda f:exercise(f,[frame([]),frame(keys)],swipes=1)),
        ("range(25)","range(24)",
         lambda f:exercise(f,[frame([])]*24+[frame(keys)],swipes=24)),
        ("gesture=list(coordinates)","gesture=[]",
         lambda f:exercise(f,[frame([]),frame(keys)],swipes=1)),
        ('assert key not in forbidden,','assert True,',
         lambda f:exercise(f,[frame(keys)+[frame(["note-delete-deleted"])[1]]],failure="deleted identity still visible")),
        ('assert node.get("enabled") == buttons[key],','assert True,',
         lambda f:exercise(f,[negatives[5][0]],failure="wrong order boundary")),
        ("summary_ui_check(expected, actual, order)","pass",
         lambda f:exercise(f,[negatives[13][0]],failure="summary display order differs")),
        ("assert text == expected[key],","assert True,",
         lambda f:exercise(f,[negatives[0][0]],failure="summary text differs")),
        ('assert key not in seen,','assert True,',
         lambda f:exercise(f,[negatives[11][0]],failure="duplicate detail identity")),
    ]
    original=inspect.getsource(scan_detail_navigation)
    for old,new,check in mutants:
        assert original.count(old)==1
        ns=dict(globals());exec(original.replace(old,new,1),ns)
        mutant=ns["scan_detail_navigation"]
        exercise(mutant,[frame(keys)])
        try:check(mutant)
        except AssertionError:pass
        else:raise AssertionError("detail mutant survived "+old)
    print("DETAIL_NAV_HOST positive="+str(len(positives))+" negative="+str(len(negatives)+3)+
          " witnessed_mutants="+str(len(mutants))+" HOST_ONLY_NOT_TOUCH_REPLAY",flush=True)


def detail_navigation_wiring_selftest():
    import ast
    import inspect
    def check(source):
        native_node=ast.parse(source).body[0]
        sections={n.name:n for n in native_node.body if isinstance(n,ast.FunctionDef)}
        total=0
        for name in ("order_ui","deletion_ui"):
            section=sections[name]
            calls=[n for n in ast.walk(section) if isinstance(n,ast.Call) and
                   isinstance(n.func,ast.Name) and n.func.id=="scan_detail_navigation"]
            assert len(calls)==2,"detail caller missing"
            total+=len(calls)
            for call in calls:
                assert [ast.unparse(a) for a in call.args[:6]]==[
                    "nodes","bounded_swipe","gate.PKG","navigation['frames']",
                    "gate.summary_viewport","gate.summary_gesture"],"detail binding missing"
            appends=[n for n in ast.walk(section) if isinstance(n,ast.Expr) and
                     ast.unparse(n)=="proof.setdefault('navigation', []).append(navigation)"]
            assert len(appends)==2,"detail retention missing"
            bounded=[n for n in ast.walk(section) if isinstance(n,ast.FunctionDef) and n.name=="bounded_swipe"]
            assert len(bounded)==2 and all(ast.unparse(n.body[0])==
                "shell('input', 'swipe', str(x1), str(y1), str(x2), str(y2), '350')" for n in bounded),"gesture wiring differs"
            locate=next(n for n in section.body if isinstance(n,ast.FunctionDef) and n.name=="locate")
            assert isinstance(locate.body[0],ast.If)
            wanted="desc.startswith(('note-up-', 'note-down-'))" if name=="order_ui" else "desc == 'note-delete-' + note"
            assert ast.unparse(locate.body[0].test)==wanted,"detail-only scope changed"
            # Original fallback remains for activity list and consent dialog.
            assert any(isinstance(n,ast.For) and ast.unparse(n.iter)=="range(25)" for n in locate.body)
            scan=calls[0] if len(calls[0].args)==9 else calls[1]
            assert len(scan.args)==9
            if name=="order_ui":
                assert [ast.unparse(a) for a in scan.args[6:]]==["expected","buttons","()"]
            else:
                assert [ast.unparse(a) for a in scan.args[6:]]==[
                    "expected","None","('note-title-' + note, 'note-delete-' + note, 'note-summary-' + note)"],"deleted guard missing"
        assert total==4
    source=inspect.getsource(native)
    check(source)
    mutations=[
        ('gate.summary_gesture,\n', 'gate.wrong_gesture,\n'),
        ('proof.setdefault("navigation", []).append(navigation)', 'pass'),
        ('desc == "note-delete-"+note','desc.startswith("note-delete-")'),
        ('("note-title-"+note, "note-delete-"+note, "note-summary-"+note)', '()'),
    ]
    for old,new in mutations:
        assert old in source
        try:check(source.replace(old,new))
        except AssertionError:pass
        else:raise AssertionError("detail wiring omission survived")
    print("DETAIL_NAV_WIRING positive=1 negative="+str(len(mutations))+" ACTUAL_CALLERS_NOT_DEVICE",flush=True)



CRASH_EVIDENCE_LINES = 160
CRASH_EVIDENCE_BYTES = 16384


def crash_evidence(command, pkg):
    """Read-only, one attempt per probe, failure path only. The result says what was
    OBSERVED; an empty probe is NOT_OBSERVED, never proof that nothing crashed."""
    keep = re.compile(r"FATAL EXCEPTION|AndroidRuntime|Process: |PID: |Caused by|Exception|Error:|\tat |"
                      r"Fatal signal|signal \d+|backtrace|tombstone|am_crash|am_proc_died|am_anr|ANR in|"
                      r"has died|Force finishing|Process .{0,80}\(pid \d+\)|OutOfMemory|" + re.escape(pkg))
    probes = (("crash_buffer", ("logcat", "-b", "crash", "-d", "-v", "epoch", "-t", "300"), False),
              ("events_buffer", ("logcat", "-b", "events", "-d", "-v", "epoch", "-t", "600"), True),
              ("main_buffer", ("logcat", "-b", "main,system", "-d", "-v", "epoch", "-t", "4000"), True),
              ("process", ("shell", "-n", "-T", "pidof", pkg), False),
              ("focus", ("shell", "-n", "-T", "dumpsys", "window", "windows"), True))
    out = {"scope": "POST_FAILURE_READ_ONLY_ONE_ATTEMPT_PER_PROBE_NOT_PROOF_OF_CAUSE", "probes": {}}
    for name, args, filtered in probes:
        row = {"args": list(args)}
        try:
            raw = command(*args)
            raw = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
            lines = [l for l in raw.splitlines() if l.strip()]
            if name == "focus":
                lines = [l for l in lines if "mCurrentFocus" in l or "mFocusedApp" in l]
            elif filtered:
                lines = [l for l in lines if keep.search(l)]
            row.update(total_bytes=len(raw.encode()), kept_lines=len(lines), sha256=hashlib.sha256(raw.encode()).hexdigest())
            text = "\n".join(lines[-CRASH_EVIDENCE_LINES:])
            text = text[-CRASH_EVIDENCE_BYTES:]
            row.update(status="OBSERVED" if lines else "NOT_OBSERVED", tail=text)
        except Exception as ex:
            row.update(status="PROBE_FAILED", returncode=getattr(ex, "returncode", None), error=type(ex).__name__ + ": " + str(getattr(ex, "stderr", "") or ex)[-300:])
        out["probes"][name] = row
    return out


def crash_evidence_selftest():
    pkg = "com.supercubegame.pockettodo"
    fatal = ("12-05 17:50:01.100 E/AndroidRuntime( 4242): FATAL EXCEPTION: main\n"
             "12-05 17:50:01.100 E/AndroidRuntime( 4242): Process: " + pkg + ", PID: 4242\n"
             "12-05 17:50:01.100 E/AndroidRuntime( 4242): java.lang.IllegalStateException: boom\n"
             "12-05 17:50:01.100 E/AndroidRuntime( 4242): \tat " + pkg + ".Example.finish(Example.java:91)\n")
    noise = "12-05 17:50:00.000 I/Unrelated( 1): private fixture message\n"
    def fake(table, calls):
        def command(*args):
            calls.append(args)
            value = table(args)
            if isinstance(value, Exception): raise value
            return value
        return command
    def check(fn):
        calls = []
        ev = fn(fake(lambda a: fatal + noise if a[0] == "logcat" and a[2] == "crash" else
                     noise + "x" * 99 + "\nam_crash: [4242," + pkg + "]\n" if a[0] == "logcat" else
                     "mCurrentFocus=Window{u0 Application Error: " + pkg + "}\nother\n" if "dumpsys" in a else "", calls), pkg)
        assert len(calls) == 5 and len(set(map(tuple, calls))) == 5, "one attempt per probe"
        crash = ev["probes"]["crash_buffer"]
        assert crash["status"] == "OBSERVED" and "IllegalStateException" in crash["tail"] and "Example.finish(Example.java:91)" in crash["tail"]
        assert "private fixture message" not in ev["probes"]["main_buffer"]["tail"], "unrelated main-buffer lines kept"
        assert "am_crash" in ev["probes"]["events_buffer"]["tail"]
        assert ev["probes"]["focus"]["tail"].splitlines() == ["mCurrentFocus=Window{u0 Application Error: " + pkg + "}"]
        assert ev["probes"]["process"]["status"] == "NOT_OBSERVED", "empty probe must not read as clean"
        calls = []
        ev = fn(fake(lambda a: subprocess.CalledProcessError(1, a, stderr="no device") if a[0] == "logcat" else "4242\n", calls), pkg)
        assert len(calls) == 5 and ev["probes"]["crash_buffer"]["status"] == "PROBE_FAILED" and ev["probes"]["crash_buffer"]["returncode"] == 1 and ev["probes"]["process"]["status"] == "OBSERVED", "probe failure must not stop later probes or retry"
        calls = []
        big = "".join("E/AndroidRuntime: line %05d %s\n" % (i, "y" * 200) for i in range(5000))
        ev = fn(fake(lambda a: big, calls), pkg)
        row = ev["probes"]["crash_buffer"]
        assert len(row["tail"]) <= CRASH_EVIDENCE_BYTES and row["tail"].splitlines()[-1].startswith("E/AndroidRuntime: line 04999") and row["total_bytes"] == len(big.encode()) and row["kept_lines"] == 5000
        ev = fn(lambda *a: b"\xff\xfe E/AndroidRuntime: bytes\n", pkg)
        assert ev["probes"]["crash_buffer"]["status"] == "OBSERVED", "binary output must decode"
    check(crash_evidence)
    import inspect
    source = inspect.getsource(crash_evidence)
    mutants = [("filtered else", 'elif filtered:\n                lines = [l for l in lines if keep.search(l)]', 'elif filtered:\n                pass'),
               ("status empty", 'status="OBSERVED" if lines else "NOT_OBSERVED"', 'status="OBSERVED"'),
               ("tail from head", 'lines[-CRASH_EVIDENCE_LINES:]', 'lines[:CRASH_EVIDENCE_LINES]'),
               ("byte cap off", 'text = text[-CRASH_EVIDENCE_BYTES:]', 'pass'),
               ("probe error fatal", 'except Exception as ex:', 'except KeyboardInterrupt as ex:'),
               ("retry once", '            raw = command(*args)\n', '            try: raw = command(*args)\n            except Exception: raw = command(*args)\n'),
               ("drop crash probe", '("crash_buffer", ("logcat", "-b", "crash", "-d", "-v", "epoch", "-t", "300"), False),\n              ', '')]
    killed = []
    for name, before, after in mutants:
        assert source.count(before) == 1, name
        mutated = source.replace(before, after, 1); assert mutated != source
        scope = dict(globals()); exec(mutated, scope)
        try: check(scope["crash_evidence"])
        except (AssertionError, subprocess.CalledProcessError): killed.append(name)
        else: raise AssertionError("crash-evidence mutant survived: " + name)
    # Wiring: called exactly once, only inside native()'s failure handler, after the screenshot, before the re-raise.
    tree = ast.parse(Path(__file__).read_text())
    native_fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "native")
    calls = [n for n in ast.walk(native_fn) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "crash_evidence"]
    assert len(calls) == 1
    outer = next(n for n in native_fn.body if isinstance(n, ast.Try) and any(isinstance(i, ast.For) for i in n.finalbody))
    handler = outer.handlers[0]; body = [ast.unparse(s) for s in handler.body]
    assert any("crash_evidence(command, gate.PKG)" in s for s in body) and body[-1] == "raise"
    assert not any(isinstance(c, ast.Call) and c in calls for s in outer.body for c in ast.walk(s)), "crash probes on success path"
    assert any("batch-failure.png" in s for s in body[:body.index(next(s for s in body if "crash_evidence(" in s))]), "screenshot first"
    print("CRASH_EVIDENCE_HOST_CONTROLS positive=7_checks mutants_killed=%d failure_path_only HOST_ONLY" % len(killed), flush=True)


def selftest():
    detail_navigation_selftest()
    detail_navigation_wiring_selftest()
    batch_scroll_selftest()
    batch_scroll_wiring_selftest()
    note_management.selftest()
    editor_order_selftest()
    order_ui_selftest()
    deletion_ui_selftest()
    _note_rename_diagnostic_selftest()
    _note_rename_wiring_selftest()
    crash_evidence_selftest()
    rename_selftest()
    summary_selftest()
    assert len(LABELS) == 34 and all("picker_cancel_preserves_state_"+kind in LABELS
                                   for kind in ("MARKDOWN", "PDF", "PNG_ZIP"))
    assert all(step+"_"+kind in LABELS for kind in ("MARKDOWN", "PDF", "PNG_ZIP")
               for step in ("same_revision_second_note_privacy", "stale_publication_refused",
                            "stale_refusal_preserves_state", "privacy_fixture_restored"))
    # Composite identity matters: both notes deliberately use the same block ID.
    row = ("second", "shared", 0, "TEXT", "chosen", None, "", 0, None)
    other = ("first", "shared", 0, "TEXT", "other", None, "", 0, None)
    original = ({"blocks": [other, row], "revision": [(1, 9)], "notes": [("first",), ("second",)]},
                {"asset": "digest"}, {1: "owner"})
    changed = copy.deepcopy(original)
    changed[0]["blocks"][1] = row[:7]+(1,)+row[8:]
    privacy_readback_check(original, changed, "second", "shared")
    bad_privacy = [copy.deepcopy(original)]
    for mode in range(6):
        bad = copy.deepcopy(changed)
        if mode == 0: bad[0]["revision"] = [(1, 10)]
        if mode == 1: bad[0]["blocks"][0] = other[:7]+(1,)+other[8:]
        if mode == 2: bad[0]["blocks"].reverse()
        if mode == 3: bad[1]["asset"] = "changed"
        if mode == 4: bad[0]["notes"].pop()
        if mode == 5: bad[0]["blocks"][1] = row[:4]+("leaked change",)+row[5:7]+(1,)+row[8:]
        bad_privacy.append(bad)
    actions = [lambda bad=bad: privacy_readback_check(original, bad, "second", "shared")
               for bad in bad_privacy]
    actions.append(lambda: privacy_readback_check(original, changed, "missing", "shared"))
    actions.append(lambda: privacy_readback_check(original, changed, "first", "shared"))
    duplicate = copy.deepcopy(original); duplicate[0]["blocks"].append(row)
    actions.append(lambda: privacy_readback_check(duplicate, changed, "second", "shared"))
    for action in actions:
        try: action()
        except AssertionError: continue
        raise AssertionError("privacy negative survived")
    stale_output_check([], "new.zip", None)
    stale_output_check(["/sdcard/Download/new.zip"], "new.zip", b"")
    stale_bad = [
        (["/sdcard/Download/new.zip"], b"private"),
        (["/sdcard/Download/new.zip"], None),
        (["/sdcard/Download/wrong.zip"], b""),
        (["/sdcard/Download/new.zip", "/sdcard/Download/extra.zip"], b""),
        ([], b"private"), (["/sdcard/Download/new.zip"], ""),
    ]
    for paths, raw in stale_bad:
        try: stale_output_check(paths, "new.zip", raw)
        except AssertionError: continue
        raise AssertionError("stale output negative survived")
    paths = ["/sdcard/Download/existing.zip"]
    baseline = ({"notes": [(1, "public")], "meta": [(9,)]}, {"asset": "digest"}, {1: "title"})
    cancel_readback_check(paths, paths[:], "new.zip", baseline, copy.deepcopy(baseline))
    changed_db = copy.deepcopy(baseline); changed_db[0]["notes"] = [(1, "private")]
    changed_revision = copy.deepcopy(baseline); changed_revision[0]["meta"] = [(10,)]
    changed_media = copy.deepcopy(baseline); changed_media[1]["asset"] = "different"
    cancel_bad = [
        (paths, paths, "existing.zip", baseline),
        (paths, paths+["/sdcard/Download/new.zip"], "new.zip", baseline),
        (paths, [], "new.zip", baseline),
        (paths, paths+["/sdcard/Download/unexpected.zip"], "new.zip", baseline),
        (paths, paths, "new.zip", changed_db),
        (paths, paths, "new.zip", changed_revision),
        (paths, paths, "new.zip", changed_media),
    ]
    for before, after, filename, actual in cancel_bad:
        try:
            cancel_readback_check(before, after, filename, baseline, actual)
        except AssertionError:
            continue
        raise AssertionError("batch cancellation negative survived")
    # The format button starts abbreviated, but preview/status use full titles.
    # These explicit expectations are independent of the product constant.
    assert FORMATS == (("MARKDOWN", "Markdown图片包", "PocketTodo-notes.zip"),
                       ("PDF", "PDF", "PocketTodo-notes.pdf"),
                       ("PNG_ZIP", "分段PNG图片包", "PocketTodo-pages.zip"))
    assert [title+"预览" for _, title, _ in FORMATS] == [
        "Markdown图片包预览", "PDF预览", "分段PNG图片包预览"]
    assert [title+"已保存，逐字节回读一致" for _, title, _ in FORMATS] == [
        "Markdown图片包已保存，逐字节回读一致", "PDF已保存，逐字节回读一致",
        "分段PNG图片包已保存，逐字节回读一致"]
    def archive(text, extra=False):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            z.writestr("notes.md", text)
            if extra:
                z.writestr("assets/original.png", b"forbidden")
        return out.getvalue()
    markdown_check(archive(EXPECTED))
    pdf_text_check("Second edited\n\nBatchsecond\n\f")
    negatives = [
        lambda: markdown_check(archive(EXPECTED, True)),
        lambda: markdown_check(archive(EXPECTED.replace("Second edited\n\nBatchsecond", "Batchsecond\n\nSecond edited"))),
        lambda: markdown_check(archive(EXPECTED + "PRIVATE_SHARE_SENTINEL")),
        lambda: markdown_check(archive(EXPECTED.replace("Batchsecond\n\n", ""))),
        lambda: pdf_text_check("Batchsecond Second edited"),
        lambda: pdf_text_check("Second edited"),
        lambda: pdf_text_check("Second edited Batchsecond Batchunselected"),
    ]
    for action in negatives:
        try:
            action()
        except AssertionError:
            continue
        raise AssertionError("batch output negative survived")
    good = {"status": "PASS", "scope": SCOPE, "api": 26, "commit": "source", "run_id": "run",
            "apk_sha256": "a"*64, "labels": LABELS[:], "checks": len(LABELS),
            "release_ready": False, "outputs": {}, "stale_privacy": {}}
    good["note_management"] = note_management.sample()
    good["deletion_ui"] = deletion_ui_sample()
    good["order_ui"] = order_ui_sample()
    good["summary_ui"] = {"status": "PASS", "labels": SUMMARY_LABELS[:], "checks": len(SUMMARY_LABELS),
        "api": 26, "commit": "source", "run_id": "run", "apk_sha256": "a"*64,
        "scope": "NATIVE_ACTIVITY_SUMMARIES_SYNTHETIC_RESTART_NOT_LMK", "release_ready": False}
    good["rename_ui"] = {"status": "PASS", "labels": RENAME_LABELS[:], "checks": len(RENAME_LABELS),
        "api": 26, "commit": "source", "run_id": "run", "apk_sha256": "a"*64,
        "scope": "NATIVE_NOTE_RENAME_EXACT_ID_RESTART_NOT_LMK", "release_ready": False}
    for kind, _, _ in FORMATS:
        good["stale_privacy"][kind] = {
            "note_id": "second", "block_id": "selected", "helper_sha256": "c"*64,
            "scope": "SAME_REVISION_SECOND_NOTE_ONE_PRIVATE_FLAG",
            "publication": "EMPTY", "published_bytes": 0,
            "state": "EXACT_CHANGED_STATE_THEN_EXACT_BASELINE_RESTORED"}
        good["outputs"][kind] = {"bytes": 100, "sha256": "b"*64,
            "state": "ALL_TABLES_AND_ALL_MEDIA_UNCHANGED",
            "observer": "EXACT_MEMBERS_UTF8" if kind == "MARKDOWN" else
                        "EXACT_PDF_TEXT" if kind == "PDF" else "TWO_TEXT_BANDS_NOT_OCR"}
    assert receipt(good, 26, "source", "run", "a"*64)
    bads = [None, {}, dict(good, status="FAIL"), dict(good, api=True), dict(good, api=34),
            dict(good, commit="old"), dict(good, run_id="old"), dict(good, apk_sha256="c"*64),
            dict(good, checks=True), dict(good, release_ready=True), dict(good, scope="backend")]
    bads.extend([dict(good, stale_privacy=None), dict(good, stale_privacy={})])
    bads.extend([dict(good, summary_ui=None), dict(good, summary_ui={})])
    bads.extend([dict(good, rename_ui=None), dict(good, rename_ui={})])
    bads.extend([dict(good, note_management=None), dict(good, note_management={})])
    bads.extend([dict(good, deletion_ui=None), dict(good, deletion_ui={})])
    bads.extend([dict(good, order_ui=None), dict(good, order_ui={})])
    for key, value in (("status", "FAIL"), ("checks", True), ("api", 34), ("api", True),
                       ("commit", "old"), ("run_id", "old"), ("apk_sha256", "d"*64),
                       ("scope", "HOST_ONLY"), ("release_ready", True)):
        b = copy.deepcopy(good); b["rename_ui"][key] = value; bads.append(b)
    for index in range(len(RENAME_LABELS)):
        b = copy.deepcopy(good); b["rename_ui"]["labels"].pop(index)
        b["rename_ui"]["checks"] -= 1; bads.append(b)
    for key, value in (("status", "FAIL"), ("checks", True), ("api", 34), ("api", True),
                       ("commit", "old"), ("run_id", "old"), ("apk_sha256", "d"*64),
                       ("scope", "HOST_ONLY"), ("release_ready", True)):
        b = copy.deepcopy(good); b["summary_ui"][key] = value; bads.append(b)
    for index in range(len(SUMMARY_LABELS)):
        b = copy.deepcopy(good); b["summary_ui"]["labels"].pop(index)
        b["summary_ui"]["checks"] -= 1; bads.append(b)
    for i in range(len(LABELS)):
        b = copy.deepcopy(good); b["labels"].pop(i); b["checks"] -= 1; bads.append(b)
    for kind, _, _ in FORMATS:
        b = copy.deepcopy(good); del b["stale_privacy"][kind]; bads.append(b)
        for key, value in (("note_id", ""), ("block_id", None), ("helper_sha256", "bad"),
                           ("scope", "SINGLE_NOTE"), ("publication", "NONEMPTY"),
                           ("published_bytes", True), ("published_bytes", 1), ("state", "NOT_VERIFIED")):
            b = copy.deepcopy(good); b["stale_privacy"][kind][key] = value; bads.append(b)
        b = copy.deepcopy(good); del b["outputs"][kind]; bads.append(b)
        for key, value in (("bytes", True), ("bytes", 0), ("sha256", "bad"),
                           ("state", "NOT_VERIFIED"), ("observer", "NONBLANK")):
            b = copy.deepcopy(good); b["outputs"][kind][key] = value; bads.append(b)
    for b in bads:
        assert not receipt(b, 26, "source", "run", "a"*64), "batch incomplete receipt accepted"
    # Execute the real composition, not a source substring check.
    from types import SimpleNamespace
    global native
    actual_native = native
    events = []
    try:
        native = lambda adb, gate: events.append(("batch", adb))
        gate = SimpleNamespace(verify_native_ui=lambda adb: events.append(("old", adb)))
        install(gate); gate.verify_native_ui("device")
        assert events == [("old", "device"), ("batch", "device")]
        sentinel = RuntimeError("old suite failed")
        def failed(adb): raise sentinel
        gate = SimpleNamespace(verify_native_ui=failed); install(gate)
        try: gate.verify_native_ui("device")
        except RuntimeError as exc: assert exc is sentinel
        else: raise AssertionError("old suite failure swallowed")
        assert events == [("old", "device"), ("batch", "device")]
    finally:
        native = actual_native
    print("BATCH_HOST_CONTROLS outputs=2_positive_7_negative receipts=1_positive_" +
          str(len(bads)) + "_negative composition=2 format_contracts=3 cancel=1_positive_7_negative "
          "privacy=1_positive_10_negative stale=2_positive_6_negative HOST_ONLY", flush=True)


def native(adb, gate):
    """Fixtures originate in visible UI. A verified external helper changes one
    privacy flag at the same revision while DocumentsUI holds a reviewed ticket."""
    from verify_paged_exports import format_button,consent_checkbox
    from verify_process_control import stop_verified
    from verify_schema3 import cancel_share_picker
    source, run_id = os.environ["GITHUB_SHA"], os.environ["GITHUB_RUN_ID"]
    run_attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "")
    out = Path("native-ui"); prefix = [str(adb), "-s", gate.SERIAL]; serial = 0
    result = {"status": "FAIL", "scope": SCOPE, "commit": source, "run_id": run_id,
              "api": gate.API, "labels": [], "checks": 0, "outputs": {}, "release_ready": False}
    def command(*args, binary=False):
        return subprocess.check_output(prefix + list(args), text=not binary, stderr=subprocess.PIPE,
                                       stdin=subprocess.DEVNULL, timeout=40)
    def shell(*args): return command("shell", "-n", "-T", *args)
    def nodes():
        shell("uiautomator", "dump", "/sdcard/batch-window.xml")
        return list(ET.fromstring(shell("cat", "/sdcard/batch-window.xml")).iter("node"))
    def find(**attrs):
        deadline = time.monotonic() + 20; current = []
        while time.monotonic() < deadline:
            current = nodes()
            found = [n for n in current if all(n.get(k) == v for k, v in attrs.items())]
            assert len(found) <= 1, "ambiguous batch control " + repr(attrs)
            if found: return found[0]
            time.sleep(.25)
        raise AssertionError("batch control missing " + repr(attrs) + " actual=" + repr([n.attrib for n in current]))
    def click(n):
        assert n.get("enabled") == "true"
        x1, y1, x2, y2 = map(int, re.findall(r"\d+", n.get("bounds")))
        assert x2 > x1 and y2 > y1
        shell("input", "tap", str((x1+x2)//2), str((y1+y2)//2))
    def tap(text): click(find(text=text))
    def touch(desc): click(find(**{"content-desc": desc}))
    def ready(): find(**{"content-desc": "v12-status", "text": "已保存到本机"})
    def stop(): stop_verified(adb, gate.SERIAL, gate.PKG)
    def start():
        shell("am", "start", "-W", "-n", gate.PKG + "/com.supercubegame.pockettodo.MainActivity"); ready()
    def state():
        nonlocal serial
        serial += 1; local = out / ("batch-state-" + str(serial) + ".db")
        local.write_bytes(command("exec-out", "run-as", gate.PKG, "cat", "databases/pocket-v12.db", binary=True))
        if "pocket-v12.db-wal" in shell("run-as", gate.PKG, "ls", "databases").splitlines():
            Path(str(local)+"-wal").write_bytes(command("exec-out", "run-as", gate.PKG, "cat", "databases/pocket-v12.db-wal", binary=True))
        with sqlite3.connect(local) as db:
            tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
            data = {t: db.execute('SELECT * FROM "'+t+'" ORDER BY rowid').fetchall() for t in tables}
            titles = dict(db.execute("SELECT id,title FROM activities"))
        media = {}
        for name in shell("run-as", gate.PKG, "ls", "files/media").splitlines():
            assert re.fullmatch("[0-9a-f]{64}", name)
            raw = command("exec-out", "run-as", gate.PKG, "cat", "files/media/"+name, binary=True)
            media[name] = hashlib.sha256(raw).hexdigest(); assert media[name] == name
        return data, media, titles
    def ok(label):
        assert LABELS[len(result["labels"])] == label, "batch obligation order"
        result["labels"].append(label)
    def checked():
        return [n for n in nodes() if n.get("class") == "android.widget.CheckedTextView"]
    def open_notes():
        tap("导出笔记"); tap("批量选择"); find(text="勾选笔记（下一步逐项选择内容）")
        assert checked() and all(n.get("checked") == "false" for n in checked())
    def select_notes():
        # Deliberately reverse click order. The output must retain document order.
        tap(note_labels[1]); tap(note_labels[0]); tap("选择内容")
        find(text="勾选内容（私有项已排除）")
        c = checked()
        assert [n.get("text") for n in c] == block_labels
        assert all(n.get("checked") == "false" for n in c)
    def consent(kind):
        for _ in range(8):
            n=consent_checkbox(nodes(),kind,gate.PKG)
            if n is not None:click(n);return
            shell("input", "swipe", "160", "440", "160", "190", "350")
        raise AssertionError("batch consent unreachable")
    def downloads():
        return sorted(shell("find", "/sdcard/Download", "-type", "f").splitlines())
    def external_privacy(value, previous):
        remote = "/data/user/0/"+gate.PKG+"/cache/share-writer.jar"
        helper = command("exec-out", "run-as", gate.PKG, "cat", remote, binary=True)
        digest = hashlib.sha256(helper).hexdigest()
        assert digest == prior["markdown_ui"]["external_helper"]["sha256"]
        output = shell("run-as", gate.PKG, "env", "CLASSPATH="+remote, "app_process",
                       "/system/bin", "ShareExternalWriter",
                       "/data/user/0/"+gate.PKG+"/databases/pocket-v12.db",
                       second, privacy_target[1], str(value), str(previous))
        assert output.splitlines() == ["EXTERNAL_WRITER_STARTED", "EXTERNAL_PRIVACY_WRITE_ONE_ROW"], output
        return digest
    def preserve_output(tag, filename):
        paths = shell("find", "/sdcard/Download", "-type", "f", "-name", filename).splitlines()
        if paths:
            assert paths == ["/sdcard/Download/"+filename]
            destination = "/sdcard/Download/batch-"+tag+"-"+filename
            assert destination not in downloads()
            shell("mv", paths[0], destination)
        assert not shell("find", "/sdcard/Download", "-type", "f", "-name", filename).splitlines()
    def summary_ui():
        # Reuse existing real-UI-created fixtures; no second APK, DB injection or suite rerun.
        proof = {"status": "FAIL", "api": gate.API, "commit": source, "run_id": run_id,
                 "apk_sha256": result["apk_sha256"], "labels": [], "screens": [],
                 "scope": "NATIVE_ACTIVITY_SUMMARIES_SYNTHETIC_RESTART_NOT_LMK", "release_ready": False}
        result["summary_ui"] = proof
        first_owner = next(r[1] for r in data["notes"] if r[0] == first)
        second_owner = second_rows[0][1]
        first_notes = [r for r in data["notes"] if r[1] == first_owner]
        assert first_owner != second_owner and len(first_notes) >= 3
        assert len({r[2] for r in first_notes}) < len(first_notes), "same-title fixture required"
        assert any(not any(b[0] == n[0] for b in data["blocks"]) for n in first_notes), "empty fixture required"
        def passed(label):
            assert SUMMARY_LABELS[len(proof["labels"])] == label
            proof["labels"].append(label)
        def swipe():
            shell("input", "swipe", "160", "440", "160", "190", "350")
        def observe(owner, snapshot, label):
            start(); tap("活动"); ready()
            # Locate an exact stable activity identity, scrolling rather than matching titles.
            for _ in range(20):
                visible = [n for n in nodes() if n.get("content-desc") == "activity-"+str(owner)]
                assert len(visible) <= 1
                if visible:
                    click(visible[0]); ready(); break
                swipe()
            else: raise AssertionError("summary fixture activity unreachable")
            expected = summary_expected(snapshot[0], owner)
            navigation = {"label": label, "owner": owner, "frames": []}
            proof.setdefault("navigation", []).append(navigation)
            def bounded_swipe(x1, y1, x2, y2):
                shell("input", "swipe", str(x1), str(y1), str(x2), str(y2), "350")
            frames = scan_batch_summaries(
                nodes, bounded_swipe, expected, gate.PKG, navigation["frames"],
                gate.summary_viewport, gate.summary_gesture)
            file = out/("summary-"+label+".png")
            file.write_bytes(command("exec-out", "screencap", "-p", binary=True))
            proof["screens"].append({"label": label, "owner": owner, "frames": frames,
                                     "screenshot": file.name, "sha256": hashlib.sha256(file.read_bytes()).hexdigest()})
            stop(); assert state() == snapshot, "summary browsing mutated database or media"
            passed(label)
        stop(); assert state() == baseline
        observe(first_owner, baseline, "all_same_title_and_empty_notes")
        observe(second_owner, baseline, "second_activity_isolated")
        observe(first_owner, baseline, "restart_all_notes")
        observe(second_owner, baseline, "restart_second_activity")
        external_privacy(1, 0); changed = state()
        privacy_readback_check(baseline, changed, second, privacy_target[1])
        assert summary_expected(baseline[0], second_owner)["note-activity-"+str(second_owner)] == "Batchsecond"
        assert summary_expected(changed[0], second_owner)["note-activity-"+str(second_owner)] == "Batchunselected"
        passed("same_revision_privacy")
        observe(second_owner, changed, "newly_private_text_hidden")
        external_privacy(0, 1); assert state() == baseline; passed("privacy_fixture_restored")
        assert command("exec-out", "cat", installed[8:], binary=True) == product
        assert state() == baseline; passed("all_tables_media_unchanged")
        assert proof["labels"] == SUMMARY_LABELS and len(proof["screens"]) == 5
        proof.update(status="PASS", checks=len(proof["labels"]))
    def rename_ui():
        # Real dialogs on the second of two same-title notes, not injected SQL edits.
        proof = {"status": "FAIL", "api": gate.API, "commit": source, "run_id": run_id,
                 "apk_sha256": result["apk_sha256"], "labels": [], "checks": 0,
                 "scope": "NATIVE_NOTE_RENAME_EXACT_ID_RESTART_NOT_LMK", "release_ready": False}
        result["rename_ui"] = proof
        pairs = [(a, b) for i, a in enumerate(data["notes"]) for b in data["notes"][i+1:]
                 if a[1] == b[1] and a[2] == b[2]]
        assert pairs, "same-title rename fixture missing"
        sibling, target = pairs[0]
        note, owner, original = target
        proof.update(note_id=note, sibling_id=sibling[0], owner=owner)
        def passed(label):
            assert RENAME_LABELS[len(proof["labels"])] == label
            proof["labels"].append(label); proof["checks"] = len(proof["labels"])
        def locate(desc):
            for _ in range(25):
                found = [n for n in nodes() if n.get("content-desc") == desc]
                assert len(found) <= 1
                if found:
                    assert found[0].get("package") == gate.PKG
                    return found[0]
                shell("input", "swipe", "160", "440", "160", "190", "350")
            raise AssertionError("rename identity unreachable "+desc)
        def form(expected):
            start(); tap("活动"); ready()
            click(locate("activity-"+str(owner))); ready()
            heading = locate("note-title-"+note)
            index = [r[0] for r in data["notes"] if r[1] == owner].index(note)
            assert heading.get("text") == str(index+1)+". "+expected
            click(heading); find(text="笔记改名")
            field = find(**{"content-desc": "note-rename-title"})
            assert field.get("text") == expected
            click(field); shell("input", "keyevent", "KEYCODE_MOVE_END")
        stop(); assert state() == baseline
        form(original); shell("input", "text", "_cancel"); tap("取消")
        stop(); assert state() == baseline; passed("cancel_readonly")
        form(original)
        # Delete UTF-16 units from the prefilled field; no clipboard/IME Unicode injection.
        units = len(original.encode("utf-16-le"))//2
        assert 0 < units <= 200, "fixture title outside bounded input driver"
        shell("input", "keyevent", *(["KEYCODE_DEL"]*units))
        assert find(**{"content-desc": "note-rename-title"}).get("text") == ""
        tap("保存标题"); find(text="笔记标题不能为空"); find(text="笔记改名"); tap("取消")
        stop(); assert state() == baseline; passed("blank_blocked_readonly")
        form(original); _note_rename_save_once(lambda:tap("保存标题"),ready,proof,adb,gate.SERIAL,gate.API,gate.PKG,
                                               diagnostic_identity)
        stop(); assert state() == baseline; passed("same_title_noop")
        changed_title = original+"_renamed"
        form(original); shell("input", "text", "_renamed"); tap("保存标题"); ready()
        stop(); saved = state()
        rename_readback_check(baseline, saved, note, owner, changed_title)
        passed("same_title_target_only")
        form(changed_title); tap("取消"); stop()
        assert state() == saved; passed("restart_title_persisted")
        form(changed_title)
        shell("input", "keyevent", *(["KEYCODE_DEL"]*len("_renamed")))
        assert find(**{"content-desc": "note-rename-title"}).get("text") == original
        tap("保存标题"); ready(); stop()
        restored = state()
        rename_readback_check(saved, restored, note, owner, original)
        assert [r for r in restored[0]["notes"] if r[0] in (note, sibling[0])] == [sibling, target]
        passed("duplicate_title_allowed")
        assert proof["labels"] == RENAME_LABELS
        proof.update(status="PASS", state="ONLY_TARGET_TITLE_AND_TWO_REVISION_INCREMENTS_TITLE_RESTORED")
    def order_ui():
        # Only existing visible-UI-created synthetic notes. Never seed the live DB.
        stop(); initial = state()
        pairs = [(a, b) for i, a in enumerate(initial[0]["notes"]) for b in initial[0]["notes"][i+1:]
                 if a[1:] == b[1:]]
        assert pairs, "same-title order fixture missing"
        sibling, target = pairs[0]; note, owner, title = target
        owner_rows = [r for r in initial[0]["notes"] if r[1] == owner]
        assert owner_rows.index(target) > 0 and owner_rows[owner_rows.index(target)-1] == sibling, "adjacent same-title order fixture required"
        proof = {"status": "FAIL", "scope": ORDER_UI_SCOPE, "api": gate.API, "commit": source,
                 "run_id": run_id, "apk_sha256": result["apk_sha256"], "labels": [], "checks": 0,
                 "release_ready": False, "note_id": note, "sibling_id": sibling[0], "owner": owner}
        result["order_ui"] = proof
        def passed(label):
            assert ORDER_UI_LABELS[len(proof["labels"])] == label
            proof["labels"].append(label); proof["checks"] = len(proof["labels"])
        def locate(desc):
            if desc.startswith(("note-up-", "note-down-")):
                navigation = {"kind": "detail-control", "target": desc, "frames": []}
                proof.setdefault("navigation", []).append(navigation)
                def bounded_swipe(x1, y1, x2, y2):
                    shell("input", "swipe", str(x1), str(y1), str(x2), str(y2), "350")
                return scan_detail_navigation(nodes, bounded_swipe, gate.PKG, navigation["frames"],
                                              gate.summary_viewport, gate.summary_gesture,
                                              {}, None, (), desc)
            for _ in range(25):
                found = [n for n in nodes() if n.get("content-desc") == desc]
                assert len(found) <= 1, "duplicate order control " + desc
                if found:
                    assert found[0].get("package") == gate.PKG
                    return found[0]
                shell("input", "swipe", "160", "440", "160", "190", "350")
            raise AssertionError("order control unreachable " + desc)
        def detail(activity):
            start(); tap("活动"); ready()
            click(locate("activity-"+str(activity))); ready()
        def observe(snapshot, activity):
            detail(activity)
            rows = [r for r in snapshot[0]["notes"] if r[1] == activity]
            expected = summary_expected(snapshot[0], activity)
            buttons = {prefix+r[0]: "true" if enabled else "false"
                       for i, r in enumerate(rows) for prefix, enabled in
                       (("note-up-", i > 0), ("note-down-", i < len(rows)-1))}
            actual, order, controls = {}, [], {}
            navigation = {"kind": "order-scan", "owner": activity, "frames": []}
            proof.setdefault("navigation", []).append(navigation)
            def bounded_swipe(x1, y1, x2, y2):
                shell("input", "swipe", str(x1), str(y1), str(x2), str(y2), "350")
            scan_detail_navigation(nodes, bounded_swipe, gate.PKG, navigation["frames"],
                                   gate.summary_viewport, gate.summary_gesture,
                                   expected, buttons, ())
            stop(); assert state() == snapshot, "order browsing wrote database or media"
        editor_proof = {"status": "FAIL", "scope": EDITOR_ORDER_SCOPE, "api": gate.API,
                        "commit": source, "run_id": run_id, "apk_sha256": result["apk_sha256"],
                        "labels": [], "checks": 0, "release_ready": False,
                        "owner": owner, "note_id": note, "sibling_id": sibling[0]}
        proof["editor_ui"] = editor_proof
        def editor_passed(label):
            assert EDITOR_ORDER_LABELS[len(editor_proof["labels"])] == label
            editor_proof["labels"].append(label); editor_proof["checks"] = len(editor_proof["labels"])
        def editor_observe(snapshot, phase):
            rows = [r for r in snapshot[0]["notes"] if r[1] == owner]
            # Existing three-entry fixture fits a single picker viewport; do not claim pagination.
            assert len(rows) == 3 and rows[0][0] not in (note, sibling[0])
            assert not any(r[0] == note for r in snapshot[0]["blocks"])
            assert any(r[0] == sibling[0] and r[3] == "TEXT" for r in snapshot[0]["blocks"])
            detail(owner); tap("笔记"); ready()
            def selected(identity):
                find(**{"content-desc": "note-current"})
                current = nodes()
                relevant = [n for n in current if n.get("content-desc") == "note-current" or
                            n.get("content-desc", "").startswith(("note-text-", "note-image-")) or
                            n.get("text") == "写点什么，或加一张图。"]
                assert relevant and all(n.get("package") == gate.PKG for n in relevant)
                editor_selection_check(snapshot[0], owner, identity, relevant)
            def picker():
                tap("切换笔记"); find(text="选择笔记")
                items = [n for n in nodes() if n.get("resource-id") == "android:id/text1"]
                assert all(n.get("package") == gate.PKG for n in items)
                editor_picker_check(rows, [n.get("text") for n in items])
            selected(rows[0][0]); editor_passed(phase+"_fresh_default_first")
            picker(); tap("取消"); selected(rows[0][0])
            stop(); assert state() == snapshot, "editor picker cancellation mutated state"
            editor_passed(phase+"_picker_order_cancel_readonly")
            detail(owner); tap("笔记"); ready()
            for identity in (note, sibling[0]):
                picker()
                index = [r[0] for r in rows].index(identity)
                tap(str(index+1)+". "+rows[index][2]); ready(); selected(identity)
            stop(); assert state() == snapshot, "editor selection mutated state"
            editor_passed(phase+"_same_title_identity_readonly")
        observe(initial, owner); passed("boundary_controls")
        singles = [a for a in initial[2] if sum(r[1] == a for r in initial[0]["notes"]) == 1]
        assert singles, "singleton order fixture missing"
        observe(initial, singles[0]); passed("singleton_disabled_readonly")
        detail(owner); click(locate("note-up-"+note)); ready()
        stop(); moved = state(); order_readback(initial, moved, note, owner, -1)
        passed("same_title_up_exact_state")
        observe(moved, owner); passed("restart_up_summary_order")
        editor_observe(moved, "up")
        detail(owner); click(locate("note-down-"+note)); ready()
        stop(); restored = state(); order_readback(moved, restored, note, owner, 1)
        passed("same_title_down_exact_state")
        observe(restored, owner); passed("restart_down_summary_order")
        editor_observe(restored, "down")
        expected = copy.deepcopy(initial)
        expected[0]["revision"] = [(1, initial[0]["revision"][0][1]+2)]
        assert restored == expected; passed("original_order_restored_two_revisions")
        assert initial[1] and state()[1] == initial[1]; passed("all_media_preserved")
        editor_proof.update(status="PASS", state="BROWSING_CANCEL_SELECTION_ALL_TABLES_REVISION_MEDIA_UNCHANGED")
        proof.update(status="PASS", state="EXACT_OWNER_SLOT_SWAP_PER_MOVE_TWO_REVISIONS_ALL_OTHER_TABLES_MEDIA_UNCHANGED")
        assert order_ui_receipt(proof, gate.API, source, run_id, result["apk_sha256"])
    def deletion_ui():
        # Run last: only synthetic emulator fixtures, after every old suite has finished.
        # Backend field-link/shared-reference/stale-write contracts remain separate.
        proof = {"status": "FAIL", "api": gate.API, "commit": source, "run_id": run_id,
                 "apk_sha256": result["apk_sha256"], "labels": [], "checks": 0,
                 "scope": DELETE_UI_SCOPE, "release_ready": False}
        result["deletion_ui"] = proof
        stop(); initial = state()
        pairs = [(a, b) for a in initial[0]["notes"] for b in initial[0]["notes"]
                 if a[0] != b[0] and a[1:] == b[1:] and
                 any(row[0] == b[0] and row[3] == "IMAGE" for row in initial[0]["blocks"])]
        assert pairs, "same-title image-note deletion fixture missing"
        sibling, target = pairs[0]
        note, owner, title = target
        blocks = [row for row in initial[0]["blocks"] if row[0] == note]
        links = [row for row in initial[0]["field_notes"] if row[0] == note]
        assert blocks and initial[1], "nonempty note and immutable media required"
        proof.update(note_id=note, sibling_id=sibling[0], owner=owner, deleted_blocks=len(blocks),
                     deleted_field_links=len(links), preserved_media_files=len(initial[1]))
        def passed(label):
            assert DELETE_UI_LABELS[len(proof["labels"])] == label
            proof["labels"].append(label); proof["checks"] = len(proof["labels"])
        def locate(desc):
            if desc == "note-delete-"+note:
                navigation = {"kind": "detail-control", "target": desc, "frames": []}
                proof.setdefault("navigation", []).append(navigation)
                def bounded_swipe(x1, y1, x2, y2):
                    shell("input", "swipe", str(x1), str(y1), str(x2), str(y2), "350")
                return scan_detail_navigation(nodes, bounded_swipe, gate.PKG, navigation["frames"],
                                              gate.summary_viewport, gate.summary_gesture,
                                              {}, None, (), desc)
            for _ in range(25):
                found = [n for n in nodes() if n.get("content-desc") == desc]
                assert len(found) <= 1, "duplicate delete control "+desc
                if found:
                    assert found[0].get("package") == gate.PKG
                    return found[0]
                shell("input", "swipe", "160", "440", "160", "190", "350")
            raise AssertionError("delete identity unreachable "+desc)
        def detail():
            start(); tap("活动"); ready()
            click(locate("activity-"+str(owner))); ready()
        label="我明白只删除这一篇，且无法撤销"
        def consent_row():
            if gate.API==26:return find(**{"package":gate.PKG,"class":"android.widget.CheckBox","text":label})
            return locate("note-delete-consent")
        def review_text(legacy,text):
            return find(**({"package":gate.PKG,"class":"android.widget.TextView","text":text} if gate.API==26 else {"content-desc":legacy,"text":text}))
        def preview():
            detail(); click(locate("note-delete-"+note)); find(text="确认删除笔记？")
            review_text("note-delete-identity","活动："+initial[2][owner]+"\n笔记："+title+"\n笔记标识："+note)
            review_text("note-delete-counts","将删除 "+str(len(blocks))+" 个正文块、"+str(len(links))+" 个字段笔记关联。\n字段和值、其他笔记和图片文件均保留。")
            consent = consent_row()
            if gate.API==26:
                frame=nodes();assert sum(n.get('text')=='确认删除笔记？' and n.get('package')==gate.PKG for n in frame)==1 and sum(n.get('class')=='android.widget.CheckBox' and n.get('text')==label and n.get('package')==gate.PKG for n in frame)==1
                assert not any(n.get('content-desc')=='v12-home' or n.get('resource-id')=='android:id/alertTitle' for n in frame),'unexpected underlying workbench/dialog heading'
                proof['api26_surface']='OWNED_ACTIVITY_REVIEW_VISIBLE'
            assert consent.get("checked") == "false" and consent.get("enabled") == "true"
            assert consent.get("text") == "我明白只删除这一篇，且无法撤销"
            return consent
        preview(); passed("preview_exact_identity_counts")
        if gate.API==26:
            click(consent_row());assert consent_row().get('checked')=='true';shell('input','keyevent','4')
            find(**{'package':gate.PKG,'content-desc':'v12-status','text':'已取消，笔记未修改。'});assert not any(n.get('text') in ('确认删除笔记？',label) for n in nodes());stop();assert state()==initial
            proof['api26_system_back']='CHECKED_PREVIEW_CANCELLED_ALL_TABLES_MEDIA_EXACT';preview()
        tap("取消"); stop(); assert state() == initial; passed("cancel_readonly")
        preview(); tap("确认删除")
        review_text("note-delete-validation","请先勾选删除确认")
        assert consent_row().get("checked") == "false"
        assert state() == initial; passed("unchecked_blocked_readonly")
        # Kill a checked, still-open dialog. No saved token/consent may reappear.
        click(consent_row())
        assert consent_row().get("checked") == "true"
        stop(); assert state() == initial; passed("process_loss_readonly")
        start()
        assert not any(n.get("text") == "确认删除笔记？" or
                       n.get("content-desc") == "note-delete-consent" or n.get("text")==label for n in nodes())
        # start() above only establishes the post-restart root; detail() can reuse it.
        consent = preview(); passed("fresh_preview_unchecked")
        click(consent); assert consent_row().get("checked") == "true"
        _note_confirm_once(lambda:tap("确认删除"),ready,proof,adb,gate.SERIAL,gate.API,gate.PKG,
                           os.environ.get("GITHUB_ACTIONS")=="true",initial[0],note,sibling[0],owner)
        stop(); deleted = state()
        deletion_readback_check(initial, deleted, note, owner)
        assert sibling in deleted[0]["notes"]
        passed("same_title_target_only")
        assert deleted[1] == initial[1] and deleted[0]["media"] == initial[0]["media"]
        passed("all_media_preserved")
        detail()
        expected = summary_expected(deleted[0], owner)
        actual, order = {}, []
        navigation = {"kind": "deletion-scan", "owner": owner, "frames": []}
        proof.setdefault("navigation", []).append(navigation)
        def bounded_swipe(x1, y1, x2, y2):
            shell("input", "swipe", str(x1), str(y1), str(x2), str(y2), "350")
        scan_detail_navigation(nodes, bounded_swipe, gate.PKG, navigation["frames"],
                               gate.summary_viewport, gate.summary_gesture,
                               expected, None,
                               ("note-title-"+note, "note-delete-"+note, "note-summary-"+note))
        stop(); assert state() == deleted; passed("restart_deletion_and_sibling_persisted")
        assert proof["labels"] == DELETE_UI_LABELS
        proof.update(status="PASS", state="EXACT_TARGET_ROWS_ONE_REVISION_ALL_MEDIA_PRESERVED")
    try:
        assert os.environ.get("GITHUB_ACTIONS") == "true" and shell("getprop", "ro.kernel.qemu").strip() == "1"
        prior = json.loads((out/"native-result.json").read_text())
        assert prior["status"] == "PASS" and prior["paged_ui"]["status"] == "PASS"
        diagnostic_identity = _note_database_identity(gate, prior, source, run_id, run_attempt)
        apks = list(Path("build/outputs/apk/debug").glob("*.apk")); assert len(apks) == 1
        product = apks[0].read_bytes(); result["apk_sha256"] = hashlib.sha256(product).hexdigest()
        installed = shell("pm", "path", gate.PKG).strip()
        assert installed.startswith("package:") and "\n" not in installed
        assert command("exec-out", "cat", installed[8:], binary=True) == product
        stop(); before = state()
        from verify_paged_exports import share_png_fixture
        derivative = share_png_fixture(before[0],prior["derivative_hardening"])
        first = derivative[0]
        assert any(r[0] == first and r[7] == 1 and r[6] == "PRIVATE_SHARE_SENTINEL" for r in before[0]["blocks"])
        assert not any(r[2] == "Batchnote" for r in before[0]["notes"])
        start(); tap("活动"); ready()
        adds = [n for n in nodes() if n.get("content-desc", "").startswith("category-add-")]
        assert adds; click(adds[0]); touch("活动名称"); shell("input", "text", "Batchnote"); tap("保存"); ready()
        activity = find(text="Batchnote").get("content-desc"); assert re.fullmatch(r"activity-\d+", activity)
        touch(activity); ready(); tap("笔记"); ready()
        for text in ("Batchsecond", "Batchunselected"):
            tap("加入文字"); touch("文字内容"); shell("input", "text", text); tap("保存"); ready()
        stop(); baseline = state(); data, media, titles = baseline
        second_rows = [r for r in data["notes"] if r[2] == "Batchnote"]; assert len(second_rows) == 1
        second = second_rows[0][0]
        assert [r[4] for r in data["blocks"] if r[0] == second] == ["Batchsecond", "Batchunselected"]
        privacy_targets = [r for r in data["blocks"] if r[0] == second and r[3] == "TEXT" and r[4] == "Batchsecond"]
        assert len(privacy_targets) == 1 and privacy_targets[0][7] == 0
        privacy_target = privacy_targets[0]
        assert media == before[1] and len(data["notes"]) == len(before[0]["notes"]) + 1
        note_labels = [next(str(i+1)+". "+titles[r[1]]+" / "+r[2] for i, r in enumerate(data["notes"]) if r[0] == n)
                       for n in (first, second)]
        selected = [r for n in (first, second) for r in sorted(data["blocks"], key=lambda r: r[2]) if r[0] == n and r[7] == 0]
        assert len(selected) == 4 and [r[4] for r in selected if r[3] == "TEXT"] == ["Second edited", "Batchsecond", "Batchunselected"]
        owners = {r[0]: titles[r[1]]+" / "+r[2] for r in data["notes"]}
        block_labels = [str(i+1)+". ["+owners[r[0]]+"] "+("文字："+r[4] if r[3] == "TEXT" else "图片："+r[6])
                        for i, r in enumerate(selected)]
        chosen = [block_labels[i] for i, r in enumerate(selected) if r[3] == "TEXT" and r[4] in ("Second edited", "Batchsecond")]
        assert len(chosen) == 2
        ok("ui_created_second_note")
        start(); open_notes(); tap("选择内容"); find(text="勾选笔记（下一步逐项选择内容）")
        assert all(n.get("checked") == "false" for n in checked()); ok("empty_note_selection_blocked")
        tap("取消"); stop(); assert state() == baseline; ok("note_cancel_preserves_state")
        start(); open_notes(); select_notes(); tap("取消"); stop()
        assert state() == baseline; ok("content_cancel_preserves_state")
        java = out/"BatchPageCheck.java"; java.write_text(PAGE_CHECK)
        subprocess.run(["javac", "-d", str(out), str(java)], check=True, timeout=40)
        subprocess.run(["java", "-Djava.awt.headless=true", "-cp", str(out), "BatchPageCheck", "--selftest"], check=True, timeout=40)
        for kind, title, filename in FORMATS:
            old = shell("find", "/sdcard/Download", "-type", "f", "-name", filename).splitlines()
            if old:
                assert old == ["/sdcard/Download/"+filename]
                destination = "/sdcard/Download/pre-batch-"+filename
                assert not shell("find", "/sdcard/Download", "-type", "f", "-name", "pre-batch-"+filename).splitlines()
                shell("mv", old[0], destination)
            before_downloads = downloads()
            start(); open_notes(); select_notes(); ok("explicit_reverse_clicks_private_excluded_"+kind)
            tap("生成预览"); find(text="勾选内容（私有项已排除）")
            assert all(n.get("checked") == "false" for n in checked()); ok("empty_content_blocked_"+kind)
            if kind != "MARKDOWN":
                button = format_button(nodes(), "Markdown", gate.PKG); assert button is not None
                click(button); tap(title)
            tap(chosen[1]); tap(chosen[0]); tap("生成预览"); find(text=title+"预览")
            tap("选择保存位置"); find(text=title+"预览")
            assert not any("documentsui" in n.get("package", "") for n in nodes())
            ok("unchecked_save_blocked_"+kind); consent(kind); tap("选择保存位置")
            assert find(text=filename).get("package") in ("com.android.documentsui", "com.google.android.documentsui")
            assert find(text="SAVE").get("package") in ("com.android.documentsui", "com.google.android.documentsui")
            trace = []
            result.setdefault("cancel_traces", {})[kind] = trace
            cancel_share_picker(nodes, lambda: shell("input", "keyevent", "KEYCODE_BACK"), gate.PKG, trace)
            stop()
            cancel_readback_check(before_downloads, downloads(), filename, baseline, state())
            ok("picker_cancel_preserves_state_"+kind)
            # Cancellation consumes the old preview. Generate and consent afresh.
            start(); open_notes(); select_notes()
            if kind != "MARKDOWN":
                button = format_button(nodes(), "Markdown", gate.PKG); assert button is not None
                click(button); tap(title)
            tap(chosen[1]); tap(chosen[0]); tap("生成预览"); find(text=title+"预览")
            consent(kind); tap("选择保存位置")
            assert find(text=filename).get("package") in ("com.android.documentsui", "com.google.android.documentsui")
            assert find(text="SAVE").get("package") in ("com.android.documentsui", "com.google.android.documentsui")
            tap("SAVE"); find(**{"content-desc": "v12-status", "text": title+"已保存，逐字节回读一致"})
            assert shell("find", "/sdcard/Download", "-type", "f", "-name", filename).splitlines() == ["/sdcard/Download/"+filename]
            raw = command("exec-out", "cat", "/sdcard/Download/"+filename, binary=True)
            assert 0 < len(raw) <= 16777216
            artifact = out/("batch-"+filename); artifact.write_bytes(raw)
            if kind == "MARKDOWN":
                markdown_check(raw)
            elif kind == "PDF":
                info = subprocess.check_output(["pdfinfo", str(artifact)], text=True, timeout=30)
                assert re.findall(r"^Pages:\s+(\d+)", info, re.M) == ["1"]
                textfile = out/"batch-pdf.txt"
                subprocess.run(["pdftotext", "-enc", "UTF-8", str(artifact), str(textfile)], check=True, timeout=30)
                pdf_text_check(textfile.read_text())
            else:
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    assert z.namelist() == ["pages/page-001.png"]
                    assert z.getinfo("pages/page-001.png").file_size <= 16777216
                    page = out/"batch-page.png"; page.write_bytes(z.read("pages/page-001.png"))
                subprocess.run(["java", "-Djava.awt.headless=true", "-cp", str(out), "BatchPageCheck", str(page)], check=True, timeout=40)
            ok("saved_and_independently_read_"+kind)
            stop(); assert state() == baseline; ok("all_tables_media_unchanged_"+kind)
            result["outputs"][kind] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                "state": "ALL_TABLES_AND_ALL_MEDIA_UNCHANGED",
                "observer": "EXACT_MEMBERS_UTF8" if kind == "MARKDOWN" else
                            "EXACT_PDF_TEXT" if kind == "PDF" else "TWO_TEXT_BANDS_NOT_OCR"}
            preserve_output("accepted", filename)
            start(); open_notes(); select_notes()
            if kind != "MARKDOWN":
                button = format_button(nodes(), "Markdown", gate.PKG); assert button is not None
                click(button); tap(title)
            tap(chosen[1]); tap(chosen[0]); tap("生成预览"); find(text=title+"预览")
            consent(kind); tap("选择保存位置")
            assert find(text=filename).get("package") in ("com.android.documentsui", "com.google.android.documentsui")
            assert find(text="SAVE").get("package") in ("com.android.documentsui", "com.google.android.documentsui")
            digest = external_privacy(1, 0)
            changed = state()
            privacy_readback_check(baseline, changed, second, privacy_target[1])
            ok("same_revision_second_note_privacy_"+kind)
            tap("SAVE")
            find(**{"content-desc": "v12-status",
                    "text": "导出未完成：预览过期或保存失败；本机笔记未改。目标可能留有空文件或部分文件，请检查"})
            paths = shell("find", "/sdcard/Download", "-type", "f", "-name", filename).splitlines()
            stale = command("exec-out", "cat", paths[0], binary=True) if paths == ["/sdcard/Download/"+filename] else None
            stale_output_check(paths, filename, stale)
            ok("stale_publication_refused_"+kind)
            stop(); assert state() == changed; ok("stale_refusal_preserves_state_"+kind)
            assert external_privacy(0, 1) == digest
            assert state() == baseline; ok("privacy_fixture_restored_"+kind)
            result.setdefault("stale_privacy", {})[kind] = {
                "note_id": second, "block_id": privacy_target[1], "helper_sha256": digest,
                "scope": "SAME_REVISION_SECOND_NOTE_ONE_PRIVATE_FLAG",
                "publication": "EMPTY" if paths else "ABSENT", "published_bytes": 0,
                "state": "EXACT_CHANGED_STATE_THEN_EXACT_BASELINE_RESTORED"}
            preserve_output("stale-empty", filename)
        summary_ui()
        rename_ui()
        result["note_management"] = note_management.native(adb, gate, state)
        order_ui()
        deletion_ui()
        assert command("exec-out", "cat", installed[8:], binary=True) == product
        result.update(status="PASS", checks=len(result["labels"]))
        assert receipt(result, gate.API, source, run_id, result["apk_sha256"])
        return result
    except Exception as exc:
        from verify_schema3 import exception_evidence
        result.update(status="FAIL", error=repr(exc), original_failure=exception_evidence(exc))
        try:
            (out/"batch-failure.png").write_bytes(command("exec-out", "screencap", "-p", binary=True))
        except Exception as diagnostic:
            result["screenshot_error"] = repr(diagnostic)
        try:
            result["crash_evidence"] = crash_evidence(command, gate.PKG)
        except Exception as diagnostic:
            result["crash_evidence_error"] = repr(diagnostic)
        raise
    finally:
        result["checks"] = len(result["labels"])
        (out/"batch-result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
        for filename in ("native-result.json", "codec-result.json"):
            path = out/filename
            parent = json.loads(path.read_text()); parent["batch_ui"] = result
            if result["status"] != "PASS": parent["status"] = "FAIL"
            path.write_text(json.dumps(parent, ensure_ascii=False, indent=2)+"\n")
        print("BATCH_NATIVE_RESULT "+json.dumps(result, ensure_ascii=False), flush=True)


def install(gate):
    previous = gate.verify_native_ui
    def previous_then_batch(adb):
        previous(adb)
        native(adb, gate)
    gate.verify_native_ui = previous_then_batch


if __name__ == "__main__":
    import sys
    assert sys.argv[1:] == ["selftest"], "usage: verify_batch_exports.py selftest"
    selftest()
