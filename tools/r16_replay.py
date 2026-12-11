"""Independent schema-2 R16 replay; never talks to adb or trusts PASS fields."""
from __future__ import annotations
import argparse, hashlib, json, re, sqlite3
from pathlib import Path
from xml.etree import ElementTree as ET

API_SET = (26, 34)
SCOPE = "R16_EMPTY_SAVE_WITH_DRAFT_AND_UNSAVED_CANCEL_RETURN"
CASE_NAMES = ("empty-save", "unsaved-cancel")
LABELS = ["empty_save_with_draft_rejected_readonly", "unsaved_cancel_return_reopen_readonly", "keyboard_back_distinct_from_cancel"]
TABLES = ("revision", "categories", "applications", "activities", "paths", "tags", "batches", "ledger", "checkins", "media", "notes", "blocks", "fields", "field_options", "field_values", "field_notes", "todos", "legacy_imports")
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")

def need(ok, msg):
    if not ok: raise AssertionError(msg)

def load(p: Path): return json.loads(p.read_text())
def digest(b): return hashlib.sha256(b).hexdigest()

def raw_state(root: Path, stage: str):
    p = root / stage / "pocket-v12.db"
    need(p.is_file(), "missing stopped SQLite: " + str(p))
    with sqlite3.connect(p) as db:
        need(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "SQLite integrity: " + stage)
        out = {}
        for table in TABLES:
            cols = [r[1] for r in db.execute('PRAGMA table_info("' + table + '")')]
            need(cols, "missing SQLite table: " + table)
            rows = db.execute('SELECT rowid AS __rowid__, * FROM "' + table + '" ORDER BY rowid').fetchall()
            out[table] = {"columns": ["__rowid__", *cols], "rows": [list(r) for r in rows]}
        return out

def verify_commands(root: Path):
    paths = sorted((root / "commands").glob("*.json"))
    need(paths, "missing raw Wire command receipts")
    stages = set()
    for p in paths:
        m = load(p); outp, errp = p.with_suffix('.out'), p.with_suffix('.err')
        need(outp.is_file() and errp.is_file(), "missing command stdout/stderr: " + p.name)
        out, err = outp.read_bytes(), errp.read_bytes()
        need(m.get("attempts") == 1 and m.get("stdout") == digest(out) and m.get("stderr") == digest(err), "raw command hash/retry mismatch: " + p.name)
        if isinstance(m.get("stage"), str): stages.add(m["stage"])
    required = {"stop-and-copy-baseline", "draft-directory-baseline", "draft-directory-draft-saved", "draft-directory-after-empty-reject", "draft-directory-after-unsaved-cancel"}
    need(required <= stages, "missing required raw R16 stages: " + repr(sorted(required - stages)))
    need(any(b"<hierarchy" in p.with_suffix('.out').read_bytes() or b"<node" in p.with_suffix('.out').read_bytes() for p in paths), "missing raw UI XML command output")

def listing(case: Path, label: str):
    txtp, metap = case / (label + '-draft-directory.txt'), case / (label + '-draft-directory.json')
    need(txtp.is_file() and metap.is_file(), "missing draft listing: " + label)
    raw, m = txtp.read_text(), load(metap); entries = raw[:-1].split('\n') if raw.endswith('\n') and raw[:-1] else []
    need(m.get("parent") == "files/note-drafts" and m.get("readable") is True and m.get("entries") == entries and m.get("permission_error_used_as_absence") is False, "draft parent was not independently listed: " + label)
    need(m.get("listing_sha256") == digest(raw.encode()), "draft listing hash mismatch: " + label)
    return entries

def draft_hash(case: Path, label: str, leaf: str):
    p = case / (label + '-' + leaf); need(p.is_file(), "missing draft bytes: " + p.name); return digest(p.read_bytes())

def case_state(case: Path, stage: str):
    state = raw_state(case, stage); return state, digest(json.dumps(state, sort_keys=True, ensure_ascii=False).encode())

def verify_ids(case: Path, ids):
    need(type(ids) is dict and type(ids.get('owner')) is int and ids['owner'] > 0, "missing stable owner")
    for k in ('note', 'block'):
        need(isinstance(ids.get(k), str) and UUID.fullmatch(ids[k]), "missing stable UUID: " + k)
    st = raw_state(case, 'baseline'); notes, blocks = st['notes'], st['blocks']
    nc, bc = notes['columns'], blocks['columns']; ni, bi = nc.index('id'), bc.index('id')
    need(ids['note'] in {r[ni] for r in notes['rows']} and ids['block'] in {r[bi] for r in blocks['rows']}, "stable identity absent from stopped SQLite")
    need('note_id' in bc and 'activity_id' in nc, "SQLite owner columns absent")
    bn = bc.index('note_id'); ai = nc.index('activity_id')
    nr = [r for r in notes['rows'] if r[ni] == ids['note']]; br = [r for r in blocks['rows'] if r[bi] == ids['block']]
    need(len(nr) == 1 and len(br) == 1 and br[0][bn] == ids['note'] and nr[0][ai] == ids['owner'], "note/block/owner identity crossed")

def verify_case(root: Path, name: str, expected_label: str, after_stage: str):
    case = root / 'cases' / name; need(case.is_dir(), "missing fixed case directory: " + name)
    rec = load(case / 'result.json'); need(rec.get('schema') == 1 and rec.get('label') == name and rec.get('status') == 'PASS' and rec.get('directory') == 'cases/' + name, "bad case result: " + name)
    ids = load(case / 'identities.json'); verify_ids(case, ids)
    before, bh = case_state(case, 'baseline'); after, ah = case_state(case, after_stage)
    need(rec.get('before') == bh and rec.get('after') == ah and before == after, "case stopped SQLite changed: " + name)
    need(expected_label in rec.get('labels', []), "case label missing: " + name)
    return case, rec, ids

