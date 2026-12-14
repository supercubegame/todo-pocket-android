#!/usr/bin/env python3
"""Portable postbuild verifier for the unified Task64+Task66 campaign.

This tool consumes files already produced by a build/device runner.  It never
runs Gradle, adb, CI, or remote work.  ``simulate`` creates explicitly labeled
SIMULATION bytes/raw streams solely to exercise the verifier and its negative
controls; simulation can never be reported as device PASS.
"""
from __future__ import annotations
import argparse, hashlib, json, re, shutil, subprocess
from pathlib import Path
from typing import Any

APP_PACKAGE = "com.supercubegame.pockettodo.v12.preview"
TEST_PACKAGE = APP_PACKAGE + ".test"
COMPONENT = TEST_PACKAGE + "/com.supercubegame.pockettodo.Task6466UnifiedInstrumentation"
APIS = (26, 34)
SUITES = ("task64", "task66")
JOBS = tuple((suite, api) for api in APIS for suite in SUITES)
HEX40 = re.compile(r"^[0-9a-f]{40}$")
HEX32 = re.compile(r"^[0-9a-f]{32}$")
RUN = re.compile(r"^[0-9]{1,20}$")
ATTEMPT = re.compile(r"^[1-9][0-9]{0,3}$")
MEASURE = re.compile(r"^TASK66_MEASURE label=([A-Za-z0-9_]+) count=([0-9]+) rows=([0-9:,-]*)$")
EXPECTED_MEASURED_ROWS = {
    "initial_real_repository_query": [(100,500),(101,300)],
    "business_close_reopen_retains_query": [(100,500),(101,300)],
    "partial_receipt_keeps_activity_match_and_updates_live_total": [(100,460),(101,300)],
    "full_settlement_removes_only_fully_settled_activity": [(101,300)],
    "rename_follows_category_ID_not_name": [(100,500),(101,300)],
    "outstanding_query_remains_live_after_receipt": [(100,400),(101,300)],
    "new_matching_activity_appears_on_live_query": [(100,400),(101,300),(104,600)],
    "non_outstanding_view_includes_active_settled_or_pending_rows": [(100,400),(101,300),(104,600)],
    "undo_restores_live_query": [(100,500),(101,300)],
}

class ReportError(Exception): pass

def fail(msg: str) -> None: raise ReportError(msg)
def need(ok: bool, msg: str) -> None:
    if not ok: fail(msg)
def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""): h.update(block)
    return h.hexdigest()
def rel(path: Path, root: Path) -> str:
    try: return str(path.resolve().relative_to(root.resolve()))
    except ValueError: fail(f"path escapes campaign root: {path}")
def load_json(path: Path) -> dict[str, Any]:
    try: value=json.loads(path.read_text())
    except Exception as e: fail(f"invalid JSON {path}: {e}")
    need(isinstance(value,dict), f"JSON object required: {path}")
    return value

def expected_job(suite: str, api: int) -> str: return f"{suite}-api{api}"
def fixture_for(suite: str, api: int, nonce: str) -> str:
    return f"task66-task66-api{api}-{nonce}" if suite == "task66" else ""
def command_args(suite: str, api: int, pair: dict[str,Any]) -> list[str]:
    nonce=pair["pair_nonce"]
    out=["adb","-s",f"emulator-api{api}","shell","am","instrument","-w","-r",
         "-e","suite",suite,"-e","expectedApi",str(api),"-e","sourceCommit",pair["source_commit"],
         "-e","sourceTree",pair["source_tree"],"-e","pairNonce",nonce,"-e","runId",pair["run_id"],
         "-e","runAttempt",pair["run_attempt"],"-e","nonce",f"{nonce}-{api}"]
    if suite == "task66": out += ["-e","fixture",fixture_for(suite,api,nonce)]
    return out+[COMPONENT]

