#!/usr/bin/env python3
"""Strict #09/#51 postbuild lane.

Build is opt-in and external-Gradle-only; this module never builds during host
selftest. Android workers consume one sealed APK pair and retain all case output.
SIMULATION output uses real bytes and SHA-256 values, never marker hashes.
"""
from __future__ import annotations
import argparse, concurrent.futures, hashlib, json, os, re, shutil, subprocess, tempfile, time, urllib.parse
from pathlib import Path
from typing import Any

SCHEMA="TASK0951_POSTBUILD_VERDICT_V2"
CASES=("full_roundtrip_populated_schema2","reject_missing_media_preserves_target","reject_corrupt_media_preserves_target","reject_stale_target_after_prepare")
APIS=(26,34)
APP_PACKAGE="com.supercubegame.pockettodo.v12.preview"
TEST_PACKAGE=APP_PACKAGE+".test"
RUNNER_DEFAULT=TEST_PACKAGE+"/com.supercubegame.pockettodo.ActivityStepArchiveDeviceTest"
REQUIRED_PROPERTY="-PpocketStepArchiveRunner=true"
REQUIRED_TASKS=("assembleDebug","assembleDebugAndroidTest")
HEX64=re.compile(r"^[0-9a-f]{64}$")
HEX40=re.compile(r"^[0-9a-f]{40}$")
ROOT=Path(__file__).resolve().parents[1]
POINTER=Path("/home/user/work/task0951-device-join")


def now(): return time.time_ns()
def sha_bytes(b:bytes)->str: return hashlib.sha256(b).hexdigest()
def sha_file(p:Path)->str:
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
    return h.hexdigest()
