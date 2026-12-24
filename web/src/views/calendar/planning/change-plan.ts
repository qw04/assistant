/** Changes to a day's plan, each sent as the whole plan, which the API checks (ADR 0007). */

import { useQueryClient } from "@tanstack/react-query";

import { answer, api, type Schemas } from "../../../shared/api/client.ts";
import { ApiFailure, isRecord } from "../../../shared/api/failure.ts";
import { useSay } from "../../../shared/messages.tsx";
import { dayAt, instantAt, shown, shownDay } from "../../../shared/time.ts";
import { type Saving, useSave } from "../../../shared/use-save.ts";
import { CALENDAR_KEY, daysQuery } from "../data.ts";
import type { DayPlan } from "../happenings.ts";

/** A task's time in a plan, saved or not. */
export type PlannedTime = Pick<Schemas["BlockOut"], "task_id" | "title" | "starts_at" | "ends_at">;

interface NewVersion {
  /** The day as the owner saw it: the change is refused if it is another by now. */
  plan: Pick<DayPlan, "day" | "timezone" | "version">;
  /** What to say once it is saved. */
  done: string;
}

interface PlanChange extends NewVersion {
  /** Everything the day will hold. */
  times: PlannedTime[];
}

interface Restoring extends NewVersion {
  /** The one to go back to. */
  version: number;
  /** What to say if nothing of it could come back. */
  nothing: string;
}

const CHANGED_ELSEWHERE =
  "This day’s plan was changed elsewhere meanwhile, so nothing was saved. Look at the day as it is now, then try again.";

/** Gives a function that loads the calendar again, after any change to it. */
export function useCalendarChanged(): () => void {
  const queries = useQueryClient();
  return () => void queries.invalidateQueries({ queryKey: CALENDAR_KEY });
}

/** Gives a function that shows a block of a day as the API just answered it, until it is loaded. */
export function useShowBlock(
  day: string,
): (id: string, changed: Partial<Schemas["BlockOut"]>) => void {
  const queries = useQueryClient();
  const calendarChanged = useCalendarChanged();
  return (id, changed) => {
    queries.setQueryData(daysQuery(day, day).queryKey, (plans) =>
      plans?.map((plan) => ({
        ...plan,
        blocks: plan.blocks.map((block) => (block.id === id ? { ...block, ...changed } : block)),
      })),
    );
    calendarChanged();
  };
}

/** The plan's times without the block `out`, and with `put`. */
export function timesWith(
  plan: DayPlan,
  { out, put }: { out?: string | undefined; put?: PlannedTime },
): PlannedTime[] {
  const others = plan.blocks.filter(({ id }) => id !== out);
  // It is there already if an earlier try was saved but its answer was lost.
  const isThere = others.some(
    (other) =>
      other.task_id === put?.task_id &&
      Date.parse(other.starts_at) === Date.parse(put.starts_at) &&
      Date.parse(other.ends_at) === Date.parse(put.ends_at),
  );
  return put === undefined || isThere ? others : [...others, put];
}

/** From what the clock says on the plan's day, such as "09:30", for this many minutes. */
export function spanFrom(
  { day, timezone }: DayPlan,
  clock: string,
  minutes: number,
): Pick<PlannedTime, "starts_at" | "ends_at"> {
  return lasting(instantAt(`${day}T${clock}`, timezone), minutes);
}

export function lasting(starts_at: string, minutes: number) {
  const ends_at = new Date(Date.parse(starts_at) + minutes * 60 * 1000).toISOString();
  return { starts_at, ends_at };
}

export function useChangePlan(onSaved?: () => void): Saving<PlanChange> {
  return useNewVersion(
    ({ plan: { day, version }, times }) =>
      api.PUT("/day-plans/{day}", {
        params: { path: { day } },
        body: {
          day,
          base_version: version,
          blocks: times.map(({ task_id, starts_at, ends_at }) => ({ task_id, starts_at, ends_at })),
        },
      }),
    onSaved,
  );
}

export function useRestore(onSaved: () => void): Saving<Restoring> {
  return useNewVersion(
    ({ plan, version }) =>
      api.POST("/day-plans/{day}/restore", {
        params: { path: { day: plan.day } },
        body: { version, base_version: plan.version },
      }),
    onSaved,
  );
}

/** Saves another version of a day, shows it everywhere, and says so. */
function useNewVersion<Change extends NewVersion & Partial<PlanChange & Restoring>>(
  send: (change: Change) => Promise<{ data?: DayPlan; error?: unknown; response: Response }>,
  onSaved?: () => void,
): Saving<Change> {
  const say = useSay();
  const queries = useQueryClient();
  const calendarChanged = useCalendarChanged();
  return useSave(
    async (change) => {
      try {
        const saved = await answer(send(change));
        const isNew = saved.version !== change.plan.version;
        return { saved, done: isNew ? change.done : (change.nothing ?? change.done) };
      } catch (error) {
        if (!(error instanceof ApiFailure)) throw error;
        if (error.status === 409) {
          calendarChanged();
          throw new ApiFailure(409, { detail: CHANGED_ELSEWHERE });
        }
        throw withNames(error, change.plan, change.times ?? []);
      }
    },
    ({ saved, done }) => {
      // The next change can come before the day is loaded again, and has to build on this one.
      queries.setQueryData(daysQuery(saved.day, saved.day).queryKey, [saved]);
      calendarChanged();
      say(done);
      onSaved?.();
    },
  );
}

/** An instant or a day, as the API writes them in its reasons, or a title, which stays as it is. */
const TITLE_OR_MOMENT =
  /"[^"]*"|\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2}))?/g;

/**
 * The same refusal, but each reason names the block it is about instead of its place in what was
 * sent, and has its times as the calendar shows them.
 */
function withNames(
  refusal: ApiFailure,
  { day, timezone }: Pick<DayPlan, "day" | "timezone">,
  times: PlannedTime[],
): ApiFailure {
  if (!Array.isArray(refusal.detail)) return refusal;
  const inWords = (moment: string) => {
    if (moment.startsWith('"') || isNaN(Date.parse(moment))) return moment;
    if (!moment.includes("T")) return shownDay(moment);
    return shown(moment, timezone, dayAt(moment, timezone) === day ? "time" : "day and time");
  };
  const detail = refusal.detail.map((problem: unknown) => {
    if (!isRecord(problem) || typeof problem.msg !== "string") return problem;
    const place: unknown = Array.isArray(problem.loc)
      ? problem.loc.find((part) => typeof part === "number")
      : undefined;
    const about = typeof place === "number" ? times[place] : undefined;
    const reason = problem.msg.replace(TITLE_OR_MOMENT, inWords);
    return { msg: about ? `“${about.title}” at ${inWords(about.starts_at)} ${reason}` : reason };
  });
  return new ApiFailure(refusal.status, { detail });
}
