import type { Schemas } from "../../shared/api/client.ts";

type Task = Schemas["TaskOut"];
type Reason = Schemas["AttentionReason"];
type Importance = NonNullable<Task["importance"]>;

export const STATUS: Record<Schemas["TaskStatus"], string> = {
  open: "Open",
  completed: "Completed",
  cancelled: "Cancelled",
  lapsed: "Lapsed: the next one's day came first",
};

export const IMPORTANCE: Record<Importance, string> = {
  low: "Low importance",
  normal: "Normal importance",
  high: "High importance",
};

/** Such as "1 h 30 min", which never breaks over two lines. */
export function lasting(minutes: number): string {
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return [hours > 0 && `${hours.toString()}\u00a0h`, rest > 0 && `${rest.toString()}\u00a0min`]
    .filter(Boolean)
    .join("\u00a0");
}

export function reasonInWords(reason: Reason, task: Task, now: Date): string {
  switch (reason) {
    case "no_duration":
      return "It can't be planned until you say how long it takes";
    case "no_time":
      return "It isn't planned for any day yet";
    case "too_little_time":
      return `${lasting(task.unplanned_minutes ?? 0)} of it still isn't planned`;
    case "misses_deadline":
      return task.deadline !== null && new Date(task.deadline) < now
        ? "Its deadline has passed"
        : "Too little time is planned before its deadline";
  }
}

/** Such as "Every Saturday". */
export function repeats({ repeats, first_day }: Schemas["RepeatingTaskOut"]): string {
  if (repeats === "daily") return "Every day";
  const weekday = new Intl.DateTimeFormat("en-GB", { weekday: "long", timeZone: "UTC" });
  return `Every ${weekday.format(new Date(first_day))}`;
}
