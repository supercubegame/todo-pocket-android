# Task 09 bounded activity-board candidate

Source: task 09 in the handoff `tasks.csv`: with a recorded activity, enter it once at the current unfinished step; do not invent a card when there is no recent activity; opening must not check in or settle money. Task 51 supplies the stable activity/step ID and manual-order contract. The source candidate is intentionally separate from the current Android navigation because the pinned native tree has no activity-board affordance on the home tab.

## Candidate

`ActivityResumeSelector` is a read-only, pure-Java adapter contract. A caller supplies:

- an explicit newest-first recent activity ID history;
- activity IDs, category, optional deadline, pending-return state, archive state;
- explicitly stable step IDs, manual positions, titles, and completion state.

`selectRecent` returns no target for empty history, stale-only history, or an archived-only history. It does not fall back from a real empty/finished selected activity to an older activity. It chooses the first active step by position and returns its stable activity ID + step ID. Duplicate titles therefore do not alias. Expired active activities return `REVIEW_RECORD`, never a continue action. Empty/finished activities return `VIEW_ACTIVITY` or `CHECK_PENDING_RETURN` without inventing a step.

`filter` provides `ALL`, `TODAY_DUE`, `PENDING_RETURN`, and `IN_PROGRESS` while preserving caller/manual order. A missing deadline never becomes today. The candidate has no input for ordinary todos, check-ins, notes, or ledger writes; selecting/opening cannot alter them.

## Host check

From a checkout containing the candidate files:

```sh
python3 tools/verify_activity_resume.py
```

The check compiles only the pure candidate against an exact non-empty fixture (duplicate activity titles, duplicate step titles, two independent activities, completed/active steps, archived/empty/finished/expired records, pending return, no recent history) and reports `LOCAL_CANDIDATE_ONLY_NO_UI_OR_DB_WRITE`. It does not certify Android UI or persistence.

## Minimal UI handoff (not implemented here)

1. On the home page's activity-board tab, add a conditional `resume` card only when the persisted recent-activity history resolves to a non-archived activity. Render activity title, `completedCount / stepCount`, current step title, and an explicit action label.
2. On activation, pass the returned `(activityId, stepId, action)` to the existing activity detail route. Scroll/focus that exact step by stable ID; do not use title or array index as identity.
3. Keep keyword, category, filter, and scroll state in the board route when returning. Filters should call the read-only selector and preserve manual order.
4. The route handler must not call check-in, step-complete, ledger, or todo APIs. Completion remains a separate explicit step action and can be undone.
5. Render expired as `查看记录` / `REVIEW_RECORD`, empty or finished as `查看活动`, and pending-return as `核对待返`; never encourage an expired continuation.

This handoff is deliberately not a schema migration, Gradle/device change, remote/schedule change, or modification of R18/4-lane/6-lane candidates.
