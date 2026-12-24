import { useState } from "react";

import type { Schemas } from "../../shared/api/client.ts";
import { reasonsByField } from "../../shared/api/failure.ts";
import { Checkbox, TextField } from "../../shared/fields.tsx";
import { Form } from "../../shared/form.tsx";
import { useSay } from "../../shared/messages.tsx";
import { capitalised } from "./capitalised.ts";
import styles from "./settings.module.css";
import { useChangeSettings } from "./use-change-settings.ts";

type Settings = Schemas["SettingsOut"];
type Hours = Schemas["HoursIn"];

const WEEKDAYS = [
  "monday",
  "tuesday",
  "wednesday",
  "thursday",
  "friday",
  "saturday",
  "sunday",
] as const;
type Weekday = (typeof WEEKDAYS)[number];

const LENGTHS = [
  {
    field: "break_minutes",
    label: "Break between blocks, in minutes",
  },
  {
    field: "min_block_minutes",
    label: "Shortest block, in minutes",
  },
  {
    field: "max_block_minutes",
    label: "Longest block, in minutes",
  },
] as const;

const FIELDS = [
  ...LENGTHS.map(({ field }) => field),
  ...WEEKDAYS.map((weekday) => `planning_hours.${weekday}` as const),
];

/** What the owner changed and hasn't saved. Only this is sent, so nothing else is overwritten. */
interface Edits {
  hours: Partial<Record<Weekday, Hours | null>>;
  lengths: Partial<Record<(typeof LENGTHS)[number]["field"], string>>;
}

const NONE: Edits = { hours: {}, lengths: {} };

export function PlanningRules({ current }: { current: Settings }) {
  const [edits, setEdits] = useState(NONE);
  const say = useSay();
  const changing = useChangeSettings(changeFrom, (sent) => {
    // What was changed while it was saving is still to be saved.
    setEdits((now) => (now === sent ? NONE : now));
    say("Planning settings saved");
  });
  const { reasons, rest } = reasonsByField(changing.failure, FIELDS);

  return (
    <>
      <p className={styles.about}>
        These are for plans from now on. Changing them moves no block: a day whose plan breaks a new
        rule says that it is out of date.
      </p>
      <Form
        action="Save planning"
        saving={{ busy: changing.busy, failure: rest }}
        onSubmit={() => {
          if (edits === NONE) say("Nothing has changed");
          else changing.save(edits);
        }}
      >
        <div className={styles.days}>
          {WEEKDAYS.map((weekday) => (
            <PlanningHours
              key={weekday}
              name={capitalised(weekday)}
              hours={hoursOn(weekday)}
              whenTurnedOn={current.planning_hours[weekday] ?? usualHours()}
              onChange={(hours) => {
                setEdits({ ...edits, hours: { ...edits.hours, [weekday]: hours } });
              }}
              problem={reasons[`planning_hours.${weekday}`]}
            />
          ))}
        </div>
        {LENGTHS.map(({ field, label }) => (
          <TextField
            key={field}
            type="number"
            label={label}
            value={edits.lengths[field] ?? current[field].toString()}
            onChange={(text) => {
              setEdits({ ...edits, lengths: { ...edits.lengths, [field]: text } });
            }}
            problem={reasons[field]}
            required
          />
        ))}
      </Form>
    </>
  );

  function hoursOn(weekday: Weekday): Hours | null {
    const edited = edits.hours[weekday];
    return edited === undefined ? (current.planning_hours[weekday] ?? null) : edited;
  }

  /** Those of the first weekday that has any, as a start for one that had none. */
  function usualHours(): Hours {
    return WEEKDAYS.map(hoursOn).find((hours) => hours !== null) ?? { start: "", end: "" };
  }
}

interface PlanningHoursProps {
  name: string;
  hours: Hours | null;
  whenTurnedOn: Hours;
  onChange: (hours: Hours | null) => void;
  problem: string | undefined;
}

function PlanningHours({ name, hours, whenTurnedOn, onChange, problem }: PlanningHoursProps) {
  return (
    <div role="group" aria-label={name} className={styles.day}>
      <Checkbox
        label={name}
        value={hours !== null}
        onChange={(on) => {
          onChange(on ? whenTurnedOn : null);
        }}
      />
      {hours === null ? (
        <p className={styles.none}>Nothing is planned</p>
      ) : (
        <>
          <TextField
            type="time"
            label="From"
            value={toTheMinute(hours.start)}
            onChange={(start) => {
              onChange({ ...hours, start });
            }}
            required
          />
          <TextField
            type="time"
            label="To"
            value={toTheMinute(hours.end)}
            onChange={(end) => {
              onChange({ ...hours, end });
            }}
            problem={problem}
            required
          />
        </>
      )}
    </div>
  );
}

function changeFrom({ hours, lengths }: Edits): Schemas["SettingsEditIn"] {
  return {
    ...(Object.keys(hours).length > 0 && { planning_hours: hours }),
    ...Object.fromEntries(Object.entries(lengths).map(([field, text]) => [field, Number(text)])),
  };
}

/** The API gives "09:00:00"; a time field takes "09:00". */
function toTheMinute(clock: string): string {
  return clock.slice(0, 5);
}
