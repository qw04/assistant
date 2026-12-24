import { useRef } from "react";

import { Checkbox, DateTimeField, TextField } from "../../../shared/fields.tsx";

/** What the fields hold. The times are on the owner's clock. */
export interface Fields {
  title: string;
  starts: string;
  ends: string;
  weekly: boolean;
  lastDay: string;
}

interface Props {
  value: Fields;
  onChange: (changed: Partial<Fields>) => void;
  /** Said below the last day, if a weekly event keeps to another clock than the owner's. */
  otherClock?: string | undefined;
}

export function EventFields({ value, onChange, otherClock }: Props) {
  // While a date is being typed the field is empty, so the start before that is kept here.
  const lastStart = useRef(value.starts);
  return (
    <>
      <TextField
        label="Title"
        value={value.title}
        onChange={(title) => {
          onChange({ title });
        }}
        required
        maxLength={200}
      />
      <DateTimeField
        label={value.weekly ? "First starts" : "Starts"}
        hint="On the clock of the time zone in your settings."
        value={value.starts}
        onChange={(starts) => {
          const before = value.starts || lastStart.current;
          lastStart.current = starts || before;
          onChange({ starts, ends: movedAlong(value.ends, before, starts) });
        }}
        required
      />
      <DateTimeField
        label={value.weekly ? "First ends" : "Ends"}
        value={value.ends}
        onChange={(ends) => {
          onChange({ ends });
        }}
        required
      />
      <Checkbox
        label="Every week"
        value={value.weekly}
        onChange={(weekly) => {
          onChange({ weekly });
        }}
      />
      {value.weekly && (
        <TextField
          type="date"
          label="Last day"
          hint={["Without one, it has no end.", otherClock].filter(Boolean).join(" ")}
          value={value.lastDay}
          onChange={(lastDay) => {
            onChange({ lastDay });
          }}
        />
      )}
    </>
  );
}

/** The end, as far after a new start as it was after the one before. */
function movedAlong(ends: string, before: string, starts: string): string {
  const inUtc = (clock: string) => Date.parse(`${clock}Z`);
  const moved = new Date(inUtc(ends) + inUtc(starts) - inUtc(before));
  // Either may be half typed, or have a year that no day has.
  if (isNaN(moved.getTime())) return ends;
  return moved.toISOString().slice(0, "2027-01-09T14:30".length);
}
