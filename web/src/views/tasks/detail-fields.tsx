import type { Schemas } from "../../shared/api/client.ts";
import { ChoiceField, TextField } from "../../shared/fields.tsx";

/** What a task and a repeating task can both have, as the fields hold it. */
export interface Details {
  title: string;
  minutes: string;
  importance: NonNullable<Schemas["TaskOut"]["importance"]> | "";
  activity: string;
}

export const NO_DETAILS: Details = { title: "", minutes: "", importance: "", activity: "" };

export function detailsOf(task: Schemas["TaskOut"]): Details {
  return {
    title: task.title,
    minutes: task.duration_minutes?.toString() ?? "",
    importance: task.importance ?? "",
    activity: task.activity ?? "",
  };
}

/** What the fields hold, as the API takes it. An empty one is null. */
export function detailsToSend({ title, minutes, importance, activity }: Details) {
  return {
    title,
    duration_minutes: minutes === "" ? null : Number(minutes),
    importance: importance === "" ? null : importance,
    activity: activity.trim() === "" ? null : activity,
  };
}

interface Props {
  value: Details;
  onChange: (value: Details) => void;
  /** A task that has a duration can get another one, but not lose it. */
  minutesRequired?: boolean;
}

export function DetailFields({ value, onChange, minutesRequired = false }: Props) {
  const change = (changed: Partial<Details>) => {
    onChange({ ...value, ...changed });
  };
  return (
    <>
      <TextField
        label="Title"
        value={value.title}
        onChange={(title) => {
          change({ title });
        }}
        required
        maxLength={200}
      />
      <TextField
        type="number"
        label="How many minutes it takes"
        value={value.minutes}
        onChange={(minutes) => {
          change({ minutes });
        }}
        required={minutesRequired}
      />
      <ChoiceField
        label="Importance"
        value={value.importance}
        onChange={(importance) => {
          change({ importance });
        }}
        choices={[
          { value: "", name: "Not set" },
          { value: "low", name: "Low" },
          { value: "normal", name: "Normal" },
          { value: "high", name: "High" },
        ]}
      />
      <TextField
        label="Activity"
        hint="The kind of thing it is, such as piano practice."
        value={value.activity}
        onChange={(activity) => {
          change({ activity });
        }}
        maxLength={100}
      />
    </>
  );
}
