import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useHref, useLocation, useNavigate, useParams } from "react-router";

import { answer, api, type Schemas } from "../../shared/api/client.ts";
import { AskFirst } from "../../shared/ask-first.tsx";
import { Button } from "../../shared/button.tsx";
import { Failure } from "../../shared/failure.tsx";
import { DateTimeField } from "../../shared/fields.tsx";
import { Form } from "../../shared/form.tsx";
import { Loaded } from "../../shared/loaded.tsx";
import { useSay } from "../../shared/messages.tsx";
import { settingsQuery, useInstantOf, When } from "../../shared/owner-time.tsx";
import { Page } from "../../shared/page.tsx";
import { clockAt, shownDay } from "../../shared/time.ts";
import { useSave } from "../../shared/use-save.ts";
import { canComplete, type Task, taskQuery, useShowTask, useTasksChanged } from "./data.ts";
import {
  DetailFields,
  type Details,
  detailsOf,
  detailsToSend,
  NO_DETAILS,
} from "./detail-fields.tsx";
import { EntryLink, Facts, Reasons } from "./parts.tsx";
import styles from "./tasks.module.css";
import { useTaskAction } from "./use-task-action.ts";
import { IMPORTANCE, lasting, STATUS } from "./words.ts";

export function TaskPage() {
  const { taskId = "" } = useParams();
  const found = useQuery(taskQuery(taskId));
  const settings = useQuery(settingsQuery);
  return (
    <Page title={found.data?.task.title ?? "Task"}>
      <Link to="/tasks">All tasks</Link>
      <Loaded from={found}>
        {({ task, reasons }) => (
          <div className={styles.task}>
            <Reasons of={reasons} />
            <Facts>
              {task.deleted_at === null ? STATUS[task.status] : "Deleted"}
              {task.occurs_on !== null && `For ${shownDay(task.occurs_on)}`}
              {task.repeating_task_id !== null && (
                <Link to="/tasks/repeating">From a repeating task</Link>
              )}
            </Facts>
            <EntryLink of={task} />
            {isOpen(task) ? (
              <Loaded from={settings}>
                {({ timezone }) => <EditTask key={task.id} task={task} timezone={timezone} />}
              </Loaded>
            ) : (
              <ClosedDetails task={task} />
            )}
            {task.deleted_at === null && <Actions task={task} />}
          </div>
        )}
      </Loaded>
    </Page>
  );
}

const isOpen = (task: Task) => task.status === "open" && task.deleted_at === null;

interface Fields extends Details {
  deadline: string;
}

function EditTask({ task, timezone }: { task: Task; timezone: string }) {
  // Only what the owner changed. The rest shows the task as it is now, also when it was edited
  // on another device. A change stays until it is saved, since a try may have been saved though
  // its answer was lost: then changing back has to be sent too.
  const [changes, setChanges] = useState<Partial<Fields>>({});
  const fields: Fields = {
    ...detailsOf(task),
    deadline: task.deadline === null ? "" : clockAt(task.deadline, timezone),
    ...changes,
  };
  const change = (changed: Partial<Fields>) => {
    setChanges((earlier) => ({ ...earlier, ...changed }));
  };
  const say = useSay();
  const instantOf = useInstantOf();
  const showTask = useShowTask();
  const tasksChanged = useTasksChanged();
  const saving = useSave(
    async (sent: Partial<Fields>) => {
      const body = await editToSend(sent, instantOf);
      const path = { task_id: task.id };
      const saved = await answer(api.PATCH("/tasks/{task_id}", { params: { path }, body }));
      return { sent, saved };
    },
    ({ sent, saved }) => {
      say("Task saved");
      showTask(saved);
      setChanges((now) => without(now, sent));
      tasksChanged();
    },
  );
  return (
    <Form
      action="Save"
      saving={saving}
      onSubmit={() => {
        if (Object.keys(changes).length === 0) say("Nothing to save: you changed nothing");
        else saving.save(changes);
      }}
    >
      <DetailFields
        value={fields}
        onChange={change}
        minutesRequired={task.duration_minutes !== null}
      />
      <DateTimeField
        label="Deadline"
        hint="On the clock of the time zone in your settings."
        value={fields.deadline}
        onChange={(deadline) => {
          change({ deadline });
        }}
      />
    </Form>
  );
}

/** What was typed while the rest was being saved. */
function without(now: Partial<Fields>, saved: Partial<Fields>): Partial<Fields> {
  const isNew = ([name, value]: [string, string]) => saved[name as keyof Fields] !== value;
  return Object.fromEntries(Object.entries(now).filter(isNew));
}

async function editToSend(
  { deadline, ...details }: Partial<Fields>,
  instantOf: (clock: string) => Promise<string>,
): Promise<Schemas["TaskEditIn"]> {
  const all = detailsToSend({ ...NO_DETAILS, ...details });
  return {
    ...("title" in details && { title: all.title }),
    ...("minutes" in details && { duration_minutes: all.duration_minutes }),
    ...("importance" in details && { importance: all.importance }),
    ...("activity" in details && { activity: all.activity }),
    ...(deadline !== undefined && {
      deadline: deadline === "" ? null : await instantOf(deadline),
    }),
  };
}

function ClosedDetails({ task }: { task: Task }) {
  return (
    <Facts>
      {task.duration_minutes !== null && lasting(task.duration_minutes)}
      {task.deadline !== null && (
        <>
          Due <When at={task.deadline} />
        </>
      )}
      {task.importance !== null && IMPORTANCE[task.importance]}
      {task.activity}
    </Facts>
  );
}

/** Each leads back to the list. */
function Actions({ task }: { task: Task }) {
  const toList = useToList();
  const completing = useTaskAction(task, "complete", toList);
  const cancelling = useTaskAction(task, "cancel", toList);
  const deleting = useTaskAction(task, "delete", toList);
  return (
    <div className={styles.task}>
      <Failure of={completing.failure} />
      <div className={styles.actions}>
        {canComplete(task) && (
          <Button busy={completing.busy} onClick={completing.run}>
            Complete
          </Button>
        )}
        {task.status === "open" && (
          <AskFirst
            action="Cancel task"
            question={`Cancel “${task.title}”?`}
            keep="Keep it"
            saving={cancelling}
            onConfirm={cancelling.run}
          >
            You give up on it, and can't open it again. Its time that hasn't started leaves your day
            plans.
          </AskFirst>
        )}
        <AskFirst
          action="Delete"
          question={`Delete “${task.title}”?`}
          keep="Keep it"
          saving={deleting}
          onConfirm={deleting.run}
        >
          It leaves your lists, and its time that hasn't started leaves your day plans. The entry it
          came from stays.
        </AskFirst>
      </div>
    </div>
  );
}

/** Opens the list, unless the owner has gone to another page while waiting for the answer. */
function useToList(): () => void {
  const navigate = useNavigate();
  const thisPage = useHref(useLocation().pathname);
  return () => {
    // The address changes as soon as a link is followed, before the next page is drawn.
    if (window.location.pathname === thisPage) void navigate("/tasks");
  };
}
