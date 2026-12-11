"""R18 host-only preflight/replay contract for a short natural midnight window.

This module never starts CI, changes an emulator clock, creates a timer, or
restores a checkpoint.  It validates receipts produced by one run using one
APK pair and two continuously running, distinct emulators.  Device execution
is deliberately outside this host candidate.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import hashlib
import json
import re
import shutil
import subprocess
import sqlite3
import tempfile
import xml.etree.ElementTree as ET
import r17_replay as draft_replay
from typing import Any, Callable
from zoneinfo import ZoneInfo

SCOPE = "R18_CROSS_BUSINESS_DAY_DRAFT"
APIS = (26, 34)
ZONE = ZoneInfo("Asia/Shanghai")
MAX_WAIT_SECONDS = 15 * 60
MAX_ABS_CLOCK_SKEW_SECONDS = 10
MAX_CLOCK_DRIFT_SECONDS = 2
MAIN_ACTIVITY = "com.supercubegame.pockettodo.v12.preview/com.supercubegame.pockettodo.MainActivity"
BOOT_ID = re.compile(r"^[0-9a-fA-F-]{8,128}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
REQUIRED_EVENTS = ("before_save", "saved", "after_midnight_reopen")
# The R18 logical target is only meaningful in the real business schema.  A
# witness-only database must never be allowed to stand in for this state.
REQUIRED_SQLITE_TABLES = (
    "revision", "categories", "applications", "activities", "paths", "tags",
    "batches", "ledger", "checkins", "media", "notes", "blocks", "fields",
    "field_options", "field_values", "field_notes", "todos", "legacy_imports",
)
SQLITE_DB_FILES = ("pocket-v12.db", "pocket-v12.db-wal", "pocket-v12.db-shm", "pocket-v12.db-journal")

PROBE_COMMANDS = (
    ("shell", "date", "+%s"),
    ("shell", "cat", "/proc/uptime"),
    ("shell", "cat", "/proc/sys/kernel/random/boot_id"),
)


class ContractError(ValueError):
    """A receipt is not eligible for R18 acceptance."""


def need(condition: bool, reason: str) -> None:
    if not condition:
        raise ContractError(reason)


def parse_utc(value: str) -> datetime:
    need(isinstance(value, str) and value.endswith("Z"), "HOST_UTC_NOT_Z")
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as exc:
        raise ContractError("HOST_UTC_INVALID") from exc
    need(parsed.tzinfo is not None and parsed.utcoffset() == timedelta(0), "HOST_UTC_NOT_UTC")
    return parsed


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha_field(value: Any, name: str) -> None:
    need(isinstance(value, str) and SHA256.fullmatch(value) is not None, name + "_SHA256_INVALID")


def _build_identity(value: dict[str, Any]) -> None:
    """R5 pair.json provenance: sha/tree/run/attempt/sql."""
    need(isinstance(value, dict), "BUILD_IDENTITY_MISSING")
    need(re.fullmatch(r"[0-9a-f]{40}", value.get("sha", "")) is not None, "BUILD_SHA_INVALID")
    need(re.fullmatch(r"[0-9a-f]{40}", value.get("tree", "")) is not None, "BUILD_TREE_INVALID")
    need(isinstance(value.get("run"), str) and value["run"].isdigit(), "BUILD_RUN_INVALID")
    need(value.get("attempt") == "1", "BUILD_ATTEMPT_NOT_ONE")
    _sha_field(value.get("sql"), "BUILD_SQL")


def _execution_identity(value: dict[str, Any]) -> None:
    """This collection's run identity; never silently inherits pair.json run."""
    need(isinstance(value, dict), "EXECUTION_IDENTITY_MISSING")
    need(re.fullmatch(r"[0-9a-f]{40}", value.get("source_sha", "")) is not None, "SOURCE_SHA_INVALID")
    need(re.fullmatch(r"[0-9a-f]{40}", value.get("tree", "")) is not None, "TREE_INVALID")
    need(isinstance(value.get("run_id"), str) and value["run_id"].isdigit(), "RUN_ID_INVALID")
    need(value.get("run_attempt") == "1", "RUN_ATTEMPT_NOT_ONE")
    _sha_field(value.get("pair_manifest_sha256"), "PAIR_MANIFEST")


def _pair(pair: dict[str, Any]) -> None:
    # Accept the actual R5 pair.json shape (files.<apk>.sha256), while also
    # retaining the compact shape used by host fixtures.
    values = {
        "app_sha256": pair.get("app_sha256"),
        "test_sha256": pair.get("test_sha256"),
    }
    files = pair.get("files")
    if isinstance(files, dict):
        values["app_sha256"] = values["app_sha256"] or (files.get("app.apk") or {}).get("sha256")
        values["test_sha256"] = values["test_sha256"] or (files.get("test.apk") or {}).get("sha256")
    for key in ("app_sha256", "test_sha256"):
        _sha_field(values[key], key.upper())
    need(pair.get("release_ready") is False, "RELEASE_READY_MUST_BE_FALSE")


def _identity_pair(build: dict[str, Any], execution: dict[str, Any]) -> None:
    # Same source/tree alone is not provenance: an execution from another run
    # cannot relabel this APK pair, even when the SHA is identical.
    need(execution.get("source_sha") == build.get("sha") and execution.get("tree") == build.get("tree"), "PAIR_BUILD_NOT_SAME_EXECUTION")
    need(execution.get("run_id") == build.get("run"), "PAIR_BUILD_RUN_NOT_SAME_EXECUTION")


