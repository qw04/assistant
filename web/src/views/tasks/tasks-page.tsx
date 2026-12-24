import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { Link } from "react-router";

import { answer, api } from "../../shared/api/client.ts";
import { Button } from "../../shared/button.tsx";
import { Failure } from "../../shared/failure.tsx";
import { TextField } from "../../shared/fields.tsx";
import { Form } from "../../shared/form.tsx";
import { Loaded } from "../../shared/loaded.tsx";
import { useSay } from "../../shared/messages.tsx";
import { When } from "../../shared/owner-time.tsx";
import { Page } from "../../shared/page.tsx";
import { shownDay } from "../../shared/time.ts";
import { useSave } from "../../shared/use-save.ts";
import {
  canComplete,
  type Task,
  tasksQuery,
  type TaskWithReasons,
  useTasksChanged,
} from "./data.ts";
import { Facts, Reasons } from "./parts.tsx";
import styles from "./tasks.module.css";
import { useFocusKept } from "./use-focus-kept.ts";
import { useTaskAction } from "./use-task-action.ts";
import { IMPORTANCE, lasting, STATUS } from "./words.ts";

export function TasksPage() {
  const tasks = useQuery(tasksQuery);
  const { attention = [], open = [], occurrences = [] } = tasks.data ?? {};
  const lists = useFocusKept(attention.length + open.length + occurrences.length);
  const row = (task: Task, reasons?: string[]) => (
    <TaskRow key={task.id} task={task} reasons={reasons ?? []} />
  );
  return (
    <Page title="Tasks">
      <AddTask />
      <Link to="repeating">Repeating tasks</Link>
      <div ref={lists} tabIndex={-1} className={styles.lists}>
        <Loaded from={tasks}>
          {({ attention, open, occurrences, closed }) => (
            <div className={styles.lists}>
              <h2>Needs attention</h2>
              {attention.length === 0 ? (
                <p>No task needs attention.</p>
              ) : (
                <TaskList name="Needs attention">
                  {attention.map(({ task, reasons }) => row(task, reasons))}
                </TaskList>
              )}
              {open.length > 0 && (
                <>
                  <h2>Other open tasks</h2>
                  <TaskList name="Other open tasks">{open.map((task) => row(task))}</TaskList>
                </>
              )}
              <Folded name="From repeating tasks">{occurrences.map((task) => row(task))}</Folded>
              <Folded name="Closed">{closed.map((task) => row(task))}</Folded>
            </div>
          )}
        </Loaded>
      </div>
    </Page>
  );
}

function AddTask() {
  const [title, setTitle] = useState("");
  const say = useSay();
  const tasksChanged = useTasksChanged();
  const adding = useSave(
    async (title: string, id) => {
      await answer(api.POST("/tasks", { body: { id, title } }));
      return title;
    },
    (added) => {
      say("Task added");
      setTitle((now) => (now === added ? "" : now)); // the next one may be typed already
      tasksChanged();
    },
  );
  return (
    <Form
      action="Add task"
      saving={adding}
      onSubmit={() => {
        adding.save(title);
      }}
    >
      <TextField
        label="New task"
        hint="Only a title is needed. Open the task to fill in the rest."
        value={title}
        onChange={setTitle}
        required
        maxLength={200}
      />
    </Form>
  );
}

function TaskList({ name, children }: { name: string; children: ReactNode }) {
  return (
    <ul aria-label={name} className={styles.list}>
      {children}
    </ul>
  );
}

/** A list that is out of the way until it is opened. */
function Folded({ name, children }: { name: string; children: ReactNode[] }) {
  if (children.length === 0) return null;
  return (
    <details>
      <summary className={styles.summary}>{`${name} (${children.length.toString()})`}</summary>
      <TaskList name={name}>{children}</TaskList>
    </details>
  );
}

function TaskRow({ task, reasons }: TaskWithReasons) {
  const completing = useTaskAction(task, "complete");
  return (
    <li className={styles.row}>
      <div className={styles.about}>
        <Link to={task.id}>{task.title}</Link>
        <Reasons of={reasons} />
        <Facts>
          {task.status !== "open" && STATUS[task.status]}
          {task.occurs_on !== null && `For ${shownDay(task.occurs_on)}`}
          {task.deadline !== null && (
            <>
              Due <When at={task.deadline} />
            </>
          )}
          {task.duration_minutes !== null && lasting(task.duration_minutes)}
          {task.importance !== null && IMPORTANCE[task.importance]}
        </Facts>
        <Failure of={completing.failure} />
      </div>
      {canComplete(task) && (
        <Button busy={completing.busy} onClick={completing.run}>
          Complete<span className={styles.unseen}>{` ${task.title}`}</span>
        </Button>
      )}
    </li>
  );
}
