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

type Weekday = Schemas["Weekday"];

const WEEKDAYS = [
  "monday",
  "tuesday",
  "wednesday",
  "thursday",
  "friday",
  "saturday",
  "sunday",
] as const satisfies Weekday[];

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

type Length = (typeof LENGTHS)[number]["field"];

/** What the owner changed and hasn't saved. Only this is sent, so nothing else is overwritten. */
type Edits = Partial<Record<Weekday, Hours | null> & Record<Length, string>>;

export function PlanningRules({ current }: { current: Settings }) {
  const [edits, setEdits] = useState<Edits>({});
  const say = useSay();
  const changing = useChangeSettings(changeFrom, (sent) => {
    setEdits((now) => changedSince(sent, now));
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
          if (Object.keys(edits).length === 0) say("Nothing has changed");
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
                setEdits({ ...edits, [weekday]: hours });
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
            value={edits[field] ?? current[field].toString()}
            onChange={(text) => {
              setEdits({ ...edits, [field]: text });
            }}
            problem={reasons[field]}
            required
          />
        ))}
      </Form>
    </>
  );

  function hoursOn(weekday: Weekday): Hours | null {
    const edited = edits[weekday];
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

function changeFrom(edits: Edits): Schemas["SettingsEditIn"] {
  const { break_minutes, min_block_minutes, max_block_minutes, ...planning_hours } = edits;
  return {
    ...(Object.keys(planning_hours).length > 0 && { planning_hours }),
    ...(break_minutes !== undefined && { break_minutes: Number(break_minutes) }),
    ...(min_block_minutes !== undefined && { min_block_minutes: Number(min_block_minutes) }),
    ...(max_block_minutes !== undefined && { max_block_minutes: Number(max_block_minutes) }),
  };
}

/** What was changed again while `sent` was being saved. */
function changedSince(sent: Edits, now: Edits): Edits {
  const before = new Map(Object.entries(sent));
  return Object.fromEntries(
    Object.entries(now).filter(([field, value]) => before.get(field) !== value),
  );
}

/** The API gives "09:00:00"; a time field takes "09:00". */
function toTheMinute(clock: string): string {
  return clock.slice(0, 5);
}
