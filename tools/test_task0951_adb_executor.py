#!/usr/bin/env python3
"""Controlled transport regression; no adb/device/network.

The current AdbExecutor runs through a command transport that returns realistic
pm-path/pull/instrument results. The exact pre-fix joined source is loaded from
git and must fail at its one-argument installed_pair call.
"""
from __future__ import annotations
import importlib.util, json, subprocess, tempfile
from pathlib import Path

HERE=Path(__file__).resolve(); SRC=HERE.parents[1]
LANE=HERE.with_name("task0951_postbuild_lane.py")
OLD=Path(tempfile.mktemp(suffix="-old-lane.py"))
subprocess.run(["git","-C",str(SRC),"show","e2e0d9e:tools/task0951_postbuild_lane.py"],stdout=OLD.open("wb"),check=True)

def load(p,name):
    spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
new=load(LANE,"new_lane");old=load(OLD,"old_lane")

def pair(root,commit,tree):
    app=root/"app.apk";test=root/"test.apk";app.write_bytes(b"actual-app-bytes");test.write_bytes(b"actual-test-bytes")
    x={"schema":"TASK0951_SEALED_PAIR_V2","source":{"path":str(SRC),"commit":commit,"tree":tree,"status":"clean","pointer":"/home/user/work/task0951-device-join","joined_source":True},"run_id":"controlled-run-001","build":{"gradle":"8.9","property":"-PpocketStepArchiveRunner=true","tasks":["assembleDebug","assembleDebugAndroidTest"]},"pair_roles":["app","test"],"app":{"path":str(app),"sha256":new.sha_file(app),"bytes":app.stat().st_size,"package":new.APP_PACKAGE},"test":{"path":str(test),"sha256":new.sha_file(test),"bytes":test.stat().st_size,"package":new.TEST_PACKAGE}}
    x["pair_sha256"]=new.sha_bytes(new.canon(x));return x

class R:
    def __init__(self,out="",err=""):self.stdout=out;self.stderr=err

def main():
  with tempfile.TemporaryDirectory(prefix="task0951-adb-transport-") as td:
    root=Path(td);commit=subprocess.check_output(["git","-C",str(SRC),"rev-parse","HEAD"],text=True).strip();tree=subprocess.check_output(["git","-C",str(SRC),"rev-parse","HEAD^{tree}"],text=True).strip();p=pair(root,commit,tree);pairfile=root/"pair.json";new.write_json(pairfile,p)
    fx=new.FakeExecutor("good",26,p);raw=fx.run_once("controlled/runner",p,26,1).replace("qemu=qemu-api26", "qemu=serial-controlled")
    calls=[]
    def transport(args,timeout):
      calls.append((args,timeout))
      if args[:3]==["shell","pm","path"]:
        pkg=args[3];return R("package:/data/app/"+("app.apk" if pkg==new.APP_PACKAGE else "test.apk")+"\n")
      if args[0]=="pull":
        remote,dst=args[1],Path(args[2]);dst.write_bytes(b"actual-app-bytes" if remote.endswith("app.apk") else b"actual-test-bytes");return R("1 file pulled\n")
      if args[0]=="shell" and args[1:3]==["am","instrument"]:return R(raw)
      if args[0]=="install":return R("Success\n")
      raise AssertionError("unexpected adb args "+repr(args))
    out=root/"current";d=new.AdbExecutor("serial-controlled",transport);result=new.run_worker(26,pairfile,out,d,"controlled/runner")
    assert result["status"]=="PASS",result
    installs=[x[0] for x in calls if x[0][0]=="install"];assert len(installs)==2 and all(x[1:3]==["-r","-t"] for x in installs),installs
    pm=[x[0] for x in calls if x[0][0:3]==["shell","pm","path"]];assert len(pm)==2,pm
    pulls=[x[0] for x in calls if x[0][0]=="pull"];assert len(pulls)==2,pulls
    inst=[x[0] for x in calls if x[0][0:3]==["shell","am","instrument"]];assert len(inst)==1,inst
    assert "-e" in inst[0] and "task0951SourceCommit" in inst[0] and commit in inst[0] and tree in inst[0] and "task0951Sdk" in inst[0] and "26" in inst[0] and "task0951Qemu" in inst[0] and "serial-controlled" in inst[0] and "task0951Nonce" in inst[0] and "controlled-run-001" in inst[0] and "task0951Attempt" in inst[0] and "1" in inst[0],inst
    # Exact old source: same strict two-argument driver is invoked with only the
    # old one-argument installed_pair call, so the regression must fail.
    class StrictDriver:
      mode="SIMULATION"
      def install(self,pair,worker):pass
      def installed_pair(self,pair,worker):return {"app":pair["app"]["sha256"],"test":pair["test"]["sha256"]}
      def run_once(self,runner,pair):return raw
      invocations=0
    old_pair=dict(p);old_pair["schema"]="TASK0951_SEALED_PAIR_V1";old_pair.pop("source",None);old_pair.pop("build",None);old_pair.pop("run_id",None);old_pair.pop("pair_sha256",None);old_pair["pair_sha256"]=old.sha_bytes(old.canon(old_pair));old_file=root/"old-pair.json";old.write_json(old_file,old_pair)
    old_result=old.run_worker(26,old_file,root/"old",StrictDriver(),"controlled/runner")
    assert old_result["status"]=="FAIL" and ("positional" in old_result.get("error","") or "argument" in old_result.get("error","") or "required" in old_result.get("error","")),old_result
    print("TASK0951_ADB_TRANSPORT_REGRESSION PASS CURRENT_INSTALL_T_RUNNER_IDENTITY_RAW_PULL_READBACK_OLD_ONE_ARG_FAIL")
if __name__=="__main__":main()