def validate_pair(root: Path, output: Path) -> dict[str,Any]:
    pair=load_json(output/"pair.json")
    need(pair.get("schema")==2, "pair schema must be 2")
    need(pair.get("mode") in ("ACTUAL","SIMULATION"), "pair mode must be ACTUAL or SIMULATION")
    for key in ("source_commit","source_tree"):
        need(isinstance(pair.get(key),str) and HEX40.fullmatch(pair[key]), f"invalid {key}")
    need(HEX32.fullmatch(str(pair.get("pair_nonce",""))) is not None, "invalid pair nonce")
    need(RUN.fullmatch(str(pair.get("run_id",""))) is not None, "invalid run id")
    need(ATTEMPT.fullmatch(str(pair.get("run_attempt",""))) is not None, "invalid run attempt")
    need(pair.get("app_package")==APP_PACKAGE and pair.get("test_package")==TEST_PACKAGE, "wrong app/test package pair")
    arts={}
    for role in ("app","android_test"):
        item=pair.get("artifacts",{}).get(role,{})
        p=item.get("path",""); need(isinstance(p,str) and not Path(p).is_absolute(), f"{role} path must be relative")
        path=root/p; need(path.is_file(), f"{role} artifact missing: {p}")
        digest=sha(path); need(digest==item.get("sha256"), f"{role} artifact hash mismatch")
        arts[role]={"path":p,"sha256":digest,"bytes":path.stat().st_size}
    need(pair.get("jobs")==[{"suite":s,"api":a,"job_id":expected_job(s,a)} for a in APIS for s in SUITES], "pair jobs are not exactly four suite/API jobs")
    need(pair.get("workers")==[{"worker_id":"worker-"+expected_job(s,a),"job_id":expected_job(s,a),"suite":s,"api":a,"clean":True} for a in APIS for s in SUITES], "pair workers are not four clean exact-suite/API workers")
    return pair

def parse_dispatch(raw: str, suite: str, api: int, pair: dict[str,Any]) -> None:
    line=next((x for x in raw.splitlines() if x.startswith("TASK6466_DISPATCH ")),"")
    expected=(f"TASK6466_DISPATCH suite={suite} api={api} pairNonce={pair['pair_nonce']} "
              f"sourceCommit={pair['source_commit']} sourceTree={pair['source_tree']}")
    need(line==expected, f"dispatcher identity/printed values mismatch for {suite}/API{api}")

EXPECTED_PLAN_BALANCES = ['TASK66_BALANCE plan=plan-100-a planned=300 received=40 expired=0 pending=260', 'TASK66_BALANCE plan=plan-100-a planned=300 received=300 expired=0 pending=0', 'TASK66_BALANCE plan=plan-100-b planned=200 received=0 expired=0 pending=200', 'TASK66_BALANCE plan=plan-100-b planned=200 received=200 expired=0 pending=0']

