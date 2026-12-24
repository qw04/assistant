import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { TextField } from "../../../shared/fields.tsx";
import { Form } from "../../../shared/form.tsx";
import { shown } from "../../../shared/time.ts";
import type { Schemas } from "../../../shared/api/client.ts";
import type { Saving } from "../../../shared/use-save.ts";
import { inputsQuery } from "../data.ts";
import type { DayPlan } from "../happenings.ts";
import styles from "./planning.module.css";

interface Props {
  plan: DayPlan;
  action: string;
  /** What the clock says when it starts, such as "09:30", or "" if the owner still has to say. */
  start: string;
  minutes: number;
  saving: Pick<Saving<never>, "busy" | "failure">;
  onSubmit: (start: string, minutes: number) => void;
}

/** When a block starts, on the clock of its day, and how long it is. */
export function TimeForm({ plan, action, saving, onSubmit, ...first }: Props) {
  const inputs = useQuery(inputsQuery(plan.day));
  const [start, setStart] = useState(first.start);
  const [opened] = useState(plan.version);
  const [minutes, setMinutes] = useState(first.minutes.toString());
  return (
    <Form
      action={action}
      saving={saving}
      onSubmit={() => {
        onSubmit(start, Number(minutes));
      }}
    >
      <div role="status" className={styles.changed}>
        {plan.version !== opened && saving.failure === null && (
          <p>
            This day’s plan was changed elsewhere since you opened this. What you save here is added
            to the day as it is now.
          </p>
        )}
      </div>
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
  { hours_start, hours_end }: Schemas["PlanningRulesOut"],
): string {
  if (hours_start === null || hours_end === null) {
    return "This weekday has no planning hours. Your settings can give it some.";
  }
  const [from, to] = [hours_start, hours_end].map((at) => shown(at, timezone, "time"));
  return `This day’s planning hours are ${from ?? ""} to ${to ?? ""}.`;
}
