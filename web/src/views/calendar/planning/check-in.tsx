import { useState } from "react";

import { answer, api, type Schemas } from "../../../shared/api/client.ts";
import { ApiFailure, reasonsByField } from "../../../shared/api/failure.ts";
import { ChoiceField, TextField } from "../../../shared/fields.tsx";
import { Form } from "../../../shared/form.tsx";
import { useSay } from "../../../shared/messages.tsx";
import { useSave } from "../../../shared/use-save.ts";
import { useCalendarChanged, useShowBlock } from "./change-plan.ts";
import styles from "./planning.module.css";

type Outcome = Schemas["Outcome"];

const OUTCOMES: { value: Outcome; name: string }[] = [
  { value: "done", name: "Done" },
  { value: "need_more_time", name: "I need more time" },
  { value: "didnt_start", name: "I didn’t start" },
];

interface Answer {
  outcome: Outcome;
  minutes: string;
}

/** Says how a block went, or corrects what was said before. */
export function CheckIn({ block, day }: { block: Schemas["BlockOut"]; day: string }) {
  // Only what the owner changed: the rest shows the last answer, also one from another device.
  const [changes, setChanges] = useState<Partial<Answer>>({});
  const last = block.check_in;
  const { outcome, minutes }: Answer = {
    outcome: last?.outcome ?? "done",
    minutes: (last?.actual_minutes ?? block.planned_minutes).toString(),
    ...changes,
  };
  const say = useSay();
  const calendarChanged = useCalendarChanged();
  const showBlock = useShowBlock(day);
  const saving = useSave(
    async (body: Schemas["CheckInIn"]) => {
      try {
        const params = { path: { block_id: block.id } };
        return await answer(api.PUT("/blocks/{block_id}/check-in", { params, body }));
      } catch (error) {
        // It left the day meanwhile, so what is on the screen is out of date.
        if (error instanceof ApiFailure && error.status === 409) calendarChanged();
        throw error;
      }
    },
    (check_in) => {
      say(last === null ? "Check-in saved" : "Check-in corrected");
      setChanges({});
      showBlock(block.id, { check_in });
    },
  );
  const { reasons, rest } = reasonsByField(saving.failure, ["actual_minutes"]);
  return (
    <section aria-labelledby="check-in" className={styles.section}>
      <h3 id="check-in">{last === null ? "How did it go?" : "Correct your answer"}</h3>
      <Form
        action={last === null ? "Check in" : "Correct it"}
        saving={{ busy: saving.busy, failure: rest }}
        onSubmit={() => {
          const actual_minutes = outcome === "didnt_start" ? null : Number(minutes);
          saving.save({ outcome, actual_minutes });
        }}
      >
        <ChoiceField
          label="What happened"
          choices={OUTCOMES}
          value={outcome}
          onChange={(value) => {
            setChanges((earlier) => ({ ...earlier, outcome: value }));
          }}
          {...(outcome === "need_more_time" && {
            hint: "This adds no time by itself. Open its task to say that it takes longer.",
          })}
        />
        {outcome !== "didnt_start" && (
          <TextField
            type="number"
            label="Minutes it took"
            value={minutes}
            onChange={(value) => {
              setChanges((earlier) => ({ ...earlier, minutes: value }));
            }}
            problem={reasons.actual_minutes}
            required
          />
        )}
      </Form>
    </section>
  );
}