def parse_task66(raw: str, suite: str, api: int, pair: dict[str,Any]) -> dict[str,Any]:
    lines=raw.splitlines()
    json_lines=[x[len("TASK66_ANDROID "):] for x in lines if x.startswith("TASK66_ANDROID ")]
    need(len(json_lines)==1, f"expected one TASK66_ANDROID JSON for API{api}")
    try: evidence=json.loads(json_lines[0])
    except Exception as e: fail(f"invalid TASK66_ANDROID JSON API{api}: {e}")
    expected_fixture=fixture_for(suite,api,pair["pair_nonce"])
    for key,value in (("schema",1),("status","PASS"),("source_head",pair["source_commit"]),("source_tree",pair["source_tree"]),
                      ("run",pair["run_id"]),("attempt",pair["run_attempt"]),("api",api),("fixture",expected_fixture)):
        need(evidence.get(key)==value, f"TASK66_ANDROID {key} mismatch API{api}: {evidence.get(key)!r}")
    need(isinstance(evidence.get("checks"),int) and evidence["checks"]>0, f"TASK66_ANDROID checks missing API{api}")
    need(evidence.get("first_errors") in ("", "{}"), f"TASK66_ANDROID first_errors nonempty API{api}")
    balances=[line for line in lines if line.startswith("TASK66_BALANCE")]
    need(balances==EXPECTED_PLAN_BALANCES, f"Task66 per-plan balances differ or are missing/duplicated API{api}")
    measured=[]
    for line in lines:
        if not line.startswith("TASK66_MEASURE "): continue
        prefix, sep, rest = line.partition(" count=")
        aliases = {"TASK66_MEASURE label=business_close/reopen_retains_query": "TASK66_MEASURE label=business_close_reopen_retains_query",
                   "TASK66_MEASURE label=non-outstanding_view_includes_active_settled_or_pending_rows": "TASK66_MEASURE label=non_outstanding_view_includes_active_settled_or_pending_rows"}
        m=MEASURE.fullmatch(aliases.get(prefix,prefix)+sep+rest)
        need(m is not None, f"malformed Task66 measurement API{api}")
        rows=[] if not m.group(3) else [(int(x.split(":")[0]),int(x.split(":")[1])) for x in m.group(3).split(",")]
        need(int(m.group(2))==len(rows), f"measured count mismatch {m.group(1)} API{api}")
        measured.append({"label":m.group(1),"count":int(m.group(2)),"rows":rows})
    need(len(measured)==len(EXPECTED_MEASURED_ROWS), f"expected {len(EXPECTED_MEASURED_ROWS)} measured Task66 result lines, found {len(measured)} API{api}")
    need({x["label"] for x in measured}==set(EXPECTED_MEASURED_ROWS), f"measured labels mismatch API{api}")
    for item in measured:
        need(item["rows"]==EXPECTED_MEASURED_ROWS[item["label"]], f"measured rows mismatch {item['label']} API{api}")
    need(all(len({row[0] for row in x["rows"]})==x["count"] for x in measured), f"measured duplicate IDs API{api}")
    need("PROCESS_KILL NOT_RUN" in raw and "ACTUAL_UI NOT_RUN" in raw, f"Task66 explicit not-run markers missing API{api}")
    return {"evidence":evidence,"measured":measured}

def parse_task64(raw: str, suite: str, api: int, pair: dict[str,Any]) -> None:
    scope=next((x for x in raw.splitlines() if x.startswith("TASK64_DEVICE_SCOPE ")),"")
    required=(f"TASK64_DEVICE_SCOPE api={api} expectedApi={api} hardware=ranchu sourceCommit={pair['source_commit']} "
              f"sourceTree={pair['source_tree']} pairNonce={pair['pair_nonce']} laneNonce={pair['pair_nonce']}-{api} "
              f"runId={pair['run_id']} runAttempt={pair['run_attempt']} asset_context=test_apk target_context=activity")
    need(scope==required, f"Task64 printed scope mismatch API{api}")
    need("TASK64_PHASE asset_context=test_apk target_context=activity ui_thread=true PASS" in raw, f"Task64 phase marker missing API{api}")
    need("TASK64_DEVICE_RESULT PASS" in raw, f"Task64 device result missing API{api}")

def verify_job(root: Path, output: Path, pair: dict[str,Any], suite: str, api: int) -> dict[str,Any]:
    job_id=expected_job(suite,api); path=output/f"job-{job_id}.json"; need(path.is_file(), f"missing job report {job_id}")
    report=load_json(path)
    worker=report.get("worker",{})
    need(worker=={"worker_id":"worker-"+job_id,"job_id":job_id,"suite":suite,"api":api,"clean":True}, f"{job_id} worker is not clean or exact suite/API")
    for key,value in (("schema",2),("job_id",job_id),("suite",suite),("api",api),("status","PASS"),("mode",pair["mode"]),
                      ("source_commit",pair["source_commit"]),("source_tree",pair["source_tree"]),("pair_nonce",pair["pair_nonce"]),
                      ("run_id",pair["run_id"]),("run_attempt",pair["run_attempt"]),("app_sha256",pair["artifacts"]["app"]["sha256"]),
                      ("android_test_sha256",pair["artifacts"]["android_test"]["sha256"])):
        need(report.get(key)==value, f"{job_id} report {key} mismatch")
    command=report.get("command"); need(command==command_args(suite,api,pair), f"{job_id} command semantics mismatch")
    raw_name=report.get("raw_evidence"); need(isinstance(raw_name,str) and not Path(raw_name).is_absolute(), f"{job_id} raw path not relative")
    raw=output/raw_name; need(raw.is_file(), f"{job_id} raw evidence missing")
    need(report.get("raw_sha256")==sha(raw), f"{job_id} raw hash mismatch")
    parse_dispatch(raw.read_text(),suite,api,pair)
    need(f"TASK6466_RESULT suite={suite} PASS" in raw.read_text(), f"{job_id} combined result missing")
    measured=None
    if suite=="task66": measured=parse_task66(raw.read_text(),suite,api,pair)
    else: parse_task64(raw.read_text(),suite,api,pair)
    installed=report.get("installed_readback",{})
    for role in ("app","android_test"):
        p=installed.get(role,""); need(isinstance(p,str) and not Path(p).is_absolute(), f"{job_id} {role} readback path not relative")
        rb=output/p; need(rb.is_file(), f"{job_id} {role} installed readback missing")
        digest=sha(rb); need(digest==pair["artifacts"][role]["sha256"], f"{job_id} {role} installed bytes differ from sealed pair")
        need(report.get("installed_sha256",{}).get(role)==digest, f"{job_id} {role} readback hash metadata mismatch")
    return {"job_id":job_id,"suite":suite,"api":api,"status":"PASS","measured":measured}

