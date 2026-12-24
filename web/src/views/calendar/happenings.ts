/** What a day of the calendar holds, and where it goes in the day. */

import type { Schemas } from "../../shared/api/client.ts";
import { clockAt, dayAt, instantAt, shown } from "../../shared/time.ts";
import { addDays } from "./periods.ts";

export type DayPlan = Schemas["DayPlanOut"];
export type HappeningKind = "block" | "fixed" | "imported" | "reminder" | "all-day";

/** Something with a time. A reminder ends when it starts. */
export interface Happening {
  kind: HappeningKind;
  title: string;
  startsAt: string;
  endsAt: string;
  /** Where its details are. */
  address: string;
  /** Set for a block of the day's own plan. */
  block?: Schemas["BlockOut"];
}

const HOUR_MINUTES = 60;
const DAY_MINUTES = 24 * HOUR_MINUTES;

export const blockAddress = (day: string, id: string) => `/calendar/day/${day}/blocks/${id}`;
/** Its day is the one it starts on, which tells the weeks of a weekly one apart. */
const commitmentAddress = (day: string, id: string) => `/calendar/day/${day}/commitments/${id}`;
export const allDayAddress = (day: string, id: string) => `/calendar/day/${day}/all-day/${id}`;

/** Midnight to midnight on the owner's clock. */
function wholeDay({ day, timezone }: DayPlan): [start: number, end: number] {
  const midnight = (of: string) => Date.parse(instantAt(`${of}T00:00`, timezone));
  return [midnight(day), midnight(addDays(day, 1))];
}

/** 24, unless the clocks change. */
export function hoursIn(plan: DayPlan): number {
  const [start, end] = wholeDay(plan);
  return (end - start) / (HOUR_MINUTES * 60 * 1000);
}

/**
 * Whether a block takes time in the day itself. After a change of time zone, one in the day's
 * plan may be in the day before or after.
 */
export function isWithin(plan: DayPlan, block: { starts_at: string; ends_at: string }): boolean {
  const [start, end] = wholeDay(plan);
  return Date.parse(block.starts_at) < end && Date.parse(block.ends_at) > start;
}

/** Everything with a time in a day, whichever day's plan it is in, earliest first. */
export function happeningsOf(plan: DayPlan): Happening[] {
  const { day, timezone } = plan;
  const blocks = [
    ...plan.blocks.map((block) => ({ ...block, address: blockAddress(day, block.id), block })),
    ...plan.blocks_of_other_days.map((block) => ({
      ...block,
      address: blockAddress(block.day, block.block_id),
    })),
  ];
  const happenings: Happening[] = [
    ...blocks
      .filter((block) => isWithin(plan, block))
      .map(({ title, starts_at, ends_at, address, ...rest }) => ({
        kind: "block" as const,
        title,
        startsAt: starts_at,
        endsAt: ends_at,
        address,
        ...("block" in rest && { block: rest.block }),
      })),
    ...plan.commitments.map((commitment) => ({
      kind: commitment.calendar_id === null ? ("fixed" as const) : ("imported" as const),
      title: commitment.title,
      startsAt: commitment.starts_at,
      endsAt: commitment.ends_at,
      address: commitmentAddress(dayAt(commitment.starts_at, timezone), commitment.commitment_id),
    })),
    ...plan.reminders.map(({ id, title, due_at }) => ({
      kind: "reminder" as const,
      title,
      startsAt: due_at,
      endsAt: due_at,
      address: `/reminders/${id}`,
    })),
  ];
  return happenings.sort((one, other) => Date.parse(one.startsAt) - Date.parse(other.startsAt));
}

/**
 * When it is, as short as the day it is shown in allows: "09:00 to 10:00", "from 22:00". It is on
 * the clock that the day itself was worked out on, so the two always fit.
 */
export function timeWithin(
  plan: DayPlan,
  { startsAt, endsAt }: Pick<Happening, "startsAt" | "endsAt">,
): string {
  const { timezone } = plan;
  const [from, to] = [shown(startsAt, timezone, "time"), shown(endsAt, timezone, "time")];
  if (startsAt === endsAt) return from;
  const [start, end] = wholeDay(plan);
  const startsHere = Date.parse(startsAt) >= start;
  const endsHere = Date.parse(endsAt) <= end;
  if (startsHere) return endsHere ? `${from} to ${to}` : `from ${from}`;
  return endsHere ? `until ${to}` : "the whole day";
}

/** Minutes from midnight, on the clock. */
export interface MinuteSpan {
  from: number;
  to: number;
}

/** Something in a day drawn as a column. */
export interface Placed extends Happening, MinuteSpan {
  /** Which of `lanes` side by side it is in, because others are at the same time. */
  lane: number;
  lanes: number;
}

/** So that a short one can still be read and pressed. */
export const LEAST_MINUTES = 30;

export function minutesInto(day: string, clock: string): number {
  if (clock < `${day}T00:00`) return 0;
  if (clock >= `${addDays(day, 1)}T00:00`) return DAY_MINUTES;
  return Number(clock.slice(11, 13)) * HOUR_MINUTES + Number(clock.slice(14, 16));
}

/** Everything with a time in a day, earliest first, each where it covers none of the others. */
export function placedIn(plan: DayPlan): Placed[] {
  const { day, timezone } = plan;
  const placed = happeningsOf(plan).map((happening): Placed => {
    const start = minutesInto(day, clockAt(happening.startsAt, timezone));
    const end = minutesInto(day, clockAt(happening.endsAt, timezone));
    const from = Math.min(start, DAY_MINUTES - LEAST_MINUTES);
    return { ...happening, from, to: Math.max(end, from + LEAST_MINUTES), lane: 0, lanes: 1 };
  });

  /** Those that overlap, directly or through others, and so share the width. */
  let together: Placed[] = [];
  let laneEnds: number[] = [];
  // When the clocks go back, a later one can be higher up in the column.
  for (const each of placed.toSorted((one, other) => one.from - other.from)) {
    if (laneEnds.every((end) => end <= each.from)) {
      together = [];
      laneEnds = [];
    }
    const free = laneEnds.findIndex((end) => end <= each.from);
    each.lane = free === -1 ? laneEnds.length : free;
    laneEnds[each.lane] = each.to;
    together.push(each);
    for (const one of together) one.lanes = laneEnds.length;
  }
  return placed;
}

/** The hours to draw: the middle of the day, and more if something is outside it. */
export function hoursToDraw(placed: MinuteSpan[]): { open: number; close: number } {
  return {
    open: Math.min(8, ...placed.map(({ from }) => Math.floor(from / HOUR_MINUTES))),
    close: Math.max(20, ...placed.map(({ to }) => Math.ceil(to / HOUR_MINUTES))),
  };
}
