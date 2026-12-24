import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router";

import { UnknownPage } from "../../../frame/problem-pages.tsx";
import type { Schemas } from "../../../shared/api/client.ts";
import { Loaded } from "../../../shared/loaded.tsx";
import { Page } from "../../../shared/page.tsx";
import { shownDay } from "../../../shared/time.ts";
import { useGoOnTo } from "../../../shared/use-go-on-to.ts";
import { inputsQuery } from "../data.ts";
import { minutesInWords } from "../minutes-in-words.ts";
import { addressOf, dayNamed } from "../periods.ts";
import { spanFrom, timesWith, useChangePlan } from "./change-plan.ts";
import styles from "./planning.module.css";
import { TimeForm } from "./time-form.tsx";
import { firstLength, minutesToPlan } from "./waiting-tasks.tsx";

/** Puts a waiting task into a day without dragging it. */
export function AddPage() {
  const { named = "", taskId = "" } = useParams();
  const day = dayNamed("day", named);
  return day === undefined ? <UnknownPage /> : <Add day={day} taskId={taskId} />;
}

function Add({ day, taskId }: { day: string; taskId: string }) {
  const inputs = useQuery(inputsQuery(day));
  return (
    <Page title={`Plan a task on ${shownDay(day)}`}>
      <Link to={addressOf("day", day)}>{`Back to ${shownDay(day)}`}</Link>
      <Loaded from={inputs}>
        {(loaded) => {
          const task = loaded.waiting_tasks.find(({ id }) => id === taskId);
          return task ? (
            <AddTask key={taskId} inputs={loaded} task={task} />
          ) : (
            <p>
              This task isn’t waiting for a time on this day. It may have been planned, closed or
              deleted since.
            </p>
          );
        }}
      </Loaded>
    </Page>
  );
}

interface Props {
  inputs: Schemas["PlanningInputsOut"];
  task: Schemas["TaskOut"];
}

function AddTask({ inputs: { current, rules }, task }: Props) {
  const adding = useChangePlan(useGoOnTo(addressOf("day", current.day)));
  return (
    <div className={styles.section}>
      <h2>{task.title}</h2>
      <p>{`${minutesInWords(minutesToPlan(task))} to plan.`}</p>
      <TimeForm
        plan={current}
        action="Put it in the day"
        start=""
        minutes={firstLength(task, rules)}
        saving={adding}
        onSubmit={(start, minutes) => {
          const span = spanFrom(current, start, minutes);
          const put = { task_id: task.id, title: task.title, ...span };
          adding.save({
            plan: current,
            times: timesWith(current, { put }),
            done: `“${task.title}” planned on ${shownDay(current.day)}`,
          });
        }}
      />
    </div>
  );
}
