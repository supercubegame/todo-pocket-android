package com.supercubegame.pockettodo;

import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;

/**
 * Read-only source selection for the task-09 activity-board candidate.
 *
 * This is deliberately a local adapter contract, not a database migration or
 * an Android screen.  The caller supplies an explicit most-recent activity
 * history and activity/step snapshots.  No choice is inferred from a title,
 * array position, ordinary todo, check-in, ledger row, or current wall clock.
 */
public final class ActivityResumeSelector {
    private ActivityResumeSelector() {}

    public enum Filter {
        ALL,
        TODAY_DUE,
        PENDING_RETURN,
        IN_PROGRESS
    }

    /** Opening an activity never means that a step was completed. */
    public enum Action {
        CONTINUE_STEP,
        REVIEW_RECORD,
        CHECK_PENDING_RETURN,
        VIEW_ACTIVITY
    }

    /** Legacy paths have no completion column. UNKNOWN is not a guessed state. */
    public enum Completion {
        UNKNOWN,
        INCOMPLETE,
        COMPLETED
    }

    public static final class Step {
        /** Numeric compatibility ID used by the earlier selector API. */
        public final long id;
        /** Durable identity when supplied by the data layer; never a title/index key. */
        public final String stableId;
        public final int position;
        public final String title;
        /** Compatibility projection: UNKNOWN is false but must be inspected via completion. */
        public final boolean completed;
        public final Completion completion;

        public Step(long id, int position, String title, boolean completed) {
            this(id, Long.toString(id), position, title, completed ? Completion.COMPLETED : Completion.INCOMPLETE);
        }

        public Step(long id, int position, String title, Completion completion) {
            this(id, Long.toString(id), position, title, completion);
        }

        public Step(String stableId, int position, String title, boolean completed) {
            this(stableId, position, title, completed ? Completion.COMPLETED : Completion.INCOMPLETE);
        }

        public Step(String stableId, int position, String title, Completion completion) {
            this(stableNumericId(stableId), stableId, position, title, completion);
        }

        private Step(long id, String stableId, int position, String title, Completion completion) {
            if (id <= 0) throw new IllegalArgumentException("step id must be positive");
            if (stableId == null || stableId.trim().isEmpty()) throw new IllegalArgumentException("stable step ID is blank");
            if (position < 0) throw new IllegalArgumentException("step position must be non-negative");
            if (completion == null) throw new IllegalArgumentException("completion is required");
            this.id = id;
            this.stableId = stableId;
            this.position = position;
            this.title = cleanTitle(title, "step title");
            this.completion = completion;
            this.completed = completion == Completion.COMPLETED;
        }

        private static long stableNumericId(String value) {
            if (value == null || value.trim().isEmpty()) throw new IllegalArgumentException("stable step ID is blank");
            long h = 1125899906842597L;
            for (int i = 0; i < value.length(); i++) h = 31 * h + value.charAt(i);
            h &= Long.MAX_VALUE;
            return h == 0 ? 1 : h;
        }

        public boolean explicitlyCompleted() {
            return completion == Completion.COMPLETED;
        }
    }

    public static final class Activity {
        public final long id;
        public final String title;
        public final String category;
        public final boolean archived;
        public final LocalDate deadline;
        public final boolean pendingReturn;
        private final List<Step> orderedSteps;

        /**
         * @param steps explicit, stably identified steps; order is by position
         * @param deadline nullable; no deadline is not treated as today
         */
        public Activity(long id, String title, String category, boolean archived,
                        LocalDate deadline, boolean pendingReturn, List<Step> steps) {
            if (id <= 0) throw new IllegalArgumentException("activity id must be positive");
            if (steps == null) throw new IllegalArgumentException("steps are required");
            this.id = id;
            this.title = cleanTitle(title, "activity title");
            this.category = cleanTitle(category, "category");
            this.archived = archived;
            this.deadline = deadline;
            this.pendingReturn = pendingReturn;

            ArrayList<Step> copy = new ArrayList<>(steps);
            copy.sort(Comparator.comparingInt(step -> step.position));
            Set<String> stableIds = new HashSet<>();
            Set<Integer> positions = new HashSet<>();
            for (Step step : copy) {
                if (step == null) throw new IllegalArgumentException("step is null");
                if (!stableIds.add(step.stableId)) throw new IllegalArgumentException("duplicate step id");
                if (!positions.add(step.position)) throw new IllegalArgumentException("duplicate step position");
            }
            orderedSteps = Collections.unmodifiableList(copy);
        }

