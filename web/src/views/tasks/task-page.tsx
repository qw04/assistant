import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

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
import { type Task, taskQuery, useTasksChanged } from "./data.ts";
import { DetailFields, type Details, detailsOf, detailsToSend } from "./detail-fields.tsx";
import { Facts, Reasons } from "./parts.tsx";
import styles from "./tasks.module.css";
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
            <Link to={`/journal/${task.entry_id}`}>Open the entry it came from</Link>
            {isOpen(task) ? (
              <Loaded from={settings}>
                {({ timezone }) => <EditTask key={task.id} task={task} timezone={timezone} />}
              </Loaded>
            ) : (
              <ClosedDetails task={task} />
            )}
            {task.deleted_at === null && <Steps task={task} />}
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
  const fieldsOf = (task: Task): Fields => ({
    ...detailsOf(task),
    deadline: task.deadline === null ? "" : clockAt(task.deadline, timezone),
  });
  // What the fields started from, so that only what the owner changed is sent. It isn't `task`,
  // which can change while they type, when it was edited on another device.
  const [before, setBefore] = useState(() => fieldsOf(task));
  const [fields, setFields] = useState(before);
  const say = useSay();
  const instantOf = useInstantOf();
  const tasksChanged = useTasksChanged();
  const saving = useSave(
    async (fields: Fields) => {
      const body = await changesBetween(before, fields, instantOf);
      if (Object.keys(body).length === 0) return null;
      const path = { task_id: task.id };
      return answer(api.PATCH("/tasks/{task_id}", { params: { path }, body }));
    },
    (saved) => {
      if (saved === null) {
        say("Nothing to save: you changed nothing");
        return;
      }
      say("Task saved");
      setBefore(fieldsOf(saved));
      setFields(fieldsOf(saved));
      tasksChanged();
    },
  );
  return (
    <Form
      action="Save"
      saving={saving}
      onSubmit={() => {
        saving.save(fields);
      }}
    >
      <DetailFields
        value={fields}
        onChange={(details) => {
          setFields({ ...fields, ...details });
        }}
        minutesRequired={before.minutes !== ""}
      />
      <DateTimeField
        label="Deadline"
        value={fields.deadline}
        onChange={(deadline) => {
          setFields({ ...fields, deadline });
        }}
      />
    </Form>
  );
}

async function changesBetween(
  before: Fields,
  after: Fields,
  instantOf: (clock: string) => Promise<string>,
): Promise<Schemas["TaskEditIn"]> {
  const all = detailsToSend(after);
  return {
    ...(after.title !== before.title && { title: all.title }),
    ...(after.minutes !== before.minutes && { duration_minutes: all.duration_minutes }),
    ...(after.importance !== before.importance && { importance: all.importance }),
    ...(after.activity !== before.activity && { activity: all.activity }),
    ...(after.deadline !== before.deadline && {
      deadline: after.deadline === "" ? null : await instantOf(after.deadline),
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

/** What can be done with a task as a whole. Each leads back to the list. */
function Steps({ task }: { task: Task }) {
  const params = { path: { task_id: task.id } };
  const completing = useStep(`“${task.title}” completed`, () =>
    answer(api.POST("/tasks/{task_id}/complete", { params })),
  );
  const cancelling = useStep(`“${task.title}” cancelled`, () =>
    answer(api.POST("/tasks/{task_id}/cancel", { params })),
  );
  const deleting = useStep(`“${task.title}” deleted`, () =>
    answer(api.DELETE("/tasks/{task_id}", { params })),
  );
  return (
    <div className={styles.task}>
      <Failure of={completing.failure} />
      <div className={styles.steps}>
        {(task.status === "open" || task.status === "lapsed") && (
          <Button busy={completing.busy} onClick={completing.take}>
            Complete
          </Button>
        )}
        {task.status === "open" && (
          <AskFirst
            action="Cancel task"
            question={`Cancel “${task.title}”?`}
            keep="Keep it"
            saving={cancelling}
            onConfirm={cancelling.take}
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
          onConfirm={deleting.take}
        >
          It leaves your lists, and its time that hasn't started leaves your day plans. The entry it
          came from stays.
        </AskFirst>
      </div>
    </div>
  );
}

function useStep(done: string, send: () => Promise<Task>) {
  const say = useSay();
  const navigate = useNavigate();
  const tasksChanged = useTasksChanged();
  const { save, busy, failure } = useSave(send, () => {
    say(done);
    void navigate("/tasks");
    tasksChanged();
  });
  return {
    busy,
    failure,
    take: () => {
      save(undefined);
    },
  };
}
