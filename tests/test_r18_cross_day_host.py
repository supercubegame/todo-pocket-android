"""Host-only R18 preflight and negative controls; no adb, emulator, CI or clock writes."""
from __future__ import annotations
import copy
import hashlib
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))
import r18_cross_day_host as r18

BUILD_IDENTITY = {"sha":"a"*40,"tree":"b"*40,"run":"48692152539","attempt":"1","sql":"c"*64}
EXECUTION_IDENTITY = {"source_sha":"a"*40,"tree":"b"*40,"run_id":"48692152539","run_attempt":"1","pair_manifest_sha256":"f"*64}
PAIR = {"app_sha256": "d" * 64, "test_sha256": "e" * 64, "release_ready": False}
BOOT = ("1" * 32, "2" * 32)

def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")

def event(name, api, serial, runner_scope, boot, epoch, uptime):
    adb = int(epoch)
    commands=[]
    for command in r18.PROBE_COMMANDS:
        commands.append({"argv":["adb","-s",serial,*command],"serial":serial,"api":api,"runner_scope_id":runner_scope,
                         "run_id":EXECUTION_IDENTITY["run_id"],"run_attempt":"1","attempts":1,"seq":len(commands)+1,
                         "returncode":0,"stdout_sha256":"3"*64,"stderr_sha256":"4"*64})
    from datetime import datetime, timezone
    at=datetime.fromtimestamp(adb, timezone.utc)
    host=datetime.fromtimestamp(epoch, timezone.utc)
    return {"name":name,"scope":r18.SCOPE,"serial":serial,"runner_scope_id":runner_scope,"api":api,"host_utc":iso(epoch),
            "host_utc_before":iso(epoch-0.001),"host_utc_after":iso(epoch+0.001),
            "host_monotonic_ns_before":int(epoch*1000000000),"host_monotonic_ns_after":int(epoch*1000000000)+1000000,
            "adb_date_epoch_s":adb,"uptime_ms":uptime,"boot_id":boot,
            "asia_shanghai_day":at.astimezone(r18.ZONE).date().isoformat(),
            "host_asia_shanghai_day":host.astimezone(r18.ZONE).date().isoformat(),
            "command_receipts":commands}

def lane(api, serial, runner_scope, boot, offset=0):
    # 15:59:50Z = 23:59:50 Asia/Shanghai; reopen 10 seconds later.
    base=1796313590 + offset
    ev=[event("before_save",api,serial,runner_scope,boot,base-2,1000),
        event("saved",api,serial,runner_scope,boot,base,1200),
        event("after_midnight_reopen",api,serial,runner_scope,boot,base+10,2200)]
    stop=event("pre_midnight_stop",api,serial,runner_scope,boot,base+1,1300)
    prelaunch=event("prelaunch_boundary",api,serial,runner_scope,boot,base+10.1,2200)
    return {"status":"PASS","api":api,"serial":serial,"runner_scope_id":runner_scope,"attempt":1,
            "start_mode":"fresh_emulator","restored_checkpoint":False,
            "build_identity":copy.deepcopy(BUILD_IDENTITY),"execution_identity":copy.deepcopy(EXECUTION_IDENTITY),"pair":copy.deepcopy(PAIR),"clock_events":ev,
            "cold_reopen":{"mode":"natural","force_stop_attempts":1,"force_stop_returncode":0,
                           "process_absent":True,"stop_before_midnight":True,"launch_after_midnight":True,"launch_attempts":1,"checkpoint_restored":False},
            "final_quiesce":{"force_stop_attempts":1,"force_stop_returncode":0,"process_absent":True,"purpose":"final_read_only_capture","distinct_from_cross_day_stop":True},
            "pre_midnight_stop_clock":stop,
            "prelaunch_probe":prelaunch,
            "draft_save":{"explicit":True,"status":"草稿已保存，正文未修改。"},
            "evidence":{"neighbor_leaf":"a.draft","canonical_before_sha256":"f"*64,"canonical_saved_sha256":"f"*64,"canonical_after_sha256":"f"*64,
                         "draft_target_before_sha256":"0"*64,"draft_target_after_sha256":"0"*64,
                         "neighbors_before":{"a.draft":"1"*64,"b.draft":"2"*64},
                         "neighbors_after":{"a.draft":"1"*64,"b.draft":"2"*64},
                         "raw_bytes_retained":True,"sqlite_read_only":True,"neighbor_draft_nonempty":True}}