        public List<Step> steps() {
            return orderedSteps;
        }
    }

    public static final class Target {
        public final long activityId;
        public final String activityTitle;
        public final String category;
        /** Zero only when the activity has no active step. Otherwise stable step ID. */
        /** Numeric compatibility ID; use stepStableId for persistence/routing. */
        public final long stepId;
        public final String stepStableId;
        public final int stepPosition;
        public final String stepTitle;
        public final Action action;
        public final boolean expired;
        public final int completedCount;
        public final int stepCount;
        public final boolean pendingReturn;
        public final Completion stepCompletion;

        private Target(Activity activity, Step current, Action action, LocalDate today) {
            activityId = activity.id;
            activityTitle = activity.title;
            category = activity.category;
            stepId = current == null ? 0 : current.id;
            stepStableId = current == null ? "" : current.stableId;
            stepPosition = current == null ? -1 : current.position;
            stepTitle = current == null ? "" : current.title;
            stepCompletion = current == null ? null : current.completion;
            this.action = action;
            expired = activity.deadline != null && activity.deadline.isBefore(today);
            int done = 0;
            for (Step step : activity.orderedSteps) if (step.completed) done++;
            completedCount = done;
            stepCount = activity.orderedSteps.size();
            pendingReturn = activity.pendingReturn;
        }
    }

    /**
     * Returns visible activities in caller-provided/manual order.  This method
     * does not sort, mutate, or manufacture an item for an empty source.
     */
    public static List<Activity> filter(List<Activity> source, Filter filter, LocalDate today) {
        if (source == null || filter == null || today == null) {
            throw new IllegalArgumentException("source, filter and today are required");
        }
        validateActivities(source);
        ArrayList<Activity> result = new ArrayList<>();
        for (Activity activity : source) {
            if (activity.archived) continue;
            boolean keep;
            switch (filter) {
                case ALL:
                    keep = true;
                    break;
                case TODAY_DUE:
                    keep = today.equals(activity.deadline);
                    break;
                case PENDING_RETURN:
                    keep = activity.pendingReturn;
                    break;
                case IN_PROGRESS:
                    keep = current(activity) != null
                            && (activity.deadline == null || !activity.deadline.isBefore(today));
                    break;
                default:
                    throw new AssertionError(filter);
            }
            if (keep) result.add(activity);
        }
        return Collections.unmodifiableList(result);
    }

    /**
     * Selects the first existing, non-archived ID in an explicit newest-first
     * history.  A stale ID is ignored; a real empty/finished activity remains
     * the selected source so that an older activity is not silently substituted.
     */
    public static Optional<Target> selectRecent(List<Activity> source,
                                                 List<Long> recentActivityIds,
                                                 LocalDate today) {
        if (source == null || recentActivityIds == null || today == null) {
            throw new IllegalArgumentException("source, history and today are required");
        }
        validateActivities(source);
        Set<Long> seenHistory = new HashSet<>();
        for (Long id : recentActivityIds) {
            if (id == null || id <= 0 || !seenHistory.add(id)) {
                throw new IllegalArgumentException("history must contain unique positive IDs");
            }
        }
        Map<Long, Activity> byId = new HashMap<>();
        for (Activity activity : source) byId.put(activity.id, activity);
        for (Long id : recentActivityIds) {
            Activity activity = byId.get(id);
            if (activity == null || activity.archived) continue;
            Step next = current(activity);
            Action action;
            if (next != null) {
                action = next.completion == Completion.UNKNOWN
                        || (activity.deadline != null && activity.deadline.isBefore(today))
                        ? Action.REVIEW_RECORD : Action.CONTINUE_STEP;
            } else if (activity.pendingReturn) {
                action = Action.CHECK_PENDING_RETURN;
            } else {
                action = Action.VIEW_ACTIVITY;
            }
            return Optional.of(new Target(activity, next, action, today));
        }
        return Optional.empty();
    }

    private static Step current(Activity activity) {
        for (Step step : activity.orderedSteps) if (step.completion != Completion.COMPLETED) return step;
        return null;
    }

    private static void validateActivities(List<Activity> source) {
        Set<Long> ids = new HashSet<>();
        for (Activity activity : source) {
            if (activity == null) throw new IllegalArgumentException("activity is null");
            if (!ids.add(activity.id)) throw new IllegalArgumentException("duplicate activity id");
        }
    }

    private static String cleanTitle(String value, String label) {
        if (value == null || value.trim().isEmpty()) throw new IllegalArgumentException(label + " is blank");
        return value.trim();
    }
}
