import { useQuery } from "@tanstack/react-query";
import { type CSSProperties, type HTMLAttributes, type ReactNode, useRef, useState } from "react";

import { Failure } from "../../../shared/failure.tsx";
import type { Schemas } from "../../../shared/api/client.ts";
import { Button } from "../../../shared/button.tsx";
import { hasStarted, inputsQuery, useNow } from "../data.ts";
import {
  type DayPlan,
  LEAST_MINUTES,
  type MinuteSpan,
  minutesInto,
  type Placed,
  timeWithin,
} from "../happenings.ts";
import { clockAt, shown as shownMoment } from "../../../shared/time.ts";
import { spanFrom, timesWith, useChangePlan } from "./change-plan.ts";
import styles from "./planning.module.css";
import { Grip, Pinned } from "./signs.tsx";
import { type Dragged, type Landing, OUT, useDrag } from "./use-drag.ts";
import { WaitingTasks } from "./waiting-tasks.tsx";

/** What the column of a day needs so that its blocks can be dragged. */
export interface ColumnDrag {
  setColumn: (column: HTMLElement | null) => void;
  /** For the element around one thing in the day. */
  propsOf: (placed: Placed) => HTMLAttributes<HTMLElement>;
  /** What stands beside its link: something to drag it by, or that it is pinned. */
  signOf: (placed: Placed) => ReactNode;
  /** The place where what is being dragged would land. */
  landing: ReactNode;
}

interface Props {
  plan: DayPlan;
  today: string | undefined;
  /** Draws the day's column. The hours are those that tasks can be planned in. */
  children: (drag?: ColumnDrag, hours?: MinuteSpan) => ReactNode;
}

/** A day's column with the tasks that wait beside it, unless the day is over. */
export function PlanByHand({ plan, today, children }: Props) {
  if (today === undefined || plan.day < today) return children();
  return <Planning plan={plan}>{children}</Planning>;
}

interface Dropped {
  what: Dragged;
  landing: Landing;
}

function Planning({ plan, children }: Omit<Props, "today">) {
  const inputs = useQuery(inputsQuery(plan.day));
  const now = useNow();
  const top = useRef<HTMLDivElement>(null);
  const [dropped, setDropped] = useState<Dropped>();
  const changing = useChangePlan();
  const { dragging, start, setColumn, setBar } = useDrag((what, landing) => {
    setDropped({ what, landing });
    // An answer that refuses it shows above the day, which can be far up.
    top.current?.scrollIntoView({ block: "nearest" });
    changing.save(changeFor(plan, what, landing));
  });

  // On a phone what waits is above the day, and would move it away under a finger.
  if (inputs.isPending) return <p role="status">Loading…</p>;

  // It stays where it was dropped until the answer comes.
  const shown = dragging ?? (changing.busy ? dropped : undefined);
  const propsFor = (what: Dragged) => ({
    className: styles.movable,
    "data-moving": shown?.what.block?.id === what.block?.id && shown?.what.taskId === what.taskId,
    onDragStart: (event: { preventDefault: () => void }) => {
      event.preventDefault(); // the browser would drag the link
    },
    onPointerDown: (event: React.PointerEvent) => {
      if (!changing.busy) start(event, what);
    },
  });
  const draggedAs = ({ block, from }: Placed): Dragged | undefined => {
    if (!block || block.pinned || hasStarted(block, now)) return undefined;
    const { id, task_id, title, planned_minutes } = block;
    return { taskId: task_id, title, minutes: planned_minutes, block: { id, from } };
  };
  const drag: ColumnDrag = {
    setColumn,
    propsOf: (placed) => {
      const what = draggedAs(placed);
      if (what) return propsFor(what);
      return placed.block?.pinned ? { className: styles.stays } : {};
    },
    signOf: (placed) => {
      if (draggedAs(placed)) return <Grip />;
      return placed.block?.pinned && <Pinned />;
    },
    landing: shown && <Landed plan={plan} {...shown} />,
  };
  const misfits = misfitsOf(plan, now);
  const hours = inputs.data && planningHours(plan, inputs.data.rules);

  return (
    <div className={styles.byHand}>
      <div ref={top} className={styles.refusal}>
        <Failure of={changing.failure} />
      </div>
      {misfits.length > 0 && (
        <div className={styles.misfits}>
          <p>
            Until these no longer clash, other changes to the day are refused too:{" "}
            {misfits.map(({ title }) => `“${title}”`).join(", ")}.
          </p>
          <Button
            busy={changing.busy}
            onClick={() => {
              const times = plan.blocks.filter((block) => !misfits.includes(block));
              changing.save({ plan, times, done: "Taken out, and waiting for another time" });
            }}
          >
            {misfits.length === 1 ? "Take it out" : "Take them out"}
          </Button>
        </div>
      )}
      <div className={styles.waiting} {...OUT}>
        <WaitingTasks day={plan.day} inputs={inputs} propsFor={propsFor} />
      </div>
      <div>{children(drag, hours)}</div>
      {dragging && (
        <div ref={setBar} aria-hidden="true" className={styles.bar}>
          {typeof dragging.landing === "number" && (
            <strong>{`${dragging.what.title}, ${landingTime(plan, dragging.what, dragging.landing)}`}</strong>
          )}
          {dragging.what.block ? (
            <span
              className={styles.out}
              data-over={dragging.landing === "out" || undefined}
              {...OUT}
            >
              Drop here to take it out of the day
            </span>
          ) : (
            <span>Drop it on the day, at the time you want</span>
          )}
        </div>
      )}
    </div>
  );
}

