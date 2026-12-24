import { useQuery } from "@tanstack/react-query";

import { addOnsQuery } from "../../shared/add-ons.ts";
import { answer, api } from "../../shared/api/client.ts";
import { Failure } from "../../shared/failure.tsx";
import styles from "./entry.module.css";
import { Pill, Pills } from "./pills.tsx";
import type { Entry } from "./queries.ts";
import { useChoice } from "./use-choice.ts";

export const LEVELS = [
  { value: "high", name: "High" },
  { value: "normal", name: "Normal" },
  { value: "low", name: "Low" },
] as const;

type Level = (typeof LEVELS)[number]["value"];

/** An entry's priority. The API gives none while the add-on is off. */
export function levelOf({ add_ons }: Entry): Level | undefined {
  return LEVELS.find(({ value }) => value === add_ons.priority?.level)?.value;
}

/** Whether the owner has the add-on on, or undefined until that is known. */
export function usePriorityIsOn(): boolean | undefined {
  return useQuery(addOnsQuery).data?.some(({ name, on }) => name === "priority" && on);
}

export function Priority({ entry }: { entry: Entry }) {
  const params = { path: { entry_id: entry.id, name: "priority" } };
  const { choose, saving, failure } = useChoice(entry, "priority", (level: Level | undefined) =>
    answer(
      level === undefined
        ? api.DELETE("/entries/{entry_id}/add-ons/{name}", { params })
        : api.PUT("/entries/{entry_id}/add-ons/{name}", { params, body: { level } }),
    ),
  );
  if (!usePriorityIsOn()) return null;
  const shown = saving ? saving.choice : levelOf(entry);
  return (
    <section className={styles.part}>
      <h2 id="priority">Priority</h2>
      <Pills labelledBy="priority">
        {[...LEVELS, { value: undefined, name: "None" }].map(({ value, name }) => (
          <Pill
            key={name}
            type="radio"
            name="priority"
            checked={shown === value}
            onChange={() => {
              choose(value);
            }}
          >
            {name}
          </Pill>
        ))}
      </Pills>
      <Failure of={failure} />
    </section>
  );
}
