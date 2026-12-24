import type { UseQueryResult } from "@tanstack/react-query";
import type { HTMLAttributes } from "react";
import { Link } from "react-router";

import type { Schemas } from "../../../shared/api/client.ts";
import { Loaded } from "../../../shared/loaded.tsx";
import { When } from "../../../shared/owner-time.tsx";
import { minutesInWords } from "../minutes-in-words.ts";
import styles from "./planning.module.css";
import { Grip } from "./signs.tsx";
import type { Dragged } from "./use-drag.ts";

type Inputs = Schemas["PlanningInputsOut"];

interface Props {
  day: string;
  inputs: UseQueryResult<Inputs>;
  propsFor: (what: Dragged) => HTMLAttributes<HTMLElement>;
}

/** The tasks that can still be put into a day, each to drag there or to choose a time for. */
export function WaitingTasks({ day, inputs, propsFor }: Props) {
  return (
    <section aria-labelledby="waiting" className={styles.section}>
      <h2 id="waiting">Waiting for a time</h2>
      <Loaded from={inputs}>
        {({ waiting_tasks, rules }) =>
          waiting_tasks.length === 0 ? (
            <p className={styles.quiet}>
              No task is waiting. One without a duration shows only in{" "}
              <Link to="/tasks">your tasks</Link>.
            </p>
          ) : (
            <ul aria-labelledby="waiting" className={styles.tasks}>
              {waiting_tasks.map((task) => (
                <WaitingTask key={task.id} {...{ day, task, rules, propsFor }} />
              ))}
            </ul>
          )
        }
      </Loaded>
    </section>
  );
}

interface TaskProps extends Pick<Props, "day" | "propsFor"> {
  task: Schemas["TaskOut"];
  rules: Inputs["rules"];
}

function WaitingTask({ day, task, rules, propsFor }: TaskProps) {
  const { id, title, deadline } = task;
  return (
    <li {...propsFor({ taskId: id, title, minutes: firstLength(task, rules) })}>
      <div>
        <p className={styles.title}>{title}</p>
        <p className={styles.quiet}>
          {`${minutesInWords(minutesToPlan(task))} to plan`}
          {deadline !== null && (
            <>
              , due <When at={deadline} />
            </>
          )}
        </p>
        <Link to={`/calendar/day/${day}/add/${id}`} aria-label={`Choose a time for “${title}”`}>
          Choose a time
        </Link>
      </div>
      <Grip />
    </li>
  );
}

/** Only a task without a duration has null, and that doesn't wait: it can't be planned yet. */
export const minutesToPlan = ({ unplanned_minutes }: Schemas["TaskOut"]) => unplanned_minutes ?? 0;

/** How long its block is until the owner says otherwise: all it needs, if one block can be that. */
export function firstLength(
  task: Schemas["TaskOut"],
  { max_block_minutes }: Inputs["rules"],
): number {
  return Math.min(minutesToPlan(task), max_block_minutes);
}