/**
 * The blocks for which the API refuses every plan that holds them. With two of them, moving or
 * taking out one alone is refused because of the other.
 */
function misfitsOf(plan: DayPlan, now: string): Schemas["BlockOut"][] {
  const ids = plan.out_of_date_reasons
    .filter(({ reason }) => reason === "commitment_clash" || reason === "broken_rule")
    .map(({ block_id }) => block_id);
  return plan.blocks.filter((block) => ids.includes(block.id) && !hasStarted(block, now));
}

function changeFor(plan: DayPlan, { taskId, title, minutes, block }: Dragged, to: number | "out") {
  if (to === "out") {
    return { plan, times: timesWith(plan, { out: block?.id }), done: `“${title}” taken out` };
  }
  const put = { task_id: taskId, title, ...spanFrom(plan, clockOf(to), minutes) };
  const start = shownMoment(put.starts_at, plan.timezone, "time");
  const done = `“${title}” ${block ? "moved to" : "planned at"} ${start}`;
  return { plan, times: timesWith(plan, { out: block?.id, put }), done };
}

/** What the clock says so many minutes after midnight, such as "09:30". */
function clockOf(minutes: number): string {
  const two = (count: number) => count.toString().padStart(2, "0");
  return `${two(Math.floor(minutes / 60))}:${two(minutes % 60)}`;
}

function landingTime(plan: DayPlan, { minutes }: Dragged, from: number): string {
  const { starts_at, ends_at } = spanFrom(plan, clockOf(from), minutes);
  return timeWithin(plan, { startsAt: starts_at, endsAt: ends_at });
}

function planningHours(
  { day, timezone }: DayPlan,
  { hours_start, hours_end }: Schemas["PlanningRulesOut"],
): MinuteSpan | undefined {
  if (hours_start === null || hours_end === null) return undefined;
  const into = (at: string) => minutesInto(day, clockAt(at, timezone));
  return { from: into(hours_start), to: into(hours_end) };
}

function Landed({ plan, what, landing }: Dropped & { plan: DayPlan }) {
  if (typeof landing !== "number") return null;
  const place = {
    "--from": landing,
    "--to": landing + Math.max(what.minutes, LEAST_MINUTES),
    "--lane": 0,
    "--lanes": 1,
  };
  return (
    <li aria-hidden="true" className={styles.landing} style={place as CSSProperties}>
      <span>
        {what.title} <span>{landingTime(plan, what, landing)}</span>
      </span>
    </li>
  );
}
