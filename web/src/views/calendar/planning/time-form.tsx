import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { TextField } from "../../../shared/fields.tsx";
import { Form } from "../../../shared/form.tsx";
import { shown } from "../../../shared/time.ts";
import type { Saving } from "../../../shared/use-save.ts";
import { inputsQuery } from "../data.ts";
import type { DayPlan } from "../happenings.ts";
import { spanFrom } from "./change-plan.ts";

interface Props {
  plan: DayPlan;
  action: string;
  /** What the clock says when it starts, such as "09:30", or "" if the owner still has to say. */
  start: string;
  minutes: number;
  saving: Pick<Saving<never>, "busy" | "failure">;
  onSubmit: (span: { starts_at: string; ends_at: string }) => void;
}

/** When a block starts, on the clock of its day, and how long it is. */
export function TimeForm({ plan, action, saving, onSubmit, ...first }: Props) {
  const inputs = useQuery(inputsQuery(plan.day));
  const [start, setStart] = useState(first.start);
  const [minutes, setMinutes] = useState(first.minutes.toString());
  return (
    <Form
      action={action}
      saving={saving}
      onSubmit={() => {
        onSubmit(spanFrom(plan, start, Number(minutes)));
      }}
    >
      <TextField
        type="time"
        label="Starts at"
        value={start}
        onChange={setStart}
        required
        {...(inputs.data && { hint: hoursInWords(plan, inputs.data.rules) })}
      />
      <TextField type="number" label="Minutes" value={minutes} onChange={setMinutes} required />
    </Form>
  );
}

function hoursInWords(
  { timezone }: DayPlan,
  { hours_start, hours_end }: { hours_start: string | null; hours_end: string | null },
): string {
  if (hours_start === null || hours_end === null) {
    return "This weekday has no planning hours. Your settings can give it some.";
  }
  const [from, to] = [hours_start, hours_end].map((at) => shown(at, timezone, "time"));
  return `This day’s planning hours are ${from ?? ""} to ${to ?? ""}.`;
}