def producer_command_args(lane: str, serial: str, pair: dict[str,Any]) -> list[str]:
    suite, api = lane.split("-api")
    nonce = pair["pair_nonce"]
    args = ["adb", "-s", serial, "shell", "am", "instrument", "-w", "-r",
            "-e", "suite", suite, "-e", "expectedApi", api,
            "-e", "sourceCommit", pair["source_commit"], "-e", "sourceTree", pair["source_tree"],
            "-e", "pairNonce", nonce, "-e", "runId", pair["run_id"],
            "-e", "runAttempt", pair["run_attempt"], "-e", "nonce", nonce + "-" + api]
    if suite == "task66": args += ["-e", "fixture", f"task66-{lane}-{nonce}"]
    return args + [COMPONENT]

def validate_actual_pair(root: Path, output: Path) -> dict[str,Any]:
    pair=load_json(output/"pair.json")
    need(pair.get("schema")==2 and pair.get("mode")=="ACTUAL", "producer pair must be schema 2 ACTUAL")
    for key in ("source_commit","source_tree"):
        need(isinstance(pair.get(key),str) and HEX40.fullmatch(pair[key]), f"invalid {key}")
    need(HEX32.fullmatch(str(pair.get("pair_nonce",""))) is not None, "invalid pair nonce")
    need(RUN.fullmatch(str(pair.get("run_id",""))) is not None, "invalid run id")
    need(ATTEMPT.fullmatch(str(pair.get("run_attempt",""))) is not None, "invalid run attempt")
    need(pair.get("app_package")==APP_PACKAGE and pair.get("test_package")==TEST_PACKAGE, "wrong app/test package pair")
    if (root / ".git").exists():
        try:
            actual_commit=subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],text=True).strip()
            actual_tree=subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD^{tree}"],text=True).strip()
        except Exception as e: fail(f"unable to resolve relocated source identity: {e}")
        need(pair["source_commit"]==actual_commit and pair["source_tree"]==actual_tree, "coherent source identity does not match relocated root")
    for role in ("app","android_test"):
        item=pair.get(role,{})
        path=item.get("path","");need(isinstance(path,str) and not Path(path).is_absolute(), f"{role} artifact path must be relative")
        artifact=root/path;need(artifact.is_file(), f"{role} artifact missing")
        need(sha(artifact)==item.get("sha256"), f"{role} artifact hash mismatch")
    expected=[{"suite":lane.split("-api")[0],"api":int(lane.split("-api")[1]),"job_id":lane} for lane in ("task64-api26","task66-api26","task64-api34","task66-api34")]
    need(pair.get("jobs")==expected, "producer pair jobs are not exactly four")
    need(pair.get("workers")==[{"worker_id":"worker-"+j["job_id"],"job_id":j["job_id"],"suite":j["suite"],"api":j["api"],"clean":True} for j in expected], "producer workers are not four clean exact lanes")
    lanes=pair.get("lanes",[]);need(len(lanes)==4 and {x.get("lane") for x in lanes}=={j["job_id"] for j in expected}, "producer lane assignments duplicated or missing")
    serials=[x.get("serial") for x in lanes];need(len(set(serials))==4, "producer serials are not four unique local devices")
    return pair