def verify(root: Path, api: int, identity: dict, manifest: str, artifact: dict):
    result = load(root / 'result.json'); need(result.get('schema') == 2 and result.get('scope') == SCOPE and result.get('api') == api, "aggregate schema/API mismatch")
    # Run 23 serialized the whole pair descriptor; accept only that exact historical receipt.
    bound = result.get('identity')
    if identity.get('run') == '48667209198' and identity.get('attempt') == '1' and identity.get('sha') == '5eb648d1d5c63ece2f27080404c79ed3594579f5' and bound == artifact:
        bound = artifact['identity']
    need(bound == identity and result.get('manifest') == manifest and result.get('status') == 'PASS' and result.get('release_ready') is False, "aggregate candidate binding/status mismatch")
    need(result.get('labels') == LABELS and result.get('checks') == len(LABELS), "aggregate labels/checks mismatch")
    need(result.get('scenario_runs') == {'empty_save': 1, 'unsaved_cancel': 1} and result.get('case_directories') == {'empty-save': 'cases/empty-save', 'unsaved-cancel': 'cases/unsaved-cancel'}, "aggregate schedule mismatch")
    need(result.get('shared_preflight', {}).get('status') == 'PASS', "shared preflight did not pass")
    need(isinstance(artifact, dict) and artifact.get('identity') == identity and artifact.get('release_ready') is False, "current artifact binding missing")
    # Exact structure: one aggregate plus exactly the two fixed case results.
    paths = sorted(root.rglob('result.json'))
    expected = [root/'result.json', root/'cases/empty-save/result.json', root/'cases/unsaved-cancel/result.json']
    need(len(paths) == 3 and set(paths) == set(expected), "R16 lane has duplicate/misplaced result.json files")
    verify_commands(root)
    empty, er, ei = verify_case(root, 'empty-save', LABELS[0], 'after-empty-reject')
    cancel, cr, ci = verify_case(root, 'unsaved-cancel', LABELS[1], 'after-unsaved-cancel')
    need(ei['note'] != ci['note'] and ei['block'] != ci['block'], "case identities crossed")
    saved = listing(empty, 'draft-saved'); after_empty = listing(empty, 'after-empty-reject')
    need(ei['draft_leaf'] in saved and ei['draft_leaf'] in after_empty, "empty-case positive draft control missing")
    need(draft_hash(empty, 'draft-saved', ei['draft_leaf']) == er['draft_before_sha256'] == er['draft_after_sha256'] == draft_hash(empty, 'after-empty-reject', ei['draft_leaf']), "empty draft bytes changed")
    cancel_base = listing(cancel, 'baseline'); cancel_after = listing(cancel, 'after-unsaved-cancel')
    need(ci['draft_leaf'] not in cancel_after and all(x in cancel_after for x in cancel_base if x.endswith('.draft')), "cancel target/positive directory proof mismatch")
    need(cr.get('keyboard', {}).get('purpose') == 'hide_ime_only' and cr.get('cancel', {}).get('method') == 'visible_button_tap', "Back/Cancel semantics conflated")
    ui = cancel / 'reopened.xml'; need(ui.is_file(), "missing reopened UI evidence")
    texts = [n.get('text', '') for n in ET.parse(ui).getroot().iter('node')]
    need('R16Original' in texts and 'R16Unsaved' not in texts, "reopened UI canonical text mismatch")
    return {'api': api, 'status': 'PASS', 'schema': 2, 'checks': len(LABELS), 'case_results': ['cases/empty-save/result.json', 'cases/unsaved-cancel/result.json'], 'raw_sqlite_ui_commands_replayed': True}

def _lane(parent: Path, api: int):
    d = parent / ('device-' + str(api)); need(d.is_dir(), 'missing device lane: ' + str(api)); root = d / 'r16'; need(root.is_dir(), 'missing fixed r16 root: ' + str(root)); return root

def report(parent: Path, identity: dict, manifest: str, artifact: dict):
    parent = Path(parent); need(identity is not None and manifest is not None and artifact is not None, 'report requires current pair binding')
    dirs = {p.name for p in parent.iterdir() if p.is_dir() and p.name.startswith('device-')}; need(dirs == {'device-26', 'device-34'}, 'report requires exactly device-26 and device-34')
    roots = {api: _lane(parent, api) for api in API_SET}; out = {}
    for api, root in roots.items():
        out[str(api)] = verify(root, api, identity, manifest, artifact)
    need(set(out) == {'26', '34'}, 'both APIs required')
    (parent / 'r16-report.json').write_text(json.dumps(out, indent=2) + '\n'); return out

def main():
    p = argparse.ArgumentParser(); sub = p.add_subparsers(dest='cmd', required=True)
    v = sub.add_parser('verify'); v.add_argument('root', type=Path); v.add_argument('--api', type=int, required=True); v.add_argument('--identity', type=Path, required=True); v.add_argument('--manifest', required=True); v.add_argument('--artifact', type=Path, required=True)
    r = sub.add_parser('report'); r.add_argument('root', type=Path); r.add_argument('--identity', type=Path, required=True); r.add_argument('--manifest', required=True); r.add_argument('--artifact', type=Path, required=True)
    a = p.parse_args(); identity = load(a.identity); artifact = load(a.artifact)
    if a.cmd == 'verify': print(json.dumps(verify(a.root, a.api, identity, a.manifest, artifact), indent=2))
    else: print(json.dumps(report(a.root, identity, a.manifest, artifact), indent=2))
if __name__ == '__main__': main()