def campaign():
    return {"scope":r18.SCOPE,"build_identity":copy.deepcopy(BUILD_IDENTITY),"execution_identity":copy.deepcopy(EXECUTION_IDENTITY),"pair":copy.deepcopy(PAIR),
            "campaign_attempt":1,"lanes":[lane(26,"emulator-5554","runner-api26-opaque",BOOT[0]),lane(34,"emulator-5554","runner-api34-opaque",BOOT[1],2)]}

def same_boot_different_serial(x):
    boot=x["lanes"][0]["clock_events"][0]["boot_id"]
    for e in x["lanes"][1]["clock_events"]:
        e["serial"]="emulator-other"
        e["boot_id"]=boot
        for receipt in e["command_receipts"]:
            receipt["serial"]="emulator-other"

def expect_fail(mutant, code):
    try:r18.validate_campaign(mutant)
    except r18.ContractError as exc:
        assert str(exc)==code,(str(exc),code)
    else:raise AssertionError("negative survived: "+code)

def main():
    result=r18.validate_campaign(campaign())
    assert result["status"]=="PASS" and [x["api"] for x in result["lanes"]]==[26,34]
    negatives=[
        (lambda x: x["lanes"][0].update(pair={**PAIR,"app_sha256":"9"*64}),"LANE_APK_PAIR_MISMATCH"),
        (lambda x: x["lanes"][1].update(runner_scope_id=x["lanes"][0]["runner_scope_id"]),"LANES_REUSE_RUNNER_SCOPE"),
        (same_boot_different_serial,"LANES_REUSE_BOOT"),
        (lambda x: x["lanes"][0].update(restored_checkpoint=True),"CHECKPOINT_RESTORED"),
        (lambda x: x["lanes"][0]["clock_events"][2].update(adb_date_epoch_s=x["lanes"][0]["clock_events"][1]["adb_date_epoch_s"]-1),"ADB_CLOCK_JUMP_BACKWARD"),
        (lambda x: x["lanes"][0]["clock_events"][2].update(boot_id="9"*32),"BOOT_ID_CHANGED"),
        (lambda x: x["lanes"][0]["clock_events"][2].update(command_receipts=[{**r,"attempts":2} for r in x["lanes"][0]["clock_events"][2]["command_receipts"]]),"CLOCK_PROBE_RETRIED"),
        (lambda x: x["lanes"][0]["evidence"].update(neighbors_after={"a.draft":"9"*64}),"NEIGHBOR_DRAFT_CHANGED_OR_MISSING"),
        (lambda x: x["lanes"][0]["clock_events"][2].update(host_utc=iso(x["lanes"][0]["clock_events"][1]["adb_date_epoch_s"]+901), host_utc_before=iso(x["lanes"][0]["clock_events"][1]["adb_date_epoch_s"]+900.999), host_utc_after=iso(x["lanes"][0]["clock_events"][1]["adb_date_epoch_s"]+901.001), adb_date_epoch_s=x["lanes"][0]["clock_events"][1]["adb_date_epoch_s"]+901),"WINDOW_MISSED"),
        (lambda x: [e.update(adb_date_epoch_s=e["adb_date_epoch_s"]+20) for e in x["lanes"][0]["clock_events"]],"CLOCK_SKEW_TOO_LARGE"),
        (lambda x: x["lanes"][1].update(execution_identity={**EXECUTION_IDENTITY,"run_id":"49999999999"}),"LANE_EXECUTION_IDENTITY_MISMATCH"),
    ]
    for mutate,code in negatives:
        m=copy.deepcopy(campaign());mutate(m);expect_fail(m,code)
    missed=copy.deepcopy(campaign())["lanes"][0]
    missed["status"]="NOT_EXECUTED";missed["clock_events"]=missed["clock_events"][:2]
    assert r18.window_result(missed)=={"status":"NOT_EXECUTED","reason":"WINDOW_MISSED_NO_AUTO_RERUN"}
    aggregate=r18.aggregate_campaign(campaign(),[
        {"status":"FAIL","failure":{"code":"FIRST","message":"first"}},
        {"status":"FAIL","failure":{"code":"SECOND","message":"second"}},
    ])
    assert aggregate["status"]=="FAIL" and aggregate["first_failure"]["code"]=="FIRST" and aggregate["automatic_rerun"] is False
    print("R18_HOST preflight=1 one_run=1 one_pair=1 api26_api34=1 natural_clock=1 cold_reopen=1 sqlite_neighbors=1 window_not_executed=1 first_failure=1 negatives=%d PASS" % len(negatives))

if __name__ == "__main__":main()
