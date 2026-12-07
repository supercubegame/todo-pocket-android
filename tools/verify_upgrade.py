#!/usr/bin/env python3
"""Stable preview signing and same-key retained-data overwrite, not phone migration."""
import base64
import copy
import hashlib
import inspect
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile

PACKAGE = "com.supercubegame.pockettodo.v12.preview"
OLD_SOURCE = "f42e88e10052a4c71e21b83aa0d4475849b807a0"
TABLES = "revision categories applications activities paths tags batches ledger checkins media notes blocks fields field_options field_values field_notes todos legacy_imports".split()
SECRET_NAMES = ("POCKET_PREVIEW_KEYSTORE_B64", "POCKET_PREVIEW_STORE_PASSWORD",
                "POCKET_PREVIEW_KEY_ALIAS", "POCKET_PREVIEW_KEY_PASSWORD",
                "POCKET_PREVIEW_CERT_SHA256")
LABELS = ["old_installed_exact", "ui_nonempty_fixture", "before_independent_snapshot",
          "replace_without_uninstall", "new_installed_exact", "immediate_state_exact",
          "new_ui_opens", "restart_state_exact"]
SCOPE = "REBUILT_OLD_SOURCE_SAME_FIXED_KEY_OVERWRITE_NOT_EXISTING_PHONE_CERTIFICATE"