def _command_receipts(event: dict[str, Any], identity: dict[str, Any], serial: str, runner_scope_id: str, api: int) -> None:
    receipts = event.get("command_receipts")
    need(isinstance(receipts, list) and len(receipts) == 3, "CLOCK_PROBES_NOT_THREE")
    seen = []
    for receipt, expected in zip(receipts, PROBE_COMMANDS):
        need(isinstance(receipt, dict), "CLOCK_PROBE_SHAPE")
        need(receipt.get("attempts") == 1, "CLOCK_PROBE_RETRIED")
        need(isinstance(receipt.get("seq"), int) and receipt["seq"] > 0, "CLOCK_PROBE_SEQ_MISSING")
        need(receipt.get("returncode") == 0, "CLOCK_PROBE_FAILED")
        _sha_field(receipt.get("stdout_sha256"), "CLOCK_PROBE_STDOUT")
        _sha_field(receipt.get("stderr_sha256"), "CLOCK_PROBE_STDERR")
        need(receipt.get("serial") == serial and receipt.get("api") == api, "CLOCK_PROBE_DEVICE_MISMATCH")
        need(receipt.get("runner_scope_id") == runner_scope_id, "CLOCK_PROBE_RUNNER_SCOPE_MISMATCH")
        need(receipt.get("run_id") == identity["run_id"] and receipt.get("run_attempt") == "1", "CLOCK_PROBE_RUN_MISMATCH")
        argv = tuple(receipt.get("argv", ()))
        need(argv[-3:] == expected, "CLOCK_PROBE_COMMAND_MISMATCH")
        seen.append(argv[-3:])
    need(tuple(seen) == PROBE_COMMANDS, "CLOCK_PROBE_ORDER_MISMATCH")


