/** Days, weeks and months as the calendar's addresses name them. A day is such as "2027-01-09". */

import { shownDay } from "../../shared/time.ts";

export const KINDS = ["day", "week", "month"] as const;
export type PeriodKind = (typeof KINDS)[number];

export interface Period {
  /** Such as "January 2027". */
  name: string;
  first: string;
  last: string;
  /** Every day to show: a month's whole weeks. */
  days: string[];
}

const DAY_MS = 24 * 60 * 60 * 1000;
const DAYS_IN_WEEK = 7;

const inUtc = (day: string) => new Date(`${day}T00:00:00Z`);
const isoDay = (at: Date) => at.toISOString().slice(0, "2027-01-09".length);

export function addDays(day: string, count: number): string {
  return isoDay(new Date(inUtc(day).getTime() + count * DAY_MS));
}

/** Such as "Sat 9 Jan", for where the year is plain. */
export function shortDay(day: string): string {
  return shownDay(day).slice(0, -" 2027".length);
}

/** Weeks start on Monday. */
function mondayOf(day: string): string {
  return addDays(day, -((inUtc(day).getUTCDay() + 6) % DAYS_IN_WEEK));
}

export function monthOf(day: string): string {
  return day.slice(0, "2027-01".length);
}

/** From the first to the last, both included. */
function daysBetween(first: string, last: string): string[] {
  const count = (inUtc(last).getTime() - inUtc(first).getTime()) / DAY_MS + 1;
  return Array.from({ length: count }, (_, place) => addDays(first, place));
}

/** The day, week or month that a day is in. */
export function periodOf(kind: PeriodKind, day: string): Period {
  switch (kind) {
    case "day":
      return { name: shownDay(day), first: day, last: day, days: [day] };
    case "week": {
      const first = mondayOf(day);
      const last = addDays(first, DAYS_IN_WEEK - 1);
      const sameYear = first.slice(0, 4) === last.slice(0, 4);
      return {
        name: `${sameYear ? shortDay(first) : shownDay(first)} to ${shownDay(last)}`,
        first,
        last,
        days: daysBetween(first, last),
      };
    }
    case "month": {
      const first = `${monthOf(day)}-01`;
      const last = addDays(`${monthOf(addDays(first, 31))}-01`, -1);
      const name = new Intl.DateTimeFormat("en-GB", {
        month: "long",
        year: "numeric",
        timeZone: "UTC",
      }).format(inUtc(first));
      const days = daysBetween(mondayOf(first), addDays(mondayOf(last), DAYS_IN_WEEK - 1));
      return { name, first, last, days };
    }
  }
}

/** Where a period has its page, under the calendar's own address. */
export function addressOf(kind: PeriodKind, day: string): string {
  return `/calendar/${kind}/${kind === "month" ? monthOf(day) : periodOf(kind, day).first}`;
}

/** The day that the end of an address names, or undefined if there is no such day or month. */
export function dayNamed(kind: PeriodKind, named: string): string | undefined {
  const day = kind === "month" ? `${named}-01` : named;
  const isDay =
    /^\d{4}-\d{2}-\d{2}$/.test(day) && !isNaN(inUtc(day).getTime()) && isoDay(inUtc(day)) === day;
  return isDay ? day : undefined;
}