def need(condition, reason):
    if not condition:
        raise AssertionError(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def signing_values(env):
    # Never include a secret value, exception repr, or underlying decoder output.
    need(all(isinstance(env.get(n), str) and env[n] for n in SECRET_NAMES),
         "STABLE_SIGNING_NOT_CONFIGURED: required repository secrets missing; no fallback")
    need(re.fullmatch(r"[0-9a-f]{64}", env[SECRET_NAMES[4]]) is not None,
         "STABLE_SIGNING_INVALID_CERTIFICATE_DIGEST")
    need(re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", env[SECRET_NAMES[2]]) is not None,
         "STABLE_SIGNING_INVALID_ALIAS")
    need(all("\n" not in env[n] and "\r" not in env[n] and "\0" not in env[n]
             for n in SECRET_NAMES[1:4]), "STABLE_SIGNING_INVALID_CREDENTIAL_FORMAT")
    try:
        raw = base64.b64decode(env[SECRET_NAMES[0]], validate=True)
    except (ValueError, TypeError):
        raise AssertionError("STABLE_SIGNING_INVALID_BASE64") from None
    need(0 < len(raw) <= 1024 * 1024, "STABLE_SIGNING_KEYSTORE_SIZE")
    return raw, dict(alias=env[SECRET_NAMES[2]], storePassword=env[SECRET_NAMES[1]],
                     keyPassword=env[SECRET_NAMES[3]], certificate=env[SECRET_NAMES[4]])


def signing_directory():
    root = Path(os.environ["RUNNER_TEMP"]).resolve()
    folder = Path(os.environ["POCKET_SIGNING_DIR"])
    need(folder.is_absolute() and folder.parent.resolve() == root and
         re.fullmatch(r"pocket-signing-(26|34)", folder.name) is not None,
         "SIGNING_DIRECTORY_MUST_BE_RUNNER_TEMP")
    need(not folder.is_symlink(), "SIGNING_DIRECTORY_SYMLINK")
    return folder


def prepare_signing():
    raw, values = signing_values(os.environ)
    folder = signing_directory()
    folder.mkdir(mode=0o700, exist_ok=False)
    try:
        key = folder / "preview.jks"
        fd = os.open(key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
        # Password is transported via subprocess environment, never argv/output.
        command = ["keytool", "-exportcert", "-keystore", str(key),
                   "-alias", values["alias"], "-storepass:env", SECRET_NAMES[1]]
        result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True,
                                timeout=30, check=False)
        need(result.returncode == 0 and result.stdout and
             digest(result.stdout) == values["certificate"],
             "STABLE_SIGNING_KEYSTORE_OR_CERTIFICATE_MISMATCH")
        fd = os.open(folder / "credentials.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as stream:
            json.dump(values, stream)
    except BaseException:
        cleanup_signing()
        raise
    print("STABLE_SIGNING_PREPARED certificate=" + values["certificate"], flush=True)


def cleanup_signing():
    folder = signing_directory()
    if not folder.exists():
        return
    need({p.name for p in folder.iterdir()} <= {"preview.jks", "credentials.json"},
         "SIGNING_CLEANUP_UNEXPECTED_FILE")
    for name in ("preview.jks", "credentials.json"):
        (folder / name).unlink(missing_ok=True)
    folder.rmdir()


def typed(value):
    if value is None:
        return ["null", None]
    if type(value) is int:
        return ["integer", str(value)]
    if type(value) is float:
        return ["real", value.hex()]
    if type(value) is str:
        return ["text", value]
    need(type(value) is bytes, "UNSUPPORTED_SQLITE_TYPE")
    return ["blob", base64.b64encode(value).decode()]


def database_snapshot(path):
    # The host reads SQLite independently; product export/restore is not the oracle.
    with sqlite3.connect("file:" + str(path.resolve()) + "?mode=ro", uri=True) as db:
        need(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "SQLITE_INTEGRITY")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        need(version == 3, "UPGRADE_EXPECTS_SCHEMA3")
        names = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        need(names == sorted(TABLES + ["android_metadata"]), "EXACT_DATABASE_TABLE_SET")
        metadata_contract(db)
        schema = db.execute("SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name").fetchall()
        tables = {}
        for name in names:
            cursor = db.execute('SELECT rowid,* FROM "' + name + '" ORDER BY rowid')
            tables[name] = dict(columns=[c[0] for c in cursor.description],
                                rows=[[typed(v) for v in row] for row in cursor.fetchall()])
        return dict(version=version, schema=schema, tables=tables)


def state_equal(before, after):
    need(before["database"] == after["database"], "DATABASE_TYPED_ROWS_OR_SCHEMA_CHANGED")
    need(before["media"] == after["media"], "MEDIA_BYTES_OR_FILE_SET_CHANGED")
    need(before["uid"] == after["uid"], "PACKAGE_UID_CHANGED")


def check_apk_identity(meta, certificate):
    need(meta["package"] == PACKAGE, "APK_PACKAGE_MISMATCH")
    need(meta["version_code"] == 3 and meta["version_name"] == "1.2",
         "APK_VERSION_MISMATCH")
    need(meta["min_sdk"] == 26, "APK_MIN_SDK_MISMATCH")
    need(meta["certificate"] == certificate, "APK_CERTIFICATE_MISMATCH")
    need(type(meta["bytes"]) is int and meta["bytes"] > 0 and
         re.fullmatch(r"[0-9a-f]{64}", meta["sha256"]) is not None, "APK_BYTES_MISSING")



LEDGER_UPGRADE_MEMO = "Upgrade_ledger_1250"
LEDGER_UPGRADE_CENTS = 1250

FIELD_UPGRADE_NAME = "Upgrade_field"
FIELD_UPGRADE_VALUE = "Upgrade_field_value"
FIELD_UPGRADE_NOTE_TITLE = "Upgrade_field_note"
FIELD_UPGRADE_BODY = "Upgrade_field_body"
ORDINARY_UPGRADE_BODY = "Upgrade_keep_text"
FIELD_ID_RE = r"field-[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"
UUID_RE = r"[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"


def _typed_value(row, columns, name):
    need(name in columns, "LEDGER_COLUMN_MISSING:" + name)
    cell = row[columns.index(name)]
    need(type(cell) is list and len(cell) == 2 and type(cell[0]) is str,
         "LEDGER_TYPED_CELL_INVALID:" + name)
    return cell


def _typed_scalar(row, columns, name, kind):
    cell = _typed_value(row, columns, name)
    need(cell[0] == kind, "LEDGER_TYPE:" + name)
    raw = cell[1]
    # Snapshot integers are canonical strings; never accept bool (bool is int in Python).
    if kind == "integer":
        need(type(raw) is str and re.fullmatch(r"(?:0|-?[1-9][0-9]*)", raw) is not None,
             "LEDGER_INTEGER_INVALID:" + name)
        return int(raw)
    if kind in ("text", "blob"):
        need(type(raw) is str, "LEDGER_STRING_OR_BLOB_INVALID:" + name)
        return raw
    raise AssertionError("LEDGER_UNSUPPORTED_TYPE:" + name)


def _ledger_payload(entry_id, activity_id, day, kind, cents, memo):
    import struct
    out = bytearray(struct.pack(">i", 1))
    def text(value):
        raw = value.encode("utf-8")
        return struct.pack(">i", len(raw)) + raw
    out += text(entry_id)
    out += struct.pack(">q", activity_id)
    out += text(day)
    out += text(kind)
    out += struct.pack(">q", cents)
    out += text(memo)
    return bytes(out)


def ledger_upgrade_readback(snapshot, witness):
    """Independent typed-snapshot oracle for the one UI-created ledger row."""
    tables = snapshot["database"]["tables"]
    need("ledger" in tables and "batches" in tables, "LEDGER_TABLES_MISSING")
    ledger = tables["ledger"]; batches = tables["batches"]
    lc, bc = ledger["columns"], batches["columns"]
    need(len(ledger["rows"]) == 1 and len(batches["rows"]) == 1,
         "LEDGER_EXPECTS_ONE_UI_ROW_AND_BATCH")
    lr, br = ledger["rows"][0], batches["rows"][0]
    rowid = _typed_scalar(lr, lc, "rowid", "integer")
    batch_rowid = _typed_scalar(br, bc, "rowid", "integer")
    need(rowid > 0 and batch_rowid > 0, "LEDGER_ROWID_INVALID")
    entry_id = _typed_scalar(lr, lc, "id", "text")
    batch_id = _typed_scalar(lr, lc, "batch_id", "text")
    stored_batch_id = _typed_scalar(br, bc, "id", "text")
    uuid_re = r"[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"
    need(re.fullmatch(uuid_re, entry_id) is not None, "LEDGER_ENTRY_ID_NOT_RUNTIME_UUID")
    need(re.fullmatch(uuid_re, batch_id) is not None and batch_id == stored_batch_id,
         "LEDGER_BATCH_ID_NOT_RUNTIME_UUID_OR_MISMATCH")
    activity = _typed_scalar(lr, lc, "activity_id", "integer")
    day = _typed_scalar(lr, lc, "day", "text")
    kind = _typed_scalar(lr, lc, "kind", "text")
    cents = _typed_scalar(lr, lc, "cents", "integer")
    memo = _typed_scalar(lr, lc, "memo", "text")
    position = _typed_scalar(lr, lc, "position", "integer")
    need(type(witness.get("activity_id")) is int and not isinstance(witness.get("activity_id"), bool),
         "LEDGER_WITNESS_ACTIVITY_INVALID")
    need(activity == witness["activity_id"] and day == witness.get("expected_day") and
         type(witness.get("expected_day")) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day) is not None,
         "LEDGER_ACTIVITY_OR_DATE_MISMATCH")
    try: __import__("datetime").date.fromisoformat(day)
    except ValueError: raise AssertionError("LEDGER_DATE_INVALID") from None
    need(kind == "EXPENSE" and cents == LEDGER_UPGRADE_CENTS and memo == LEDGER_UPGRADE_MEMO,
         "LEDGER_AMOUNT_KIND_OR_MEMO_MISMATCH")
    need(position == 0 and ("batch_id" not in witness or batch_id == witness["batch_id"]), "LEDGER_BATCH_OWNERSHIP_MISMATCH")
    payload = _typed_scalar(br, bc, "payload", "blob")
    try: raw = base64.b64decode(payload, validate=True)
    except (ValueError, TypeError): raise AssertionError("LEDGER_PAYLOAD_NOT_BLOB") from None
    expected = _ledger_payload(entry_id, activity, day, kind, cents, memo)
    need(raw == expected and ("payload_sha256" not in witness or digest(raw) == witness["payload_sha256"]), "LEDGER_PAYLOAD_MISMATCH")
    revision = _typed_scalar(br, bc, "revision", "integer")
    undone = _typed_scalar(br, bc, "undone", "integer")
    need(revision > 0 and undone == 0, "LEDGER_BATCH_STATE_INVALID")
    observed = dict(entry_id=entry_id, batch_id=batch_id, activity_id=activity, expected_day=day, day=day,
                    kind=kind, cents=cents, memo=memo, position=position,
                    ledger_rowid=rowid, batch_rowid=batch_rowid, revision=revision,
                    payload_sha256=digest(raw))
    if witness.get("entry_id") is not None: need(observed == witness, "LEDGER_WITNESS_CHANGED")
    return observed


def check_ledger_upgrade(value):
    witness = value.get("ledger_witness")
    need(type(witness) is dict, "UPGRADE_LEDGER_WITNESS_MISSING")
    before = value["snapshots"]["before"]
    need(ledger_upgrade_readback(before, witness) == witness,
         "UPGRADE_LEDGER_BEFORE_READBACK_MISMATCH")
    for phase in ("immediate", "restart"):
        need(ledger_upgrade_readback(value["snapshots"][phase], witness) == witness,
             "UPGRADE_LEDGER_" + phase.upper() + "_READBACK_MISMATCH")


def field_upgrade_readback(snapshot, witness):
    """Independent typed-snapshot oracle for the UI-created field/note fixture.

    IDs and text are collected from the old native UI; this function only reads
    the host's typed snapshot and never seeds or repairs SQLite.  Rowids are
    included in the returned witness so all three phase checks bind the same
    physical rows, while the caller-supplied values remain the UI witness.
    """
    need(isinstance(witness, dict), "UPGRADE_FIELD_WITNESS_MISSING")
    tables = snapshot["database"]["tables"]
    for name in ("categories", "activities", "fields", "field_values", "notes", "field_notes", "blocks"):
        need(name in tables, "FIELD_TABLE_MISSING:" + name)
    def rows(name):
        return tables[name]["rows"]
    def cols(name):
        return tables[name]["columns"]
    def text(row, table, name):
        return _typed_scalar(row, cols(table), name, "text")
    def integer(row, table, name):
        return _typed_scalar(row, cols(table), name, "integer")
    field_id = witness.get("field_id")
    activity_id = witness.get("activity_id")
    note_id = witness.get("note_id")
    block_id = witness.get("block_id")
    need(isinstance(field_id, str) and re.fullmatch(FIELD_ID_RE, field_id), "FIELD_ID_NOT_RUNTIME_UUID")
    need(type(activity_id) is int and not isinstance(activity_id, bool) and activity_id > 0,
         "FIELD_ACTIVITY_ID_INVALID")
    need(isinstance(note_id, str) and re.fullmatch(UUID_RE, note_id), "FIELD_NOTE_ID_NOT_RUNTIME_UUID")
    need(isinstance(block_id, str) and re.fullmatch(UUID_RE, block_id), "FIELD_BLOCK_ID_NOT_RUNTIME_UUID")

    fr = [r for r in rows("fields") if text(r, "fields", "id") == field_id]
    need(len(fr) == 1, "FIELD_DEFINITION_ID_OR_COUNT")
    f = fr[0]
    need(text(f, "fields", "name") == witness.get("field_name", FIELD_UPGRADE_NAME) and
         text(f, "fields", "type") == witness.get("field_type", "TEXT") and
         integer(f, "fields", "archived") == 0, "FIELD_DEFINITION_MISMATCH")
    ar = [r for r in rows("activities") if integer(r, "activities", "id") == activity_id]
    need(len(ar) == 1, "FIELD_ACTIVITY_ID_OR_COUNT")
    a = ar[0]
    category_id = integer(a, "activities", "category_id")
    need(text(a, "activities", "title") == witness.get("activity_title", "Upgrade_activity") and
         integer(a, "activities", "archived") == 0, "FIELD_ACTIVITY_MISMATCH")
    cr = [r for r in rows("categories") if integer(r, "categories", "id") == category_id]
    need(len(cr) == 1 and text(cr[0], "categories", "name") ==
         witness.get("expected_category", "Upgrade_category"), "FIELD_ACTIVITY_CATEGORY_MISMATCH")
    values = [r for r in rows("field_values")
              if integer(r, "field_values", "activity_id") == activity_id and
              text(r, "field_values", "field_id") == field_id]
    need(len(values) == 1 and integer(values[0], "field_values", "position") == 0 and
         text(values[0], "field_values", "value") ==
         witness.get("expected_value", FIELD_UPGRADE_VALUE), "FIELD_VALUE_MISMATCH")
    nr = [r for r in rows("notes") if text(r, "notes", "id") == note_id]
    need(len(nr) == 1 and integer(nr[0], "notes", "activity_id") == activity_id and
         text(nr[0], "notes", "title") ==
         witness.get("expected_note_title", FIELD_UPGRADE_NOTE_TITLE), "FIELD_NOTE_OWNER_OR_TITLE_MISMATCH")
    links = [r for r in rows("field_notes") if text(r, "field_notes", "note_id") == note_id]
    need(len(links) == 1 and text(links[0], "field_notes", "field_id") == field_id,
         "FIELD_NOTE_LINK_MISMATCH")
    blocks = [r for r in rows("blocks") if text(r, "blocks", "note_id") == note_id]
    need(len(blocks) == 1, "FIELD_NOTE_BLOCK_COUNT")
    b = blocks[0]
    need(text(b, "blocks", "id") == block_id and text(b, "blocks", "kind") == "TEXT" and
         text(b, "blocks", "text") == witness.get("expected_body", FIELD_UPGRADE_BODY) and
         _typed_value(b, cols("blocks"), "asset_id")[0] == "null" and
         text(b, "blocks", "caption") == "" and integer(b, "blocks", "private") == 0,
         "FIELD_NOTE_BODY_MISMATCH")
    observed = dict(field_id=field_id, activity_id=activity_id, activity_title=text(a, "activities", "title"),
                    category_id=category_id, expected_category=text(cr[0], "categories", "name"),
                    field_name=text(f, "fields", "name"), field_type=text(f, "fields", "type"),
                    expected_value=text(values[0], "field_values", "value"), note_id=note_id,
                    expected_note_title=text(nr[0], "notes", "title"), block_id=block_id,
                    expected_body=text(b, "blocks", "text"), field_rowid=integer(f, "fields", "rowid"),
                    value_rowid=integer(values[0], "field_values", "rowid"),
                    note_rowid=integer(nr[0], "notes", "rowid"), link_rowid=integer(links[0], "field_notes", "rowid"),
                    block_rowid=integer(b, "blocks", "rowid"))
    for key, expected in witness.items():
        need(observed.get(key) == expected, "FIELD_WITNESS_CHANGED:" + key)
    return observed


def ordinary_note_readback(snapshot, witness):
    """Read the retained ordinary note's text and image independently."""
    tables=snapshot["database"]["tables"]
    for name in ("activities","notes","blocks","media"): need(name in tables,"ORDINARY_TABLE_MISSING:"+name)
    def cols(name): return tables[name]["columns"]
    def text(row,table,name): return _typed_scalar(row,cols(table),name,"text")
    def integer(row,table,name): return _typed_scalar(row,cols(table),name,"integer")
    activity_id=witness.get("activity_id");note_id=witness.get("note_id")
    text_id=witness.get("text_block_id");image_id=witness.get("image_block_id")
    need(type(activity_id) is int and activity_id>0,"ORDINARY_ACTIVITY_ID_INVALID")
    need(isinstance(note_id,str) and re.fullmatch(UUID_RE,note_id),"ORDINARY_NOTE_ID_NOT_RUNTIME_UUID")
    need(isinstance(text_id,str) and re.fullmatch(UUID_RE,text_id),"ORDINARY_TEXT_BLOCK_ID_NOT_RUNTIME_UUID")
    need(isinstance(image_id,str) and re.fullmatch(UUID_RE,image_id),"ORDINARY_IMAGE_BLOCK_ID_NOT_RUNTIME_UUID")
    nr=[r for r in tables["notes"]["rows"] if text(r,"notes","id")==note_id]
    need(len(nr)==1 and integer(nr[0],"notes","activity_id")==activity_id and text(nr[0],"notes","title")==witness.get("expected_note_title","Upgrade_activity"),"ORDINARY_NOTE_OWNER_OR_TITLE_MISMATCH")
    br=[r for r in tables["blocks"]["rows"] if text(r,"blocks","note_id")==note_id]
    need(len(br)==2,"ORDINARY_NOTE_BLOCK_COUNT")
    tr=[r for r in br if text(r,"blocks","id")==text_id];ir=[r for r in br if text(r,"blocks","id")==image_id]
    need(len(tr)==1 and len(ir)==1,"ORDINARY_NOTE_BLOCK_IDS_OR_COUNT")
    need(text(tr[0],"blocks","kind")=="TEXT" and text(tr[0],"blocks","text")==witness.get("expected_text",ORDINARY_UPGRADE_BODY) and _typed_value(tr[0],cols("blocks"),"asset_id") == ["null", None],"ORDINARY_TEXT_BLOCK_MISMATCH")
    need(text(ir[0],"blocks","kind")=="IMAGE" and text(ir[0],"blocks","text")=="" and text(ir[0],"blocks","caption")=="" and integer(ir[0],"blocks","private")==0,"ORDINARY_IMAGE_BLOCK_MISMATCH")
    asset_id=text(ir[0],"blocks","asset_id")
    media=[r for r in tables["media"]["rows"] if text(r,"media","id")==asset_id]
    need(len(media)==1 and text(media[0],"media","mime")=="image/png" and integer(media[0],"media","bytes")>0,"ORDINARY_IMAGE_MEDIA_REGISTRY_MISMATCH")
    need(asset_id in snapshot["media"] and snapshot["media"][asset_id]["bytes"]==integer(media[0],"media","bytes"),"ORDINARY_IMAGE_MEDIA_BYTES_MISMATCH")
    observed=dict(activity_id=activity_id,note_id=note_id,expected_note_title=text(nr[0],"notes","title"),text_block_id=text_id,image_block_id=image_id,expected_text=text(tr[0],"blocks","text"),image_asset_id=asset_id,note_rowid=integer(nr[0],"notes","rowid"),text_block_rowid=integer(tr[0],"blocks","rowid"),image_block_rowid=integer(ir[0],"blocks","rowid"),image_media_bytes=integer(media[0],"media","bytes"))
    for key,expected in witness.items(): need(observed.get(key)==expected,"ORDINARY_WITNESS_CHANGED:"+key)
    return observed


def check_ordinary_upgrade(value):
    witness=value.get("ordinary_witness");need(type(witness) is dict,"UPGRADE_ORDINARY_WITNESS_MISSING")
    for phase,label in (("before","BEFORE"),("immediate","IMMEDIATE"),("restart","RESTART")):
        need(ordinary_note_readback(value["snapshots"][phase],witness)==witness,"UPGRADE_ORDINARY_"+label+"_READBACK_MISMATCH")


def check_field_upgrade(value):
    witness = value.get("field_witness")
    need(type(witness) is dict, "UPGRADE_FIELD_WITNESS_MISSING")
    for phase, label in (("before", "BEFORE"), ("immediate", "IMMEDIATE"), ("restart", "RESTART")):
        need(field_upgrade_readback(value["snapshots"][phase], witness) == witness,
             "UPGRADE_FIELD_" + label + "_READBACK_MISMATCH")


def host_ordinary_fixture(state, prefix="99999999"):
    tables=state["database"]["tables"];note_id=prefix+"-1111-4111-8111-111111111111";text_id=prefix+"-2222-4222-8222-222222222222";image_id=prefix+"-3333-4333-8333-333333333333";asset_id="e"*64
    tables["notes"]["rows"].append([["integer","8"],["text",note_id],["integer","7"],["text","Upgrade_activity"]])
    tables["blocks"]["rows"] += [[["integer","9"],["text",note_id],["text",text_id],["integer","0"],["text","TEXT"],["text",ORDINARY_UPGRADE_BODY],["null",None],["text",""],["integer","0"]],[["integer","10"],["text",note_id],["text",image_id],["integer","1"],["text","IMAGE"],["text",""],["text",asset_id],["text",""],["integer","0"]]]
    tables["media"]=dict(columns=["rowid","id","mime","bytes"],rows=[[["integer","11"],["text",asset_id],["text","image/png"],["integer","3"]]])
    state["media"][asset_id]=dict(bytes=3,base64="YWJj")
    return ordinary_note_readback(state,dict(activity_id=7,note_id=note_id,expected_note_title="Upgrade_activity",text_block_id=text_id,image_block_id=image_id,expected_text=ORDINARY_UPGRADE_BODY))


def host_field_fixture(state, prefix="11111111"):
    """Build only an in-memory typed witness for checker selftests, never device data."""
    field_id = "field-" + prefix + "-1111-4111-8111-111111111111"
    note_id = prefix + "-2222-4222-8222-222222222222"
    block_id = prefix + "-3333-4333-8333-333333333333"
    tables = state["database"]["tables"]
    tables.update({
        "categories": dict(columns=["rowid", "id", "name", "position"], rows=[
            [["integer", "1"], ["integer", "7"], ["text", "Upgrade_category"], ["integer", "0"]]]),
        "activities": dict(columns=["rowid", "id", "category_id", "application_id", "title", "archived"], rows=[
            [["integer", "2"], ["integer", "7"], ["integer", "7"], ["null", None], ["text", "Upgrade_activity"], ["integer", "0"]]]),
        "fields": dict(columns=["rowid", "id", "name", "type", "archived"], rows=[
            [["integer", "3"], ["text", field_id], ["text", FIELD_UPGRADE_NAME], ["text", "TEXT"], ["integer", "0"]]]),
        "field_values": dict(columns=["rowid", "activity_id", "field_id", "position", "value"], rows=[
            [["integer", "4"], ["integer", "7"], ["text", field_id], ["integer", "0"], ["text", FIELD_UPGRADE_VALUE]]]),
        "notes": dict(columns=["rowid", "id", "activity_id", "title"], rows=[
            [["integer", "5"], ["text", note_id], ["integer", "7"], ["text", FIELD_UPGRADE_NOTE_TITLE]]]),
        "field_notes": dict(columns=["rowid", "note_id", "field_id"], rows=[
            [["integer", "6"], ["text", note_id], ["text", field_id]]]),
        "blocks": dict(columns=["rowid", "note_id", "id", "position", "kind", "text", "asset_id", "caption", "private"], rows=[
            [["integer", "7"], ["text", note_id], ["text", block_id], ["integer", "0"], ["text", "TEXT"],
             ["text", FIELD_UPGRADE_BODY], ["null", None], ["text", ""], ["integer", "0"]]]),
    })
    base = dict(field_id=field_id, activity_id=7, activity_title="Upgrade_activity",
                expected_category="Upgrade_category", field_name=FIELD_UPGRADE_NAME, field_type="TEXT",
                expected_value=FIELD_UPGRADE_VALUE, note_id=note_id, expected_note_title=FIELD_UPGRADE_NOTE_TITLE,
                block_id=block_id, expected_body=FIELD_UPGRADE_BODY)
    return field_upgrade_readback(state, base)

def check_receipt(value, source, run, attempt, api, candidate):
    need(value["status"] == "PASS" and value["scope"] == SCOPE, "UPGRADE_NOT_ACCEPTED")
    need((value["commit"], value["run_id"], value["run_attempt"], value["api"]) ==
         (source, run, attempt, api) and type(value["api"]) is int, "UPGRADE_BINDING_MISMATCH")
    need(value["old_source"] == OLD_SOURCE, "OLD_SOURCE_MISMATCH")
    need(value["labels"] == LABELS, "UPGRADE_STAGES_MISSING_OR_REORDERED")
    need(value["install_command"] == ["install", "-r", "-t", "candidate.apk"],
         "OVERWRITE_COMMAND_CHANGED")
    installs = [r for r in value["commands"] if r["args"] and r["args"][0] == "install"]
    need(len(installs) == 2 and installs[0]["args"][:2] == ["install", "-t"] and
         installs[1]["args"] == ["install", "-r", "-t", "upgrade-evidence/candidate.apk"] and
         all(r["returncode"] == 0 and r["attempts"] == 1 for r in installs),
         "OBSERVED_INSTALL_COMMANDS_DIFFER")
    need(all(not ({"clear", "uninstall", "-d"} & set(r["args"])) for r in value["commands"]),
         "DESTRUCTIVE_INSTALL_HISTORY")
    need(value["old_apk"]["sha256"] != value["new_apk"]["sha256"], "NOT_A_DISTINCT_UPGRADE")
    need(value["new_apk"]["sha256"] == candidate["sha256"] and
         value["new_apk"]["bytes"] == candidate["bytes"], "DELIVERED_APK_NOT_TESTED")
    for key in ("old_apk", "new_apk"):
        check_apk_identity(value[key], candidate["certificate_sha256"])
        need(value["installed"][key] == value[key]["sha256"], "INSTALLED_APK_NOT_EXACT")
    before = value["snapshots"]["before"]
    need(before["database"]["tables"]["todos"]["rows"] and
         before["database"]["tables"]["blocks"]["rows"] and before["media"],
         "UPGRADE_EMPTY_FIXTURE")
    state_equal(before, value["snapshots"]["immediate"])
    state_equal(before, value["snapshots"]["restart"])
    check_ledger_upgrade(value)
    check_field_upgrade(value)
    check_ordinary_upgrade(value)
    check_business_witnesses(value)
    need(value["release_ready"] is False and value["durable_upgrade_ready"] is False and
         value["current_phone_certificate_compatible"] is False, "UPGRADE_SCOPE_OVERCLAIM")


def apk_identity(path, sdk):
    tools = Path(sdk) / "build-tools/35.0.0"
    def output(*args):
        return subprocess.check_output(list(map(str, args)), text=True,
                                       stderr=subprocess.PIPE, timeout=30)
    badging = output(tools / "aapt", "dump", "badging", path)
    signature = output(tools / "apksigner", "verify", "--verbose", "--print-certs", path)
    package = re.findall(r"^package: name='([^']+)' versionCode='(\d+)' versionName='([^']+)'",
                         badging, re.M)
    minimum = re.findall(r"^sdkVersion:'(\d+)'$", badging, re.M)
    certs = re.findall(r"^Signer #\d+ certificate SHA-256 digest: ([0-9a-f]{64})$",
                       signature, re.M)
    need(len(package) == len(minimum) == len(certs) == 1, "APK_IDENTITY_AMBIGUOUS")
    need("uses-permission:" not in output(tools / "aapt", "dump", "permissions", path),
         "APK_UNEXPECTED_PERMISSION")
    raw = path.read_bytes()
    return dict(package=package[0][0], version_code=int(package[0][1]),
                version_name=package[0][2], min_sdk=int(minimum[0]),
                certificate=certs[0], sha256=digest(raw), bytes=len(raw))


def read_candidate(folder, source, run):
    meta = json.loads((folder / "preview.json").read_text())
    need(meta["commit"] == source and meta["run_id"] == run and meta.get("run_attempt") == os.environ["GITHUB_RUN_ATTEMPT"], "CANDIDATE_BINDING")
    need(meta["release_ready"] is False and meta["durable_upgrade_ready"] is False,
         "CANDIDATE_OVERCLAIM")
    name = meta["apk"]
    need(isinstance(name, str) and re.fullmatch(r"PocketTodo-v1\.2-preview-[0-9a-f]{12}\.apk", name),
         "CANDIDATE_UNSAFE_FILENAME")
    need(name == "PocketTodo-v1.2-preview-"+source[:12]+".apk", "CANDIDATE_NAME_SOURCE")
    path = folder / name
    need(path.is_file() and not path.is_symlink(), "CANDIDATE_NOT_ORDINARY_FILE")
    raw = path.read_bytes()
    need(len(raw) == meta["bytes"] and digest(raw) == meta["sha256"], "CANDIDATE_BYTES")
    return meta, path


SIGNING_OVERLAY_SHA256 = "0180d9d882c1aa6f65803dfb398b42afadd952d98d48acddf212bac7ced2e3f4"  # Reviewed build.gradle, signing-only delta against OLD_SOURCE.
SETTINGS_OVERLAY_SHA256 = "b6d992dcc652632934c2149c04ab9e5a1769f57f1bd097afc8d7d4dc1a444b48"  # Reviewed settings.gradle: only adds the Maven Central mirror before repo1, so old and new builds share repository identities in the module seed.
OLD_OVERLAY_FILES = ["build.gradle", "settings.gradle"]
BASELINE_NAME = "legacy.apk"
BASELINE_META = "baseline.json"
BASELINE_SCOPE = "PINNED_SOURCE_SINGLE_BUILD_SAME_RUN_ONLY"
BASELINE_MAX = 64 * 1024 * 1024  # Internal transport guard, not an application storage limit.


def baseline_binding(source, run, attempt):
    need(isinstance(source, str) and re.fullmatch('[0-9a-f]{40}', source) and
         all(isinstance(x, str) and re.fullmatch('[1-9][0-9]*', x) for x in (run, attempt)),
         'BASELINE_COORDINATES')
    return dict(commit=source, run_id=run, run_attempt=attempt, old_source=OLD_SOURCE, scope=BASELINE_SCOPE)


def baseline_file(path, limit):
    need(not path.is_symlink() and path.is_file() and 0 < path.stat().st_size <= limit,
         'BASELINE_MEMBER_NOT_ORDINARY_OR_BOUNDED')
    with path.open('rb') as stream:
        raw = stream.read(limit+1)
    need(len(raw) == path.stat().st_size and len(raw) <= limit, 'BASELINE_READBACK_INCOMPLETE')
    return raw


def baseline_members(folder):
    need(not folder.is_symlink() and folder.is_dir() and
         {p.name for p in folder.iterdir()} == {BASELINE_META, BASELINE_NAME}, 'BASELINE_MEMBER_SET')


def package_baseline(path, folder, source, run, attempt, cert, identify):
    # identify is apk_identity(..., SDK) in CI. The host tests replace ONLY the Android SDK boundary.
    bind = baseline_binding(source, run, attempt)
    need(isinstance(cert, str) and re.fullmatch('[0-9a-f]{64}', cert), 'BASELINE_SIGNER_BINDING')
    raw = baseline_file(path, BASELINE_MAX); identity = identify(path)
    check_apk_identity(identity, cert)
    need(set(identity) == {'package','version_code','version_name','min_sdk','certificate','sha256','bytes'} and
         identity['sha256'] == digest(raw) and identity['bytes'] == len(raw), 'BASELINE_SOURCE_BYTES')
    folder.mkdir(mode=0o700, exist_ok=False)
    target = folder / BASELINE_NAME
    with target.open('xb') as stream: stream.write(raw)
    need(baseline_file(target, BASELINE_MAX) == raw and identify(target) == identity, 'BASELINE_STAGE_READBACK')
    meta = dict(**bind, filename=BASELINE_NAME, apk=identity)
    payload = (json.dumps(meta, sort_keys=True, separators=(',', ':'))+'\n').encode('utf-8')
    with (folder/BASELINE_META).open('xb') as stream: stream.write(payload)
    seal = {'apk_sha256': digest(raw), 'manifest_sha256': digest(payload)}
    read_baseline(folder, source, run, attempt, cert, seal)
    return seal


def read_baseline(folder, source, run, attempt, cert, seal):
    bind = baseline_binding(source, run, attempt); baseline_members(folder)
    need(isinstance(cert,str) and re.fullmatch('[0-9a-f]{64}',cert), 'BASELINE_SIGNER_BINDING')
    need(set(seal) == {'apk_sha256','manifest_sha256'} and all(isinstance(v,str) and re.fullmatch('[0-9a-f]{64}',v) for v in seal.values()),'BASELINE_PRODUCER_OUTPUT_MISSING')
    payload=baseline_file(folder/BASELINE_META,8192)
    need(digest(payload)==seal['manifest_sha256'],'BASELINE_MANIFEST_NOT_PRODUCER_BYTES')
    meta=json.loads(payload); need(isinstance(meta,dict) and set(meta)==set(bind)|{'filename','apk'} and
        all(meta[k]==v for k,v in bind.items()) and meta['filename']==BASELINE_NAME, 'BASELINE_BINDING')
    # Reject duplicate keys, trailing data and noncanonical manifests even if the wrong producer emitted one.
    need((json.dumps(meta,sort_keys=True,separators=(',',':'))+'\n').encode('utf-8')==payload,'BASELINE_MANIFEST_NONCANONICAL')
    ident=meta['apk'];need(isinstance(ident,dict) and set(ident)=={'package','version_code','version_name','min_sdk','certificate','sha256','bytes'},'BASELINE_IDENTITY_FIELDS')
    check_apk_identity(ident,cert);path=folder/BASELINE_NAME;raw=baseline_file(path,BASELINE_MAX)
    need(ident['bytes']==len(raw) and digest(raw)==ident['sha256']==seal['apk_sha256'], 'BASELINE_APK_NOT_PRODUCER_BYTES')
    return ident,path


def producer_seal():
    # Both values originate in the producing job's verified outputs, not the downloaded file or a matrix leg.
    return dict(apk_sha256=os.environ.get('EXPECTED_BASELINE_APK_SHA256'),
                manifest_sha256=os.environ.get('EXPECTED_BASELINE_MANIFEST_SHA256'))


def baseline_pair(value, old, candidate, seal):
    need(value.get('baseline_input')==seal and value['old_apk']==old and
         value['installed']['old_apk']==old['sha256']==seal['apk_sha256'], 'DEVICE_DID_NOT_USE_SHARED_BASELINE')
    need(value['old_apk']['sha256']!=candidate['sha256'] and
         value['new_apk']['sha256']==value['installed']['new_apk']==candidate['sha256'], 'DEVICE_CANDIDATE_PAIR')
    installs=[v['args'] for v in value['commands'] if v['args'] and v['args'][0]=='install']
    need(installs==[['install','-t','upgrade-input/legacy.apk'],
                   ['install','-r','-t','upgrade-evidence/candidate.apk']], 'SHARED_INPUT_INSTALL_PATH')


MIRROR_REPOSITORY = "maven { url = uri('https://maven-central.storage-download.googleapis.com/maven2/') }"
CENTRAL_REPOSITORY = "maven { url = uri('https://repo1.maven.org/maven2') }"


def settings_mirror_structure(text):
    """Both repository blocks must try the mirror after google() and before repo1; a mirror 404 falls through, a repo1 429 does not."""
    code=[line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("//")]
    need(code.count(MIRROR_REPOSITORY)==2 and code.count(CENTRAL_REPOSITORY)==2 and code.count("google()")==2, "SETTINGS_MIRROR_COUNTS")
    for first, middle, last in [(i, i+1, i+2) for i, line in enumerate(code) if line=="google()"]:
        need(code[first:last+1]==["google()", MIRROR_REPOSITORY, CENTRAL_REPOSITORY], "SETTINGS_MIRROR_ORDER")
    need(code.count("gradlePluginPortal()")==1 and code.index("gradlePluginPortal()")>code.index(CENTRAL_REPOSITORY), "SETTINGS_PORTAL_LAST")


def old_overlay_binding(names, old_files, root_files):
    """The pinned old app may differ from its commit only by the two reviewed overlays, byte for byte the current files."""
    need(names==OLD_OVERLAY_FILES, "OLD_SOURCE_DIFF_ESCAPES_SIGNING")
    need(old_files["build.gradle"]==root_files["build.gradle"] and digest(old_files["build.gradle"])==SIGNING_OVERLAY_SHA256, "OLD_SOURCE_DIFF_ESCAPES_SIGNING")
    need(old_files["settings.gradle"]==root_files["settings.gradle"] and digest(old_files["settings.gradle"])==SETTINGS_OVERLAY_SHA256, "OLD_SOURCE_DIFF_ESCAPES_SIGNING")


def settings_overlay_selftest():
    """Real git, real repository files, no Gradle: the mirror never lands in only one of the two builds."""
    import tempfile
    root=Path(__file__).resolve().parents[1]
    current={name:(root/name).read_bytes() for name in OLD_OVERLAY_FILES}
    settings=current["settings.gradle"].decode()
    settings_mirror_structure(settings)
    need(digest(current["settings.gradle"])==SETTINGS_OVERLAY_SHA256, "SETTINGS_OVERLAY_HASH_STALE")
    legacy=settings.replace("        "+MIRROR_REPOSITORY+"\n","")
    need(legacy!=settings and MIRROR_REPOSITORY not in legacy and legacy.count(CENTRAL_REPOSITORY)==2, "LEGACY_FIXTURE_NOT_BUILT")
    def structure_rejects(text):
        try: settings_mirror_structure(text)
        except AssertionError: return True
        return False
    swapped=settings.replace(MIRROR_REPOSITORY+"\n        "+CENTRAL_REPOSITORY, "@@").replace("@@", CENTRAL_REPOSITORY+"\n        "+MIRROR_REPOSITORY)
    one_block=settings.replace("        "+MIRROR_REPOSITORY+"\n","",1)
    commented=settings.replace(MIRROR_REPOSITORY,"// "+MIRROR_REPOSITORY)
    portal_first=settings.replace("        google()\n","        gradlePluginPortal()\n        google()\n",1)
    mutants={"legacy":legacy,"swapped":swapped,"one_block":one_block,"commented":commented,"portal_first":portal_first}
    for name,text in mutants.items():
        need(text!=settings and structure_rejects(text), "SETTINGS_MUTANT_SURVIVED_"+name)
    outcomes=[]
    with tempfile.TemporaryDirectory() as temp:
        old=Path(temp)/"old"; old.mkdir()
        def git(*args): return subprocess.check_output(["git","-C",str(old),*args],text=True,timeout=30).strip()
        git("init","-q"); git("config","user.email","fixture@example.invalid"); git("config","user.name","fixture")
        (old/"build.gradle").write_text("legacy build\n"); (old/"settings.gradle").write_text(legacy); (old/"README.md").write_text("legacy\n")
        git("add","."); git("commit","-q","-m","fixture")
        def files(): return {name:(old/name).read_bytes() for name in OLD_OVERLAY_FILES}
        def check(label):
            names=git("diff","HEAD","--name-only").splitlines()
            try: old_overlay_binding(names,files(),current)
            except AssertionError: outcomes.append((label,False)); return
            outcomes.append((label,True))
        (old/"build.gradle").write_bytes(current["build.gradle"]); check("signing_only")
        (old/"settings.gradle").write_bytes(current["settings.gradle"]); check("both_overlays")
        (old/"settings.gradle").write_bytes(swapped.encode()); check("wrong_settings")
        (old/"settings.gradle").write_bytes(current["settings.gradle"]); (old/"README.md").write_text("escaped\n"); check("extra_file")
    expected=[("signing_only",False),("both_overlays",True),("wrong_settings",False),("extra_file",False)]
    need(outcomes==expected, "OLD_OVERLAY_CONTROLS "+repr(outcomes))
    print("SETTINGS_MIRROR_HOST 1 positive, "+str(len(mutants))+" structure mutants, 3 old-overlay refusals; real git; NO_GRADLE_NOT_DEPENDENCY_RESOLUTION")


FOREGROUND_LIMIT = 40
FOCUS_PATTERN = re.compile(r"([A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+)/")


def foreground_record(phase, node_packages, focus_text):
    """Read-only environment record: which packages own the UI before a control is sought.

    This only reads; another package's dialog is evidence, not a target."""
    packages = sorted({p for p in node_packages if isinstance(p, str) and p})
    focus = sorted({m for m in FOCUS_PATTERN.findall(focus_text if isinstance(focus_text, str) else "")})
    return dict(phase=phase, ui_packages=packages, focus_packages=focus,
                foreign_ui=[p for p in packages if p != PACKAGE])


def record_foreground(result, phase, node_packages, focus_text):
    rows = result.setdefault("foreground", [])
    row = foreground_record(phase, node_packages, focus_text)
    if len(rows) < FOREGROUND_LIMIT:
        rows.append(row)
    else:
        result["foreground_truncated"] = True
    return row


def foreground_selftest():
    result = {}
    own = record_foreground(result, "start", [PACKAGE, PACKAGE], "mCurrentFocus=Window{1 u0 " + PACKAGE + "/x.Main}")
    need(own["foreign_ui"] == [] and own["focus_packages"] == [PACKAGE], "FOREGROUND_OWN_PACKAGE")
    foreign = record_foreground(result, "control_missing", ["com.android.systemui", PACKAGE],
                                "mCurrentFocus=Window{2 u0 com.google.android.inputmethod.latin/a.B}")
    need(foreign["foreign_ui"] == ["com.android.systemui"] and
         foreign["focus_packages"] == ["com.google.android.inputmethod.latin"], "FOREGROUND_FOREIGN_RECORDED")
    need(record_foreground({}, "x", [None, "", 3], None)["ui_packages"] == [], "FOREGROUND_GARBAGE_TOLERATED")
    flood = {}
    for i in range(FOREGROUND_LIMIT + 5):
        record_foreground(flood, "p%d" % i, [PACKAGE], "")
    need(len(flood["foreground"]) == FOREGROUND_LIMIT and flood.get("foreground_truncated") is True,
         "FOREGROUND_BOUNDED_AND_MARKED")
    source = Path(__file__).read_text()
    block = source.split("def foreground_record", 1)[1].split("def foreground_selftest", 1)[0]
    need("shell(" not in block and "input" not in block and "tap" not in block.lower(),
         "FOREGROUND_RECORD_READ_ONLY")
    flow = inspect.getsource(android) + inspect.getsource(find_control)
    def wired(source):
        return (source.count('foreground_now(current, "control_missing")') == 1 and
                source.count('foreground_now(nodes(), "after_start")') == 1 and
                source.index('foreground_now(current, "control_missing")') <
                source.index('raise AssertionError("UPGRADE_CONTROL_MISSING'))
    need(wired(flow), "FOREGROUND_RECORD_WIRED_INTO_FLOW")
    for old_call, new_call in (('foreground_now(current, "control_missing")', "{}"),
                               ('foreground_now(nodes(), "after_start")', "{}")):
        mutant = flow.replace(old_call, new_call)
        need(mutant != flow and not wired(mutant), "FOREGROUND_MUTANT_SURVIVED")
    print("UPGRADE_FOREGROUND_RECORD_CONTROLS 4 positive 1 wiring 2 mutants; read-only; HOST_ONLY_NOT_DEVICE", flush=True)


IME_SHOWN_PATTERN = re.compile(r"\bmInputShown=(true|false)\b")
IME_GUARD_LIMIT = 40


def ime_shown(dumpsys_text):
    """True/False from `dumpsys input_method`; None when the text names neither (unknown, never guessed)."""
    found = IME_SHOWN_PATTERN.findall(dumpsys_text if isinstance(dumpsys_text, str) else "")
    if not found or len(set(found)) != 1:
        return None
    return found[0] == "true"


def ime_guard_plan(node_class, shown):
    """Pure decision. Only app Buttons are guarded; text fields must keep the keyboard they need."""
    if node_class != "android.widget.Button":
        return "tap"
    if shown is True:
        return "hide_then_tap"
    if shown is False:
        return "tap"
    return "tap_unknown"


def ime_find_plan(node_class, shown, tried):
    """Pure decision for a control that is missing from the dump. The active-window dump never lists the
    keyboard, and it clips a ScrollView to the area left above it, so a Button can be absent only because the
    keyboard covers it. Hide it once and look again; text fields keep the keyboard they need."""
    if tried or node_class == "android.widget.EditText":
        return "raise"
    return "hide_then_retry" if shown is True else "raise"


def ime_guard_record(result, phase, shown, plan, hidden_after):
    rows = result.setdefault("ime_guard", [])
    row = dict(phase=phase, shown=shown, plan=plan, hidden_after=hidden_after)
    if len(rows) < IME_GUARD_LIMIT:
        rows.append(row)
    else:
        result["ime_guard_truncated"] = True
    return row


def ime_guard_selftest():
    need(ime_shown("mInputShown=true mFoo=1") is True and ime_shown("x mInputShown=false") is False, "IME_PARSE")
    for garbage in (None, "", 3, "mInputShown=maybe", "mInputShown=true mInputShown=false"):
        need(ime_shown(garbage) is None, "IME_PARSE_UNKNOWN_NOT_GUESSED")
    button, field = "android.widget.Button", "android.widget.EditText"
    need(ime_guard_plan(button, True) == "hide_then_tap" and ime_guard_plan(button, False) == "tap" and
         ime_guard_plan(button, None) == "tap_unknown", "IME_PLAN_BUTTON")
    for shown in (True, False, None):
        need(ime_guard_plan(field, shown) == "tap" and ime_guard_plan("android.widget.RadioButton", shown) == "tap",
             "IME_PLAN_NON_BUTTON_UNTOUCHED")
    result = {}
    for i in range(IME_GUARD_LIMIT + 3):
        ime_guard_record(result, "p%d" % i, True, "hide_then_tap", False)
    need(len(result["ime_guard"]) == IME_GUARD_LIMIT and result.get("ime_guard_truncated") is True, "IME_RECORD_BOUNDED")
    flow = inspect.getsource(android) + inspect.getsource(find_control)
    for shown in (True, False, None):
        need(ime_find_plan(field, shown, False) == "raise" and ime_find_plan(button, shown, True) == "raise",
             "IME_FIND_PLAN_TEXT_FIELD_AND_SECOND_TRY_RAISE")
    need(ime_find_plan(button, True, False) == "hide_then_retry" and ime_find_plan(None, True, False) == "hide_then_retry" and
         ime_find_plan(button, False, False) == "raise" and ime_find_plan(button, None, False) == "raise",
         "IME_FIND_PLAN_ONLY_WHEN_KEYBOARD_KNOWN_SHOWN")
    def wired(text):
        keys = ('ime_guard_plan(node.get("class"), shown)', 'ime_find_plan(attrs.get("class"), shown, tried)',
                '"keyevent", "4"', 'hide_ime("before_button_tap", shown, plan)', 'hide_ime("before_find_retry", shown, plan)')
        if any(text.count(k) != 1 for k in keys):
            return False
        return (text.index("def hide_ime(") < text.index('"keyevent", "4"') < text.index('ime_find_plan(attrs.get("class"), shown, tried)') <
                text.index('hide_ime("before_find_retry", shown, plan)') < text.index('raise AssertionError("UPGRADE_CONTROL_MISSING') and
                text.index('ime_guard_plan(node.get("class"), shown)') < text.index('hide_ime("before_button_tap", shown, plan)') <
                text.index('shell("input", "tap"'))
    need(wired(flow), "IME_GUARD_WIRED_BEFORE_TAP_AND_FIND_RETRY")
    for old_call, new_call in (('ime_guard_plan(node.get("class"), shown)', 'ignore_plan(node.get("class"), shown)'),
                               ('ime_find_plan(attrs.get("class"), shown, tried)', 'ignore_plan(attrs.get("class"), shown, tried)'),
                               ('hide_ime("before_find_retry", shown, plan)', 'noop("before_find_retry", shown, plan)'),
                               ('hide_ime("before_button_tap", shown, plan)', 'noop("before_button_tap", shown, plan)'),
                               ('"keyevent", "4"', '"keyevent", "3"')):
        mutant = flow.replace(old_call, new_call)
        need(mutant != flow and not wired(mutant), "IME_MUTANT_SURVIVED")
    need(flow.count('"keyevent"') == 1 and "keyevent\", \"66" not in flow and "keyevent\", \"67" not in flow, "IME_ONLY_BACK_KEY")
    print("UPGRADE_IME_GUARD_CONTROLS parse 6 plan 7 find_plan 11 bounded 1 wiring 2 mutants 5; HOST_ONLY_NOT_DEVICE", flush=True)


SCROLL_FORWARD_LIMIT = 4
SCROLL_BACK_LIMIT = 6
SCROLL_SWIPE_LIMIT = SCROLL_FORWARD_LIMIT + SCROLL_BACK_LIMIT
SCROLL_SETTLE_SECONDS = 3
SWIPE_MS = 300
SCROLL_RECORD_LIMIT = 40
BOUNDS_PATTERN = re.compile(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]")


def scroll_containers(attribs):
    """App-owned scrollable containers visible in the dump, largest first. Read-only."""
    rows = []
    for item in attribs:
        if item.get("package") != PACKAGE or item.get("scrollable") != "true" or item.get("enabled") != "true":
            continue
        match = BOUNDS_PATTERN.fullmatch(item.get("bounds", ""))
        if match is None:
            continue
        left, top, right, bottom = map(int, match.groups())
        if right - left < 40 or bottom - top < 120:
            continue
        rows.append(dict(bounds=(left, top, right, bottom), area=(right - left) * (bottom - top)))
    rows.sort(key=lambda row: (-row["area"], row["bounds"]))
    return rows


def scroll_find_plan(containers, swipes_done):
    """Pure decision for a control missing from the dump. The dump lists only what is on screen, so a control
    below (or above) the fold of a scrollable form is absent, not broken. Forward first, then back past the start."""
    if not containers or swipes_done >= SCROLL_SWIPE_LIMIT:
        return "raise"
    return "swipe_forward" if swipes_done < SCROLL_FORWARD_LIMIT else "swipe_back"


def swipe_args(bounds, plan):
    """Vertical drag strictly inside the container: from 3/4 to 1/4 of its height to scroll forward."""
    left, top, right, bottom = bounds
    height = bottom - top
    x = (left + right) // 2
    low, high = top + height // 4, top + height * 3 // 4
    y1, y2 = (high, low) if plan == "swipe_forward" else (low, high)
    return x, y1, x, y2, SWIPE_MS


def scroll_record(result, attrs, plan, bounds, number, found):
    rows = result.setdefault("scroll_swipes", [])
    row = dict(control=repr(attrs)[:160], plan=plan, bounds=list(bounds), swipe_no=number, found_after=found)
    if len(rows) < SCROLL_RECORD_LIMIT:
        rows.append(row)
    else:
        result["scroll_swipes_truncated"] = True
    return row


def find_control(attrs, nodes, shell, hide_ime, foreground_now, record_swipe, clock, sleep):
    """Locate exactly one control. Order: poll; if the keyboard is known shown, hide it once; if an app scrollable
    is on screen, swipe inside it (bounded, forward then back) and look again. Every give-up says how many swipes."""
    attrs = dict(attrs)
    pattern = attrs.pop("content-desc-regex", None)
    tried = False
    swipes = 0
    shown = None
    containers = []
    def poll(seconds):
        deadline = clock() + seconds
        current = []
        while clock() < deadline:
            current = nodes()
            found = [n for n in current if all(n.get(k) == v for k, v in attrs.items()) and
                     (pattern is None or re.fullmatch(pattern, n.get("content-desc", "")) is not None)]
            need(len(found) <= 1, "AMBIGUOUS_UPGRADE_CONTROL")
            if found:
                return found[0], current
            sleep(.25)
        return None, current
    node, current = poll(20)
    while node is None:
        shown = ime_shown(shell("dumpsys", "input_method"))
        plan = ime_find_plan(attrs.get("class"), shown, tried)
        if plan == "hide_then_retry":
            hide_ime("before_find_retry", shown, plan)
            tried = True
            node, current = poll(20)
            continue
        containers = scroll_containers([n.attrib for n in current])
        move = scroll_find_plan(containers, swipes)
        if move == "raise":
            break
        shell("input", "swipe", *map(str, swipe_args(containers[0]["bounds"], move)))
        swipes += 1
        node, current = poll(SCROLL_SETTLE_SECONDS)
        record_swipe(attrs, move, containers[0]["bounds"], swipes, node is not None)
    if node is not None:
        return node
    seen = foreground_now(current, "control_missing")
    raise AssertionError("UPGRADE_CONTROL_MISSING: " + repr(attrs) +
                         " ime_shown=" + repr(shown) + " find_retry_tried=" + repr(tried) +
                         " swipes=" + repr(swipes) + " scroll_containers=" + repr(len(containers)) +
                         " foreground=" + repr(seen) +
                         " actual=" + repr([n.attrib for n in current]))



def freeze_old():
    root=Path.cwd();old=root/'upgrade-old';sdk=Path(os.environ['ANDROID_HOME']);cert=json.loads((signing_directory()/'credentials.json').read_text())['certificate']
    def git(*args):return subprocess.check_output(['git','-C',str(old),*args],text=True,timeout=30).strip()
    need(git('rev-parse','HEAD')==OLD_SOURCE, 'OLD_SOURCE_DIFF_ESCAPES_SIGNING')
    old_overlay_binding(git('diff','HEAD','--name-only').splitlines(),{n:(old/n).read_bytes() for n in OLD_OVERLAY_FILES},{n:(root/n).read_bytes() for n in OLD_OVERLAY_FILES})
    out=old/'build/outputs/apk/debug';apk=out/'todo-pocket-android-debug.apk'
    need(not any(p.is_symlink() for p in [old,out,*[x for x in out.parents if x!=root and root in x.parents]]) and
         list(out.glob('*.apk'))==[apk], 'ONE_PINNED_OLD_OUTPUT_REQUIRED')
    seal=package_baseline(apk,root/'baseline-transfer',os.environ['GITHUB_SHA'],os.environ['GITHUB_RUN_ID'],
                          os.environ['GITHUB_RUN_ATTEMPT'],cert,lambda p:apk_identity(p,sdk))
    with open(os.environ['GITHUB_OUTPUT'],'a',encoding='utf-8') as stream:
        for k,v in seal.items():stream.write(k+'='+v+'\n')
    print('BASELINE_TRANSFER_VERIFIED '+json.dumps(seal),flush=True)




def seed_legacy_ledger(find,click,shell,ready):
    """Normal historical UI, no fixture DB import. Only the two text entries and one Save mutate UI state."""
    def owned(kind,**attrs):return find(**dict(attrs,package=PACKAGE,enabled='true',**{'class':'android.widget.'+kind}))
    def button(label):click(owned('Button',text=label))
    def field(label,**attrs):return owned('EditText',**dict({'content-desc':label},**attrs))
    a=owned('Button',text='Upgrade_activity');key=a.get('content-desc','');need(re.fullmatch(r'activity-[1-9][0-9]*',key),'LEDGER_ACTIVITY_STABLE_ID');activity=int(key.split('-')[1]);click(a);ready()
    button('日历账本');ready();button('记一笔')
    day=field('账目日期').get('text','')
    try: canonical=__import__('datetime').date.fromisoformat(day).isoformat()
    except (ValueError,TypeError):canonical=None
    need(canonical is not None and day==canonical,'LEDGER_UI_DATE_INVALID')
    owned('RadioButton',**{'content-desc':'ledger-kind-EXPENSE','checked':'true'})
    for label,value in (('金额（元）','12.50'),('账目备注',LEDGER_UPGRADE_MEMO)):
        click(field(label)); field(label,focused='true'); shell('input','text',value)
        field(label,text=value,focused='true') # read this field, not text left in a different window
    field('账目日期',text=day);field('金额（元）',text='12.50');field('账目备注',text=LEDGER_UPGRADE_MEMO)
    button('保存账目');ready();owned('TextView',text='日历账本') # content page, not the editor Save or the launching Button
    return {'activity_id':activity,'expected_day':day}


def seed_legacy_field(find, click, shell, ready, activity_id):
    """Create the field, value, linked note and body solely through old UI."""
    def owned(kind, **attrs):
        return find(**dict(attrs, package=PACKAGE, enabled="true", **{"class": "android.widget." + kind}))
    def field(key, **attrs):
        return owned("EditText", **dict({"content-desc": key}, **attrs))
    def button(label):
        click(owned("Button", text=label))
    def tap_desc(desc):
        click(find(package=PACKAGE, enabled="true", **{"content-desc": desc}))
    tap_desc("activity-" + str(activity_id)); ready()
    tap_desc("activity-fields-" + str(activity_id)); ready(); tap_desc("field-new")
    click(field("field-name")); field("field-name", focused="true"); shell("input", "text", FIELD_UPGRADE_NAME)
    field("field-name", text=FIELD_UPGRADE_NAME, focused="true"); tap_desc("field-create"); ready()
    # The field ID is opaque and generated by the old UI; discover it, never derive it.
    field_node = find(package=PACKAGE, enabled="true", **{"content-desc-regex": r"^field-value-field-" + UUID_RE})
    raw = field_node.get("content-desc", "")
    need(re.fullmatch(r"field-value-field-" + UUID_RE, raw) is not None, "FIELD_UI_ID_NOT_DISCOVERED")
    field_id = raw[len("field-value-"):]
    tap_desc("field-edit-" + field_id); ready()
    click(field("field-value-input")); field("field-value-input", focused="true"); shell("input", "text", FIELD_UPGRADE_VALUE)
    field("field-value-input", text=FIELD_UPGRADE_VALUE, focused="true"); tap_desc("field-save"); ready()
    tap_desc("field-notes-" + field_id); ready(); tap_desc("field-note-new")
    click(field("field-note-title")); field("field-note-title", focused="true"); shell("input", "text", FIELD_UPGRADE_NOTE_TITLE)
    field("field-note-title", text=FIELD_UPGRADE_NOTE_TITLE, focused="true"); tap_desc("field-note-create"); ready()
    note_node = find(package=PACKAGE, enabled="true", **{"content-desc-regex": r"^field-note-" + UUID_RE + r"$"})
    note_raw = note_node.get("content-desc", "")
    need(re.fullmatch(r"field-note-" + UUID_RE, note_raw) is not None, "FIELD_UI_NOTE_ID_NOT_DISCOVERED")
    note_id = note_raw[len("field-note-"):]
    tap_desc("field-note-" + note_id); ready(); button("加入文字")
    click(field("文字内容")); field("文字内容", focused="true"); shell("input", "text", FIELD_UPGRADE_BODY)
    field("文字内容", text=FIELD_UPGRADE_BODY, focused="true"); button("保存"); ready()
    body_node = find(package=PACKAGE, enabled="true", **{"content-desc-regex": r"^note-text-" + UUID_RE + r"$"})
    body_raw = body_node.get("content-desc", "")
    need(re.fullmatch(r"note-text-" + UUID_RE, body_raw) is not None, "FIELD_UI_BLOCK_ID_NOT_DISCOVERED")
    block_id = body_raw[len("note-text-"):]
    button("返回活动"); ready(); tap_desc("field-notes-back"); ready(); tap_desc("field-back"); ready()
    owned("Button", **{"content-desc": "activity-fields-" + str(activity_id)})
    return dict(field_id=field_id, activity_id=activity_id, activity_title="Upgrade_activity",
                expected_category="Upgrade_category", field_name=FIELD_UPGRADE_NAME, field_type="TEXT",
                expected_value=FIELD_UPGRADE_VALUE, note_id=note_id, expected_note_title=FIELD_UPGRADE_NOTE_TITLE,
                block_id=block_id, expected_body=FIELD_UPGRADE_BODY)


def seed_legacy_ordinary_note(find,click,shell,ready,activity_id):
    def owned(kind,**attrs): return find(**dict(attrs,package=PACKAGE,enabled="true",**{"class":"android.widget."+kind}))
    def field(key,**attrs): return owned("EditText",**dict({"content-desc":key},**attrs))
    def button(label): click(owned("Button",text=label))
    def tap_desc(desc): click(find(package=PACKAGE,enabled="true",**{"content-desc":desc}))
    # CalendarScreen returns to its selected activity detail, not to the list.
    button("返回活动");ready()
    owned("Button", **{"content-desc": "activity-fields-" + str(activity_id)})
    button("笔记");ready()
    # The fixed old editor selects its first note. Never write the ordinary
    # fixture into an existing field note: require an empty selected identity.
    owned("TextView", text="", **{"content-desc": "note-selected-id"})
    button("加入文字")
    click(field("文字内容"));field("文字内容",focused="true");shell("input","text",ORDINARY_UPGRADE_BODY);field("文字内容",text=ORDINARY_UPGRADE_BODY,focused="true");button("保存");ready()
    note_id=find(package=PACKAGE,enabled="true",**{"content-desc":"note-selected-id"}).get("text","");need(re.fullmatch(UUID_RE,note_id),"ORDINARY_UI_NOTE_ID_NOT_DISCOVERED")
    text_node=find(package=PACKAGE,enabled="true",**{"content-desc-regex":r"^note-text-"+UUID_RE+r"$"});text_raw=text_node.get("content-desc","");text_id=text_raw[len("note-text-"):];need(re.fullmatch(UUID_RE,text_id) and text_node.get("text")==ORDINARY_UPGRADE_BODY,"ORDINARY_UI_TEXT_NOT_READ_BACK")
    button("加入图片");button("加入合成图");ready();image_node=find(package=PACKAGE,enabled="true",**{"content-desc-regex":r"^note-image-"+UUID_RE+r"$"});image_raw=image_node.get("content-desc","");image_id=image_raw[len("note-image-"):];need(re.fullmatch(UUID_RE,image_id),"ORDINARY_UI_IMAGE_BLOCK_ID_NOT_DISCOVERED")
    button("返回活动");ready()
    owned("Button", **{"content-desc": "activity-fields-" + str(activity_id)})
    button("返回分类");ready()
    return dict(activity_id=activity_id,note_id=note_id,expected_note_title="Upgrade_activity",text_block_id=text_id,image_block_id=image_id,expected_text=ORDINARY_UPGRADE_BODY)


def check_business_witnesses(value):
    ledger, linked, plain = (value[k] for k in ("ledger_witness", "field_witness", "ordinary_witness"))
    need(ledger["activity_id"] == linked["activity_id"] == plain["activity_id"], "LEDGER_FIELD_ORDINARY_ACTIVITY_MISMATCH")
    need(linked["note_id"] != plain["note_id"] and
         len({linked["block_id"], plain["text_block_id"], plain["image_block_id"]}) == 3,
         "UPGRADE_ORDINARY_FIELD_IDENTITIES_OVERLAP")
    need((linked["field_name"], linked["field_type"], linked["expected_value"], linked["expected_body"],
          linked["expected_note_title"], linked["activity_title"], linked["expected_category"]) ==
         (FIELD_UPGRADE_NAME, "TEXT", FIELD_UPGRADE_VALUE, FIELD_UPGRADE_BODY,
          FIELD_UPGRADE_NOTE_TITLE, "Upgrade_activity", "Upgrade_category") and
         (plain["expected_note_title"], plain["expected_text"]) == ("Upgrade_activity", ORDINARY_UPGRADE_BODY),
         "UPGRADE_NONEMPTY_FIXTURE_EXPECTATIONS_CHANGED")


def seed_legacy_business(find, click, shell, ready):
    ledger = seed_legacy_ledger(find, click, shell, ready)
    activity = ledger["activity_id"]
    plain = seed_legacy_ordinary_note(find, click, shell, ready, activity)
    linked = seed_legacy_field(find, click, shell, ready, activity)
    need(linked["note_id"] != plain["note_id"], "UPGRADE_ORDINARY_FIELD_IDENTITIES_OVERLAP")
    return ledger, plain, linked



def android():
    import time
    import xml.etree.ElementTree as ET
    import emulator_gate as gate
    from verify_adb_transfer import pull_exact
    from verify_process_control import stop_verified
    from verify_ui_observer import Observer
    need(os.environ.get("GITHUB_ACTIONS") == "true", "DISPOSABLE_RUNNER_ONLY")
    source, run, attempt = [os.environ[k] for k in
                            ("GITHUB_SHA", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT")]
    out = Path("upgrade-evidence"); out.mkdir(exist_ok=True)
    need(not (out / "result.json").exists(), "OLD_UPGRADE_RESULT_PRESENT")
    result = dict(status="FAIL", scope=SCOPE, commit=source, run_id=run,
                  run_attempt=attempt, api=gate.API, old_source=OLD_SOURCE,
                  labels=[], installed={}, snapshots={}, commands=[], stops=[],
                  release_ready=False, durable_upgrade_ready=False,
                  current_phone_certificate_compatible=False)
    completed = []

    def save():
        (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")

    def execute(adb):
        meta, candidate_path = read_candidate(Path("upgrade-candidate"), source, run)
        cert = meta["certificate_sha256"]
        seal = producer_seal(); baseline, old = read_baseline(Path("upgrade-input"), source, run, attempt, cert, seal)
        result["baseline_input"] = seal
        # Constant filename makes the asserted overwrite command independent of build naming.
        candidate = out / "candidate.apk"
        candidate.write_bytes(candidate_path.read_bytes())
        result["old_apk"] = apk_identity(old, gate.SDK)
        need(result["old_apk"] == baseline, "BASELINE_DEVICE_SIGNATURE_OR_BYTES")
        result["new_apk"] = apk_identity(candidate, gate.SDK)
        for key in ("old_apk", "new_apk"):
            check_apk_identity(result[key], cert)
        need(result["old_apk"]["sha256"] != result["new_apk"]["sha256"],
             "NOT_A_DISTINCT_UPGRADE")
        need(meta["sha256"] == result["new_apk"]["sha256"] and
             meta["certificate_sha256"] == cert, "CANDIDATE_SIGNATURE_OR_BYTES")
        prefix = [str(adb), "-s", gate.SERIAL]
        def command(args, timeout=40, binary=False):
            need("uninstall" not in args and "clear" not in args and "-d" not in args,
                 "DESTRUCTIVE_OR_DOWNGRADE_COMMAND_FORBIDDEN")
            trace = dict(args=list(map(str, args)), timeout=timeout, attempts=1)
            result["commands"].append(trace); save()
            try:
                p = subprocess.run(prefix + list(map(str, args)), capture_output=True,
                                   stdin=subprocess.DEVNULL, timeout=timeout)
            except subprocess.TimeoutExpired as exc:
                trace.update(error="TIMEOUT", stdout_bytes=len(exc.stdout or b""),
                             stderr_bytes=len(exc.stderr or b""))
                save()
                raise
            trace.update(returncode=p.returncode, stdout_bytes=len(p.stdout),
                         stderr_bytes=len(p.stderr), stdout_sha256=digest(p.stdout),
                         stderr_sha256=digest(p.stderr))
            if p.returncode:
                trace.update(stdout_tail=p.stdout[-8000:].decode(errors="replace"),
                             stderr_tail=p.stderr[-8000:].decode(errors="replace"),
                             truncated=len(p.stdout) > 8000 or len(p.stderr) > 8000)
            save()
            p.check_returncode()
            return p.stdout if binary else p.stdout.decode()
        def shell(*args):
            return command(["shell", "-n", "-T", *args])
        def stop():
            stop_verified(adb, gate.SERIAL, PACKAGE, emit=result["stops"].append)
        def installed(key, path):
            lines = shell("pm", "path", PACKAGE).splitlines()
            need(len(lines) == 1 and lines[0].startswith("package:/data/app/"), "ONE_INSTALLED_APK")
            trace = {}
            result.setdefault("transfers", []).append(trace)
            raw = pull_exact(adb, gate.SERIAL, lines[0][8:], path.read_bytes(), trace)
            need(raw == path.read_bytes(), "INSTALLED_BYTES")
            result["installed"][key] = digest(raw)
        def snapshot(phase):
            folder = out / phase; folder.mkdir()
            names = shell("run-as", PACKAGE, "ls", "databases").splitlines()
            need("pocket-v12.db" in names, "MAIN_DATABASE_ABSENT")
            for name in ("pocket-v12.db", "pocket-v12.db-wal"):
                if name in names:
                    raw = command(["exec-out", "run-as", PACKAGE, "cat", "databases/" + name], binary=True)
                    need(0 < len(raw) <= 8 * 1024 * 1024, "DATABASE_READ_BUDGET")
                    (folder / name).write_bytes(raw)
            database = database_snapshot(folder / "pocket-v12.db")
            media = {}
            names = shell("run-as", PACKAGE, "ls", "files/media").splitlines()
            need(names and len(names) == len(set(names)), "MEDIA_EMPTY_OR_DUPLICATE")
            total = 0
            for name in names:
                need(re.fullmatch(r"[0-9a-f]{64}", name), "UNSAFE_MEDIA_NAME")
                raw = command(["exec-out", "run-as", PACKAGE, "cat", "files/media/" + name], binary=True)
                total += len(raw)
                need(0 < len(raw) <= 8 * 1024 * 1024 and total <= 64 * 1024 * 1024,
                     "MEDIA_READ_BUDGET")
                need(digest(raw) == name, "MEDIA_CONTENT_ID_MISMATCH")
                media[name] = dict(bytes=len(raw), base64=base64.b64encode(raw).decode())
            registry = database["tables"]["media"]
            columns = registry["columns"]
            actual = {row[columns.index("id")][1]: int(row[columns.index("bytes")][1])
                      for row in registry["rows"]}
            need(actual == {k: v["bytes"] for k, v in media.items()}, "MEDIA_REGISTRY_MISMATCH")
            uid = shell("run-as", PACKAGE, "id", "-u").strip()
            need(re.fullmatch(r"[1-9][0-9]+", uid), "PACKAGE_UID_INVALID")
            return dict(database=database, media=media, uid=uid)
        def passed(label):
            need(label == LABELS[len(result["labels"])], "UPGRADE_STAGE_ORDER")
            result["labels"].append(label); save()
        need(shell("getprop", "ro.kernel.qemu").strip() == "1", "NOT_EMULATOR")
        # Fresh disposable AVD only. Never remove any existing installation.
        need(shell("pm", "list", "packages", PACKAGE).strip() == "", "PREEXISTING_INSTALL_REFUSED")
        command(["install", "-t", str(old)], timeout=120)
        installed("old_apk", old); passed("old_installed_exact")
        observer = Observer(adb, gate.SERIAL, gate.SDK, out / "observer", result.setdefault("observer", {}))
        def nodes():
            return list(ET.fromstring(observer.dump()).iter("node"))
        def foreground_now(current, phase):
            try:
                focus = "\n".join(line for line in shell("dumpsys", "window").splitlines()
                                  if "mCurrentFocus" in line or "mFocusedApp" in line)[:2000]
            except Exception as exc:
                focus = "FOCUS_READ_FAILED " + type(exc).__name__
            return record_foreground(result, phase, [n.get("package") for n in current], focus)
        def hide_ime(phase, shown, plan):
            shell("input", "keyevent", "4")
            hidden_after = False
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                hidden_after = ime_shown(shell("dumpsys", "input_method")) is False
                if hidden_after:
                    break
                time.sleep(.25)
            ime_guard_record(result, phase, shown, plan, hidden_after)
            need(hidden_after, "IME_HIDE_FAILED")
        def find(**attrs):
            return find_control(attrs, nodes, shell, hide_ime, foreground_now,
                                lambda *record: scroll_record(result, *record), time.monotonic, time.sleep)
        def click(node):
            need(node.get("package") == PACKAGE and node.get("enabled") == "true", "UNSAFE_UI_TARGET")
            if node.get("class") == "android.widget.Button":
                # The active-window dump never lists the keyboard, so a Save button can sit under it.
                shown = ime_shown(shell("dumpsys", "input_method"))
                plan = ime_guard_plan(node.get("class"), shown)
                if plan == "hide_then_tap":
                    hide_ime("before_button_tap", shown, plan)
                    same = {k: node.get(k) for k in ("class", "text", "content-desc", "resource-id", "package")}
                    node = find(**{k: v for k, v in same.items() if v})
                else:
                    ime_guard_record(result, "before_button_tap", shown, plan, None)
            match = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", node.get("bounds", ""))
            need(match is not None, "UI_TARGET_BOUNDS")
            a, b, c, d = map(int, match.groups())
            need(c > a and d > b, "UI_TARGET_EMPTY")
            shell("input", "tap", str((a + c) // 2), str((b + d) // 2))
        def tap(text):
            click(find(text=text))
        def touch(desc):
            click(find(**{"content-desc": desc}))
        def ready():
            find(**{"content-desc": "v12-status", "text": "已保存到本机"})
        def start():
            shell("am", "start", "-W", "-n", PACKAGE + "/com.supercubegame.pockettodo.MainActivity")
            try:
                foreground_now(nodes(), "after_start")
            except Exception as exc:
                result.setdefault("foreground_errors", []).append(type(exc).__name__)
            ready()
        try:
            observer.start(); start()
            touch("新待办输入"); shell("input", "text", "Upgrade_keep_todo"); tap("添加"); ready()
            tap("活动"); ready(); tap("新建分类"); touch("分类名称")
            shell("input", "text", "Upgrade_category"); tap("保存"); ready()
            controls = [n for n in nodes() if n.get("content-desc", "").startswith("category-add-")]
            need(len(controls) == 1 and controls[0].get("package") == PACKAGE and
                 controls[0].get("class") == "android.widget.Button" and controls[0].get("enabled") == "true",
                 "ONE_SYNTHETIC_CATEGORY")
            click(controls[0]); touch("活动名称"); shell("input", "text", "Upgrade_activity")
            tap("保存"); ready()
            ledger_ui, ordinary_ui, field_ui = seed_legacy_business(find,click,shell,ready)
            stop()
            before = snapshot("before")
            tables = before["database"]["tables"]
            result['ledger_witness']=ledger_upgrade_readback(before,ledger_ui)
            result['field_witness']=field_upgrade_readback(before,field_ui)
            result['ordinary_witness']=ordinary_note_readback(before,ordinary_ui)
            check_business_witnesses(result)
            need(len(tables["todos"]["rows"]) == 1 and len(tables["notes"]["rows"]) == 2 and
                 len(tables["blocks"]["rows"]) == 3 and len(before["media"]) == 1,
                 "SYNTHETIC_FIXTURE_POPULATION")
            need(any(["text", "Upgrade_keep_text"] in row for row in tables["blocks"]["rows"]) and
                 any(["text", "Upgrade_keep_todo"] in row for row in tables["todos"]["rows"]),
                 "SYNTHETIC_FIXTURE_CONTENT")
            result["snapshots"]["before"] = before
            passed("ui_nonempty_fixture"); passed("before_independent_snapshot")
            # Installed observer is closed before replacement and restarted afterwards.
            observer.close()
            result["install_command"] = ["install", "-r", "-t", "candidate.apk"]
            command(["install", "-r", "-t", str(candidate)], timeout=120)
            passed("replace_without_uninstall")
            installed("new_apk", candidate); passed("new_installed_exact")
            result["snapshots"]["immediate"] = snapshot("immediate")
            state_equal(before, result["snapshots"]["immediate"]); passed("immediate_state_exact")
            observer = Observer(adb, gate.SERIAL, gate.SDK, out / "new-observer",
                                result.setdefault("new_observer", {}))
            observer.start(); start()
            find(text="Upgrade_keep_todo"); passed("new_ui_opens")
            stop(); result["snapshots"]["restart"] = snapshot("restart")
            state_equal(before, result["snapshots"]["restart"]); passed("restart_state_exact")
            observer.close()
            result["status"] = "PASS"
            check_receipt(result, source, run, attempt, gate.API, meta)
            baseline_pair(result, baseline, meta, seal)
            completed.append("verified")
        finally:
            observer.close(primary_failed=result["status"] != "PASS")
            save()

    def finish(adb):
        need(completed == ["verified"], "UPGRADE_CALLBACK_NOT_COMPLETED")
    gate.verify_database = execute
    gate.verify_native_ui = finish
    try:
        gate.main()
        need(completed == ["verified"], "UPGRADE_NOT_EXECUTED")
    except BaseException as exc:
        result.update(status="FAIL", error=repr(exc))
        raise
    finally:
        save()
        # Never include APK, key material, credentials or entire workspace in evidence uploads.
        (out / "candidate.apk").unlink(missing_ok=True)
        print("UPGRADE_RESULT status=" + result["status"] + " stages=" + str(len(result["labels"])))


def report():
    import urllib.request
    from verify_evidence import publish
    source, run, attempt = [os.environ[k] for k in
                            ("GITHUB_SHA", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT")]
    root = Path("collected")
    value = dict(status="FAIL", scope=SCOPE, commit=source, run_id=run, run_attempt=attempt,
                 devices={}, release_ready=False, durable_upgrade_ready=False,
                 current_phone_certificate_compatible=False)
    failure = None
    try:
        errors = collect_upgrade_devices(root, value, source, run, attempt)
        value["baseline_build"]=baseline_build_observation(root,source,run,attempt)
        meta, _ = read_candidate(root / "internal-preview-candidate", source, run)
        seal=producer_seal()
        old,_ = read_baseline(root/("upgrade-baseline-"+run+"-"+attempt),source,run,attempt,meta["certificate_sha256"],seal)
        value["baseline_input"]=seal
        need(value["baseline_build"]["status"]=="BUILT","BASELINE_BUILD_NOT_CONFIRMED")
        needs = json.loads(os.environ["NEEDS_JSON"])
        validation = {}
        for api in (26, 34):
            if str(api) in errors:
                continue
            try:
                check_receipt(value["devices"][str(api)], source, run, attempt, api, meta)
                baseline_pair(value["devices"][str(api)],old,meta,seal)
            except (AssertionError, OSError, ValueError, KeyError, TypeError) as exc:
                validation[str(api)] = repr(exc)
        value["device_validation_errors"] = validation
        need(needs["upgrade_baseline"]["result"] == "success", "BASELINE_PRODUCER_NOT_SUCCESS")
        need(needs["upgrade"]["result"] == "success", "UPGRADE_MATRIX_JOB_NOT_SUCCESS")
        need(not errors and not validation and set(value["devices"]) == {"26", "34"},
             "UPGRADE_DEVICE_RECEIPTS_NOT_ACCEPTED")
        value["status"] = "PASS"
    except (AssertionError, OSError, ValueError, KeyError, TypeError) as exc:
        value["error"] = repr(exc); failure = exc
    def api(path, method="GET", body=None):
        request = urllib.request.Request("https://api.github.com/repos/" + os.environ["GITHUB_REPOSITORY"] + "/" + path,
                    method=method, data=None if body is None else json.dumps(body).encode(),
                    headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"],
                             "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    raw = (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()
    Path("upgrade-report.json").write_bytes(raw)
    asset = publish(api, "reports/upgrade-" + source + "-" + run + "-" + attempt + ".json", raw)
    print("UPGRADE_EVIDENCE " + json.dumps(asset), flush=True)
    need(failure is None and value["status"] == "PASS", "UPGRADE_NOT_ACCEPTED: see published evidence")


SIGNING_PATH_SCRIPT = """set -euo pipefail
case "$TEST_API" in 26|34) ;; *) exit 1 ;; esac
python3 - <<'PY'
import os
from pathlib import Path
root = Path(os.environ["RUNNER_TEMP"])
assert root.is_absolute() and root.is_dir(), "valid runner temp required"
assert not any(c in str(root) for c in ("\\n", "\\r", "\\0")), "unsafe runner temp"
folder = root / ("pocket-signing-" + os.environ["TEST_API"])
with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as stream:
    stream.write("POCKET_SIGNING_DIR=" + str(folder) + "\\n")
PY
"""


def signing_path_wiring(lines, prefix=()):
    """Validate this canonical job's env scope and executable first step."""
    step_start = lines.index("    steps:")
    job_env = lines[:step_start]
    need(not any("runner." in v or "POCKET_SIGNING_DIR:" in v for v in job_env),
         "RUNNER_CONTEXT_FORBIDDEN_IN_JOB_ENV")
    steps = []
    for line in lines[step_start + 1:]:
        if line.startswith("      - "):
            steps.append([])
        need(bool(steps), "UNEXPECTED_STEP_LAYOUT")
        steps[-1].append(line)
    expected = ["      - name: Initialize fixed signing directory",
                "        run: |"] + ["          " + v for v in SIGNING_PATH_SCRIPT.splitlines()]
    need(steps[:len(prefix)] == list(prefix), "SIGNING_PATH_REQUIRED_PREFIX")
    need(steps[len(prefix)] == expected, "SIGNING_PATH_INITIALIZATION_ORDER")
    need(sum("Initialize fixed signing directory" in v for v in lines) == 1,
         "SIGNING_PATH_INITIALIZER_DUPLICATED")
    need(not any(line.startswith("          POCKET_SIGNING_DIR:")
                 for step in steps[len(prefix)+1:] for line in step),
         "SIGNING_PATH_LATER_OVERRIDE")


def signing_path_selftest():
    """Execute the real initialization shell; never import or invoke Android."""
    import tempfile
    lines = ["    env:", "      TEST_API: ${{ matrix.api }}",
             "      POCKET_STABLE_SIGNING: '1'", "    steps:",
             "      - name: Initialize fixed signing directory", "        run: |"]
    lines += ["          " + v for v in SIGNING_PATH_SCRIPT.splitlines()]
    lines += ["      - name: Later step", "        run: echo no-secrets"]
    signing_path_wiring(lines)
    signing_path_wiring(lines + ["      - name: Read configured path", "        run: |",
                                 "          print(os.environ['POCKET_SIGNING_DIR'])"])
    invalid = []
    # Reproduce the actual rejected job-level expression, with a valid initializer witness.
    bad = lines[:]; bad.insert(3, "      POCKET_SIGNING_DIR: ${{ runner.temp }}/pocket-signing-${{ matrix.api }}")
    invalid.append(bad)
    invalid.append([v for v in lines if v != "      - name: Initialize fixed signing directory"])
    invalid.append([v.replace('stream.write(', '#stream.write(') for v in lines])
    invalid.append(lines + ["      - name: Wrong override", "        env:",
                            "          POCKET_SIGNING_DIR: /tmp/wrong", "        run: echo wrong"])
    for bad in invalid:
        try:
            signing_path_wiring(bad)
        except (AssertionError, ValueError):
            pass
        else:
            raise AssertionError("SIGNING_PATH_NEGATIVE_SURVIVED")
    with tempfile.TemporaryDirectory(prefix="signing-path-host-") as tmp:
        root = Path(tmp) / "runner with spaces"; root.mkdir()
        target = Path(tmp) / "github-env"
        def execute(script, api, temp=str(root)):
            target.write_text("EXISTING=retained\n")
            env = dict(os.environ, TEST_API=api, RUNNER_TEMP=temp, GITHUB_ENV=str(target))
            result = subprocess.run(["bash", "-euo", "pipefail", "-c", script],
                                    env=env, capture_output=True, timeout=10)
            return result, target.read_text()
        for api in ("26", "34"):
            result, output = execute(SIGNING_PATH_SCRIPT, api)
            need(result.returncode == 0 and output ==
                 "EXISTING=retained\nPOCKET_SIGNING_DIR=" + str(root / ("pocket-signing-" + api)) + "\n",
                 "SIGNING_PATH_RUNTIME_BINDING")
            need(not (root / ("pocket-signing-" + api)).exists(),
                 "INITIALIZER_MUST_NOT_CREATE_SECRET_DIRECTORY")
        for api, temp in (("25", str(root)), ("", str(root)), ("34\nINJECTED=1", str(root)),
                          ("26", "relative"), ("26", str(root / "missing"))):
            result, output = execute(SIGNING_PATH_SCRIPT, api, temp)
            need(result.returncode != 0 and output == "EXISTING=retained\n",
                 "INVALID_PATH_INPUT_NOT_REJECTED")
        # Compiled shell/Python mutation, valid API witness retained; the path observer rejects it.
        old = '("pocket-signing-" + os.environ["TEST_API"])'
        need(SIGNING_PATH_SCRIPT.count(old) == 1, "PATH_MUTATION_ANCHOR")
        changed = SIGNING_PATH_SCRIPT.replace(old, '"pocket-signing-26"')
        result, output = execute(changed, "26")
        need(result.returncode == 0 and output.endswith("/pocket-signing-26\n"), "PATH_MUTANT_WITNESS")
        result, output = execute(changed, "34")
        need(result.returncode == 0 and not output.endswith("/pocket-signing-34\n"),
             "PATH_MUTANT_SURVIVED")
    print("SIGNING_PATH_HOST runtime_positive=2 invalid_inputs=5 wiring_negative=4 witnessed_mutant=1 PASS; NOT_ANDROID")



def baseline_build_observation(root, source, run, attempt):
    name='upgrade-baseline-log-'+run+'-'+attempt
    try:
        f=root/name/'old-build.log';need(f.is_file() and not f.is_symlink(),'BASELINE_BUILD_LOG_MISSING')
        with f.open('rb') as stream:
            size=f.stat().st_size;stream.seek(max(0,size-65536));tail=stream.read(65536).decode('utf-8',errors='replace')
        line=tail.rstrip('\n').split('\n')[-1];need(line.startswith('BUILD_ATTEMPTS '),'BASELINE_BUILD_LOG_INCOMPLETE')
        j=json.loads(line[len('BUILD_ATTEMPTS '):]);rows=j['attempts']
        need((j['commit'],j['run_id'],j['run_attempt'],j['role'],j['api'],j['scope'])==
             (source,run,attempt,'PINNED_OLD_SINGLETON',None,'BUILD_CONFIGURATION_RETRY_NOT_DEVICE_RETRY'),'BASELINE_BUILD_LOG_BINDING')
        need(isinstance(rows,list) and 1<=len(rows)<=3 and all(isinstance(q,dict) and
             type(q.get('attempt')) is int and q['attempt']==i and type(q.get('returncode')) is int and
             type(q.get('dependency_429_only')) is bool and type(q.get('retry_wait_seconds')) is int and
             (q['returncode']!=0 and q['dependency_429_only'] is True and q['retry_wait_seconds']>0 if i<len(rows) else q['retry_wait_seconds']==0)
             for i,q in enumerate(rows,1)),'BASELINE_BUILD_ATTEMPT_SHAPE')
        return dict(status='BUILT' if rows[-1]['returncode']==0 else 'BUILD_FAILED', role='OLD_APK_NOT_DEVICE',attempts=[{k:q[k] for k in ('attempt','returncode','dependency_429_only','retry_wait_seconds')} for q in rows])
    except (OSError,KeyError,ValueError,AssertionError,TypeError):
        return dict(status='NOT_OBSERVED',role='OLD_APK_NOT_DEVICE')


def baseline_transfer_selftest():
    """Exercise the real handoff on files. Signed-package identity checker is a double here; real CI re-verifies bytes using aapt/apksigner."""
    import tempfile
    from unittest.mock import patch
    S='4'*40;run='53';attempt='2';cert='a'*64;old=b'known old payload\x00\xff';changed=old[::-1];tests=[]
    def identity(p):return dict(package=PACKAGE,version_code=3,version_name='1.2',min_sdk=26,certificate=cert,sha256=digest(p.read_bytes()),bytes=p.stat().st_size)
    def reject(label,fn):
        try:fn()
        except (AssertionError, OSError, ValueError, KeyError, TypeError):tests.append(label);return
        raise AssertionError('BASELINE_BAD_INPUT_ACCEPTED '+label)
    with tempfile.TemporaryDirectory(prefix='upgrade-handoff-') as td:
        root=Path(td);p=root/'old.apk';p.write_bytes(old);folder=root/'made';seal=package_baseline(p,folder,S,run,attempt,cert,identity)
        published=folder/BASELINE_NAME;meta=folder/BASELINE_META;orig=meta.read_bytes();original=json.loads(orig)
        def read(s=S,r=run,a=attempt,c=cert,sh=None):return read_baseline(folder,s,r,a,c,sh if sh is not None else seal)
        got,path=read();need(path.read_bytes()==old and got==identity(p) and seal==dict(apk_sha256=digest(old),manifest_sha256=digest(orig)),'SHARED_POSITIVE')
        for label,kw in [('source',{'s':'5'*40}),('run',{'r':'54'}),('attempt',{'a':'1'}),('short-sha',{'s':'4'}),('attempt-as-int',{'a':2}),('cert',{'c':'b'*64}),('missing-pin',{'sh':{}}),('wrong-independent-output',{'sh':dict(seal,apk_sha256=digest(changed))})]:
            reject(label,lambda kw=kw:read(**kw))
        def setmeta(obj):raw=(json.dumps(obj,sort_keys=True,separators=(',',':'))+'\n').encode();meta.write_bytes(raw);return dict(seal,manifest_sha256=digest(raw))
        for k,v in [('old_source','0'*40),('scope','historical artifact'),('filename','../candidate.apk'),('wrong',1),('run_attempt','3'),('commit','1'*40)]:
            sh=setmeta(dict(original,**{k:v}));reject('meta:'+k,lambda:read(sh=sh));meta.write_bytes(orig)
        for k,v in [('package','other.pkg'),('certificate','b'*64),('version_code',4),('min_sdk',34),('sha256',digest(changed)),('bytes',len(old)-1),('signing_password','fixture-only')]:
            sh=setmeta(dict(original,apk=dict(original['apk'],**{k:v})));reject('identity:'+k,lambda:read(sh=sh));meta.write_bytes(orig)
        meta.write_bytes(orig+b' ');reject('tampered-manifest',lambda:read());meta.write_bytes(orig);dup=b'{"filename":"legacy.apk",'+orig[1:];meta.write_bytes(dup);reject('duplicate-key',lambda:read(sh=dict(seal,manifest_sha256=digest(dup))));meta.write_bytes(orig)
        for label,raw in [('corrupt-same-size',changed),('empty',b''),('trailing',old+b'x')]:published.write_bytes(raw);reject(label,read)
        published.unlink();reject('missing-file',read);published.symlink_to(p);reject('symlink',read);published.unlink();published.write_bytes(old)
        other=folder/'extra.txt';other.write_text('fixture');reject('extra-file',read);other.unlink();reject('no-overwrite',lambda:package_baseline(p,folder,S,run,attempt,cert,identity))
        foreign=root/'source-link';foreign.symlink_to(p);reject('source-link',lambda:package_baseline(foreign,root/'bad1',S,run,attempt,cert,identity));reject('source-signature',lambda:package_baseline(p,root/'bad2',S,run,attempt,cert,lambda p:dict(identity(p),certificate='b'*64)));reject('source-digest',lambda:package_baseline(p,root/'bad3',S,run,attempt,cert,lambda p:dict(identity(p),sha256='0'*64)))
        def switch(path):return identity(path) if path==p else dict(identity(path),version_code=4)
        reject('staged-file-verifier',lambda:package_baseline(p,root/'bad4',S,run,attempt,cert,switch))
        with patch.dict(os.environ,GITHUB_RUN_ATTEMPT=attempt):
            newdir=root/'new';newdir.mkdir();n='PocketTodo-v1.2-preview-'+S[:12]+'.apk';(newdir/n).write_bytes(changed);v=dict(commit=S,run_id=run,run_attempt=attempt,apk=n,bytes=len(changed),sha256=digest(changed),certificate_sha256=cert,release_ready=False,durable_upgrade_ready=False);vf=newdir/'preview.json';vf.write_text(json.dumps(v));need(read_candidate(newdir,S,run)[1].read_bytes()==changed,'NEW_POSITIVE');vf.write_text(json.dumps(dict(v,run_attempt='1')));reject('new-stale-attempt',lambda:read_candidate(newdir,S,run));vf.write_text(json.dumps(dict(v,apk='PocketTodo-v1.2-preview-000000000000.apk')));reject('new-wrong-source-name',lambda:read_candidate(newdir,S,run))
        need(read()[0]==got,'BASELINE_VALID_AFTER_NEGATIVES')
    print('BASELINE_TRANSFER_HOST two exact files, signed-identity boundary doubled;',len(tests),'rejected handoffs; NOT_ANDROID',flush=True)


def shared_baseline_wiring(jobs):
    p=jobs['upgrade_baseline'];u=jobs['upgrade'];r=jobs['report'];artifact='upgrade-baseline-${{ github.run_id }}-${{ github.run_attempt }}'
    def steps(lines):
        vals=[]
        for line in lines[lines.index('    steps:')+1:]:
            if line.startswith('      - '): vals.append([])
            vals[-1].append(line)
        return ['\n'.join(v) for v in vals]
    def only(data,token):
        matches=[s for s in data if token in s.splitlines()];need(len(matches)==1,'BASELINE_STEP_MISSING_OR_DUPLICATE');return matches[0]
    ps=steps(p);us=steps(u);rs=steps(r)
    need('    needs: [core, database]' in p and "    if: github.event_name != 'pull_request'" in p and
         not any('matrix' in x or 'strategy:' in x for x in p) and not any(x.startswith('    permissions:') for x in p+u), 'BASELINE_NOT_SINGLETON_OR_PERMISSIONS')
    need(not any(any(m in x for m in ('secrets.', 'POCKET_SIGNING', 'prepare-signing','cleanup-signing','build-old','freeze-old','upgrade-old','verified_build','upgrade_build_setup','gradle')) for x in u ),'CONSUMER_MAY_NOT_BUILD_OR_HOLD_KEY')
    pin='actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683';ul='actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02';dl='actions/download-artifact@d3f86a106a0bac45b974a628896c90dbdf5c8093'
    need(only(ps,'          path: upgrade-old').splitlines()==['      - uses: '+pin,'        with:','          ref: '+OLD_SOURCE,'          path: upgrade-old','          persist-credentials: false'],'OLD_CHECKOUT_NOT_PINNED')
    pack=only(ps,'        run: python3 tools/verify_upgrade.py freeze-old');upl=only(ps,'          name: '+artifact);old=only(ps,'        run: python3 tools/verify_upgrade.py build-old')
    need(pack.splitlines()==['      - name: Freeze only verified old APK and manifest','        id: freeze','        run: python3 tools/verify_upgrade.py freeze-old'] and
         not any('if:' in t or 'continue-on-error:' in t for t in old.splitlines()) and ps.index(old)<ps.index(pack)<ps.index(upl),'BASELINE_FREEZE_ORDER')
    need(upl.splitlines()==['      - uses: '+ul,'        with:','          name: '+artifact,'          path: |','            baseline-transfer/legacy.apk','            baseline-transfer/baseline.json','          if-no-files-found: error','          retention-days: 1'],'BASELINE_UPLOAD_SCOPE')
    get=only(us,'          name: '+artifact);device=only(us,'        run: python3 tools/verify_upgrade.py android');new=only(us,'          name: internal-preview-candidate');need(get.splitlines()==['      - uses: '+dl,'        with:','          name: '+artifact,'          path: upgrade-input'] and new.splitlines()==['      - uses: '+dl,'        with:','          name: internal-preview-candidate','          path: upgrade-candidate'] and
        us.index(device)>max(us.index(get),us.index(new)) and not any('if:' in t or 'continue-on-error:' in t for t in device.splitlines()),'BASELINE_CONSUMER_ORDER')
    # The module cache is only a compilation input. Source pinning, signing, both installs and report gates remain independent.
    db=steps(jobs['database']);pin='0400d5f644dc74513175e3cd8d07132dd4860809'
    path='          path: ${{ runner.temp }}/pocket-old-modules-v1';key='          key: pocket-old-deps-v1-${{ github.repository_id }}-${{ github.sha }}-${{ github.run_id }}-${{ github.run_attempt }}'
    start=only(db,'        run: python3 tools/verify_baseline_modules.py start');pack_seed=only(db,'        run: python3 tools/verify_baseline_modules.py pack');save=only(db,'      - uses: actions/cache/save@'+pin);write_receipt=only(db,'          name: database-api-${{ matrix.api }}');built=only(db,'        id: current_db_build')
    need(all(x.splitlines()[1:]==['        if: matrix.api == 26','        run: python3 tools/verify_baseline_modules.py '+mode] for x,mode in [(start,'start'),(pack_seed,'pack')]) and save.splitlines()==['      - uses: actions/cache/save@'+pin,'        if: matrix.api == 26','        with:',path,key] and '            baseline-module-seed.json' in write_receipt.splitlines() and db.index(start)<db.index(built)<db.index(pack_seed)<db.index(save)<db.index(write_receipt),'UNSCOPED_PUBLIC_MODULE_SOURCE')
    get_seal=only(ps,'          path: baseline-source-proof');read=only(ps,'      - uses: actions/cache/restore@'+pin);use=only(ps,'        run: python3 tools/verify_baseline_modules.py use');key_step=only(ps,'        run: python3 tools/verify_upgrade.py prepare-signing')
    need(get_seal.splitlines()==['      - uses: '+dl,'        with:','          name: database-api-26','          path: baseline-source-proof'] and read.splitlines()==['      - uses: actions/cache/restore@'+pin,'        id: seed_restore','        with:',path,key,'          fail-on-cache-miss: true'] and use.splitlines()[1:]==['        env:','          SEED_HIT: ${{ steps.seed_restore.outputs.cache-hit }}','        run: python3 tools/verify_baseline_modules.py use'] and ps.index(get_seal)<ps.index(read)<ps.index(use)<ps.index(key_step)<ps.index(old),'UNSCOPED_PUBLIC_MODULE_HANDOFF')
    for key in ('apk_sha256','manifest_sha256'):
        need('      '+key+': ${{ steps.freeze.outputs.'+key+' }}' in p,'BASELINE_SOURCE_OUTPUT')
        line='EXPECTED_BASELINE_'+key.upper()+': ${{ needs.upgrade_baseline.outputs.'+key+' }}';need('      '+line in u and '          '+line in only(rs,'        run: python3 tools/verify_upgrade.py report').splitlines(),'BASELINE_OUTPUT_NOT_BOUND')
    need(sum(x.strip()=='run: python3 tools/verify_upgrade.py build-old' for v in jobs.values() for x in v)==1,'OLD_BUILD_NOT_UNIQUE')


def upgrade_only_contract(text):
    """The diagnostic switch may only skip device tests and publication, never weaken the full path.

    Every line that reads the switch is enumerated here; a new reader or a removed gate is a red.
    """
    jobs = {}
    current = None
    for line in text.split("jobs:\n", 1)[1].splitlines():
        if re.fullmatch(r"  [a-z_]+:", line):
            current = line.strip()[:-1]
            jobs[current] = []
        elif current is not None:
            jobs[current].append(line)
    head = text.split("jobs:\n", 1)[0].splitlines()
    need(head.count("      upgrade_only:") == 1 and "        type: boolean" in head and "        default: false" in head,
         "UPGRADE_ONLY_INPUT")
    readers = [(name, line) for name, lines in jobs.items() for line in lines if "inputs.upgrade_only" in line]
    gate = "github.event.inputs.upgrade_only != 'true'"
    expected = [
        ("export_probe", "    if: github.event_name != 'pull_request' && " + gate),
        ("export_feedback", "    if: always() && github.event_name != 'pull_request' && " + gate),
        ("database", "        if: " + gate),
        ("database", "        if: matrix.api == 34 && " + gate),
        ("database", "        if: matrix.api == 34 && github.event.inputs.upgrade_only == 'true'"),
        ("report", "    if: always() && github.event_name != 'pull_request' && " + gate),
    ]
    need(readers == expected, "UPGRADE_ONLY_READERS_NOT_EXACT")
    chunks = []
    for line in jobs["database"]:
        if line.startswith("      - "):
            chunks.append((line, []))
        if chunks:
            chunks[-1][1].append(line)
    def step(prefix):
        found = [v for k, v in chunks if k.startswith(prefix)]
        need(len(found) == 1, "UPGRADE_ONLY_STEP_MISSING_OR_DUPLICATE")
        return found[0]
    device = step("      - name: Database, semantic backups")
    need(device[1] == "        if: " + gate and "        run: |" in device, "UPGRADE_ONLY_DEVICE_STEP_NOT_GATED")
    full = step("      - name: Package tested API34 preview candidate")
    diag = step("      - name: Package UNTESTED API34 upgrade-only candidate")
    need(full[1] == "        if: matrix.api == 34 && " + gate and
         diag[1] == "        if: matrix.api == 34 && github.event.inputs.upgrade_only == 'true'", "UPGRADE_ONLY_PACKAGE_NOT_EXCLUSIVE")
    full_text, diag_text = "\n".join(full[2:]), "\n".join(diag[2:])
    for needle in ("native['status']=='PASS'", "device['checks']=={'seed':155,'reopen':25}",
                   "native['release_ready'] is False and device['release_ready'] is False",
                   "'exact_binary_device_api':34"):
        need(needle in full_text and needle not in diag_text, "UPGRADE_ONLY_FULL_ASSERTS_LOST")
    absent = "          assert not Path('native-ui/native-result.json').exists() and not Path('device-result.json').exists(),'upgrade-only must not carry database device results'"
    need(absent in diag, "UPGRADE_ONLY_RESULTS_NOT_REFUSED")
    for needle in ("'database_device_tested':False", "'upgrade_only_diagnostic':True", "'exact_binary_device_api':None",
                   "'release_ready':False,'durable_upgrade_ready':False}"):
        need(needle in diag_text, "UPGRADE_ONLY_NOT_MARKED_DIAGNOSTIC")
    # Everything else must be byte-identical to the tested path: derive the diagnostic body from the full body.
    lines_full = full_text.splitlines()
    derived = []
    for line in lines_full:
        if line.startswith(("          native=json.loads", "          device=json.loads", "          assert native['status']", "          assert device['status']", "          assert native['release_ready']")):
            continue
        derived.append(line)
    pos = derived.index("          apks=list(Path('build/outputs/apk/debug').glob('*.apk'))")
    derived.insert(pos, absent)
    derived = "\n".join(derived)
    derived = derived.replace("'exact_binary_device_api':34,", "'exact_binary_device_api':None,'database_device_tested':False,'upgrade_only_diagnostic':True,")
    derived = derived.replace("'口袋待办 v1.2 阶段开发预览", "'诊断专用：未经过数据库与原生界面设备测试，仅用于覆盖升级验证，不得安装给用户。\\n口袋待办 v1.2 阶段开发预览")
    need(derived == diag_text, "UPGRADE_ONLY_PACKAGE_DIVERGED")
    upload = [v for k, v in chunks if "uses: actions/upload-artifact" in k and "          name: internal-preview-candidate" in v]
    need(len(upload) == 1 and upload[0][1] == "        if: matrix.api == 34", "UPGRADE_ONLY_CANDIDATE_UPLOAD_GATED")
    for job in ("core", "upgrade_baseline", "upgrade"):
        need(not any("upgrade_only" in line for line in jobs[job]), "UPGRADE_ONLY_MAY_NOT_TOUCH_" + job.upper())


def workflow_contract(text):
    """Canonical job/step layout only; separate from the stages it guards."""
    jobs = {}
    current = None
    need(text.splitlines().count("jobs:") == 1, "ONE_JOBS_BLOCK_REQUIRED")
    for line in text.split("jobs:\n", 1)[1].splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if re.fullmatch(r"  [a-z_]+:", line):
            current = line.strip()[:-1]
            need(current not in jobs, "DUPLICATE_JOB")
            jobs[current] = []
        elif current is not None:
            jobs[current].append(line)
    need(set(jobs) == {"core", "database", "export_probe", "export_feedback", "upgrade_baseline", "upgrade", "report"},
         "UPGRADE_JOB_POPULATION")
    for job, budget in (("core", 5), ("database", 75), ("export_probe", 35),
                        ("export_feedback", 5), ("report", 5), ("upgrade", 35), ("upgrade_baseline", 35)):
        need([v for v in jobs[job] if v.startswith("    timeout-minutes:")] ==
             ["    timeout-minutes: " + str(budget)], "JOB_BUDGET_CHANGED")
    need("    needs: [core, database, upgrade_baseline]" in jobs["upgrade"] and
         "        api: [26, 34]" in jobs["upgrade"] and
         "    if: github.event_name != 'pull_request'" in jobs["upgrade"],
         "UPGRADE_MATRIX_OR_DEPENDENCY")
    need("    needs: [core, database, export_probe, export_feedback, upgrade_baseline, upgrade]" in jobs["report"],
         "REPORT_DOES_NOT_WAIT_FOR_UPGRADE")
    for job in ("database", "upgrade_baseline"):
        lines = jobs[job]
        prefix = (
            ["      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683"],
            ["      - name: Require isolated tracing before full regression device work",
             "        run: *isolated_trace_setup"],
        ) if job == "database" else ()
        signing_path_wiring(lines, prefix)
        need("      POCKET_STABLE_SIGNING: '1'" in lines, "STABLE_MODE_NOT_MANDATORY")
        prepare = [i for i, line in enumerate(lines)
                   if line.strip() == "run: python3 tools/verify_upgrade.py prepare-signing"]
        build = [i for i, line in enumerate(lines)
                 if line.strip() == ("run: *verified_build" if job == "database" else
                                     "run: python3 tools/verify_upgrade.py build-old")]
        need(len(prepare) == len(build) == 1 and prepare[0] < build[0], "SIGNING_PREPARE_BEFORE_BUILD")
        for name in SECRET_NAMES:
            need("          " + name + ": ${{ secrets." + name + " }}" in lines, "SIGNING_SECRET_WIRING")
        cleanup = [i for i, line in enumerate(lines)
                   if line.strip() == "run: python3 tools/verify_upgrade.py cleanup-signing"]
        need(len(cleanup) == 1 and lines[cleanup[0] - 1] == "        if: always()",
             "SIGNING_CLEANUP_NOT_ALWAYS")
    shared_baseline_wiring(jobs)
    upgrade_only_contract(text)
    need("        run: python3 tools/verify_upgrade.py android" in jobs["upgrade"],
         "ANDROID_UPGRADE_CALLER_MISSING")
    need("        run: python3 tools/verify_upgrade.py report" in jobs["report"],
         "UPGRADE_REPORT_CALLER_MISSING")
    report_lines = jobs["report"]
    gate = report_lines.index("        run: python3 tools/verify_upgrade.py report")
    publish = report_lines.index("        id: preview")
    need(gate < publish and "      - name: Require both current-source devices before preview delivery" in report_lines,
         "UPGRADE_MUST_BLOCK_PREVIEW_DELIVERY")
    need("          name: upgrade-api-${{ matrix.api }}" in jobs["upgrade"] and
         "          path: upgrade-evidence/" in jobs["upgrade"],
         "UPGRADE_ARTIFACT_OMITTED")
    need(not any(line.strip() in ("path: .", "path: ./", "path: ${{ runner.temp }}")
                 for lines in jobs.values() for line in lines), "UNSAFE_ARTIFACT_SCOPE")


def baseline_framing_selftest(text):
    """A dependency process need not finish its last line. Exercise the real guard, preserving raw stdout and explicit exit code."""
    import contextlib,io
    from unittest.mock import patch
    marker='        run: &verified_build |\n';need(text.count(marker)==1,'ONE_PRESERVED_BUILD_GUARD');lines=[]
    for line in text.split(marker,1)[1].splitlines():
        if line and not line.startswith('          '):break
        lines.append(line[10:] if line else '')
    code=compile(('\n'.join(lines)+'\n').split("python3 - <<'PY'\n",1)[1].rsplit('\nPY',1)[0],'<actual-producer-build-driver>','exec')
    source='c'*40;run='17';attempt='2'
    with tempfile.TemporaryDirectory(prefix='baseline-log-') as td:
        root=Path(td);folder=root/('upgrade-baseline-log-'+run+'-'+attempt);folder.mkdir();f=folder/'old-build.log'
        for rc,raw in ((0,b'build succeeded with no newline'),(7,b'compile error with no newline'),(0,b'normal output\n')):
            f.unlink(missing_ok=True);calls=[]
            def exe(args,**kw):
                need(args==['gradle','--offline','--no-build-cache','--no-daemon','--console=plain','assembleDebug'],'OLD_APP_ONLY_BUILD');calls.append(args)
                return subprocess.CompletedProcess(args,rc,raw)
            env=dict(POCKET_MODULE_SEAL='a'*64,GITHUB_SHA=source,GITHUB_RUN_ID=run,GITHUB_RUN_ATTEMPT=attempt,TEST_API='34',BUILD_LINT='false',BUILD_ROLE='PINNED_OLD_SINGLETON',BUILD_429_EXECUTE='true',BUILD_LOG=str(f))
            with patch.dict(os.environ,env),patch.object(subprocess,'run',exe),contextlib.redirect_stdout(io.StringIO()):
                try:exec(code,{})
                except SystemExit as e:need(e.code==rc,'BUILD_EXIT_NOT_PRESERVED')
                else:raise AssertionError('BUILD_EXIT_NOT_PROPAGATED')
            observed=baseline_build_observation(root,source,run,attempt)
            record=json.loads(f.read_bytes().split(b'BUILD_ATTEMPTS ')[-1]);need(record['module_seed_sha256']==env['POCKET_MODULE_SEAL'] and record['dependency_mode']=='SAME_RUN_OFFLINE_NO_BUILD_CACHE' and record['command']==calls[0],'OLD_SEED_NOT_RECORDED')
            need(len(calls)==1 and f.read_bytes().startswith(b'\nBUILD_ATTEMPT 1\n'+raw) and observed['status']==('BUILT' if rc==0 else 'BUILD_FAILED') and
                 observed['attempts']==[dict(attempt=1,returncode=rc,dependency_429_only=False,retry_wait_seconds=0)], 'UNTERMINATED_BUILD_OUTPUT_LOST_RECEIPT')
    print('BASELINE_BUILD_FRAMING 3 real guard path cases; child process simulated; NOT_ANDROID')


def workflow_selftest():
    signing_path_selftest()
    text = Path(".github/workflows/android.yml").read_text()
    workflow_contract(text)
    baseline_framing_selftest(text)
    start = text.index("  database:\n")
    end = text.index("  upgrade_baseline:\n", start)
    database = text[start:end]
    initializer = ("      - name: Initialize fixed signing directory\n        run: |\n" +
                   "".join("          " + line + "\n" for line in SIGNING_PATH_SCRIPT.splitlines()))
    trace = ("      - name: Require isolated tracing before full regression device work\n"
             "        run: *isolated_trace_setup\n")
    need(database.count(initializer) == database.count(trace) == 1, "ORDER_TEST_ANCHORS")
    wrong = database.replace(initializer, "").replace("    steps:\n", "    steps:\n" + initializer, 1)
    original_failure = text[:start] + wrong + text[end:]
    for changed in (original_failure, text.replace(trace, "", 1),
                    text.replace(trace, trace.replace("        run:", "        if: false\n        run:"), 1)):
        need(changed != text, "ORDER_MUTATION_NOT_APPLIED")
        try:
            workflow_contract(changed)
        except AssertionError:
            pass
        else:
            raise AssertionError("ORIGINAL_ORDER_OR_TRACE_OMISSION_SURVIVED")
    print("SIGNING_ORDER original_first_step_REJECTED missing_trace_REJECTED conditional_trace_REJECTED")
    variants = [
        ("  upgrade:", "  missing:"),
        ("    needs: [core, database, export_probe, export_feedback, upgrade_baseline, upgrade]",
         "    needs: [core, database, export_probe, export_feedback]"),
        ("        run: python3 tools/verify_upgrade.py android", "        run: echo omitted"),
        ("        run: python3 tools/verify_upgrade.py report", "        run: echo omitted"),
        ("      POCKET_STABLE_SIGNING: '1'", "      POCKET_STABLE_SIGNING: '0'"),
        ("          name: upgrade-api-${{ matrix.api }}", "          name: other-evidence"),
    ]
    variants.extend([
        ('    needs: [core, database]\n', '    needs: core\n'),
        ('    needs: [core, database, upgrade_baseline]', '    needs: [core, database]'),
        ('  upgrade_baseline:', '  other_producer:'),
        ('        id: freeze', '        if: false\n        id: freeze'),
        ('          name: upgrade-baseline-${{ github.run_id }}-${{ github.run_attempt }}', '          name: historical-apk'),
        ('            baseline-transfer/baseline.json', '            baseline-transfer/**'),
        ('          retention-days: 1\n', '          retention-days: 7\n'),
        ('          path: upgrade-input', '          path: upgrade-candidate'),
        ('          ref: '+OLD_SOURCE,'          ref: main'),
        ('      EXPECTED_BASELINE_MANIFEST_SHA256: ${{ needs.upgrade_baseline.outputs.manifest_sha256 }}','      EXPECTED_BASELINE_MANIFEST_SHA256: local'),
        ('      - name: Fixed device validation tools (no build, no key material)', '      - run: python3 tools/verify_upgrade.py build-old\n      - name: Fixed device validation tools (no build, no key material)'),
        ('      - name: Fixed device validation tools (no build, no key material)', '      - run: echo omitted\n        env:\n          UNEXPECTED: ${{ secrets.POCKET_PREVIEW_KEY_ALIAS }}\n      - name: Fixed device validation tools (no build, no key material)'),
        ('        run: python3 tools/verify_upgrade.py freeze-old','        run: echo skipped'),
        ('        run: python3 tools/verify_baseline_modules.py start','        run: true'),
        ('        run: python3 tools/verify_baseline_modules.py pack','        run: true'),
        ('${{ github.repository_id }}-${{ github.sha }}-${{ github.run_id }}-${{ github.run_attempt }}','unbound'),
        ('          fail-on-cache-miss: true','          fail-on-cache-miss: false'),
        ('          fail-on-cache-miss: true','          restore-keys: pocket-old-deps-v1'),
        ('          SEED_HIT: ${{ steps.seed_restore.outputs.cache-hit }}','          SEED_HIT: true'),
        ('          path: baseline-source-proof','          path: wrong-proof'),
        ('            baseline-module-seed.json','            unknown-proof.json'),
        ('        run: python3 tools/verify_baseline_modules.py use','        run: true'),
    ])
    variants.extend([
        ("      - name: Database, semantic backups and actual native UI interactions\n        if: github.event.inputs.upgrade_only != 'true'\n", "      - name: Database, semantic backups and actual native UI interactions\n"),
        ("        if: matrix.api == 34 && github.event.inputs.upgrade_only != 'true'\n", "        if: matrix.api == 34\n"),
        ("        if: matrix.api == 34 && github.event.inputs.upgrade_only == 'true'\n", "        if: matrix.api == 34 && github.event.inputs.upgrade_only != 'true'\n"),
        ("    if: always() && github.event_name != 'pull_request' && github.event.inputs.upgrade_only != 'true'\n    runs-on: ubuntu-24.04\n    timeout-minutes: 5\n    permissions:\n      contents: write\n      actions: read\n    steps:\n      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683\n      - uses: actions/download-artifact@d3f86a106a0bac45b974a628896c90dbdf5c8093\n        with:\n          path: collected", "    if: always() && github.event_name != 'pull_request'\n    runs-on: ubuntu-24.04\n    timeout-minutes: 5\n    permissions:\n      contents: write\n      actions: read\n    steps:\n      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683\n      - uses: actions/download-artifact@d3f86a106a0bac45b974a628896c90dbdf5c8093\n        with:\n          path: collected"),
        ("    needs: core\n    if: github.event_name != 'pull_request' && github.event.inputs.upgrade_only != 'true'\n", "    needs: core\n    if: github.event_name != 'pull_request'\n"),
        ("          assert not Path('native-ui/native-result.json').exists() and not Path('device-result.json').exists(),'upgrade-only must not carry database device results'\n", ""),
        ("'database_device_tested':False,", ""),
        ("'upgrade_only_diagnostic':True,", "'upgrade_only_diagnostic':False,"),
        ("          assert native['status']=='PASS' and native['count']==len(native['checks']) and native['count']>=164\n", ""),
        ("          assert device['status']=='PASS' and device['checks']=={'seed':155,'reopen':25}\n", "          assert device['status']=='PASS'\n"),
        ("          sha256sum -c tested-apk.sha256\n          python3 - <<'PY'\n          import hashlib,json,os,re,shutil,subprocess\n          from pathlib import Path\n          assert not Path", "          python3 - <<'PY'\n          import hashlib,json,os,re,shutil,subprocess\n          from pathlib import Path\n          assert not Path"),
        ("        type: boolean\n        default: false\n", "        type: boolean\n        default: true\n"),
        ("    needs: [core, database]\n    if: github.event_name != 'pull_request'\n    runs-on: ubuntu-24.04\n    timeout-minutes: 35\n    outputs:", "    needs: [core, database]\n    if: github.event_name != 'pull_request' && github.event.inputs.upgrade_only != 'true'\n    runs-on: ubuntu-24.04\n    timeout-minutes: 35\n    outputs:"),
        ("      - uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02\n        if: matrix.api == 34\n        with:\n          name: internal-preview-candidate", "      - uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02\n        if: matrix.api == 34 && github.event.inputs.upgrade_only != 'true'\n        with:\n          name: internal-preview-candidate"),
    ])
    for old, new in variants:
        need(old in text, "WORKFLOW_MUTATION_NOT_APPLIED")
        changed = text.replace(old, new, 1)
        try:
            workflow_contract(changed)
        except (AssertionError, ValueError):
            pass
        else:
            raise AssertionError("WORKFLOW_OMISSION_SURVIVED")
    print("UPGRADE_WORKFLOW positive=1 negative=" + str(len(variants)) + " STRUCTURE_ONLY_NOT_DEVICE")


def build_old():
    """Pinned historical app, only signing config overlaid; no rewritten product Java."""
    import ast
    root = Path.cwd()
    old = root / "upgrade-old"
    from verify_baseline_modules import build_input
    build_input(os.environ,root)
    need(subprocess.check_output(["git", "-C", str(old), "rev-parse", "HEAD"],
                                 text=True, timeout=30).strip() == OLD_SOURCE, "OLD_CHECKOUT_IDENTITY")
    need(not (old/"build").exists() and not (old/".gradle").exists(),"OLD_CHECKOUT_HAS_PREEXISTING_BUILD")
    need(not subprocess.check_output(["git", "-C", str(old), "status", "--porcelain", "--untracked-files=all"], timeout=30).strip(), "OLD_CHECKOUT_MUST_START_CLEAN")
    overlay=(root / "build.gradle").read_bytes()
    need(digest(overlay)==SIGNING_OVERLAY_SHA256,"OLD_SIGNING_OVERLAY_NOT_REVIEWED")
    (old / "build.gradle").write_bytes(overlay)
    repositories=(root / "settings.gradle").read_bytes()
    need(digest(repositories)==SETTINGS_OVERLAY_SHA256,"OLD_SETTINGS_OVERLAY_NOT_REVIEWED")
    (old / "settings.gradle").write_bytes(repositories)
    changed = subprocess.check_output(["git", "-C", str(old), "diff", "--name-only"],
                                      text=True, timeout=30).splitlines()
    need(changed == OLD_OVERLAY_FILES, "OLD_SOURCE_DIFF_ESCAPES_SIGNING")
    text = (root / ".github/workflows/android.yml").read_text()
    marker = "        run: &verified_build |\n"
    need(text.count(marker) == 1, "ONE_PRESERVED_BUILD_GUARD")
    lines = []
    for line in text.split(marker, 1)[1].splitlines():
        if line and not line.startswith("          "):
            break
        lines.append(line[10:] if line else "")
    script = "\n".join(lines) + "\n"
    need(script.startswith("set -euo pipefail\npython3 - <<'PY'\n") and script.endswith("PY\n"),
         "BUILD_GUARD_SHAPE")
    ast.parse(script.split("python3 - <<'PY'\n", 1)[1][:-3])
    env = dict(os.environ, BUILD_429_EXECUTE="true", BUILD_ROLE="PINNED_OLD_SINGLETON", BUILD_LOG=str(root / "upgrade-evidence/old-build.log"))
    subprocess.run(["bash", "-euo", "pipefail", "-c", script], cwd=old, env=env,
                   check=True, timeout=900)



def ledger_ui_helper_selftest():
    # The actual old-UI caller gets exactly one amount input, one memo input and one Save click.
    kinds={'Upgrade_activity':'Button','日历账本':'Button','记一笔':'Button','保存账目':'Button','ledger-kind-EXPENSE':'RadioButton','账目日期':'EditText','金额（元）':'EditText','账目备注':'EditText'}
    def play(mode):
        title='Upgrade_activity'; rows={};events=[];active=[None];stage=['activities'];inputs=[]
        for key,kind in kinds.items():
            rows[key]=dict(package=PACKAGE,enabled='true',focused='false',text=key if kind=='Button' else '',**{'class':'android.widget.'+kind,'content-desc':('activity-7' if key==title else key)})
        rows['ledger-kind-EXPENSE']['checked']='true';rows['账目日期']['text']='2024-02-29'
        if mode=='bad-day': rows['账目日期']['text']='2026-02-30'
        if mode=='wrong-kind':rows['ledger-kind-EXPENSE']['checked']='false'
        if mode=='bad-id':rows[title]['content-desc']='activity-0'
        def current():
            groups={'activities':[title],'detail':['日历账本'],'calendar':['记一笔'],'dialog':['账目日期','ledger-kind-EXPENSE','金额（元）','账目备注','保存账目']};res=[rows[k] for k in groups[stage[0]]]
            if stage[0]=='calendar':res.append(dict(package=PACKAGE,enabled='true',text='日历账本',**{'class':'android.widget.TextView'}))
            if mode=='duplicate' and stage[0]=='activities':res.append(dict(rows[title]))
            return res
        def find(**attrs):
            found=[e for e in current() if all(e.get(k)==v for k,v in attrs.items())];need(len(found)==1,'CONTROL_NOT_UNIQUE_OR_MISSING');return found[0]
        def click(n):
            label=next(k for k,v in rows.items() if v is n);events.append(label)
            if label in (title,'日历账本','记一笔','保存账目'):stage[0]={title:'detail','日历账本':'calendar','记一笔':'dialog','保存账目':'calendar'}[label]
            else:
                for x in rows.values():x['focused']='false'
                active[0]=label
                if mode!='wrong-focus':n['focused']='true'
        def shell(*args):
            need(args[:2]==('input','text'),'only synthetic input');inputs.append((active[0],args[-1]));rows[active[0]]['text']=('12.51' if mode=='wrong-cent' and active[0]=='金额（元）' else '' if mode=='lost-memo' and active[0]=='账目备注' else args[-1]);
            if mode=='changed-day':rows['账目日期']['text']='2024-03-01'
        try:w=seed_legacy_ledger(find,click,shell,lambda:None)
        except AssertionError as exc:
            assert mode!='valid' and str(exc)==({'bad-day':'LEDGER_UI_DATE_INVALID','bad-id':'LEDGER_ACTIVITY_STABLE_ID'}.get(mode,'CONTROL_NOT_UNIQUE_OR_MISSING')) and '保存账目' not in events,(mode,str(exc),events);return
        assert mode=='valid' and w==dict(activity_id=7,expected_day='2024-02-29') and events.count('保存账目')==1 and inputs==[('金额（元）','12.50'),('账目备注',LEDGER_UPGRADE_MEMO)]
    for mode in ('valid','bad-day','bad-id','wrong-focus','wrong-kind','duplicate','wrong-cent','lost-memo','changed-day'):play(mode)
    print('LEDGER_UI_HELPER_HOST 1 positive, 8 refusals on the actual callable; no Android')


def legacy_field_seed_host_selftest():
    """Call the production seed helper against the old FieldScreen/NoteEditor
    accessibility contract. This is a UI-control double, not an Android claim."""
    import copy
    def run(field_tag_mode="actual"):
        field_id="field-aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
        note_id="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
        block_id="cccccccc-cccc-4ccc-8ccc-cccccccccccc"
        state=["list"];active=[None];focused=[None];closed=[False];events=[];values={}
        def node(kind,text="",desc="",**extra):
            value=dict(package=PACKAGE,enabled="true",text=values.get(desc,text) if kind=="EditText" else text,**{"class":"android.widget."+kind,"content-desc":desc})
            value.update(extra);return value
        def controls():
            page=state[0];out=[]
            if page=="list":
                out += [node("Button","Upgrade_activity","activity-7")]
            elif page=="detail":
                out += [node("Button","字段","activity-fields-7"),node("Button","笔记","")]
            elif page=="fields":
                desc="field-value-"+field_id if field_tag_mode=="actual" else "field-value-"+field_id[len("field-"):]
                out += [node("Button","新建字段","field-new"),node("Button","返回活动","field-back"),node("TextView",FIELD_UPGRADE_VALUE,desc),node("Button","填写 / 修改","field-edit-"+field_id),node("Button","字段笔记","field-notes-"+field_id)]
            elif page=="create-field":
                out += [node("EditText","","field-name"),node("Button","创建字段","field-create")]
            elif page=="edit-field":
                out += [node("EditText","","field-value-input"),node("Button","保存值","field-save")]
            elif page=="notes":
                out += [node("Button",FIELD_UPGRADE_NOTE_TITLE+" · "+note_id,"field-note-"+note_id),node("Button","新建字段笔记","field-note-new"),node("Button","返回字段","field-notes-back")]
            elif page=="create-note":
                out += [node("EditText","","field-note-title"),node("Button","创建并关联","field-note-create")]
            elif page in ("note","note-saved"):
                out += [node("Button","返回活动",""),node("Button","加入文字","")]
                if page=="note-saved": out += [node("TextView",FIELD_UPGRADE_BODY,"note-text-"+block_id)]
            elif page=="text-dialog":
                out += [node("EditText","","文字内容"),node("Button","保存","")]
            return out
        def find(**attrs):
            pattern=attrs.pop("content-desc-regex",None)
            # Match the string-valued Android hierarchy; focus is not optional.
            all_nodes=controls()
            for x in all_nodes:
                if x.get("class")=="android.widget.EditText":
                    x["focused"]="true" if x.get("content-desc")==focused[0] else "false"
            found=[x for x in all_nodes if all(x.get(k)==v for k,v in attrs.items()) and (pattern is None or re.fullmatch(pattern,x.get("content-desc","")) is not None)]
            need(len(found)==1,"HOST_SEED_CONTROL_CONTRACT:"+repr(attrs));return found[0]
        def click(item):
            desc=item.get("content-desc","");text=item.get("text","");events.append((state[0],text,desc))
            if desc=="activity-7":state[0]="detail"
            elif desc=="activity-fields-7":state[0]="fields"
            elif desc=="field-new":state[0]="create-field"
            elif desc=="field-create":state[0]="fields"
            elif desc=="field-edit-"+field_id:state[0]="edit-field"
            elif desc=="field-save":state[0]="fields"
            elif desc=="field-notes-"+field_id:state[0]="notes"
            elif desc=="field-note-new":state[0]="create-note"
            elif desc=="field-note-create":state[0]="notes"
            elif desc=="field-note-"+note_id:state[0]="note"
            elif text=="加入文字":state[0]="text-dialog"
            elif text=="保存" and state[0]=="text-dialog":state[0]="note-saved"
            elif text=="返回活动" and state[0]=="note-saved":state[0]="notes"
            elif desc=="field-notes-back":state[0]="fields"
            elif desc=="field-back":state[0]="detail";closed[0]=True
            if item.get("class")=="android.widget.EditText":active[0]=item;focused[0]=desc
        def shell(*args):
            need(args[:2]==("input","text"),"HOST_SEED_INPUT_CONTRACT");active[0]["text"]=args[-1];values[active[0].get("content-desc")]=args[-1]
        witness=seed_legacy_field(find,click,shell,lambda:None,7)
        need(closed[0] and state[0]=="detail","FIELD_SEED_CLOSE_PATH")
        need(witness["field_id"]==field_id and witness["note_id"]==note_id and witness["block_id"]==block_id,"FIELD_SEED_DYNAMIC_IDS")
        need([e[2] for e in events].count("field-create")==1 and [e[2] for e in events].count("field-note-create")==1,"FIELD_SEED_SINGLE_SUBMIT")
        return witness
    actual_tag="field-value-field-aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    need(re.fullmatch(r"field-value-"+UUID_RE, actual_tag) is None,"LEGACY_FIELD_TAG_BUG_NOT_WITNESSED")
    need(re.fullmatch(r"field-value-field-"+UUID_RE, actual_tag) is not None,"REVISED_FIELD_TAG_PATTERN")
    run("actual")
    try: run("bare")
    except AssertionError: pass
    else: raise AssertionError("FIELD_SEED_BARE_UUID_NEGATIVE_SURVIVED")
    print("FIELD_SEED_HOST legacy_pattern_failed=1 revised_pattern_passed=1 actual_tags=1 bare_uuid_rejected=1 close_path=1; UI_DOUBLE_NOT_ANDROID")


class ScrollDouble:
    """UI double shaped like the #820 field form: a scrollable container whose create button is below the fold.
    The dump lists visible nodes only, clipped to the container. Not Android."""
    def __init__(self, scrollable=True, offset=0, ime=False, package=None, foreign=False):
        self.container = (0, 185, 320, 578); self.scrollable = scrollable; self.offset = offset
        self.ime = ime; self.package = package or PACKAGE; self.foreign = foreign; self.clock = 0.0
        self.content_end = 660
        self.controls = [("field-name", "android.widget.EditText", 200, 240), ("type-multi", "android.widget.Button", 562, 600),
                         ("field-create", "android.widget.Button", 610, 650)]
        self.ime_covers = set(); self.events = []; self.hides = 0
    max_offset = property(lambda self: max(0, self.content_end - self.container[3]))
    def nodes(self):
        import xml.etree.ElementTree as ET
        l, t, r, b = self.container
        out = []
        if self.scrollable:
            out.append(ET.Element("node", {"package": ("com.other.app" if self.foreign else self.package), "enabled": "true",
                                           "scrollable": "true", "class": "android.widget.ScrollView", "bounds": "[%d,%d][%d,%d]" % self.container}))
        for desc, cls, top, bot in self.controls:
            if self.ime and desc in self.ime_covers:
                continue
            a, c = max(t, top - self.offset), min(b, bot - self.offset)
            if c > a:
                out.append(ET.Element("node", {"package": self.package, "enabled": "true", "class": cls, "content-desc": desc,
                                               "bounds": "[%d,%d][%d,%d]" % (l, a, r, c)}))
        return out
    def shell(self, *args):
        if args[:2] == ("dumpsys", "input_method"):
            return "mInputShown=" + ("true" if self.ime else "false")
        if args[:2] == ("input", "swipe"):
            x1, y1, x2, y2, dur = map(int, args[2:7]); l, t, r, b = self.container
            need(l < x1 < r and x1 == x2 and t <= y1 <= b and t <= y2 <= b and y1 != y2 and dur >= 100, "SWIPE_OUTSIDE_CONTAINER")
            self.offset = min(self.max_offset, max(0, self.offset + (y1 - y2))); self.events.append(("swipe", y1, y2)); return ""
        raise AssertionError("UNEXPECTED_SHELL " + repr(args))
    def hide(self, phase, shown, plan):
        self.hides += 1; self.ime = False
    def run(self, desc, find_fn=None, **extra):
        result = {}
        attrs = {"package": PACKAGE, "enabled": "true", "content-desc": desc}; attrs.update(extra)
        def sleep(s): self.clock += s
        return (find_fn or find_control)(attrs, self.nodes, self.shell, self.hide, lambda cur, ph: dict(phase=ph),
                                         lambda *record: scroll_record(result, *record), lambda: self.clock, sleep), result


def scroll_find_selftest():
    kinds = lambda **kw: dict(package=PACKAGE, enabled="true", scrollable="true", bounds="[0,185][320,578]", **kw)
    rows = scroll_containers([kinds(), dict(kinds(), package="com.other.app"), dict(kinds(), scrollable="false"),
                              dict(kinds(), bounds="[0,0][30,500]"), dict(kinds(), bounds="[0,0][320,60]"), dict(kinds(), bounds="junk"),
                              dict(kinds(), enabled="false"), dict(kinds(), bounds="[0,100][320,300]")])
    need([r["bounds"] for r in rows] == [(0, 185, 320, 578), (0, 100, 320, 300)], "SCROLL_CONTAINER_FILTER_AND_ORDER")
    need(scroll_find_plan([], 0) == "raise" and scroll_find_plan(rows, 0) == "swipe_forward" and
         scroll_find_plan(rows, SCROLL_FORWARD_LIMIT - 1) == "swipe_forward" and scroll_find_plan(rows, SCROLL_FORWARD_LIMIT) == "swipe_back" and
         scroll_find_plan(rows, SCROLL_SWIPE_LIMIT - 1) == "swipe_back" and scroll_find_plan(rows, SCROLL_SWIPE_LIMIT) == "raise", "SCROLL_PLAN_TABLE")
    need(SCROLL_SWIPE_LIMIT == SCROLL_FORWARD_LIMIT + SCROLL_BACK_LIMIT == 10 and SCROLL_SETTLE_SECONDS * SCROLL_SWIPE_LIMIT <= 40, "SCROLL_BUDGET_COUPLING")
    x, y1, x2, y2, ms = swipe_args((0, 185, 320, 578), "swipe_forward")
    bx, by1, bx2, by2, _ = swipe_args((0, 185, 320, 578), "swipe_back")
    need(x == x2 == bx == bx2 == 160 and 185 < y2 < y1 < 578 and by1 == y2 and by2 == y1 and ms == SWIPE_MS, "SWIPE_GEOMETRY_INSIDE_CONTAINER")
    positives = 0
    # a. below the fold: one forward swipe, no tap, recorded, well under the 20s poll
    dev = ScrollDouble(); need(not [n for n in dev.nodes() if n.get("content-desc") == "field-create"], "DOUBLE_SHOWS_BUTTON_AT_TOP")
    node, rec = dev.run("field-create")
    need(node.get("content-desc") == "field-create" and [e[0] for e in dev.events] == ["swipe"] and dev.events[0][1] > dev.events[0][2], "SCROLL_FORWARD_FINDS_BELOW_FOLD")
    need(len(rec["scroll_swipes"]) == 1 and rec["scroll_swipes"][0]["found_after"] is True and rec["scroll_swipes"][0]["swipe_no"] == 1, "SCROLL_RECORD_WRITTEN")
    positives += 1
    # b. already visible: zero swipes
    dev = ScrollDouble(); node, rec = dev.run("field-name")
    need(node is not None and dev.events == [] and "scroll_swipes" not in rec and dev.clock == 0.0, "VISIBLE_CONTROL_NEVER_SWIPES")
    positives += 1
    # c. above the fold after earlier scrolling: forward passes fail, then back finds it
    dev = ScrollDouble(offset=82); need(not [n for n in dev.nodes() if n.get("content-desc") == "field-name"], "DOUBLE_HIDES_ABOVE_FOLD")
    node, rec = dev.run("field-name")
    need(node.get("content-desc") == "field-name" and len(dev.events) == SCROLL_FORWARD_LIMIT + 1 and dev.events[-1][1] < dev.events[-1][2] and
         rec["scroll_swipes"][-1]["plan"] == "swipe_back", "SCROLL_BACK_FINDS_ABOVE_FOLD")
    positives += 1
    # d. keyboard first, then no swipe when hiding it reveals the control
    dev = ScrollDouble(ime=True); dev.ime_covers = {"field-create"}; dev.controls[2] = ("field-create", "android.widget.Button", 400, 440)
    node, rec = dev.run("field-create", **{"class": "android.widget.Button"})
    need(node is not None and dev.hides == 1 and dev.events == [], "IME_HIDE_BEFORE_SCROLL")
    positives += 1
    def refused(dev, desc, reason_parts, swipes, fn=None, **extra):
        try: dev.run(desc, find_fn=fn, **extra)
        except AssertionError as exc:
            text = str(exc)
            need(text.startswith("UPGRADE_CONTROL_MISSING") and all(part in text for part in reason_parts), "WRONG_REFUSAL: " + text[:200])
            need(len(dev.events) == swipes, "REFUSAL_SWIPE_COUNT")
            return text
        raise AssertionError("MISSING_CONTROL_NOT_REFUSED")
    negatives = 0
    # e. absent everywhere: bounded swipes, count written into the failure
    dev = ScrollDouble(); refused(dev, "field-nope", ["swipes=10", "scroll_containers=1", "ime_shown=False"], SCROLL_SWIPE_LIMIT); negatives += 1
    # f. nothing scrollable: no swipe at all
    dev = ScrollDouble(scrollable=False); refused(dev, "field-create", ["swipes=0", "scroll_containers=0"], 0); negatives += 1
    # g. scrollable owned by another package is never swiped
    dev = ScrollDouble(foreign=True); refused(dev, "field-create", ["swipes=0", "scroll_containers=0"], 0); negatives += 1
    # h. two matches stay a hard error, not a swipe
    dev = ScrollDouble(); dev.controls.append(("field-create", "android.widget.Button", 300, 340)); dev.controls.append(("field-create", "android.widget.Button", 350, 380))
    try: dev.run("field-create")
    except AssertionError as exc: need(str(exc) == "AMBIGUOUS_UPGRADE_CONTROL" and dev.events == [], "AMBIGUOUS_REFUSAL"); negatives += 1
    else: raise AssertionError("AMBIGUOUS_NOT_REFUSED")
    flood = {}
    for i in range(SCROLL_RECORD_LIMIT + 3): scroll_record(flood, {"i": i}, "swipe_forward", (0, 0, 1, 1), i, False)
    need(len(flood["scroll_swipes"]) == SCROLL_RECORD_LIMIT and flood.get("scroll_swipes_truncated") is True, "SCROLL_RECORD_BOUNDED")
    # wiring: the real android() flow routes find() through find_control, once
    flow = inspect.getsource(android)
    need(flow.count("find_control(attrs, nodes, shell, hide_ime, foreground_now,") == 1 and "def find(**attrs):\n            return find_control(" in flow, "FIND_ROUTES_THROUGH_FIND_CONTROL")
    need('"swipe"' in inspect.getsource(find_control) and inspect.getsource(find_control).count('shell("input", "swipe"') == 1, "SWIPE_ONLY_IN_FIND_CONTROL")
    need(flow.count('"swipe"') == 0 and flow.count('"input", "tap"') == 1, "NO_OTHER_SWIPE_OR_EXTRA_TAP_IN_FLOW")
    # mutants: each rewrites one function, runs the SAME cases, and must be caught
    def build(fn_name, old, new):
        sources = {n: inspect.getsource(globals()[n]) for n in ("find_control", "scroll_find_plan", "swipe_args")}
        need(old in sources[fn_name], "MUTANT_ANCHOR_MISSING: " + old)
        sources[fn_name] = sources[fn_name].replace(old, new)
        need(sources[fn_name] != inspect.getsource(globals()[fn_name]), "MUTANT_NOT_APPLIED")
        ns = dict(globals()); exec("\n".join(sources.values()), ns); return ns["find_control"]
    def caught(mutant):
        try:
            dev = ScrollDouble(); node, rec = dev.run("field-create", find_fn=mutant)
            need(len(dev.events) == 1 and rec.get("scroll_swipes", [{}])[0].get("found_after") is True, "MUTANT_WRONG_SWIPES")
            dev = ScrollDouble(); refused(dev, "field-nope", ["swipes=10", "scroll_containers=1"], SCROLL_SWIPE_LIMIT, mutant)
            dev = ScrollDouble(scrollable=False); refused(dev, "field-create", ["swipes=0", "scroll_containers=0"], 0, mutant)
            dev = ScrollDouble(offset=82); dev.run("field-name", find_fn=mutant)
            need(len(dev.events) == SCROLL_FORWARD_LIMIT + 1, "MUTANT_WRONG_BACK_COUNT")
        except AssertionError:
            return True
        return False
    witnesses = 0
    for fn_name, old, new in (("find_control", "move = scroll_find_plan(containers, swipes)", 'move = "raise"'),
                              ("find_control", 'shell("input", "swipe", *map(str, swipe_args(containers[0]["bounds"], move)))', "pass"),
                              ("find_control", '" swipes=" + repr(swipes) + ', ""),
                              ("find_control", "containers = scroll_containers([n.attrib for n in current])", "containers = containers"),
                              ("scroll_find_plan", '"swipe_forward" if swipes_done < SCROLL_FORWARD_LIMIT else "swipe_back"', '"swipe_back" if swipes_done < SCROLL_FORWARD_LIMIT else "swipe_forward"'),
                              ("scroll_find_plan", "swipes_done >= SCROLL_SWIPE_LIMIT", "swipes_done >= SCROLL_SWIPE_LIMIT + 3"),
                              ("swipe_args", "x = (left + right) // 2", "x = right + 5"),
                              ("swipe_args", "y1, y2 = (high, low) if", "y1, y2 = (low, high) if")):
        need(caught(build(fn_name, old, new)), "SCROLL_MUTANT_SURVIVED: " + old[:60]); witnesses += 1
    # mutants that must NOT be needed: the unmutated finder passes every case above (control run)
    need(not caught(find_control), "SCROLL_CONTROL_RUN_FAILED")
    print("UPGRADE_SCROLL_FIND_CONTROLS positive %d negative %d mutants %d (swipe-less == fix819 behaviour); #820 shape: create button below fold; HOST_ONLY_NOT_DEVICE" % (positives, negatives, witnesses), flush=True)


def selftest():
    foreground_selftest()
    ime_guard_selftest()
    scroll_find_selftest()
    settings_overlay_selftest()
    legacy_field_seed_host_selftest()
    ledger_ui_helper_selftest()
    baseline_transfer_selftest()
    metadata_selftest()
    upgrade_report_selftest()
    import contextlib
    import io
    import secrets
    positives = negatives = mutants = 0

    def rejected(fn, reason):
        nonlocal negatives
        try:
            fn()
        except AssertionError as exc:
            need(str(exc) == reason, "WRONG_NEGATIVE_FAILURE: " + str(exc))
            negatives += 1
            return
        raise AssertionError("NEGATIVE_SURVIVED: " + reason)

    sentinel = secrets.token_hex(24)
    env = dict(zip(SECRET_NAMES, [base64.b64encode(b"fixture-not-a-key").decode(),
                                 sentinel, "fixture", sentinel, "a" * 64]))
    output = io.StringIO()
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
        need(signing_values(env)[0] == b"fixture-not-a-key", "SIGNING_POSITIVE")
        positives += 1
        for name in SECRET_NAMES:
            bad = dict(env); bad[name] = ""
            rejected(lambda bad=bad: signing_values(bad),
                     "STABLE_SIGNING_NOT_CONFIGURED: required repository secrets missing; no fallback")
        for name, value, reason in (
            (SECRET_NAMES[0], sentinel + "!", "STABLE_SIGNING_INVALID_BASE64"),
            (SECRET_NAMES[0], "", "STABLE_SIGNING_NOT_CONFIGURED: required repository secrets missing; no fallback"),
            (SECRET_NAMES[2], "../other", "STABLE_SIGNING_INVALID_ALIAS"),
            (SECRET_NAMES[4], "B" * 64, "STABLE_SIGNING_INVALID_CERTIFICATE_DIGEST"),
            (SECRET_NAMES[1], sentinel + "\n", "STABLE_SIGNING_INVALID_CREDENTIAL_FORMAT")):
            bad = dict(env); bad[name] = value
            rejected(lambda bad=bad: signing_values(bad), reason)
    need(sentinel not in output.getvalue() and sentinel not in Path(__file__).read_text(),
         "SIGNING_SENTINEL_LEAKED")
    # Actual keytool round-trip using a disposable test key, never a delivery key.
    # Nothing from the temporary directory becomes a repository file or artifact.
    from unittest.mock import patch
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        key = root / "fixture.p12"
        test_env = dict(os.environ, TEST_SIGNING_PASSWORD=sentinel)
        generated = subprocess.run(["keytool", "-genkeypair", "-storetype", "PKCS12",
            "-keystore", str(key), "-alias", "fixture", "-storepass:env", "TEST_SIGNING_PASSWORD",
            "-keypass:env", "TEST_SIGNING_PASSWORD", "-keyalg", "RSA", "-keysize", "2048",
            "-dname", "CN=Disposable Host Control", "-validity", "1"],
            env=test_env, capture_output=True, timeout=30)
        need(generated.returncode == 0, "HOST_KEYTOOL_GENERATION_FAILED")
        exported = subprocess.run(["keytool", "-exportcert", "-keystore", str(key),
            "-alias", "fixture", "-storepass:env", "TEST_SIGNING_PASSWORD"],
            env=test_env, capture_output=True, timeout=30)
        need(exported.returncode == 0, "HOST_CERTIFICATE_EXPORT_FAILED")
        real = dict(zip(SECRET_NAMES, [base64.b64encode(key.read_bytes()).decode(),
                    sentinel, "fixture", sentinel, digest(exported.stdout)]))
        real.update(RUNNER_TEMP=str(root), POCKET_SIGNING_DIR=str(root / "pocket-signing-26"))
        capture = io.StringIO()
        with patch.dict(os.environ, real), contextlib.redirect_stdout(capture), contextlib.redirect_stderr(capture):
            prepare_signing()
            folder = signing_directory()
            need((folder / "preview.jks").read_bytes() == key.read_bytes(), "SIGNING_EXACT_FILE")
            need((folder / "preview.jks").stat().st_mode & 0o777 == 0o600 and
                 (folder / "credentials.json").stat().st_mode & 0o777 == 0o600, "SECRET_FILE_PERMISSIONS")
            cleanup_signing()
            need(not folder.exists(), "SIGNING_CLEANUP_FAILED")
            positives += 1
            os.environ[SECRET_NAMES[4]] = "0" * 64
            rejected(prepare_signing, "STABLE_SIGNING_KEYSTORE_OR_CERTIFICATE_MISMATCH")
            need(not folder.exists(), "FAILED_SIGNING_LEFT_PRIVATE_FILES")
            os.environ[SECRET_NAMES[4]] = real[SECRET_NAMES[4]]
            os.environ[SECRET_NAMES[1]] = "wrong-" + sentinel
            rejected(prepare_signing, "STABLE_SIGNING_KEYSTORE_OR_CERTIFICATE_MISMATCH")
            need(not folder.exists(), "BAD_PASSWORD_LEFT_PRIVATE_FILES")
        need(sentinel not in capture.getvalue() and real[SECRET_NAMES[0]] not in capture.getvalue(),
             "REAL_SIGNING_CONTROL_LEAKED")
    cert = "a" * 64
    meta = dict(package=PACKAGE, version_code=3, version_name="1.2", min_sdk=26,
                certificate=cert, bytes=13, sha256="b" * 64)
    candidate = dict(sha256="c" * 64, bytes=14, certificate_sha256=cert)
    state = dict(database=dict(tables=dict(todos=dict(rows=[[[1, "todo"]]]),
                                          blocks=dict(rows=[[[1, "image"]]]),
                                          ledger=dict(columns=["rowid","id","activity_id","day","kind","cents","memo","batch_id","position"], rows=[]),
                                          batches=dict(columns=["rowid","id","payload","revision","undone"], rows=[]))),
                 media={"d" * 64: dict(bytes=3, base64="YWJj")}, uid="10077")
    eid="11111111-1111-4111-8111-111111111111"; bid="22222222-2222-4222-8222-222222222222"
    payload=_ledger_payload(eid,7,"2026-09-01","EXPENSE",LEDGER_UPGRADE_CENTS,LEDGER_UPGRADE_MEMO)
    state["database"]["tables"]["ledger"]["rows"]=[[["integer", "2"],["text",eid],["integer","7"],["text","2026-09-01"],["text","EXPENSE"],["integer","1250"],["text",LEDGER_UPGRADE_MEMO],["text",bid],["integer","0"]]]
    state["database"]["tables"]["batches"]["rows"]=[[["integer","3"],["text",bid],["blob",base64.b64encode(payload).decode()],["integer","1"],["integer","0"]]]
    field_witness=host_field_fixture(state)
    ordinary_witness=host_ordinary_fixture(state)
    witness=dict(entry_id=eid,batch_id=bid,activity_id=7,expected_day="2026-09-01",day="2026-09-01",kind="EXPENSE",cents=1250,memo=LEDGER_UPGRADE_MEMO,position=0,ledger_rowid=2,batch_rowid=3,revision=1,payload_sha256=digest(payload))
    receipt = dict(status="PASS", scope=SCOPE, commit="e" * 40, run_id="12",
                   run_attempt="1", api=26, old_source=OLD_SOURCE, labels=LABELS[:],
                   install_command=["install", "-r", "-t", "candidate.apk"],
                   commands=[dict(args=["install", "-t", "old.apk"], returncode=0, attempts=1),
                             dict(args=["install", "-r", "-t", "upgrade-evidence/candidate.apk"],
                                  returncode=0, attempts=1)],
                   old_apk=meta, new_apk=dict(meta, bytes=14, sha256="c" * 64),
                   installed=dict(old_apk="b" * 64, new_apk="c" * 64), ledger_witness=witness, field_witness=field_witness, ordinary_witness=ordinary_witness,
                   snapshots={p: copy.deepcopy(state) for p in ("before", "immediate", "restart")},
                   release_ready=False, durable_upgrade_ready=False,
                   current_phone_certificate_compatible=False)

    def check(value, checker=check_receipt):
        checker(value, "e" * 40, "12", "1", 26, candidate)

    check(receipt); positives += 1
    empty_field = copy.deepcopy(receipt); empty_field.pop("field_witness")
    rejected(lambda: check(empty_field), "UPGRADE_FIELD_WITNESS_MISSING")
    negatives += 1
    # Separately fixed expectations reject a self-consistent but wrong witness.
    for who, key, wrong, why in [
        ("ledger_witness", "activity_id", 42, "LEDGER_FIELD_ORDINARY_ACTIVITY_MISMATCH"),
        ("ordinary_witness", "note_id", field_witness["note_id"], "UPGRADE_ORDINARY_FIELD_IDENTITIES_OVERLAP"),
        ("field_witness", "expected_body", "Wrong", "UPGRADE_NONEMPTY_FIXTURE_EXPECTATIONS_CHANGED"),
    ]:
        bad = copy.deepcopy(receipt); bad[who][key] = wrong
        rejected(lambda: check_business_witnesses(bad), why); negatives += 1
    cases = []
    for key, value, reason in [
        ("status", "NOT_VERIFIED", "UPGRADE_NOT_ACCEPTED"),
        ("commit", "f" * 40, "UPGRADE_BINDING_MISMATCH"),
        ("api", 34, "UPGRADE_BINDING_MISMATCH"),
        ("labels", LABELS[:-1], "UPGRADE_STAGES_MISSING_OR_REORDERED"),
        ("install_command", ["install", "-t", "candidate.apk"], "OVERWRITE_COMMAND_CHANGED"),
        ("current_phone_certificate_compatible", True, "UPGRADE_SCOPE_OVERCLAIM")]:
        bad = copy.deepcopy(receipt); bad[key] = value; cases.append((bad, reason))
    for key, value, reason in [
        ("package", "foreign.package", "APK_PACKAGE_MISMATCH"),
        ("certificate", "f" * 64, "APK_CERTIFICATE_MISMATCH"),
        ("sha256", "f" * 64, "DELIVERED_APK_NOT_TESTED")]:
        bad = copy.deepcopy(receipt); bad["new_apk"][key] = value; cases.append((bad, reason))
    for phase in ("immediate", "restart"):
        for key, value, reason in [
            ("database", {}, "DATABASE_TYPED_ROWS_OR_SCHEMA_CHANGED"),
            ("media", {}, "MEDIA_BYTES_OR_FILE_SET_CHANGED"),
            ("uid", "10078", "PACKAGE_UID_CHANGED")]:
            bad = copy.deepcopy(receipt); bad["snapshots"][phase][key] = value
            cases.append((bad, reason))
    bad = copy.deepcopy(receipt); bad["installed"]["new_apk"] = "0" * 64
    cases.append((bad, "INSTALLED_APK_NOT_EXACT"))
    for bad, reason in cases:
        rejected(lambda bad=bad: check(bad), reason)
    # Each weakened checker still accepts the valid witness, then must be killed
    # by the SAME behavioral negatives, not by a special mutant-only validator.
    for function, anchor in [
        (state_equal, 'need(before["database"] == after["database"], "DATABASE_TYPED_ROWS_OR_SCHEMA_CHANGED")'),
        (state_equal, 'need(before["media"] == after["media"], "MEDIA_BYTES_OR_FILE_SET_CHANGED")'),
        (state_equal, 'need(before["uid"] == after["uid"], "PACKAGE_UID_CHANGED")'),
        (check_apk_identity, 'need(meta["certificate"] == certificate, "APK_CERTIFICATE_MISMATCH")')]:
        source = inspect.getsource(function)
        need(source.count(anchor) == 1, "MUTATION_ANCHOR_DRIFT")
        namespace = dict(globals())
        exec(compile(source.replace(anchor, "pass", 1), "<upgrade-mutant>", "exec"), namespace)
        # Rebind the actual outer checker to the mutated dependency.
        exec(compile(inspect.getsource(check_receipt), "<receipt-with-mutant>", "exec"), namespace)
        # This host-only loop isolates each pre-existing guard. The production
        # checker always invokes check_ledger_upgrade; its own red/green cases
        # are exercised below and are never disabled in android/report paths.
        namespace["check_ledger_upgrade"] = lambda value: None
        namespace["check_field_upgrade"] = lambda value: None
        namespace["check_ordinary_upgrade"] = lambda value: None
        exec(compile(inspect.getsource(check_receipt), "<receipt-with-mutant-isolated>", "exec"), namespace)
        mutant = namespace["check_receipt"]
        check(receipt, mutant)
        caught = False
        for bad, _ in cases:
            try:
                check(bad, mutant)
            except (AssertionError, KeyError, TypeError, ValueError):
                continue
            caught = True
        need(caught, "MUTANT_NOT_WITNESSED_BY_NEGATIVE_POPULATION")
        mutants += 1
    # Real SQLite files prove typed values, NULL, BLOB and hidden rowid retention.
    with tempfile.TemporaryDirectory() as tmp:
        dbfile = Path(tmp) / "fixture.db"
        with sqlite3.connect(dbfile) as db:
            db.execute("PRAGMA user_version=3")
            for name in TABLES:
                db.execute('CREATE TABLE "' + name + '" (value)')
            db.execute("CREATE TABLE android_metadata (locale TEXT)")
            db.execute("INSERT INTO android_metadata VALUES('en_US')")
            db.executemany("INSERT INTO todos(rowid,value) VALUES(?,?)",
                           [(2, None), (4, b"abc"), (7, 1), (9, "1"), (12, 1.5)])
        original = database_snapshot(dbfile)
        need(original["tables"]["todos"]["rows"][1] == [["integer", "4"], ["blob", "YWJj"]],
             "SQLITE_TYPED_ORACLE")
        positives += 1
        with sqlite3.connect(dbfile) as db:
            db.execute("UPDATE todos SET value='1' WHERE rowid=7")
        need(database_snapshot(dbfile) != original, "SQLITE_TYPE_CHANGE_UNDETECTED")
        negatives += 1
    # The ledger contract is intentionally exercised against the same positive and
    # behavioral negatives required by the report: empty, one-cent, wrong owner,
    # wrong batch and fixed/stable IDs are all rejected.
    ledger_upgrade_readback(state, witness)
    wrong_bid = "55555555-5555-4555-8555-555555555555"
    for name, mutate in (("empty", lambda x: x["database"]["tables"]["ledger"].update(rows=[])),
                         ("one_cent", lambda x: x["database"]["tables"]["ledger"]["rows"][0].__setitem__(5,["integer","1251"])),
                         ("wrong_activity", lambda x: x["database"]["tables"]["ledger"]["rows"][0].__setitem__(2,["integer","8"])),
                         ("wrong_batch", lambda x: x["database"]["tables"]["ledger"]["rows"][0].__setitem__(7,["text",wrong_bid])),
                         ("fixed_id", lambda x: x["database"]["tables"]["ledger"]["rows"][0].__setitem__(1,["text","not-runtime-id"]))):
        bad=copy.deepcopy(state)
        mutate(bad)
        try: ledger_upgrade_readback(bad,witness)
        except AssertionError: negatives += 1
        else: raise AssertionError("LEDGER_NEGATIVE_SURVIVED:"+name)
    field_mutations = []
    bad = copy.deepcopy(field_witness); bad["field_id"] = "field-22222222-2222-4222-8222-222222222222"
    field_mutations.append(("wrong_field_id", bad, state))
    bad_state = copy.deepcopy(state); bad_state["database"]["tables"]["blocks"]["rows"][0][5] = ["text", "Wrong body"]
    field_mutations.append(("wrong_body", field_witness, bad_state))
    bad_state = copy.deepcopy(state); bad_state["database"]["tables"]["categories"]["rows"][0][2] = ["text", "Wrong category"]
    field_mutations.append(("wrong_category", field_witness, bad_state))
    for name, bad_witness, bad_state in field_mutations:
        try: field_upgrade_readback(bad_state, bad_witness)
        except AssertionError: negatives += 1
        else: raise AssertionError("FIELD_NEGATIVE_SURVIVED:" + name)
    result = dict(status="PASS", positive=positives+1, negative=negatives,
                  witnessed_mutants=mutants, scope="HOST_ONLY_NOT_ANDROID_OR_SIGNING_ACCEPTANCE")
    print("UPGRADE_HOST " + json.dumps(result, sort_keys=True))
    return result


def metadata_contract(db):
    """Android owns this one known table; retain it rather than filtering it out.
    Locale values are environment-dependent, so compare exact typed rows between
    phases instead of hardcoding the CI locale. Unknown tables remain forbidden.
    """
    need(db.execute("PRAGMA table_info(android_metadata)").fetchall() ==
         [(0, "locale", "TEXT", 0, None, 0)], "ANDROID_METADATA_SCHEMA")
    rows = db.execute("SELECT rowid,locale FROM android_metadata ORDER BY rowid").fetchall()
    need(len(rows) == 1 and type(rows[0][0]) is int and rows[0][0] > 0 and
         type(rows[0][1]) is str and bool(rows[0][1].strip()) and
         not any(c in rows[0][1] for c in "\0\r\n"), "ANDROID_METADATA_ROWS")


def collect_upgrade_devices(root, value, source, run, attempt):
    """Collect both originals independently, even if one is failed/malformed.
    Read errors and identity errors never become acceptance. Keep the raw hash
    and byte size alongside each parsed original, never manufacture a device row.
    """
    errors = {}
    value["device_readback"] = {}
    for api in (26, 34):
        key = str(api)
        try:
            path = root / ("upgrade-api-" + key) / "result.json"
            with path.open("rb") as stream:
                raw = stream.read(2 * 1024 * 1024 + 1)
            need(0 < len(raw) <= 2 * 1024 * 1024, "UPGRADE_REPORT_BUDGET")
            value["device_readback"][key] = dict(bytes=len(raw), sha256=digest(raw))
            row = json.loads(raw)
            need(isinstance(row, dict), "UPGRADE_REPORT_OBJECT")
            value["devices"][key] = row
            need((row.get("commit"), row.get("run_id"), row.get("run_attempt"), row.get("api")) ==
                 (source, run, attempt, api) and type(row.get("api")) is int,
                 "UPGRADE_BINDING_MISMATCH")
        except (AssertionError, OSError, ValueError, KeyError, TypeError) as exc:
            errors[key] = repr(exc)
    value["device_read_errors"] = errors
    return errors


def metadata_selftest():
    """Real host SQLite, not Android. Check exact table population, typed cells,
    metadata structure and phase equality; keep mutants in the permanent gate.
    """
    positives = negatives = mutants = 0
    def fixture(path):
        with sqlite3.connect(path) as db:
            db.execute("PRAGMA user_version=3")
            for name in TABLES:
                db.execute('CREATE TABLE "' + name + '" (value)')
            db.execute("CREATE TABLE android_metadata (locale TEXT)")
            db.execute("INSERT INTO android_metadata VALUES('en_US')")
            db.executemany("INSERT INTO todos(rowid,value) VALUES(?,?)",
                           [(2, None), (4, b"abc"), (7, 1), (9, "1"), (12, 1.5)])
    def rejected(checker, path, reason):
        try:
            checker(path)
        except AssertionError as exc:
            need(str(exc) == reason, "WRONG_METADATA_NEGATIVE: " + str(exc))
        else:
            raise AssertionError("METADATA_NEGATIVE_SURVIVED: " + reason)
    with tempfile.TemporaryDirectory(prefix="upgrade-metadata-host-") as td:
        root = Path(td); good = root / "good.db"; fixture(good)
        before = database_snapshot(good)
        need(set(before["tables"]) == set(TABLES) | {"android_metadata"}, "METADATA_NOT_CAPTURED")
        need(before["tables"]["android_metadata"] ==
             dict(columns=["rowid", "locale"], rows=[[["integer", "1"], ["text", "en_US"]]]),
             "METADATA_TYPED_ROWS_NOT_EXACT")
        need(before["tables"]["todos"]["rows"] ==
             [[["integer", "2"], ["null", None]], [["integer", "4"], ["blob", "YWJj"]],
              [["integer", "7"], ["integer", "1"]], [["integer", "9"], ["text", "1"]],
              [["integer", "12"], ["real", (1.5).hex()]]], "BUSINESS_TYPED_ROWS_CHANGED")
        positives += 1
        bad = []
        edits = [
            ("CREATE TABLE unexpected(value)", "EXACT_DATABASE_TABLE_SET"),
            ("DROP TABLE android_metadata", "EXACT_DATABASE_TABLE_SET"),
            ("ALTER TABLE android_metadata ADD COLUMN extra TEXT", "ANDROID_METADATA_SCHEMA"),
            ("DELETE FROM android_metadata", "ANDROID_METADATA_ROWS"),
            ("INSERT INTO android_metadata VALUES('fr_FR')", "ANDROID_METADATA_ROWS"),
            ("UPDATE android_metadata SET locale=NULL", "ANDROID_METADATA_ROWS"),
            ("UPDATE android_metadata SET locale=x'656e'", "ANDROID_METADATA_ROWS"),
            ("UPDATE android_metadata SET locale=' '", "ANDROID_METADATA_ROWS"),
            ("UPDATE android_metadata SET rowid=0", "ANDROID_METADATA_ROWS"),
        ]
        edits += [('DROP TABLE "' + name + '"', "EXACT_DATABASE_TABLE_SET") for name in TABLES]
        for i, (sql, reason) in enumerate(edits):
            path = root / (str(i) + ".db"); path.write_bytes(good.read_bytes())
            with sqlite3.connect(path) as db:
                db.execute(sql)
            rejected(database_snapshot, path, reason); bad.append((path, reason)); negatives += 1
        # Valid, different metadata must remain a valid snapshot but fail equality.
        for sql in ("UPDATE android_metadata SET locale='fr_FR'",
                    "UPDATE android_metadata SET rowid=3",
                    "UPDATE todos SET value='1' WHERE rowid=7"):
            path = root / "changed.db"; path.write_bytes(good.read_bytes())
            with sqlite3.connect(path) as db:
                db.execute(sql)
            after = database_snapshot(path)
            need(after != before, "METADATA_OR_TYPED_CHANGE_LOST")
            try:
                state_equal(dict(database=before, media={}, uid="10001"),
                            dict(database=after, media={}, uid="10001"))
            except AssertionError as exc:
                need(str(exc) == "DATABASE_TYPED_ROWS_OR_SCHEMA_CHANGED", "WRONG_STATE_REASON")
            else:
                raise AssertionError("METADATA_OR_TYPED_CHANGE_ACCEPTED")
            positives += 1; negatives += 1
        snapshot_source = inspect.getsource(database_snapshot)
        for old, new in (
            ('need(names == sorted(TABLES + ["android_metadata"]), "EXACT_DATABASE_TABLE_SET")', "pass"),
            ("metadata_contract(db)", "pass"),
        ):
            need(snapshot_source.count(old) == 1, "METADATA_MUTATION_ANCHOR")
            ns = dict(globals())
            exec(compile(snapshot_source.replace(old, new, 1), "<metadata-mutant>", "exec"), ns)
            checker = ns["database_snapshot"]
            need(checker(good) == before, "METADATA_MUTANT_POSITIVE")
            escaped = 0
            for path, reason in bad:
                try:
                    checker(path)
                except (AssertionError, sqlite3.Error):
                    continue
                escaped += 1
            need(escaped > 0, "METADATA_MUTANT_NOT_WITNESSED")
            mutants += 1
        # Dropping only the metadata row from the equality oracle must be caught.
        old = 'for name in names:'
        need(snapshot_source.count(old) == 1, "METADATA_CAPTURE_ANCHOR")
        ns = dict(globals())
        exec(compile(snapshot_source.replace(old, 'for name in [n for n in names if n != "android_metadata"]:', 1),
                     "<metadata-capture-mutant>", "exec"), ns)
        checker = ns["database_snapshot"]
        need(checker(good)["tables"]["todos"] == before["tables"]["todos"], "CAPTURE_MUTANT_WITNESS")
        path = root / "locale.db"; path.write_bytes(good.read_bytes())
        with sqlite3.connect(path) as db:
            db.execute("UPDATE android_metadata SET locale='fr_FR'")
        need(checker(good) == checker(path) and database_snapshot(good) != database_snapshot(path),
             "METADATA_CAPTURE_MUTANT_NOT_WITNESSED")
        mutants += 1
    result = dict(positive=positives, negative=negatives, witnessed_mutants=mutants,
                  scope="HOST_REAL_SQLITE_NOT_ANDROID_UPGRADE")
    print("UPGRADE_METADATA_HOST " + json.dumps(result), flush=True)
    return result


def upgrade_report_selftest():
    """Execute the actual report entry with synthetic receipts and a publication
    double. A failed matrix must preserve both original rows and still fail.
    """
    import contextlib
    import io
    import sys
    import types
    from unittest.mock import patch
    source, run, attempt = "e" * 40, "12", "1"
    meta = dict(sha256="c" * 64, bytes=14, certificate_sha256="a" * 64)
    raw_old=b"OLD-APK-BYTES"
    identity = dict(package=PACKAGE, version_code=3, version_name="1.2", min_sdk=26,
                    certificate="a" * 64, bytes=len(raw_old), sha256=digest(raw_old))
    manifest=dict(**baseline_binding(source,run,attempt),filename=BASELINE_NAME,apk=identity)
    payload=(json.dumps(manifest,sort_keys=True,separators=(",",":"))+"\n").encode()
    seal=dict(apk_sha256=digest(raw_old),manifest_sha256=digest(payload))
    state = dict(database=dict(tables=dict(todos=dict(rows=[["fixture"]]),
                                          blocks=dict(rows=[["fixture"]]),
                                          ledger=dict(columns=["rowid","id","activity_id","day","kind","cents","memo","batch_id","position"], rows=[]),
                                          batches=dict(columns=["rowid","id","payload","revision","undone"], rows=[]))),
                 media={"d" * 64: dict(bytes=3, base64="YWJj")}, uid="10077")
    eid="33333333-3333-4333-8333-333333333333"; bid="44444444-4444-4444-8444-444444444444"
    ledger_bytes=_ledger_payload(eid,7,"2026-09-01","EXPENSE",LEDGER_UPGRADE_CENTS,LEDGER_UPGRADE_MEMO)
    state["database"]["tables"]["ledger"]["rows"]=[[["integer", "2"],["text",eid],["integer","7"],["text","2026-09-01"],["text","EXPENSE"],["integer","1250"],["text",LEDGER_UPGRADE_MEMO],["text",bid],["integer","0"]]]
    state["database"]["tables"]["batches"]["rows"]=[[["integer","3"],["text",bid],["blob",base64.b64encode(ledger_bytes).decode()],["integer","1"],["integer","0"]]]
    witness=dict(entry_id=eid,batch_id=bid,activity_id=7,expected_day="2026-09-01",day="2026-09-01",kind="EXPENSE",cents=1250,memo=LEDGER_UPGRADE_MEMO,position=0,ledger_rowid=2,batch_rowid=3,revision=1,payload_sha256=digest(ledger_bytes))
    field_witness=host_field_fixture(state, prefix="33333333")
    ordinary_witness=host_ordinary_fixture(state, prefix="77777777")
    def sample(api):
        return dict(status="PASS", scope=SCOPE, commit=source, run_id=run, run_attempt=attempt, baseline_input=seal.copy(),
                    api=api, old_source=OLD_SOURCE, labels=LABELS[:],
                    install_command=["install", "-r", "-t", "candidate.apk"],
                    commands=[dict(args=["install", "-t", "upgrade-input/legacy.apk"], returncode=0, attempts=1),
                              dict(args=["install", "-r", "-t", "upgrade-evidence/candidate.apk"],
                                   returncode=0, attempts=1)],
                    old_apk=identity, new_apk=dict(identity, bytes=14, sha256="c" * 64),
                    installed=dict(old_apk=identity["sha256"], new_apk="c" * 64), ledger_witness=witness, field_witness=field_witness, ordinary_witness=ordinary_witness,
                    snapshots={p: copy.deepcopy(state) for p in ("before", "immediate", "restart")},
                    release_ready=False, durable_upgrade_ready=False,
                    current_phone_certificate_compatible=False)
    def execute(rows, matrix="success", candidate_ok=True, checker=report, baseline_mode="good"):
        with tempfile.TemporaryDirectory(prefix="upgrade-report-host-") as td:
            root = Path(td)
            raw_rows = {}
            for api, row in rows.items():
                if row is None:
                    continue
                path = root / "collected" / ("upgrade-api-" + str(api)) / "result.json"
                path.parent.mkdir(parents=True)
                raw = row if isinstance(row, bytes) else json.dumps(row).encode()
                path.write_bytes(raw); raw_rows[str(api)] = raw
            log=root/'collected'/('upgrade-baseline-log-'+run+'-'+attempt)/'old-build.log';log.parent.mkdir(parents=True)
            fixture_log=dict(commit=source,run_id=run,run_attempt=attempt,api=None,scope='BUILD_CONFIGURATION_RETRY_NOT_DEVICE_RETRY',role='PINNED_OLD_SINGLETON',attempts=[dict(attempt=1,returncode=1 if baseline_mode=='failed' else 0,dependency_429_only=False,retry_wait_seconds=0)])
            if baseline_mode!='missing-log':log.write_text('BUILD_ATTEMPTS '+json.dumps(fixture_log)+'\n')
            folder=root/'collected'/('upgrade-baseline-'+run+'-'+attempt)
            if baseline_mode!='missing':
                folder.mkdir(parents=True);(folder/BASELINE_META).write_bytes(payload)
                (folder/BASELINE_NAME).write_bytes(raw_old if baseline_mode!='altered' else raw_old[::-1])
            published = []
            evidence = types.ModuleType("verify_evidence")
            evidence.publish = lambda api, path, raw: (published.append((path, raw)) or {"host": True})
            def candidate(*args):
                need(candidate_ok, "HOST_CANDIDATE_FAILURE")
                return meta, None
            env = dict(GITHUB_SHA=source, GITHUB_RUN_ID=run, GITHUB_RUN_ATTEMPT=attempt,
                       EXPECTED_BASELINE_APK_SHA256=seal["apk_sha256"], EXPECTED_BASELINE_MANIFEST_SHA256=seal["manifest_sha256"],
                       NEEDS_JSON=json.dumps({"upgrade_baseline":{"result":"failure" if baseline_mode=="failed" else "success"}, "upgrade": {"result": matrix}}))
            cwd = Path.cwd(); caught = None
            try:
                os.chdir(root)
                with patch.dict(os.environ, env), patch.dict(sys.modules, verify_evidence=evidence), \
                        patch.dict(checker.__globals__, read_candidate=candidate), \
                        contextlib.redirect_stdout(io.StringIO()):
                    try:
                        checker()
                    except AssertionError as exc:
                        caught = exc
            finally:
                os.chdir(cwd)
            need(len(published) == 1, "REPORT_NOT_PUBLISHED_ON_FAILURE")
            raw = (root / "upgrade-report.json").read_bytes()
            need(raw == published[0][1], "REPORT_LOCAL_PUBLICATION_BYTES_DIFFER")
            value = json.loads(raw)
            if caught is not None:
                need(str(caught) == "UPGRADE_NOT_ACCEPTED: see published evidence", "REPORT_WRONG_FAILURE")
                need(value["status"] == "FAIL", "FAILED_REPORT_CLAIMS_PASS")
            return value, caught, raw_rows
    def verify(rows, matrix="success", candidate_ok=True, checker=report, passed=False, baseline_mode="good"):
        value, failure, raw_rows = execute(rows, matrix, candidate_ok, checker, baseline_mode)
        need((failure is None) == passed, "REPORT_ACCEPTANCE_WRONG")
        need(all(value[k] is False for k in ("release_ready", "durable_upgrade_ready",
                                             "current_phone_certificate_compatible")), "REPORT_SCOPE_CHANGED")
        for api, row in rows.items():
            if isinstance(row, dict):
                need(value["devices"].get(str(api)) == row, "ORIGINAL_DEVICE_FAILURE_OMITTED")
                need(value["device_readback"][str(api)] ==
                     dict(bytes=len(raw_rows[str(api)]), sha256=digest(raw_rows[str(api)])),
                     "ORIGINAL_DEVICE_BYTES_UNBOUND")
            else:
                need(str(api) in value.get("device_read_errors", {}), "MALFORMED_DEVICE_NOT_REPORTED")
        return value
    good = {26: sample(26), 34: sample(34)}
    verify(good, passed=True)
    failures = {}
    for api in (26, 34):
        failures[api] = dict(sample(api), status="FAIL", labels=["old_installed_exact"],
                             error="HOST_ORIGINAL_" + str(api), snapshots={})
    cases = [(failures, "failure", True), (failures, "success", True),
             (failures, "failure", False), (good, "failure", True)]
    for api in (26, 34):
        for replacement in (None, b"{", b"x" * (2 * 1024 * 1024 + 1), []):
            rows = dict(failures); rows[api] = replacement
            cases.append((rows, "failure", True))
        for key, wrong in (("commit", "old"), ("run_id", "old"), ("run_attempt", "2"), ("api", True)):
            rows = copy.deepcopy(good); rows[api][key] = wrong
            cases.append((rows, "success", True))
    for rows, matrix, candidate_ok in cases:
        verify(rows, matrix, candidate_ok)
    for mode in ('missing','altered','failed','missing-log'):verify(good,baseline_mode=mode)
    for api in (26,34):
        for key,val in [('apk_sha256','a'*64),('manifest_sha256','0'*64)]:
            rows=copy.deepcopy(good);rows[api]['baseline_input'][key]=val;verify(rows)
        rows=copy.deepcopy(good);rows[api]['old_apk']['sha256']=rows[api]['installed']['old_apk']='9'*64;verify(rows)
        rows=copy.deepcopy(good);rows[api]['commands'][0]['args'][-1]='historical.apk';verify(rows)
    # Actual entry mutations preserve the success witness but lose originals on
    # failure; run the same observer rather than a special mutant checker.
    text = inspect.getsource(report)
    mutants = 0
    old = "        errors = collect_upgrade_devices(root, value, source, run, attempt)"
    for replacement in (
        '        need(json.loads(os.environ["NEEDS_JSON"])["upgrade"]["result"] == "success", "UPGRADE_MATRIX_JOB_NOT_SUCCESS")\n' + old,
        "        meta, _ = read_candidate(root / \"internal-preview-candidate\", source, run)\n" + old,
    ):
        need(text.count(old) == 1, "REPORT_MUTATION_ANCHOR")
        ns = dict(globals())
        exec(compile(text.replace(old, replacement, 1), "<report-mutant>", "exec"), ns)
        checker = ns["report"]
        verify(good, checker=checker, passed=True)
        detected = False
        for rows, matrix, candidate_ok in cases:
            try:
                verify(rows, matrix, candidate_ok, checker)
            except AssertionError:
                detected = True
        need(detected, "REPORT_OMISSION_MUTANT_SURVIVED")
        mutants += 1
    result = dict(positive=1, negative=len(cases)+12, witnessed_mutants=mutants,
                  scope="HOST_REPORT_ENTRY_PUBLICATION_DOUBLE_NOT_ANDROID")
    print("UPGRADE_REPORT_HOST " + json.dumps(result), flush=True)
    return result


if __name__ == "__main__":
    import sys
    command = sys.argv[1] if len(sys.argv) == 2 else ""
    if command == "selftest":
        selftest()
    elif command == "prepare-signing":
        try:
            prepare_signing()
        except BaseException:
            # Do not expose keytool/decoder arguments or secret-bearing exceptions.
            print("STABLE_SIGNING_NOT_VERIFIED: missing/invalid configuration; no temporary-key fallback")
            raise SystemExit(1) from None
    elif command == "cleanup-signing":
        cleanup_signing()
    elif command == "android":
        android()
    elif command == "report":
        report()
    elif command == "workflow-selftest":
        workflow_selftest()
    elif command == "freeze-old":
        freeze_old()
    elif command == "build-old":
        build_old()
    else:
        raise SystemExit("unknown upgrade command")
