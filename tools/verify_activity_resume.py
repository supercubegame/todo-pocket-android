#!/usr/bin/env python3
"""Host-only checks for the bounded task-09 source-selection candidate.

Compiles only the pure Java adapter and an exact non-empty fixture.  It does
not launch Android, open SQLite, write app data, or claim UI acceptance.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src/main/java/com/supercubegame/pockettodo/ActivityResumeSelector.java"

HOST = r'''package com.supercubegame.pockettodo;
import java.time.*;
import java.util.*;

final class ActivityResumeFast {
    static int checks;
    static void yes(boolean value, String message) { if (!value) throw new AssertionError(message); checks++; }
    static void no(Runnable run, String message) {
        try { run.run(); } catch (IllegalArgumentException expected) { checks++; return; }
        throw new AssertionError(message);
    }
    static ActivityResumeSelector.Step s(long id, int pos, String title, boolean done) {
        return new ActivityResumeSelector.Step(id, pos, title, done);
    }
    static ActivityResumeSelector.Activity a(long id, String title, String cat, boolean archived,
                                              String deadline, boolean pending,
                                              ActivityResumeSelector.Step... steps) {
        return new ActivityResumeSelector.Activity(id, title, cat, archived,
            deadline.isEmpty() ? null : LocalDate.parse(deadline), pending, Arrays.asList(steps));
    }
    public static void main(String[] args) {
        LocalDate today = LocalDate.of(2026, 12, 8);
        // Exact non-empty fixture: duplicate titles, two independent activities,
        // archived/empty/finished/expired records, and a pending-return record.
        ActivityResumeSelector.Activity supermarket = a(101, "同名活动", "购物", false, "2026-12-08", false,
            s(1002, 1, "同名步骤", false), s(1001, 0, "已完成步骤", true));
        ActivityResumeSelector.Activity transport = a(202, "同名活动", "交通", false, "2026-12-11", false,
            s(2001, 0, "出行核对", true), s(2002, 1, "待记次数", false));
        ActivityResumeSelector.Activity archived = a(303, "已归档", "旧分类", true, "2026-12-08", false,
            s(3001, 0, "不应出现", false));
        ActivityResumeSelector.Activity empty = a(404, "空活动", "日常", false, "", false);
        ActivityResumeSelector.Activity finished = a(505, "已完成", "日常", false, "2026-12-08", true,
            s(5001, 0, "已做", true));
        ActivityResumeSelector.Activity expired = a(606, "过期活动", "购物", false, "2026-12-06", false,
            s(6001, 0, "仅供回看", false));
        List<ActivityResumeSelector.Activity> rows = Arrays.asList(
            supermarket, transport, archived, empty, finished, expired);

        ActivityResumeSelector.Target selected = ActivityResumeSelector
            .selectRecent(rows, Arrays.asList(202L, 101L), today).orElseThrow();
        yes(selected.activityId == 202 && selected.stepId == 2002,
            "must choose stable activity/step IDs, not duplicate title");
        yes(selected.stepPosition == 1 && selected.action == ActivityResumeSelector.Action.CONTINUE_STEP,
            "must preserve manual order and active action");
        yes(selected.completedCount == 1 && selected.stepCount == 2,
            "completed count must not be inferred from opening");

        ActivityResumeSelector.Target first = ActivityResumeSelector
            .selectRecent(rows, Arrays.asList(101L), today).orElseThrow();
        yes(first.activityId == 101 && first.stepId == 1002 && first.stepPosition == 1,
            "completed step must be skipped by stable ID/order");
        yes(first.stepTitle.equals("同名步骤"), "duplicate step title is still readable");

        ActivityResumeSelector.Target old = ActivityResumeSelector
            .selectRecent(rows, Arrays.asList(606L), today).orElseThrow();
        yes(old.action == ActivityResumeSelector.Action.REVIEW_RECORD && old.expired,
            "expired activity must not be encouraged to continue");
        ActivityResumeSelector.Target done = ActivityResumeSelector
            .selectRecent(rows, Arrays.asList(505L), today).orElseThrow();
        yes(done.action == ActivityResumeSelector.Action.CHECK_PENDING_RETURN && done.stepId == 0,
            "finished steps go to pending-return action, not a fake step");
        ActivityResumeSelector.Target blank = ActivityResumeSelector
            .selectRecent(rows, Arrays.asList(404L), today).orElseThrow();
        yes(blank.action == ActivityResumeSelector.Action.VIEW_ACTIVITY && blank.stepId == 0,
            "empty activity has a view action and no invented step");
        yes(ActivityResumeSelector.selectRecent(rows, Arrays.asList(303L), today).isEmpty(),
            "archived recent source is not surfaced");
        yes(ActivityResumeSelector.selectRecent(rows, Collections.emptyList(), today).isEmpty(),
            "no recent source must not invent one");

        List<ActivityResumeSelector.Activity> due = ActivityResumeSelector.filter(
            rows, ActivityResumeSelector.Filter.TODAY_DUE, today);
        yes(due.size() == 2 && due.get(0).id == 101 && due.get(1).id == 505,
            "today filter preserves caller/manual order and excludes no-date");
        List<ActivityResumeSelector.Activity> pending = ActivityResumeSelector.filter(
            rows, ActivityResumeSelector.Filter.PENDING_RETURN, today);
        yes(pending.size() == 1 && pending.get(0).id == 505, "pending filter is independent");
        List<ActivityResumeSelector.Activity> doing = ActivityResumeSelector.filter(
            rows, ActivityResumeSelector.Filter.IN_PROGRESS, today);
        yes(doing.size() == 2 && doing.get(0).id == 101 && doing.get(1).id == 202,
            "in-progress filter excludes expired, archived, and finished records");
        yes(ActivityResumeSelector.filter(rows, ActivityResumeSelector.Filter.ALL, today).size() == 5,
            "all filter excludes only archived records");

        // Opening/selecting is pure: the same fixture still reports the same
        // completed flags. Ordinary todos and daily check-ins are not inputs.
        yes(supermarket.steps().get(0).completed && !supermarket.steps().get(1).completed,
            "opening must not mutate activity steps");
        yes(transport.steps().get(0).completed && !transport.steps().get(1).completed,
            "independent activity completion remains unchanged");

        no(() -> new ActivityResumeSelector.Step(0, 0, "bad", false), "zero step ID accepted");
        no(() -> new ActivityResumeSelector.Activity(707, "bad", "x", false, null, false,
            Arrays.asList(s(7001, 0, "same", false), s(7002, 0, "same", false))), "duplicate position accepted");
        no(() -> ActivityResumeSelector.selectRecent(rows, Arrays.asList(101L, 101L), today),
            "duplicate recent IDs accepted");
        System.out.println("ACTIVITY_RESUME_FAST " + checks
            + " PASS LOCAL_CANDIDATE_ONLY_NO_UI_OR_DB_WRITE");
    }
}
'''

def main():
    if not SOURCE.is_file():
        raise SystemExit("missing candidate source: " + str(SOURCE))
    javac = ["javac"] if shutil.which("javac") else ["java", "-m", "jdk.compiler/com.sun.tools.javac.Main"]
    with tempfile.TemporaryDirectory(prefix="activity-resume-") as out:
        out = Path(out)
        harness = out / "ActivityResumeFast.java"
        harness.write_text(HOST, encoding="utf-8")
        subprocess.run([*javac, "-encoding", "UTF-8", "-d", str(out), str(SOURCE), str(harness)],
                       check=True, timeout=40)
        result = subprocess.run(["java", "-cp", str(out), "com.supercubegame.pockettodo.ActivityResumeFast"],
                                check=True, text=True, capture_output=True, timeout=25)
        line = result.stdout.strip()
        expected_prefix = "ACTIVITY_RESUME_FAST "
        if not line.startswith(expected_prefix) or " PASS LOCAL_CANDIDATE_ONLY_NO_UI_OR_DB_WRITE" not in line:
            raise AssertionError("unexpected candidate receipt: " + line)
        print(line)

if __name__ == "__main__":
    main()
