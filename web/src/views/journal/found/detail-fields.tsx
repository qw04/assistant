import { ChoiceField, DateTimeField, LongTextField, TextField } from "../../../shared/fields.tsx";
import { type Fields, TITLE_LENGTH } from "./details.ts";

interface Props {
  value: Fields;
  /** Gets only what was changed. */
  onChange: (changed: Partial<Fields>) => void;
}

/** What to make, and with what. */
export function DetailFields({ value, onChange }: Props) {
  const field = <Name extends keyof Fields>(name: Name) => ({
    value: value[name],
    onChange: (changed: Fields[Name]) => {
      onChange({ [name]: changed });
    },
  });
  return (
    <>
      <ChoiceField
        label="What to make"
        {...field("kind")}
        choices={[
          { value: "task", name: "Task, which takes time" },
          { value: "reminder", name: "Reminder, at a moment" },
        ]}
      />
      <TextField label="Title" {...field("title")} required maxLength={TITLE_LENGTH} />
      {value.kind === "reminder" ? (
        <>
          <DateTimeField label="Due" {...field("due")} required />
          <LongTextField label="Notes" {...field("notes")} maxLength={4000} />
        </>
      ) : (
        <>
          <TextField type="number" label="How many minutes it takes" {...field("minutes")} />
          <DateTimeField label="Deadline" {...field("deadline")} />
          <ChoiceField
            label="Importance"
            {...field("importance")}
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
            {...field("activity")}
            maxLength={100}
          />
        </>
      )}
    </>
  );
}