def verify_producer_lane(root: Path, output: Path, pair: dict[str,Any], lane: str) -> dict[str,Any]:
    path=output/"lanes"/lane/"lane.json";need(path.is_file(), f"missing producer lane report {lane}")
    report=load_json(path);suite,api=lane.split("-api");api=int(api)
    serial=report.get("serial")
    for key,value in (("schema",2),("lane",lane),("suite",suite),("api",api),("status","PASS"),("pair_nonce",pair["pair_nonce"]),
                      ("source_commit",pair["source_commit"]),("source_tree",pair["source_tree"]),("run_id",pair["run_id"]),("run_attempt",pair["run_attempt"]),
                      ("fixture",f"task66-{lane}-{pair['pair_nonce']}" if suite=="task66" else ""),
                      ("app_sha256",pair["app"]["sha256"]),("android_test_sha256",pair["android_test"]["sha256"])):
        need(report.get(key)==value, f"{lane} report {key} mismatch")
    need(report.get("worker")=={"worker_id":"worker-"+lane,"lane":lane,"suite":suite,"api":api,"clean":True}, f"{lane} worker mismatch")
    need(report.get("command")==producer_command_args(lane,serial,pair), f"{lane} producer command mismatch")
    raw_name=report.get("raw_evidence");need(isinstance(raw_name,str) and not Path(raw_name).is_absolute(), f"{lane} raw path not relative")
    raw=output/raw_name;need(raw.is_file(), f"{lane} raw output missing");need(report.get("raw_sha256")==sha(raw),f"{lane} raw output hash mismatch")
    text=raw.read_text(errors="replace")
    parse_dispatch(text,suite,api,pair);need(f"TASK6466_RESULT suite={suite} PASS" in text,f"{lane} PASS marker missing")
    if suite=="task66": parse_task66(text,suite,api,pair)
    else: parse_task64(text,suite,api,pair)
    installed=report.get("installed_readback",{});need(set(installed)=={"app","android_test"},f"{lane} installed readback roles missing")
    for role in ("app","android_test"):
        item=installed[role];relpath=item.get("path","");need(isinstance(relpath,str) and not Path(relpath).is_absolute(),f"{lane} {role} readback path not relative")
        rb=output/relpath;need(rb.is_file(),f"{lane} {role} installed readback missing")
        need(sha(rb)==pair[role]["sha256"],f"{lane} {role} readback differs from sealed artifact")
        need(item.get("sha256")==sha(rb) and report.get("installed_sha256",{}).get(role)==sha(rb),f"{lane} {role} readback hash metadata mismatch")
        need(item.get("package")== (APP_PACKAGE if role=="app" else TEST_PACKAGE),f"{lane} {role} package identity mismatch")
        need(item.get("remote_path"),f"{lane} {role} pm path missing")
    return {"job_id":lane,"suite":suite,"api":api,"serial":serial,"status":"PASS"}

