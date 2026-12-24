/** Dates and times on the clock of a time zone, never of the device. */

export type Show = "day" | "time" | "day and time";

const DAY = { weekday: "short", day: "numeric", month: "short", year: "numeric" } as const;
const TIME = { hour: "2-digit", minute: "2-digit", hourCycle: "h23" } as const;
const DAY_MS = 24 * 60 * 60 * 1000;

/** Such as "Sat 9 Jan 2027, 14:30". */
export function shown(instant: string, timeZone: string, show: Show): string {
  const at = new Date(instant);
  const day = new Intl.DateTimeFormat("en-GB", { ...DAY, timeZone }).format(at).replace(",", "");
  const time = new Intl.DateTimeFormat("en-GB", { ...TIME, timeZone }).format(at);
  if (show === "day") return day;
  return show === "time" ? time : `${day}, ${time}`;
}

/** A whole day, such as "2027-01-09", which is the same day in every time zone. */
export function shownDay(day: string): string {
  return shown(`${day}T00:00:00Z`, "UTC", "day");
}

/** The day it is at an instant, such as "2027-01-09". */
export function dayAt(instant: string, timeZone: string): string {
  return clockAt(instant, timeZone).slice(0, "2027-01-09".length);
}

/** What the clock says at an instant, as a date and time field holds it: "2027-01-09T14:30". */
export function clockAt(instant: string, timeZone: string): string {
  const parts = new Intl.DateTimeFormat("en-GB", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    ...TIME,
    timeZone,
  }).formatToParts(new Date(instant));
  const part = (type: Intl.DateTimeFormatPartTypes) =>
    parts.find((each) => each.type === type)?.value ?? "";
  return `${part("year").padStart(4, "0")}-${part("month")}-${part("day")}T${part("hour")}:${part("minute")}`;
}

/**
 * The instant at which the clock says this. When the clocks go back and it says it twice, the
 * first; when they go forward over it, as much later as they went.
 */
export function instantAt(clock: string, timeZone: string): string {
  const asUtc = Date.parse(`${clock}Z`);
  const aheadOfUtc = (at: number) => {
    const instant = new Date(at).toISOString();
    return Date.parse(`${clockAt(instant, timeZone)}Z`) - at;
  };
  const [first, second] = [asUtc - DAY_MS, asUtc + DAY_MS].map((near) =>
    new Date(asUtc - aheadOfUtc(near)).toISOString(),
  ) as [string, string];
  return clockAt(first, timeZone) !== clock && clockAt(second, timeZone) === clock ? second : first;
}
