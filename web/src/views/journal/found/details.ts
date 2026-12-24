import { clockAt } from "../../../shared/time.ts";
import type { ActionDetails } from "./data.ts";

type TaskDetails = Extract<ActionDetails, { kind: "task" }>;

/** The longest title the API takes. */
export const TITLE_LENGTH = 200;

/** What a task or reminder is made with, as the fields hold it. */
export interface Fields {
  kind: ActionDetails["kind"];
  title: string;
  minutes: string;
  deadline: string;
  importance: NonNullable<TaskDetails["importance"]> | "";
  activity: string;
  due: string;
  notes: string;
}

export const NO_FIELDS: Fields = {
  kind: "task",
  title: "",
  minutes: "",
  deadline: "",
  importance: "",
  activity: "",
  due: "",
  notes: "",
};

export function fieldsOf(details: ActionDetails, timezone: string): Fields {
  const { kind, title } = details;
  if (kind === "reminder") {
    const { due_at, notes } = details;
    return { ...NO_FIELDS, kind, title, due: clockAt(due_at, timezone), notes: notes ?? "" };
  }
  const { duration_minutes, deadline, importance, activity } = details;
  return {
    ...NO_FIELDS,
    kind,
    title,
    minutes: duration_minutes?.toString() ?? "",
    deadline: deadline ? clockAt(deadline, timezone) : "",
    importance: importance ?? "",
    activity: activity ?? "",
  };
}

/** What the fields hold, as the API takes it. */
export async function detailsIn(
  fields: Fields,
  instantOf: (clock: string) => Promise<string>,
): Promise<ActionDetails> {
  const { kind, title } = fields;
  if (kind === "reminder") {
    return { kind, title, due_at: await instantOf(fields.due), notes: orNull(fields.notes) };
  }
  return {
    kind,
    title,
    duration_minutes: fields.minutes === "" ? null : Number(fields.minutes),
    deadline: fields.deadline === "" ? null : await instantOf(fields.deadline),
    importance: fields.importance === "" ? null : fields.importance,
    activity: orNull(fields.activity),
  };
}

const orNull = (text: string) => (text.trim() === "" ? null : text);