def _clock_event(event: dict[str, Any], identity: dict[str, Any], serial: str, runner_scope_id: str, api: int) -> dict[str, Any]:
    need(event.get("serial") == serial and event.get("api") == api, "EVENT_DEVICE_MISMATCH")
    need(event.get("runner_scope_id") == runner_scope_id, "EVENT_RUNNER_SCOPE_MISMATCH")
    need(event.get("scope") == SCOPE, "EVENT_SCOPE_MISMATCH")
    _command_receipts(event, identity, serial, runner_scope_id, api)
    host = parse_utc(event.get("host_utc", ""))
    before = parse_utc(event.get("host_utc_before", event.get("host_utc", "")))
    after = parse_utc(event.get("host_utc_after", event.get("host_utc", "")))
    need(after >= before and before <= host <= after, "HOST_TIME_NOT_BRACKETED")
    try:
        adb_epoch = int(event["adb_date_epoch_s"])
        uptime = int(event["uptime_ms"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ContractError("CLOCK_NUMERIC_INVALID") from exc
    need(adb_epoch >= 0 and uptime >= 0, "CLOCK_NUMERIC_NEGATIVE")
    boot = event.get("boot_id")
    need(isinstance(boot, str) and BOOT_ID.fullmatch(boot) is not None, "BOOT_ID_INVALID")
    adb_at = datetime.fromtimestamp(adb_epoch, timezone.utc)
    host_epoch = host.timestamp()
    need(abs(adb_epoch - host_epoch) <= MAX_ABS_CLOCK_SKEW_SECONDS, "CLOCK_SKEW_TOO_LARGE")
    expected_day = adb_at.astimezone(ZONE).date().isoformat()
    need(event.get("asia_shanghai_day") == expected_day, "ASIA_SHANGHAI_CONVERSION_MISMATCH")
    need(event.get("host_asia_shanghai_day") == host.astimezone(ZONE).date().isoformat(), "HOST_ASIA_SHANGHAI_MISMATCH")
    try:
        mono_before = int(event["host_monotonic_ns_before"])
        mono_after = int(event["host_monotonic_ns_after"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ContractError("HOST_MONOTONIC_BRACKET_MISSING") from exc
    need(mono_after >= mono_before, "HOST_MONOTONIC_BACKWARD")
    return {"host": host, "host_epoch": host_epoch, "adb": adb_epoch, "uptime": uptime, "boot": boot, "day": expected_day}


def _validate_clock_sequence(events: list[dict[str, Any]], identity: dict[str, Any], serial: str, runner_scope_id: str, api: int) -> list[dict[str, Any]]:
    # Check raw monotonic counters before skew checks so a backward jump is not
    # obscured by the larger absolute host/guest difference it creates.
    for previous, current in zip(events, events[1:]):
        try:
            if int(current["adb_date_epoch_s"]) < int(previous["adb_date_epoch_s"]):
                raise ContractError("ADB_CLOCK_JUMP_BACKWARD")
            if int(current["uptime_ms"]) < int(previous["uptime_ms"]):
                raise ContractError("UPTIME_RESET_OR_DEVICE_REPLACED")
        except KeyError as exc:
            raise ContractError("CLOCK_NUMERIC_INVALID") from exc
    parsed = [_clock_event(event, identity, serial, runner_scope_id, api) for event in events]
    need(len(parsed) == len({event.get("name") for event in events}), "DUPLICATE_CLOCK_EVENT")
    for previous, current in zip(parsed, parsed[1:]):
        need(current["host_epoch"] >= previous["host_epoch"], "HOST_CLOCK_JUMP_BACKWARD")
        need(current["adb"] >= previous["adb"], "ADB_CLOCK_JUMP_BACKWARD")
        need(current["uptime"] >= previous["uptime"], "UPTIME_RESET_OR_DEVICE_REPLACED")
        host_delta = current["host_epoch"] - previous["host_epoch"]
        adb_delta = current["adb"] - previous["adb"]
        need(abs(adb_delta - host_delta) <= MAX_CLOCK_DRIFT_SECONDS, "CLOCK_JUMP_DETECTED")
        need(current["boot"] == previous["boot"], "BOOT_ID_CHANGED")
    return parsed


def _evidence(lane: dict[str, Any]) -> None:
    evidence = lane.get("evidence")
    need(isinstance(evidence, dict), "EVIDENCE_MISSING")
    for key in ("canonical_before_sha256", "canonical_saved_sha256", "canonical_after_sha256", "draft_target_before_sha256", "draft_target_after_sha256"):
        _sha_field(evidence.get(key), key.upper())
    need(evidence["canonical_before_sha256"] == evidence["canonical_saved_sha256"] == evidence["canonical_after_sha256"], "CANONICAL_SQLITE_CHANGED")
    need(evidence["draft_target_before_sha256"] == evidence["draft_target_after_sha256"], "TARGET_DRAFT_CHANGED")
    before = evidence.get("neighbors_before")
    after = evidence.get("neighbors_after")
    need(isinstance(before, dict) and isinstance(after, dict), "NEIGHBOR_EVIDENCE_MISSING")
    need(before and before == after, "NEIGHBOR_DRAFT_CHANGED_OR_MISSING")
    need(evidence.get("neighbor_draft_nonempty") is True, "NEIGHBOR_DRAFT_EMPTY")
    for mapping in (before, after):
        for key, digest in mapping.items():
            need(isinstance(key, str) and isinstance(digest, str) and SHA256.fullmatch(digest) is not None, "NEIGHBOR_SHA256_INVALID")
    need(evidence.get("raw_bytes_retained") is True, "RAW_EVIDENCE_NOT_RETAINED")
    need(evidence.get("sqlite_read_only") is True, "SQLITE_READ_NOT_READONLY")


def _cold_reopen(lane: dict[str, Any]) -> None:
    value = lane.get("cold_reopen")
    need(isinstance(value, dict), "COLD_REOPEN_MISSING")
    need(value.get("mode") == "natural", "COLD_REOPEN_NOT_NATURAL")
    need(value.get("force_stop_attempts") == 1 and value.get("force_stop_returncode") == 0, "FORCE_STOP_NOT_ONCE")
    need(value.get("process_absent") is True, "PROCESS_NOT_ABSENT_AFTER_STOP")
    need(value.get("stop_before_midnight") is True, "STOP_NOT_BEFORE_MIDNIGHT")
    need(value.get("launch_after_midnight") is True, "LAUNCH_NOT_AFTER_MIDNIGHT")
    need(value.get("launch_attempts") == 1, "LAUNCH_NOT_ONCE")
    need(value.get("checkpoint_restored") is False, "CHECKPOINT_RESTORED")


def _final_quiesce(lane: dict[str, Any]) -> None:
    value = lane.get("final_quiesce")
    need(isinstance(value, dict), "FINAL_QUIESCE_MISSING")
    need(value.get("force_stop_attempts") == 1 and value.get("force_stop_returncode") == 0, "FINAL_FORCE_STOP_NOT_ONCE")
    need(value.get("process_absent") is True, "FINAL_PROCESS_NOT_ABSENT")
    need(value.get("purpose") == "final_read_only_capture", "FINAL_QUIESCE_PURPOSE_INVALID")
    need(value.get("distinct_from_cross_day_stop") is True, "FINAL_QUIESCE_CONFLATED")


def _lane(lane: dict[str, Any], build_identity: dict[str, Any], execution_identity: dict[str, Any], pair: dict[str, Any]) -> dict[str, Any]:
    need(lane.get("status") == "PASS", "LANE_NOT_PASS")
    api = lane.get("api")
    need(api in APIS, "API_NOT_IN_MATRIX")
    serial = lane.get("serial")
    need(isinstance(serial, str) and serial, "SERIAL_MISSING")
    runner_scope_id = lane.get("runner_scope_id")
    need(isinstance(runner_scope_id, str) and runner_scope_id.strip() and runner_scope_id != "github.job", "RUNNER_SCOPE_ID_INVALID")
    need(lane.get("attempt") == 1, "LANE_ATTEMPT_NOT_ONE")
    need(lane.get("start_mode") == "fresh_emulator", "NOT_FRESH_EMULATOR")
    need(lane.get("restored_checkpoint") is False, "CHECKPOINT_RESTORED")
    _build_identity(lane.get("build_identity", build_identity))
    _execution_identity(lane.get("execution_identity", execution_identity))
    need(lane.get("execution_identity") == execution_identity, "LANE_EXECUTION_IDENTITY_MISMATCH")
    need(lane.get("pair") == pair, "LANE_APK_PAIR_MISMATCH")
    events = lane.get("clock_events")
    need(isinstance(events, list) and [event.get("name") for event in events] == list(REQUIRED_EVENTS), "CLOCK_EVENTS_INCOMPLETE_OR_REORDERED")
    parsed = _validate_clock_sequence(events, execution_identity, serial, runner_scope_id, api)
    stop_clock = lane.get("pre_midnight_stop_clock")
    need(isinstance(stop_clock, dict) and stop_clock.get("name") == "pre_midnight_stop", "PRE_MIDNIGHT_STOP_CLOCK_MISSING")
    stopped = _clock_event(stop_clock, execution_identity, serial, runner_scope_id, api)
    need(stopped["host_epoch"] >= parsed[1]["host_epoch"], "STOP_NOT_AFTER_EXPLICIT_SAVE")
    need(stopped["day"] == parsed[1]["day"], "STOP_AFTER_MIDNIGHT")
    need(stopped["boot"] == parsed[1]["boot"] and stopped["uptime"] >= parsed[1]["uptime"], "STOP_DEVICE_CHANGED")
    prelaunch = lane.get("prelaunch_probe")
    need(isinstance(prelaunch, dict) and prelaunch.get("name") == "prelaunch_boundary", "PRELAUNCH_PROBE_MISSING")
    prelaunch_parsed = _clock_event(prelaunch, execution_identity, serial, runner_scope_id, api)
    need(prelaunch_parsed["host_epoch"] >= stopped["host_epoch"], "PRELAUNCH_PROBE_BEFORE_STOP")
    next_day = (date.fromisoformat(stopped["day"]) + timedelta(days=1)).isoformat()
    need(prelaunch_parsed["day"] == next_day, "PRELAUNCH_NOT_NEXT_DAY")
    need(prelaunch_parsed["host"].astimezone(ZONE).date().isoformat() == next_day, "PRELAUNCH_HOST_NOT_NEXT_DAY")
    need(parse_utc(prelaunch["host_utc_before"]).astimezone(ZONE).date().isoformat() == next_day, "PRELAUNCH_HOST_BEFORE_NOT_NEXT_DAY")
    need(parse_utc(prelaunch["host_utc_after"]).astimezone(ZONE).date().isoformat() == next_day, "PRELAUNCH_HOST_AFTER_NOT_NEXT_DAY")
    _cold_reopen(lane)
    _final_quiesce(lane)
    draft_save = lane.get("draft_save")
    need(isinstance(draft_save, dict) and draft_save.get("explicit") is True and draft_save.get("status") == "草稿已保存，正文未修改。", "EXPLICIT_DRAFT_SAVE_MISSING")
    _evidence(lane)
    saved = parsed[1]
    reopened = parsed[2]
    need(reopened["host_epoch"] > saved["host_epoch"], "REOPEN_NOT_AFTER_SAVE")
    elapsed = reopened["host_epoch"] - saved["host_epoch"]
    need(elapsed <= MAX_WAIT_SECONDS, "WINDOW_MISSED")
    need(saved["day"] != reopened["day"], "NO_BUSINESS_DAY_CROSSING")
    need(date.fromisoformat(reopened["day"]) == date.fromisoformat(saved["day"]) + timedelta(days=1), "CROSSING_NOT_ONE_DAY")
    saved_adb = datetime.fromtimestamp(saved["adb"], timezone.utc).astimezone(ZONE)
    next_midnight = datetime.combine(saved_adb.date() + timedelta(days=1), datetime.min.time(), tzinfo=ZONE)
    seconds_to_midnight = (next_midnight - saved_adb).total_seconds()
    need(0 < seconds_to_midnight <= MAX_WAIT_SECONDS, "SAVE_NOT_IN_SHORT_MIDNIGHT_WINDOW")
    return {"api": api, "serial": serial, "runner_scope_id": runner_scope_id, "boot_id": parsed[0]["boot"], "wait_seconds": elapsed,
            "saved_day": saved["day"], "reopened_day": reopened["day"], "status": "PASS"}


def validate_campaign(campaign: dict[str, Any]) -> dict[str, Any]:
    """Validate one complete run; never performs scheduling or device I/O."""
    need(campaign.get("scope") == SCOPE, "SCOPE_MISMATCH")
    build_identity = campaign.get("build_identity")
    execution_identity = campaign.get("execution_identity")
    pair = campaign.get("pair")
    need(isinstance(pair, dict), "CAMPAIGN_PAIR_MISSING")
    _build_identity(build_identity)
    _execution_identity(execution_identity)
    _identity_pair(build_identity, execution_identity)
    _pair(pair)
    need(campaign.get("campaign_attempt") == 1, "CAMPAIGN_ATTEMPT_NOT_ONE")
    lanes = campaign.get("lanes")
    need(isinstance(lanes, list) and len(lanes) == 2, "EXACTLY_TWO_LANES_REQUIRED")
    need([lane.get("api") for lane in lanes] == [26, 34], "API_MATRIX_MUST_BE_26_34")
    need(lanes[0].get("runner_scope_id") != lanes[1].get("runner_scope_id"), "LANES_REUSE_RUNNER_SCOPE")
    boots = []
    for lane in lanes:
        events = lane.get("clock_events")
        need(isinstance(events, list) and events and isinstance(events[0], dict), "CLOCK_EVENTS_MISSING")
        boots.append(events[0].get("boot_id"))
    need(boots[0] != boots[1], "LANES_REUSE_BOOT")
    validated = [_lane(lane, build_identity, execution_identity, pair) for lane in lanes]
    return {"scope": SCOPE, "status": "PASS", "campaign_attempt": 1,
            "build_identity": build_identity, "execution_identity": execution_identity,
            "lanes": validated, "first_failure": None}


def first_failure(records: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Return the first failure in scheduled lane order; never replace it."""
    for record in records:
        if record.get("status") == "FAIL":
            return record.get("failure")
    return None


def aggregate_campaign(campaign: dict[str, Any], lane_results: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate already-collected results without retrying or filling missing lanes."""
    need(len(lane_results) == 2, "AGGREGATE_REQUIRES_TWO_LANE_RESULTS")
    failures = [row for row in lane_results if row.get("status") != "PASS"]
    return {"scope": SCOPE, "campaign_attempt": campaign.get("campaign_attempt"),
            "status": "PASS" if not failures else "FAIL",
            "lanes": lane_results, "first_failure": first_failure(lane_results),
            "automatic_rerun": False}


def window_result(lane: dict[str, Any]) -> dict[str, Any]:
    """Classify a missed boundary without waiting or launching a replacement."""
    if lane.get("status") == "NOT_EXECUTED":
        return {"status": "NOT_EXECUTED", "reason": "WINDOW_MISSED_NO_AUTO_RERUN"}
    events = lane.get("clock_events", [])
    names = {event.get("name") for event in events if isinstance(event, dict)}
    if "saved" not in names or "after_midnight_reopen" not in names:
        return {"status": "NOT_EXECUTED", "reason": "WINDOW_MISSED_NO_AUTO_RERUN"}
    try:
        saved = next(event for event in events if event.get("name") == "saved")
        reopened = next(event for event in events if event.get("name") == "after_midnight_reopen")
        elapsed = parse_utc(reopened["host_utc"]).timestamp() - parse_utc(saved["host_utc"]).timestamp()
    except (KeyError, StopIteration, ContractError):
        return {"status": "NOT_EXECUTED", "reason": "WINDOW_MISSED_NO_AUTO_RERUN"}
    if elapsed > MAX_WAIT_SECONDS:
        return {"status": "NOT_EXECUTED", "reason": "WINDOW_MISSED_NO_AUTO_RERUN"}
    return {"status": "PENDING", "reason": "AWAITING_REOPEN_RECEIPT"}


def write_result(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


def _raw_receipt(root: Path, receipt: dict[str, Any]) -> None:
    seq = receipt["seq"]
    stem = root / "commands" / f"{seq:04d}"
    out = stem.with_suffix(".stdout").read_bytes()
    err = stem.with_suffix(".stderr").read_bytes()
    need(receipt.get("stdout_sha256") == sha256_bytes(out), "RAW_STDOUT_SHA_MISMATCH")
    need(receipt.get("stderr_sha256") == sha256_bytes(err), "RAW_STDERR_SHA_MISMATCH")
    need(receipt.get("attempts") == 1 and isinstance(receipt.get("returncode"), int), "RAW_RECEIPT_ATTEMPT_OR_RC")
    before = parse_utc(receipt.get("host_utc_before", ""))
    after = parse_utc(receipt.get("host_utc_after", ""))
    need(after >= before, "RAW_RECEIPT_WALL_BRACKET")
    need(int(receipt.get("host_monotonic_ns_after", -1)) >= int(receipt.get("host_monotonic_ns_before", -2)), "RAW_RECEIPT_MONO_BRACKET")


def _verify_clock_raw(root: Path, event: dict[str, Any]) -> None:
    """Recompute numeric clock fields from retained bytes, not metadata flags."""
    receipts = event.get("command_receipts")
    need(isinstance(receipts, list) and len(receipts) == 3, "RAW_CLOCK_PROBES_MISSING")
    raw_values = []
    for receipt, kind in zip(receipts, ("date", "uptime", "boot_id")):
        seq = receipt.get("seq")
        need(isinstance(seq, int) and seq > 0, "RAW_CLOCK_SEQ_INVALID")
        stem = root / "commands" / f"{seq:04d}"
        raw = stem.with_suffix(".stdout").read_bytes()
        need(sha256_bytes(raw) == receipt.get("stdout_sha256"), "RAW_CLOCK_STDOUT_SHA_MISMATCH")
        raw_values.append(raw)
        expected_hash = (event.get("clock_raw_sha256") or {}).get(kind)
        need(expected_hash == sha256_bytes(raw), "RAW_CLOCK_EVENT_HASH_MISMATCH")
    try:
        adb_epoch = int(raw_values[0].decode().strip())
        uptime_ms = int(float(raw_values[1].decode().split()[0]) * 1000)
        boot_id = raw_values[2].decode().strip()
    except (UnicodeDecodeError, IndexError, ValueError) as exc:
        raise ContractError("RAW_CLOCK_PARSE_INVALID") from exc
    need(adb_epoch == int(event.get("adb_date_epoch_s")), "RAW_CLOCK_DATE_MISMATCH")
    need(uptime_ms == int(event.get("uptime_ms")), "RAW_CLOCK_UPTIME_MISMATCH")
    need(boot_id == event.get("boot_id"), "RAW_CLOCK_BOOT_MISMATCH")


def replay_raw_lane(root: Path, lane: dict[str, Any], execution_identity: dict[str, Any]) -> dict[str, Any]:
    """Re-read raw command bytes and stopped snapshot files; never trust flags alone."""
    commands = sorted((root / "commands").glob("*.json"))
    need(commands, "RAW_COMMANDS_MISSING")
    metadata = [json.loads(path.read_text()) for path in commands]
    need([x.get("seq") for x in metadata] == list(range(1, len(metadata) + 1)), "RAW_COMMAND_SEQ_GAP")
    for item in metadata:
        _raw_receipt(root, item)
        need(item.get("scope") == SCOPE and item.get("run_id") == execution_identity["run_id"] and item.get("run_attempt") == "1", "RAW_EXECUTION_MISMATCH")
        need(item.get("api") == lane.get("api"), "RAW_API_MISMATCH")
        need(item.get("serial") == lane["serial"] and item.get("runner_scope_id") == lane["runner_scope_id"], "RAW_LANE_DEVICE_MISMATCH")
    clock_events = list(lane.get("clock_events", []))
    if lane.get("pre_midnight_stop_clock") is not None:
        clock_events.append(lane["pre_midnight_stop_clock"])
    if lane.get("prelaunch_probe") is not None:
        clock_events.append(lane["prelaunch_probe"])
    clock_receipts = [r for event in clock_events for r in event.get("command_receipts", [])]
    for receipt in clock_receipts:
        _raw_receipt(root, receipt)
    for event in clock_events:
        _verify_clock_raw(root, event)
    stages = [x.get("stage") for x in metadata]
    for required in ("baseline-quiesce-stop", "baseline-relaunch", "cold-reopen-force-stop", "cold-reopen-launch", "final-quiesce-stop"):
        need(stages.count(required) == 1, "RAW_STAGE_COUNT_" + required)
    need(stages.index("baseline-quiesce-stop") < stages.index("baseline-relaunch"), "BASELINE_ORDER_INVALID")
    stop_idx = stages.index("cold-reopen-force-stop")
    launch_idx = stages.index("cold-reopen-launch")
    need(stop_idx < launch_idx, "COLD_REOPEN_ORDER_INVALID")
    saved_probe = max(i for i, stage in enumerate(stages) if stage == "clock-saved-boot")
    stop_probe = max(i for i, stage in enumerate(stages) if stage == "clock-pre_midnight_stop-boot")
    need(saved_probe < stop_idx < stop_probe < launch_idx, "STOP_LAUNCH_MIDNIGHT_ORDER_INVALID")
    final_idx = stages.index("final-quiesce-stop")
    prelaunch_event = next((e for e in clock_events if e.get("name") == "prelaunch_boundary"), None)
    need(prelaunch_event is not None, "RAW_PRELAUNCH_PROBE_MISSING")
    prelaunch_seq = min(r.get("seq", 0) for r in prelaunch_event.get("command_receipts", []))
    need(stop_probe < prelaunch_seq < launch_idx, "PRELAUNCH_PROBE_ORDER_INVALID")
    prelaunch_pid = [item for item in metadata if item.get("stage") == "cold-reopen-prelaunch-pidof"]
    need(len(prelaunch_pid) == 1, "RAW_PRELAUNCH_PIDOF_MISSING")
    pid_item = prelaunch_pid[0]
    pid_raw = (root / "commands" / f"{pid_item['seq']:04d}.stdout").read_bytes()
    need(pid_raw == b"", "RAW_PRELAUNCH_PROCESS_PRESENT")
    prelaunch = _clock_event(prelaunch_event, execution_identity, lane["serial"], lane["runner_scope_id"], lane["api"])
    need(prelaunch["day"] == (date.fromisoformat(lane["clock_events"][1]["asia_shanghai_day"]) + timedelta(days=1)).isoformat(), "RAW_PRELAUNCH_NOT_NEXT_DAY")
    need(prelaunch["host"].astimezone(ZONE).date().isoformat() == prelaunch["day"], "RAW_PRELAUNCH_HOST_NOT_NEXT_DAY")
    need(parse_utc(prelaunch_event["host_utc_before"]).astimezone(ZONE).date().isoformat() == prelaunch["day"], "RAW_PRELAUNCH_HOST_BEFORE_NOT_NEXT_DAY")
    need(parse_utc(prelaunch_event["host_utc_after"]).astimezone(ZONE).date().isoformat() == prelaunch["day"], "RAW_PRELAUNCH_HOST_AFTER_NOT_NEXT_DAY")
    # Between the retained stopped probe and final quiesce there may be only
    # the one cold-reopen am start. This catches inherited Wire.launch helpers,
    # including generic `sh am start` argv not labelled as the launch stage.
    def is_main_start(item):
        argv = item.get("argv", [])
        return any(argv[i:i + 2] == ["am", "start"] and MAIN_ACTIVITY in argv[i:]
                   for i in range(0, len(argv) - 1))
    interval = metadata[stop_idx:final_idx + 1]
    starts = [item for item in interval if is_main_start(item)]
    need(len(starts) == 1 and starts[0].get("stage") == "cold-reopen-launch", "DUPLICATE_OR_GENERIC_COLD_LAUNCH")
    # The launch receipt itself, not just the later reading, must begin after
    # the retained D+1 boundary probe.
    launch_receipt = metadata[launch_idx]
    launch_before = parse_utc(launch_receipt.get("host_utc_before", ""))
    need(launch_before.astimezone(ZONE).date() == prelaunch["host"].astimezone(ZONE).date(), "LAUNCH_RECEIPT_BEFORE_BOUNDARY")
    prelaunch_after = parse_utc(prelaunch_event.get("host_utc_after", ""))
    need(launch_before >= prelaunch_after, "LAUNCH_RECEIPT_BEFORE_PROBE")
    need(launch_idx < final_idx, "FINAL_QUIESCE_BEFORE_LAUNCH")
    # The post-midnight clock event must be observed after the real launch
    # receipt, not merely reported by lane metadata.
    after_event = next((e for e in clock_events if e.get("name") == "after_midnight_reopen"), None)
    need(after_event is not None, "AFTER_REOPEN_CLOCK_MISSING")
    after_seq = min(r.get("seq", 0) for r in after_event.get("command_receipts", []))
    need(launch_idx + 1 < after_seq, "AFTER_CLOCK_NOT_AFTER_LAUNCH")
    return {"commands": len(metadata), "stages": stages, "raw_verified": True}


def _snapshot_files(root: Path, label: str) -> tuple[dict[str, Any], dict[str, bytes]]:
    folder = root / label
    state_path = folder / "state.json"
    db_path = folder / "pocket-v12.db"
    directory_path = folder / "directory.txt"
    need(state_path.is_file() and db_path.is_file() and directory_path.is_file(), "SNAPSHOT_FILES_MISSING_" + label)
    # Bind the primary database to the exact stopped inventory.  In particular,
    # never open the primary while a WAL/journal companion is still elsewhere.
    inventory = directory_path.read_text().splitlines()
    need(inventory.count("pocket-v12.db") == 1 and len(inventory) == len(set(inventory)), "SNAPSHOT_DATABASE_DIRECTORY_INVALID_" + label)
    need(set(inventory) <= set(SQLITE_DB_FILES), "SNAPSHOT_DATABASE_COMPANION_INVALID_" + label)
    need(all((folder / name).is_file() for name in inventory), "SNAPSHOT_DATABASE_COMPANION_MISSING_" + label)
    actual = {p.name for p in folder.glob("pocket-v12.db*") if p.is_file()}
    need(actual == set(inventory), "SNAPSHOT_DATABASE_INVENTORY_MISMATCH_" + label)
    state = json.loads(state_path.read_bytes())
    db_meta = folder / "database.json"
    need(db_meta.is_file(), "SNAPSHOT_DATABASE_METADATA_MISSING_" + label)
    db_info = json.loads(db_meta.read_text())
    db_bytes = db_path.read_bytes()
    need(db_info.get("sha256") == sha256_bytes(db_bytes), "SNAPSHOT_DATABASE_SHA_MISMATCH_" + label)
    business_path = folder / "business-state.json"
    need(business_path.is_file(), "SNAPSHOT_BUSINESS_STATE_MISSING_" + label)
    summary = json.loads(business_path.read_text())
    need(summary == state, "SNAPSHOT_BUSINESS_STATE_MISMATCH_" + label)
    with tempfile.TemporaryDirectory(prefix="r18-sqlite-") as temp:
        # Copy every retained companion beside the primary before opening it.
        # This makes WAL/journal recovery part of the captured snapshot, not
        # an accidental read of a live source path.
        local = Path(temp)
        for name in inventory:
            shutil.copyfile(folder / name, local / name)
        local_db = local / "pocket-v12.db"
        with sqlite3.connect(f"file:{local_db}?mode=ro", uri=True) as db:
            need(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "SNAPSHOT_SQLITE_INVALID_" + label)
            tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            need(set(REQUIRED_SQLITE_TABLES) <= set(tables), "SNAPSHOT_SQLITE_BUSINESS_TABLES_MISSING_" + label)
            # Reconstruct the complete user-table state independently.  state.json
            # is only a cross-check; target/revision are never sourced from it.
            rebuilt = {}
            for table in tables:
                safe = table.replace('"', '""')
                cols = [r[1] for r in db.execute('PRAGMA table_info("' + safe + '")')]
                rows = [list(r) for r in db.execute('SELECT rowid AS __rowid__, * FROM "' + safe + '" ORDER BY rowid')]
                rebuilt[table] = {"columns": ["__rowid__", *cols], "rows": rows}
            meta_state = db_info.get("canonical_sql")
            need(meta_state == rebuilt, "SNAPSHOT_SQL_CANONICAL_STATE_MISMATCH_" + label)
            need(state == rebuilt, "SNAPSHOT_STATE_SQLITE_MISMATCH_" + label)
    listing = (root / f"{label}-draft-directory.txt").read_text()
    entries = listing[:-1].split("\n") if listing.endswith("\n") and listing[:-1] else []
    raw = {}
    for entry in entries:
        if entry.endswith(".draft"):
            path = root / f"{label}-{entry}"
            need(path.is_file(), "SNAPSHOT_DRAFT_BYTES_MISSING_" + label)
            raw[entry] = path.read_bytes()
    meta = json.loads((root / f"{label}-draft-directory.json").read_text())
    need(meta.get("entries") == entries and meta.get("listing_sha256") == sha256_bytes(listing.encode()), "SNAPSHOT_LISTING_MISMATCH_" + label)
    for entry, value in raw.items():
        need(meta.get("draft_sha256", {}).get(entry) == sha256_bytes(value), "SNAPSHOT_DRAFT_SHA_MISMATCH_" + label)
    return state, raw


def _ui_recovery_evidence(root: Path, lane: dict[str, Any]) -> None:
    recovery = lane.get("explicit_recovery")
    need(isinstance(recovery, dict), "UI_RECOVERY_EVIDENCE_MISSING")
    need(recovery.get("ui_files") == ["before-recovery.xml", "recovery-confirmation.xml", "after-recovery.xml"], "UI_RECOVERY_FILES_INCOMPLETE")
    def xml(name):
        path = root / name
        need(path.is_file(), "UI_XML_MISSING_" + name)
        try: return ET.parse(path).getroot()
        except ET.ParseError as exc: raise ContractError("UI_XML_INVALID_" + name) from exc
    def hits(node, **attrs):
        return [n for n in node.iter("node") if all(n.get(k) == v for k,v in attrs.items())]
    before = xml("before-recovery.xml")
    confirm = xml("recovery-confirmation.xml")
    after = xml("after-recovery.xml")
    need(len(hits(before, **{"content-desc":"note-draft-recover", "class":"android.widget.Button", "enabled":"true"})) == 1, "UI_RECOVER_CONTROL_MISSING")
    need(len(hits(confirm, text="恢复草稿？")) == 1, "UI_CONFIRM_TITLE_MISSING")
    need(len(hits(confirm, text="恢复", **{"class":"android.widget.Button", "enabled":"true"})) == 1, "UI_CONFIRM_ACTION_MISSING")
    need(len(hits(after, **{"content-desc":"文字内容", "class":"android.widget.EditText", "text":"R18Draft"})) == 1, "UI_RECOVERED_TEXT_MISSING")
    actions = recovery.get("actions")
    need(actions == {"recover":"note-draft-recover", "confirm":"恢复"}, "UI_RECOVERY_ACTION_METADATA_INVALID")
    def bounds(node):
        raw=node.get("bounds", "")
        import re
        m=re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", raw)
        return tuple(map(int,m.groups())) if m else None
    def tap_inside(stage, frame, attrs):
        hit=[n for n in frame.iter("node") if all(n.get(k)==v for k,v in attrs.items())]
        need(len(hit)==1, "UI_TAP_TARGET_MISSING_"+stage)
        b=bounds(hit[0]); need(b is not None, "UI_TAP_BOUNDS_MISSING_"+stage)
        rows=[json.loads(p.read_text()) for p in sorted((root/"commands").glob("*.json")) if json.loads(p.read_text()).get("stage")==stage]
        need(len(rows)==1, "UI_TAP_RECEIPT_MISSING_"+stage)
        argv=rows[0].get("argv", []); need(argv[-4:-2] == ["input", "tap"], "UI_TAP_ARGV_INVALID_"+stage)
        x,y=int(argv[-2]),int(argv[-1]); left,top,right,bottom=b
        need(left <= x <= right and top <= y <= bottom, "UI_TAP_OUTSIDE_XML_"+stage)
    tap_inside("r18-recover-control-tap", before, {"content-desc":"note-draft-recover", "class":"android.widget.Button", "enabled":"true"})
    tap_inside("r18-recover-confirm-tap", confirm, {"text":"恢复", "class":"android.widget.Button", "enabled":"true"})
    stages = [json.loads(p.read_text()).get("stage") for p in sorted((root / "commands").glob("*.json"))]
    need(any("cold-reopen-launch" == stage for stage in stages), "LAUNCH_RECEIPT_MISSING")
    need(any("r18-recover-control-tap" == stage for stage in stages), "RECOVERY_TAP_RECEIPT_MISSING")
    need(any("r18-recover-confirm-tap" == stage for stage in stages), "CONFIRM_TAP_RECEIPT_MISSING")
    need(stages.index("cold-reopen-launch") < stages.index("r18-recover-control-tap"), "RECOVERY_BEFORE_LAUNCH")
    after_event = next((e for e in lane.get("clock_events", []) if e.get("name") == "after_midnight_reopen"), None)
    need(after_event is not None, "AFTER_REOPEN_CLOCK_MISSING")
    after_seq = min(r.get("seq", 0) for r in after_event.get("command_receipts", []))
    need(after_seq < min(i + 1 for i, stage in enumerate(stages) if stage == "r18-recover-control-tap"), "RECOVERY_BEFORE_AFTER_CLOCK")
    need(stages.index("r18-recover-confirm-tap") < stages.index("final-quiesce-stop"), "CONFIRM_AFTER_FINAL_STOP")
    need(stages.index("cold-reopen-launch") < stages.index("final-quiesce-stop"), "LAUNCH_NOT_BEFORE_FINAL_STOP")


def replay_file_backed_lane(root: Path, lane: dict[str, Any], execution_identity: dict[str, Any]) -> dict[str, Any]:
    """Replay lane artifacts from disk, including bytes, DB integrity and ordering."""
    raw = replay_raw_lane(root, lane, execution_identity)
    _ui_recovery_evidence(root, lane)
    wait = lane.get("natural_wait")
    need(isinstance(wait, dict) and 0 < wait.get("seconds_to_midnight", 0) <= MAX_WAIT_SECONDS and 0 < wait.get("sleep_seconds", 0) <= MAX_WAIT_SECONDS, "NATURAL_WAIT_BOUND_INVALID")
    before_state, before_drafts = _snapshot_files(root, "baseline")
    saved_state, saved_drafts = _snapshot_files(root, "saved")
    after_state, after_drafts = _snapshot_files(root, "after-midnight-reopen")
    # Compare every captured table, column, row, and rowid across all three
    # stopped snapshots; a summary hash or one witness row is insufficient.
    need(before_state == saved_state == after_state, "CANONICAL_SQLITE_STATE_CHANGED")
    target = lane.get("evidence", {}).get("target_leaf")
    need(isinstance(target, str) and target not in before_drafts and target in saved_drafts and target in after_drafts, "TARGET_DRAFT_SEQUENCE_INVALID")
    need(saved_drafts[target] == after_drafts[target], "TARGET_DRAFT_BYTES_CHANGED")
    owner, note, block = (lane.get("evidence", {}).get(k) for k in ("owner", "note", "block"))
    need(isinstance(owner, int) and isinstance(note, str) and isinstance(block, str), "TARGET_SLOT_IDENTITY_MISSING")
    target_saved = draft_replay.parse_record(saved_drafts[target], owner, note, block)
    target_after = draft_replay.parse_record(after_drafts[target], owner, note, block)
    need(target_saved.get("present") is True and target_saved.get("text") == "R18Draft", "TARGET_PTDR_CONTENT_INVALID")
    need(target_after == target_saved, "TARGET_PTDR_IDENTITY_CHANGED")
    anchor = lane.get("canonical_anchor")
    need(isinstance(anchor, dict) and anchor.get("original") == "R18Original", "R18_ORIGINAL_ANCHOR_MISSING")
    def table_row(state, table, **wanted):
        value=state.get(table, {}); cols=value.get("columns", [])
        hits=[]
        for row in value.get("rows", []):
            # Canonical SQLite rows include rowid; retain column/row alignment
            # while matching logical IDs.
            index={name:i for i,name in enumerate(cols)}
            if all(name in index and row[index[name]] == expected for name, expected in wanted.items()):
                hits.append(row)
        return hits
    note_rows=table_row(before_state, "notes", id=anchor.get("note"), activity_id=anchor.get("owner"))
    block_rows=table_row(before_state, "blocks", id=anchor.get("block"), note_id=anchor.get("note"))
    rev_rows=table_row(before_state, "revision", id=1)
    need(len(note_rows)==1 and len(block_rows)==1 and len(rev_rows)==1, "R18_STABLE_DB_ROWS_MISSING")
    bcols=before_state["blocks"]["columns"]; need(block_rows[0][bcols.index("text")] == "R18Original", "R18_ORIGINAL_DB_TEXT_MISMATCH")
    rcols=before_state["revision"]["columns"]; need(rev_rows[0][rcols.index("value")] == anchor.get("revision"), "R18_REVISION_ANCHOR_MISMATCH")
    neighbor_leaf = lane.get("evidence", {}).get("neighbor_leaf")
    need(isinstance(neighbor_leaf, str) and neighbor_leaf in before_drafts and neighbor_leaf in after_drafts, "NEIGHBOR_DRAFT_LEAF_MISSING")
    need(len(before_drafts[neighbor_leaf]) > 32 and len(after_drafts[neighbor_leaf]) > 32, "NEIGHBOR_DRAFT_EMPTY")
    neighbor_owner, neighbor_note, neighbor_block = (lane.get("evidence", {}).get(k) for k in ("neighbor_owner", "neighbor_note", "neighbor_block"))
    need(isinstance(neighbor_owner, int) and isinstance(neighbor_note, str) and isinstance(neighbor_block, str), "NEIGHBOR_SLOT_IDENTITY_MISSING")
    neighbor_record = draft_replay.parse_record(before_drafts[neighbor_leaf], neighbor_owner, neighbor_note, neighbor_block)
    need(neighbor_record.get("present") is True and neighbor_record.get("text") == "R18NeighborDraft", "NEIGHBOR_PTDR_CONTENT_INVALID")
    neighbors_before = {k: v for k, v in before_drafts.items()}
    neighbors_after = {k: v for k, v in after_drafts.items() if k != target}
    need(set(neighbors_before) == set(neighbors_after), "NEIGHBOR_SET_CHANGED")
    for key, value in neighbors_before.items():
        need(value == neighbors_after[key], "NEIGHBOR_BYTES_CHANGED")
    return {"status": "PASS", "raw": raw, "baseline_state_sha256": sha256_bytes(json.dumps(before_state, sort_keys=True, ensure_ascii=False).encode()), "target_leaf": target, "neighbor_count": len(neighbors_before)}


def replay_campaign_artifacts(campaign: dict[str, Any], lane_roots: list[Path]) -> dict[str, Any]:
    """Validate aggregate identity then replay both lane directories from disk."""
    validated = validate_campaign(campaign)
    need(len(lane_roots) == 2, "CAMPAIGN_LANE_ROOT_COUNT")
    results = []
    for lane, root in zip(campaign["lanes"], lane_roots):
        results.append(replay_file_backed_lane(root, lane, campaign["execution_identity"]))
    return {"scope": SCOPE, "status": "PASS", "campaign": validated, "lanes": results, "raw_replay": True}


def cli_report(argv: list[str] | None = None) -> int:
    """CLI entry for independent replay of two already-collected lane roots."""
    import argparse
    parser = argparse.ArgumentParser(description="Replay/report one R18 API26/API34 campaign")
    parser.add_argument("--campaign", type=Path, required=True)
    parser.add_argument("--lane-26", type=Path, required=True)
    parser.add_argument("--lane-34", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    campaign = json.loads(args.campaign.read_text())
    result = replay_campaign_artifacts(campaign, [args.lane_26, args.lane_34])
    write_result(args.output, result)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "report":
        raise SystemExit(cli_report(sys.argv[2:]))