def producer_report(root: Path, output: Path) -> dict[str,Any]:
    pair=validate_actual_pair(root,output);errors=[];statuses=[]
    try: lanes_doc=json.loads((output/"lanes.json").read_text())
    except Exception as e: fail(f"invalid producer lanes.json: {e}")
    need(isinstance(lanes_doc,list),"producer lanes.json must be an array")
    ids=[x.get("lane") for x in lanes_doc];expected=[j["job_id"] for j in pair["jobs"]]
    if len(ids)!=4 or set(ids)!=set(expected) or len(set(ids))!=4:
        raise ReportError("producer lanes.json has missing or duplicate lane output")
    for lane in expected:
        try: statuses.append(verify_producer_lane(root,output,pair,lane))
        except ReportError as e: statuses.append({"job_id":lane,"status":"FAIL","error":str(e)});errors.append(f"{lane}: {e}")
    result={"schema":3,"status":"PASS" if not errors else "FAIL","acceptance_class":"HOST_ONLY","host_only":True,"mode":"ACTUAL","pair":pair,"jobs":statuses,"errors":errors}
    (output/"postbuild-report.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    return result

def report(root: Path, output: Path) -> dict[str,Any]:
    if (output / "lanes.json").is_file():
        try:
            return producer_report(root, output)
        except ReportError as e:
            result={"schema":3,"status":"FAIL","acceptance_class":"HOST_ONLY","host_only":True,"mode":"ACTUAL","jobs":[],"errors":[str(e)]}
            (output/"postbuild-report.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
            return result
    pair=validate_pair(root,output); statuses=[]; errors=[]
    for suite,api in JOBS:
        try: statuses.append(verify_job(root,output,pair,suite,api))
        except ReportError as e: statuses.append({"job_id":expected_job(suite,api),"suite":suite,"api":api,"status":"FAIL","error":str(e)}); errors.append(f"{expected_job(suite,api)}: {e}")
    # Independent common-byte proof across all four job reports/readbacks.
    hashes=[]
    for suite,api in JOBS:
        p=output/f"job-{expected_job(suite,api)}.json"
        if p.is_file():
            j=load_json(p); hashes.append((j.get("app_sha256"),j.get("android_test_sha256")))
    if len(hashes)==4 and len(set(hashes))!=1: errors.append("job reports do not share common sealed app/test hashes")
    result={"schema":2,"status":"PASS" if not errors and len(statuses)==4 else "FAIL","acceptance_class":"HOST_ONLY","mode":pair["mode"],"host_only":True,"pair":pair,"jobs":statuses,"errors":errors}
    (output/"report.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    return result

def write_raw(output: Path, pair: dict[str,Any], suite: str, api: int) -> Path:
    fixture=fixture_for(suite,api,pair["pair_nonce"])
    lines=[f"SIMULATION RAW_POSITIVE suite={suite} api={api} -- not device evidence",
           f"TASK6466_DISPATCH suite={suite} api={api} pairNonce={pair['pair_nonce']} sourceCommit={pair['source_commit']} sourceTree={pair['source_tree']}"]
    if suite=="task64":
        lines += [f"TASK64_DEVICE_SCOPE api={api} expectedApi={api} hardware=ranchu sourceCommit={pair['source_commit']} sourceTree={pair['source_tree']} pairNonce={pair['pair_nonce']} laneNonce={pair['pair_nonce']}-{api} runId={pair['run_id']} runAttempt={pair['run_attempt']} asset_context=test_apk target_context=activity",
                  "TASK64_PHASE asset_context=test_apk target_context=activity ui_thread=true PASS","TASK64_DEVICE_RESULT PASS"]
    else:
        evidence={"schema":1,"status":"PASS","source_head":pair["source_commit"],"source_tree":pair["source_tree"],"run":pair["run_id"],"attempt":pair["run_attempt"],"api":api,"fixture":fixture,"checks":42,"process_kill":"NOT_RUN","actual_ui":"NOT_RUN","first_errors":""}
        lines.append("TASK66_ANDROID "+json.dumps(evidence,separators=(",",":")))
        lines.extend(EXPECTED_PLAN_BALANCES)
        rows=[("initial_real_repository_query",[(100,500),(101,300)]),("business_close_reopen_retains_query",[(100,500),(101,300)]),("partial_receipt_keeps_activity_match_and_updates_live_total",[(100,460),(101,300)]),("full_settlement_removes_only_fully_settled_activity",[(101,300)]),("rename_follows_category_ID_not_name",[(100,500),(101,300)]),("outstanding_query_remains_live_after_receipt",[(100,400),(101,300)]),("new_matching_activity_appears_on_live_query",[(100,400),(101,300),(104,600)]),("non_outstanding_view_includes_active_settled_or_pending_rows",[(100,400),(101,300),(104,600)]),("undo_restores_live_query",[(100,500),(101,300)])]
        for label,rows2 in rows: lines.append("TASK66_MEASURE label="+label+" count="+str(len(rows2))+" rows="+",".join(f"{i}:{v}" for i,v in rows2))
        lines += ["PROCESS_KILL NOT_RUN: simulation of dispatcher stream","ACTUAL_UI NOT_RUN: simulation of dispatcher stream"]
    lines.append(f"TASK6466_RESULT suite={suite} PASS")
    p=output/f"raw-{expected_job(suite,api)}.txt"; p.write_text("\n".join(lines)+"\n"); return p

def simulate(base: Path, output: Path, commit: str, tree: str, nonce: str, run_id: str, attempt: str) -> dict[str,Any]:
    need(HEX40.fullmatch(commit) is not None and HEX40.fullmatch(tree) is not None,"simulation source IDs invalid")
    need(HEX32.fullmatch(nonce) is not None,"simulation nonce invalid")
    output.mkdir(parents=True,exist_ok=True); simroot=output/"simulation-root"; simroot.mkdir(exist_ok=True)
    app=simroot/"build/outputs/apk/debug/app-debug.apk"; test=simroot/"build/outputs/apk/androidTest/debug/app-debug-androidTest.apk"; app.parent.mkdir(parents=True,exist_ok=True);test.parent.mkdir(parents=True,exist_ok=True)
    app.write_bytes(b"SIMULATION_APP_BYTES_TASK6466\n");test.write_bytes(b"SIMULATION_TEST_BYTES_TASK6466\n")
    pair={"schema":2,"mode":"SIMULATION","source_commit":commit,"source_tree":tree,"pair_nonce":nonce,"run_id":run_id,"run_attempt":attempt,"app_package":APP_PACKAGE,"test_package":TEST_PACKAGE,
          "artifacts":{"app":{"path":rel(app,simroot),"sha256":sha(app)},"android_test":{"path":rel(test,simroot),"sha256":sha(test)}},"jobs":[{"suite":s,"api":a,"job_id":expected_job(s,a)} for a in APIS for s in SUITES],
          "workers":[{"worker_id":"worker-"+expected_job(s,a),"job_id":expected_job(s,a),"suite":s,"api":a,"clean":True} for a in APIS for s in SUITES]}
    (output/"pair.json").write_text(json.dumps(pair,indent=2,sort_keys=True)+"\n")
    for suite,api in JOBS:
        raw=write_raw(output,pair,suite,api)
        for role,src in (("app",app),("android_test",test)):
            dest=output/"readback"/expected_job(suite,api)/("app.apk" if role=="app" else "android-test.apk");dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(src,dest)
        report_data={"schema":2,"mode":"SIMULATION","status":"PASS","job_id":expected_job(suite,api),"worker":{"worker_id":"worker-"+expected_job(suite,api),"job_id":expected_job(suite,api),"suite":suite,"api":api,"clean":True},"suite":suite,"api":api,"pair_nonce":nonce,"source_commit":commit,"source_tree":tree,"run_id":run_id,"run_attempt":attempt,"app_sha256":sha(app),"android_test_sha256":sha(test),"raw_evidence":raw.name,"raw_sha256":sha(raw),"process_exit":0,"command":command_args(suite,api,pair),"installed_readback":{"app":rel(output/"readback"/expected_job(suite,api)/"app.apk",output),"android_test":rel(output/"readback"/expected_job(suite,api)/"android-test.apk",output)},"installed_sha256":{"app":sha(app),"android_test":sha(test)}}
        (output/f"job-{expected_job(suite,api)}.json").write_text(json.dumps(report_data,indent=2,sort_keys=True)+"\n")
    return report(simroot,output)

def controls(output: Path) -> None:
    full=load_json(output/"report.json");need(full["status"]=="PASS" and full["host_only"],"simulation positive must be HOST_ONLY PASS")
    wrong=output.parent/(output.name+"-wrong-package");shutil.copytree(output,wrong,dirs_exist_ok=True)
    wrong_pair=load_json(wrong/"pair.json");wrong_pair["app_package"]="com.supercubegame.pockettodo.v12";(wrong/"pair.json").write_text(json.dumps(wrong_pair,indent=2,sort_keys=True)+"\n")
    try: report(wrong/"simulation-root",wrong)
    except ReportError as e:
        need("wrong app/test package pair" in str(e),"wrong package pair was not rejected")
        (wrong/"report.json").write_text(json.dumps({"schema":2,"status":"FAIL","mode":"SIMULATION","host_only":True,"errors":[str(e)]},indent=2,sort_keys=True)+"\n")
    else: fail("wrong package pair unexpectedly accepted")
    (wrong/"controls.txt").write_text("HOST_CONTROL wrong_package_pair=REJECT\n")
    printed=output.parent/(output.name+"-printed-mismatch");shutil.copytree(output,printed,dirs_exist_ok=True)
    raw_path=printed/"raw-task66-api26.txt";raw=raw_path.read_text().replace("rows=100:400,101:300,104:600","rows=100:400,101:300,104:601",1);raw_path.write_text(raw)
    printed_job=load_json(printed/"job-task66-api26.json");printed_job["raw_sha256"]=sha(raw_path);(printed/"job-task66-api26.json").write_text(json.dumps(printed_job,indent=2,sort_keys=True)+"\n")
    printed_result=report(printed/"simulation-root",printed);need(printed_result["status"]=="FAIL" and any("measured rows mismatch" in x for x in printed_result["errors"]),"printed measured value mismatch was not rejected")
    (printed/"controls.txt").write_text("HOST_CONTROL printed_measure_mismatch=REJECT\n")
    missing=output.parent/(output.name+"-missing-one");shutil.copytree(output,missing,dirs_exist_ok=True);(missing/"job-task66-api34.json").unlink()
    # Keep three checked statuses instead of collapsing missing to success.
    result=report(missing/"simulation-root",missing)
    need(result["status"]=="FAIL","missing-one simulation must fail aggregate")
    statuses={x["job_id"]:x["status"] for x in result["jobs"]};need(statuses.get("task64-api26")=="PASS" and statuses.get("task64-api34")=="PASS" and statuses.get("task66-api26")=="PASS","three independent checked statuses were not retained")
    (missing/"controls.txt").write_text("HOST_CONTROL missing_one=task66-api34 retained_checked=3 aggregate=FAIL missing_not_pass=PASS\n")
    (output/"controls.txt").write_text("HOST_CONTROL simulation_positive=HOST_ONLY_PASS wrong_package=REJECT printed_measure_mismatch=REJECT missing_one=FAIL_retains_three_checked\n")

def main() -> int:
    ap=argparse.ArgumentParser();sub=ap.add_subparsers(dest="cmd",required=True)
    s=sub.add_parser("simulate");s.add_argument("--output",type=Path,required=True);s.add_argument("--source-commit",required=True);s.add_argument("--source-tree",required=True);s.add_argument("--pair-nonce",required=True);s.add_argument("--run-id",required=True);s.add_argument("--run-attempt",required=True)
    r=sub.add_parser("report");r.add_argument("--root",type=Path,required=True);r.add_argument("--output",type=Path,required=True)
    c=sub.add_parser("controls");c.add_argument("--output",type=Path,required=True)
    args=ap.parse_args()
    try:
        if args.cmd=="simulate": result=simulate(args.output.parent,args.output,args.source_commit,args.source_tree,args.pair_nonce,args.run_id,args.run_attempt);print(json.dumps({"status":result["status"],"mode":result["mode"],"host_only":result["host_only"]},sort_keys=True));return 0
        if args.cmd=="report": result=report(args.root,args.output);print(json.dumps({"status":result["status"],"mode":result["mode"],"host_only":result["host_only"],"errors":result["errors"]},sort_keys=True));return 0 if result["status"]=="PASS" else 2
        controls(args.output);print("TASK6466_HOST_CONTROLS simulation_positive=HOST_ONLY_PASS missing_one=three_checked_FAIL PASS");return 0
    except ReportError as e: print(f"TASK6466_POSTBUILD FAIL {e}");return 2
if __name__=="__main__": raise SystemExit(main())