def canon(x:Any)->bytes: return (json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\n").encode()
def write_json(p:Path,x:Any): p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(canon(x))
def bad(s): raise RuntimeError(s)
def valid_hash(x): return isinstance(x,str) and bool(HEX64.fullmatch(x))
def valid_git(x): return isinstance(x,str) and bool(HEX40.fullmatch(x))
def positive_int(x): return isinstance(x,int) and x>0


def source_meta(source:Path)->dict[str,Any]:
    source=source.resolve()
    if not (source/".git").exists(): bad("source is not a git worktree: "+str(source))
    status=subprocess.check_output(["git","-C",str(source),"status","--porcelain=v1","--untracked-files=no"],text=True)
    if status: bad("source worktree is not clean: "+status)
    commit=subprocess.check_output(["git","-C",str(source),"rev-parse","HEAD"],text=True).strip()
    tree=subprocess.check_output(["git","-C",str(source),"rev-parse","HEAD^{tree}"],text=True).strip()
    return {"path":str(source),"commit":commit,"tree":tree,"status":"clean","pointer":str(POINTER),"joined_source":True}


def apk_roots(source:Path)->tuple[Path,Path]: return source/"build/outputs/apk/debug",source/"build/outputs/apk/androidTest/debug"
def exactly_one_apk(folder:Path,role:str)->Path:
    if not folder.is_dir(): bad("missing "+role+" APK output directory: "+str(folder))
    hits=sorted(folder.glob("*.apk"))
    if len(hits)!=1: bad("expected exactly one fresh "+role+" APK, found "+str([p.name for p in hits]))
    return hits[0]


def seal_pair(app:Path,test:Path,out:Path,source:Path,run_id:str|None=None)->dict[str,Any]:
    source=source.resolve();meta=source_meta(source)
    ad,td=apk_roots(source)
    expected_app=exactly_one_apk(ad,"app");expected_test=exactly_one_apk(td,"test")
    if app.resolve()!=expected_app.resolve() or test.resolve()!=expected_test.resolve(): bad("APK inputs must be the sole exact root output APKs")
    if app.resolve()==test.resolve(): bad("app and test APK must differ")
    run_id=run_id or (os.environ.get("TASK0951_RUN_ID") or (str(now())+"-"+meta["commit"][:12]))
    x={"schema":"TASK0951_SEALED_PAIR_V2","source":meta,"run_id":run_id,"build":{"gradle":"8.9","property":REQUIRED_PROPERTY,"tasks":list(REQUIRED_TASKS)},"pair_roles":["app","test"],
       "app":{"path":str(app.resolve()),"sha256":sha_file(app),"bytes":app.stat().st_size,"package":APP_PACKAGE},"test":{"path":str(test.resolve()),"sha256":sha_file(test),"bytes":test.stat().st_size,"package":TEST_PACKAGE},"sealed_at_ns":now()}
    x["pair_sha256"]=sha_bytes(canon(x));write_json(out,x);return x


def read_sealed(path:Path)->dict[str,Any]:
    x=json.loads(path.read_text());d=x.get("pair_sha256");y=dict(x);y.pop("pair_sha256",None)
    if d!=sha_bytes(canon(y)): bad("sealed pair digest mismatch")
    if x.get("schema")!="TASK0951_SEALED_PAIR_V2" or x.get("pair_roles")!=["app","test"]: bad("invalid sealed pair")
    src=x.get("source",{}); 
    if src.get("status")!="clean" or not valid_git(src.get("commit")) or not valid_git(src.get("tree")): bad("sealed source identity is not clean commit/tree")
    if x.get("build",{}).get("gradle")!="8.9" or x["build"].get("property")!=REQUIRED_PROPERTY or tuple(x["build"].get("tasks",()))!=REQUIRED_TASKS: bad("sealed build contract mismatch")
    for role in ("app","test"):
        e=x.get(role,{});p=Path(e.get("path",""))
        if not p.is_file() or p.stat().st_size!=e.get("bytes") or sha_file(p)!=e.get("sha256"): bad("sealed "+role+" APK changed/missing")
    return x


def gradle_version(bin_path:str)->str:
    p=subprocess.run([bin_path,"--version"],text=True,capture_output=True,check=True,timeout=30)
    m=re.search(r"Gradle\s+([0-9]+\.[0-9]+(?:\.[0-9]+)?)",p.stdout+p.stderr)
    if not m or m.group(1)!="8.9": bad("external Gradle 8.9 required; got "+(m.group(1) if m else "unknown"))
    return m.group(1)


def build_once(source:Path,gradle_bin:str,log:Path,scratch:Path|None=None)->dict[str,Any]:
    source=source.resolve(); meta=source_meta(source); version=gradle_version(gradle_bin)
    extra=[]
    if scratch is not None:
        scratch=scratch.resolve()
        if scratch.is_relative_to(source) or source.is_relative_to(scratch): bad("build scratch overlaps source")
        scratch.mkdir(parents=True,exist_ok=False)
        ad,td=apk_roots(scratch)
        extra=["--project-cache-dir",str(scratch/"cache"),"-PpocketStepArchiveBuildDir="+str(scratch/"build")]
    else: ad,td=apk_roots(source)
    for folder in (ad,td):
        if folder.exists() and list(folder.glob("*.apk")): bad("stale APK exists before build: "+str(folder))
    cmd=[gradle_bin,"--no-daemon","--stacktrace",*extra,*REQUIRED_TASKS,REQUIRED_PROPERTY]
    if cmd.count(REQUIRED_PROPERTY)!=1 or any(cmd.count(t)!=1 for t in REQUIRED_TASKS): bad("build option/task is not exactly once")
    log.parent.mkdir(parents=True,exist_ok=True)
    with log.open("w") as f: subprocess.run(cmd,cwd=source,stdout=f,stderr=subprocess.STDOUT,check=True)
    app=exactly_one_apk(ad,"app");test=exactly_one_apk(td,"test")
    return {"gradle":"8.9","command":cmd,"source":meta,"app":str(app),"test":str(test),"log":str(log)}


def expected_fixture()->dict[str,Any]:
    private=b"private-source-bytes";shared=b"shared-source-bytes"; archive=b"actual-fixture-zip";ordinary=b"actual-ordinary-state";steps=b"actual-step-state";old=b"old-target-state";oldsteps=b"old-target-steps";new=ordinary;newsteps=steps
    return {"archive":(len(archive),sha_bytes(archive)),"ordinary":(len(ordinary),sha_bytes(ordinary)),"steps":(len(steps),sha_bytes(steps)),"old":(len(old),sha_bytes(old)),"oldsteps":(len(oldsteps),sha_bytes(oldsteps)),"new":(len(new),sha_bytes(new)),"changed":(len(b"changed-media"),sha_bytes(b"changed-media")),"newsteps":(len(newsteps),sha_bytes(newsteps)),"private":sha_bytes(private),"shared":sha_bytes(shared),"private_bytes":len(private),"shared_bytes":len(shared),"stable_ids":"legacy-100-2:0:COMPLETED,legacy-100-1:1:UNKNOWN|copy-101-1:0:COMPLETED,copy-101-2:1:UNKNOWN","projections":"Same step,Renamed same-title step|Same step,Renamed same-title step"}


def sim_line(case:str,fx:dict[str,Any],variant:str="good")->str:
    if case==CASES[0]:
        media="" if variant not in ("changed_media",) else " media_readback_sha256="+sha_bytes(b"changed-media")
        ident="" if variant!="swapped_identity" else " stable_ids=copy-101-1:0:COMPLETED,copy-101-2:1:UNKNOWN|legacy-100-2:0:COMPLETED,legacy-100-1:1:UNKNOWN"
        return f"TASK0951_CASE id={case} result=PASS archive_bytes={fx['archive'][0]} archive_sha256={fx['archive'][1]} ordinary_bytes={fx['ordinary'][0]} ordinary_sha256={fx['ordinary'][1]} step_bytes={fx['steps'][0]} step_sha256={fx['steps'][1]} target_before_bytes={fx['old'][0]} target_before_sha256={fx['old'][1]} target_before_steps_bytes={fx['oldsteps'][0]} target_before_steps_sha256={fx['oldsteps'][1]} target_after_bytes={fx['new'][0]} target_after_sha256={fx['changed'][1] if variant=='changed_media' else fx['new'][1]} target_after_steps_bytes={fx['newsteps'][0]} target_after_steps_sha256={fx['newsteps'][1]} stable_ids={fx['stable_ids'] if not ident else ident.split(' stable_ids=')[1]} projections={fx['projections'].replace(" ","%20")} private_media={fx['private']} shared_media={fx['shared']} private_bytes={fx['private_bytes']} shared_bytes={fx['shared_bytes']}{media}"
    if case in CASES[1:3]: return f"TASK0951_CASE id={case} result=PASS rejection=IOException archive_bytes={fx['archive'][0]} archive_sha256={fx['archive'][1]} target_before_bytes={fx['old'][0]} target_before_sha256={fx['old'][1]} target_after_bytes={fx['old'][0]} target_after_sha256={fx['old'][1]} target_before_steps_bytes={fx['oldsteps'][0]} target_before_steps_sha256={fx['oldsteps'][1]} target_after_steps_bytes={fx['oldsteps'][0]} target_after_steps_sha256={fx['oldsteps'][1]}"
    return f"TASK0951_CASE id={case} result=PASS rejection=IllegalStateException archive_bytes={fx['archive'][0]} archive_sha256={fx['archive'][1]} target_after_stale_bytes={fx['new'][0]} target_after_stale_sha256={fx['new'][1]} target_after_stale_steps_bytes={fx['newsteps'][0]} target_after_stale_steps_sha256={fx['newsteps'][1]}"


def parse_tokens(line:str)->dict[str,str]:
    d={}
    for token in line.split()[1:]:
        if "=" in token:
            k,v=token.split("=",1);d[k]=v
    return d


def parse_receipt(raw:str,scope:str,api:int,source:dict[str,Any],qemu:str,nonce:str,attempt:int)->list[dict[str,str]]:
    rows=[]; finals=[]
    for line in raw.splitlines():
        line=line.removeprefix("INSTRUMENTATION_RESULT: stream=")
        if line.startswith("TASK0951_CASE "):
            d=parse_tokens(line)
            if "id" not in d or "result" not in d: bad("malformed case line")
            d["case"]=d.pop("id");d["status"]=d.pop("result");d["scope"]=scope
            if "projections" in d: d["projections"]=urllib.parse.unquote(d["projections"])
            rows.append(d)
        elif line.startswith("TASK0951_RECEIPT "): finals.append(parse_tokens(line))
    if len(finals)!=1: bad("expected one final receipt")
    f=finals[0]
    if f.get("cases")!="4" or f.get("status")!="PASS" or f.get("android_api")!=str(api) or f.get("sdk")!=str(api) or f.get("qemu")!=qemu or f.get("nonce")!=nonce or f.get("attempt")!=str(attempt) or f.get("source_commit")!=source["commit"] or f.get("source_tree")!=source["tree"] or not f.get("run_id"): bad("final receipt identity/case summary mismatch")
    if len(rows)!=4 or {r.get("case") for r in rows}!=set(CASES): bad("missing/duplicate case receipt")
    return rows


def reqhash(d,k):
    if not valid_hash(d.get(k)): bad("invalid SHA-256 field "+k)
def reqbytes(d,k):
    try:v=int(d[k])
    except Exception: bad("invalid byte length "+k)
    if v<=0: bad("nonpositive byte length "+k)

def validate_cases(rows:list[dict[str,str]],scope:str,fx:dict[str,Any],strict_fixture:bool=False)->None:
    for r in rows:
        if r["scope"]!=scope or r.get("status")!="PASS": bad("case failed or scope mismatch: "+r.get("case","?"))
        c=r["case"]
        if c==CASES[0]:
            for k in ("archive_sha256","ordinary_sha256","step_sha256","target_before_sha256","target_before_steps_sha256","target_after_sha256","target_after_steps_sha256","private_media","shared_media"): reqhash(r,k)
            for k in ("archive_bytes","ordinary_bytes","step_bytes","target_before_bytes","target_before_steps_bytes","target_after_bytes","target_after_steps_bytes","private_bytes","shared_bytes"): reqbytes(r,k)
            # These are independent readbacks from the runner: target-after must
            # equal the validated incoming ordinary/step bytes, while target-before
            # must differ. This works for real device bytes, not fixture markers.
            if int(r["target_after_bytes"])!=int(r["ordinary_bytes"]) or int(r["target_after_steps_bytes"])!=int(r["step_bytes"]): bad("normal target readback length mismatch")
            if r["target_after_sha256"]!=r["ordinary_sha256"] or r["target_after_steps_sha256"]!=r["step_sha256"]: bad("normal target readback does not equal incoming raw bytes")
            if r["target_before_sha256"]==r["target_after_sha256"] or r["target_before_steps_sha256"]==r["target_after_steps_sha256"]: bad("normal target did not change")
            if r["private_media"]!=fx["private"] or r["shared_media"]!=fx["shared"] or int(r["private_bytes"])!=fx["private_bytes"] or int(r["shared_bytes"])!=fx["shared_bytes"]: bad("normal media ID/length mismatch")
            if r.get("stable_ids")!=fx["stable_ids"] or r.get("projections")!=fx["projections"]: bad("stable ID/projection mismatch")
            if strict_fixture and ((int(r["archive_bytes"]),r["archive_sha256"])!=fx["archive"] or (int(r["ordinary_bytes"]),r["ordinary_sha256"])!=fx["ordinary"] or (int(r["step_bytes"]),r["step_sha256"])!=fx["steps"] or r["target_before_sha256"]!=fx["old"][1] or r["target_before_steps_sha256"]!=fx["oldsteps"][1] or r["target_after_sha256"]!=fx["new"][1] or r["target_after_steps_sha256"]!=fx["newsteps"][1]): bad("synthetic fixture raw bytes mismatch")
        elif c in CASES[1:3]:
            for k in ("archive_sha256","target_before_sha256","target_after_sha256","target_before_steps_sha256","target_after_steps_sha256"): reqhash(r,k)
            for k in ("archive_bytes","target_before_bytes","target_after_bytes","target_before_steps_bytes","target_after_steps_bytes"): reqbytes(r,k)
            if not r.get("rejection") or r["target_before_sha256"]!=r["target_after_sha256"] or r["target_before_steps_sha256"]!=r["target_after_steps_sha256"] or r["target_before_bytes"]!=r["target_after_bytes"] or r["target_before_steps_bytes"]!=r["target_after_steps_bytes"]: bad(c+" changed target after rejection")
        else:
            for k in ("archive_sha256","target_after_stale_sha256","target_after_stale_steps_sha256"): reqhash(r,k)
            for k in ("archive_bytes","target_after_stale_bytes","target_after_stale_steps_bytes"): reqbytes(r,k)
            if not r.get("rejection"): bad("stale restore missing rejection")



class FakeExecutor:
    mode="SIMULATION"
    def __init__(self,variant,api,pair):self.variant=variant;self.api=api;self.qemu=f"qemu-api{api}";self.pair=pair;self.invocations=0
    def install(self,pair,worker): return None
    def installed_pair(self,pair,worker):
        h={"app":self.pair["app"]["sha256"],"test":self.pair["test"]["sha256"]}
        if self.variant=="missing_worker": return None
        if self.variant=="wrong_pair": h["test"]="0"*64
        write_json(worker/"installed-apk-check.json",{"scope":self.mode,"api":self.api,"hashes":h,"sealed_pair":self.pair["pair_sha256"]});return h
    def run_once(self,runner,pair,api,attempt):
        self.invocations+=1;fx=expected_fixture();source=pair["source"]
        return "\n".join([sim_line(c,fx,self.variant) for c in CASES]+[f"TASK0951_RECEIPT cases=4 assertions=20 status=PASS android_api={self.api} sdk={self.api} qemu={self.qemu} nonce={pair['run_id']} attempt={attempt} source_commit={source['commit']} source_tree={source['tree']} run_id={pair['run_id']}"])+"\n"



class AdbExecutor:
    mode="ANDROID"
    def __init__(self,serial,transport=None):self.serial=serial;self.qemu=serial;self.invocations=0;self.transport=transport or self._subprocess
    def _subprocess(self,args,timeout=90):return subprocess.run(["adb","-s",self.serial,*args],text=True,capture_output=True,timeout=timeout,check=True)
    def adb(self,*args,timeout=90):return self.transport(list(args),timeout)
    def install(self,pair,worker):
        # -t is required when a test-only APK is installed; use one common path
        # for both roles so FakeExecutor and ADB workers share the interface.
        self.adb("install","-r","-t",pair["app"]["path"],timeout=180)
        self.adb("install","-r","-t",pair["test"]["path"],timeout=180)
    def installed_pair(self,pair,worker):
        got={}
        for role,pkg in (("app",APP_PACKAGE),("test",TEST_PACKAGE)):
            lines=self.adb("shell","pm","path",pkg).stdout.strip().splitlines();paths=[x.split(":",1)[1] for x in lines if x.startswith("package:")]
            if len(paths)!=1: bad("expected exactly one installed "+role+" APK")
            dst=worker/(role+"-installed.apk");self.adb("pull",paths[0],str(dst),timeout=90);got[role]=sha_file(dst)
            if got[role]!=pair[role]["sha256"]: bad("installed "+role+" APK differs from sealed bytes")
        write_json(worker/"installed-apk-check.json",{"scope":self.mode,"serial":self.serial,"hashes":got,"sealed_pair":pair["pair_sha256"],"roles_checked":["app","test"]});return got
    def run_once(self,runner,pair,api,attempt):
        self.invocations+=1
        source=pair["source"];args=["shell","am","instrument","-w","-r","-e","task0951Cases",",".join(CASES),"-e","task0951Sdk",str(api),"-e","task0951Qemu",self.qemu,"-e","task0951Nonce",pair["run_id"],"-e","task0951Attempt",str(attempt),"-e","task0951SourceCommit",source["commit"],"-e","task0951SourceTree",source["tree"],"-e","task0951RunId",pair["run_id"],runner]
        p=self.adb(*args,timeout=600);return p.stdout+p.stderr


def run_worker(api:int,pair_path:Path,out:Path,driver,runner:str)->dict[str,Any]:
    w=out/f"api{api}";w.mkdir(parents=True,exist_ok=True);r={"schema":"TASK0951_WORKER_RESULT_V2","api":api,"scope":driver.mode,"status":"FAIL","runner_invocations":0,"cases":[],"started_ns":now()}
    try:
        pair=read_sealed(pair_path);r["sealed_pair_sha256"]=pair["pair_sha256"]
        driver.install(pair,w)
        got=driver.installed_pair(pair,w)
        if not got or got.get("app")!=pair["app"]["sha256"] or got.get("test")!=pair["test"]["sha256"]: bad("installed APK pair does not match sealed pair")
        raw=driver.run_once(runner,pair,api,1);r["runner_invocations"]=driver.invocations;(w/"runner.raw").write_text(raw)
        rows=parse_receipt(raw,driver.mode,api,pair["source"],driver.qemu,pair["run_id"],1);r["cases"]=rows;validate_cases(rows,driver.mode,expected_fixture(),strict_fixture=(driver.mode=="SIMULATION"));r["status"]="PASS"
    except Exception as e:r["error"]=str(e);r["runner_invocations"]=getattr(driver,"invocations",0)
    r["finished_ns"]=now();write_json(w/"result.json",r);return r


def verdict(pair_path:Path,results:list[dict[str,Any]],out:Path,meta:dict[str,Any])->dict[str,Any]:
    pair=read_sealed(pair_path);ws=[]
    for r in sorted(results,key=lambda x:x["api"]): ws.append({"api":r["api"],"scope":r["scope"],"status":r["status"],"runner_invocations":r.get("runner_invocations",0),"error":r.get("error"),"result_file":str((out.parent/f"api{r['api']}/result.json").resolve())})
    passed=len(results)==2 and {r["api"] for r in results}==set(APIS) and all(r["status"]=="PASS" and r.get("runner_invocations")==1 for r in results)
    x={"schema":SCHEMA,"verdict":"PASS" if passed else "FAIL","release_ready":False,"promotion":"NEVER_AUTOMATIC","sealed_pair_sha256":pair["pair_sha256"],"workers":ws,"cases":list(CASES),"metadata":meta,"created_ns":now()};x["verdict_sha256"]=sha_bytes(canon(x));write_json(out,x);return x


def run_selftest(out:Path):
    out.mkdir(parents=True,exist_ok=True);tmp=Path(tempfile.mkdtemp(prefix="task0951-real-sim-"))
    try:
        ad,td=apk_roots(ROOT);ad.mkdir(parents=True,exist_ok=True);td.mkdir(parents=True,exist_ok=True)
        app=ad/"sim-app.apk";test=td/"sim-test.apk";app.write_bytes(b"APP-SEALED-BYTES");test.write_bytes(b"TEST-SEALED-BYTES")
        # Synthetic APK bytes are only simulation; source identity is the real clean joined commit/tree.
        pair=seal_pair(app,test,out/"sealed-pair.json",ROOT)
        good=[]
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            fs=[pool.submit(run_worker,a,out/"sealed-pair.json",out,FakeExecutor("good",a,pair),"sim/runner") for a in APIS];good=[f.result() for f in concurrent.futures.as_completed(fs)]
        v=verdict(out/"sealed-pair.json",good,out/"verdict.json",{"mode":"SIMULATION","host_only":True,"driver":"FakeExecutor","candidate_joined":True,"source_commit":pair["source"]["commit"],"source_tree":pair["source"]["tree"]})
        if v["verdict"]!="PASS":bad("good simulation failed")
        neg=[]
        for name,variant in (("changed-raw", "changed_media"),("swapped-identity","swapped_identity"),("missing-worker","missing_worker"),("wrong-pair","wrong_pair")):
            rr=run_worker(26,out/"sealed-pair.json",out/"negative"/name,FakeExecutor(variant,26,pair),"sim/runner");neg.append({"name":name,"status":rr["status"],"error":rr.get("error"),"runner_invocations":rr.get("runner_invocations",0)})
            if rr["status"]!="FAIL":bad("negative accepted: "+name)
        write_json(out/"negative-results.json",{"schema":"TASK0951_SIMULATION_NEGATIVES_V2","scope":"SIMULATION","results":neg})
        # Missing API26 worker must not prevent API34 from executing.
        iso=out/"sibling"; 
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            fs=[pool.submit(run_worker,26,out/"sealed-pair.json",iso,FakeExecutor("missing_worker",26,pair),"sim/runner"),pool.submit(run_worker,34,out/"sealed-pair.json",iso,FakeExecutor("good",34,pair),"sim/runner")];sib=[f.result() for f in fs]
        write_json(iso/"sibling.json",{"scope":"SIMULATION","workers":[{"api":r["api"],"status":r["status"],"runner_invocations":r.get("runner_invocations",0)} for r in sorted(sib,key=lambda x:x["api"])]})
        if not any(r["api"]==34 and r["status"]=="PASS" and r.get("runner_invocations")==1 for r in sib):bad("sibling was cancelled")
        print("TASK0951_POSTBUILD_SELFTEST SIMULATION PASS REAL_HASHES_LENGTHS_IDS_PROJECTIONS_CHANGED_BYTES_SWAPPED_IDS_MISSING_WORKER_SIBLING")
    finally:
        for p in (ROOT/"build/outputs/apk/debug/sim-app.apk",ROOT/"build/outputs/apk/androidTest/debug/sim-test.apk"):
            try:p.unlink()
            except FileNotFoundError:pass
        shutil.rmtree(tmp,ignore_errors=True)


def main():
    ap=argparse.ArgumentParser();sp=ap.add_subparsers(dest="cmd",required=True)
    q=sp.add_parser("build-once");q.add_argument("--source",default=str(ROOT));q.add_argument("--gradle-bin",default="gradle");q.add_argument("--log",required=True)
    q=sp.add_parser("seal");q.add_argument("--source",default=str(ROOT));q.add_argument("--app",required=True);q.add_argument("--test",required=True);q.add_argument("--out",required=True);q.add_argument("--run-id")
    q=sp.add_parser("run");q.add_argument("--pair",required=True);q.add_argument("--out",required=True);q.add_argument("--serial26",required=True);q.add_argument("--serial34",required=True);q.add_argument("--runner",default=RUNNER_DEFAULT)
    q=sp.add_parser("selftest");q.add_argument("--out",required=True)
    a=ap.parse_args()
    if a.cmd=="build-once":print(json.dumps(build_once(Path(a.source),a.gradle_bin,Path(a.log))))
    elif a.cmd=="seal":print(json.dumps(seal_pair(Path(a.app),Path(a.test),Path(a.out),Path(a.source),a.run_id)))
    elif a.cmd=="run":
        pair=read_sealed(Path(a.pair));root=Path(a.out);root.mkdir(parents=True,exist_ok=True)
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            fs=[pool.submit(run_worker,26,Path(a.pair),root,AdbExecutor(a.serial26),a.runner),pool.submit(run_worker,34,Path(a.pair),root,AdbExecutor(a.serial34),a.runner)];rs=[f.result() for f in fs]
        print(verdict(Path(a.pair),rs,root/"verdict.json",{"mode":"ANDROID","driver":"adb","source_commit":pair["source"]["commit"],"source_tree":pair["source"]["tree"],"candidate_joined":True,"runner":"one invocation per API worker"})["verdict"])
    else:run_selftest(Path(a.out))
if __name__=="__main__":main()
