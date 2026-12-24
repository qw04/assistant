import { useQuery } from "@tanstack/react-query";
import { type CSSProperties, type HTMLAttributes, type ReactNode, useRef, useState } from "react";

import { Failure } from "../../../shared/failure.tsx";
import { Icon } from "../../../shared/icons.tsx";
import { inputsQuery, useNow } from "../data.ts";
import {
  blockAddress,
  type DayPlan,
  type MinuteSpan,
  minutesInto,
  type Placed,
  timeWithin,
} from "../happenings.ts";
import { clockAt } from "../../../shared/time.ts";
import { spanFrom, timesWith, useChangePlan } from "./change-plan.ts";
import styles from "./planning.module.css";
import { type Dragged, GRIP, type Landing, OUT, useDrag } from "./use-drag.ts";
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
  const blockAt = ({ address }: Placed) =>
    plan.blocks.find(({ id }) => blockAddress(plan.day, id) === address);
  const draggedAs = (placed: Placed): Dragged | undefined => {
    const block = blockAt(placed);
    if (!block || block.pinned || Date.parse(block.starts_at) <= Date.parse(now)) return undefined;
    const { id, task_id, title, planned_minutes } = block;
    return { taskId: task_id, title, minutes: planned_minutes, block: { id, from: placed.from } };
  };
  const drag: ColumnDrag = {
    setColumn,
    propsOf: (placed) => {
      const what = draggedAs(placed);
      if (what) return propsFor(what);
      return blockAt(placed)?.pinned === true ? { className: styles.stays } : {};
    },
    signOf: (placed) => {
      if (draggedAs(placed)) return <Grip />;
      return blockAt(placed)?.pinned === true && <Pinned />;
    },
    landing: shown && <Landed plan={plan} {...shown} />,
  };
  const hours = inputs.data && planningHours(plan, inputs.data.rules);

  return (
    <div className={styles.byHand}>
      <div ref={top} className={styles.refusal}>
        <Failure of={changing.failure} />
      </div>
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

function changeFor(plan: DayPlan, { taskId, title, minutes, block }: Dragged, to: number | "out") {
  if (to === "out") {
    return { plan, times: timesWith(plan, { out: block?.id }), done: `“${title}” taken out` };
  }
  const put = { task_id: taskId, title, ...spanFrom(plan, clockOf(to), minutes) };
  const done = `“${title}” ${block ? "moved to" : "planned at"} ${clockOf(to)}`;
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
  { hours_start, hours_end }: { hours_start: string | null; hours_end: string | null },
): MinuteSpan | undefined {
  if (hours_start === null || hours_end === null) return undefined;
  const into = (at: string) => minutesInto(day, clockAt(at, timezone));
  return { from: into(hours_start), to: into(hours_end) };
}

function Landed({ plan, what, landing }: Dropped & { plan: DayPlan }) {
  if (typeof landing !== "number") return null;
  const place = {
    "--from": landing,
    "--to": landing + Math.max(what.minutes, 30),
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

/** Only for a mouse or finger: the link beside it leads to the same without dragging. */
export function Grip() {
  return (
    <span aria-hidden="true" className={styles.grip} {...GRIP}>
      <Icon size={20}>
        <path d="M9 6v.01M15 6v.01M9 12v.01M15 12v.01M9 18v.01M15 18v.01" strokeWidth="3" />
      </Icon>
    </span>
  );
}

function Pinned() {
  return (
    <span className={styles.pinned}>
      <Icon size={16}>
        <path d="M9 3h6l-1 7 3 3H7l3-3zM12 13v8" />
      </Icon>
      <span className={styles.unseen}>Pinned</span>
    </span>
  );
}
