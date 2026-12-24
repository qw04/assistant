import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { answer, api, type Schemas } from "../../shared/api/client.ts";
import { AskFirst } from "../../shared/ask-first.tsx";
import { ChoiceField, TextField } from "../../shared/fields.tsx";
import { Form } from "../../shared/form.tsx";
import { Loaded } from "../../shared/loaded.tsx";
import { useSay } from "../../shared/messages.tsx";
import { settingsQuery } from "../../shared/owner-time.tsx";
import { Page } from "../../shared/page.tsx";
import { clockAt, shownDay } from "../../shared/time.ts";
import { useSave } from "../../shared/use-save.ts";
import { type RepeatingTask, repeatingTasksQuery, useTasksChanged } from "./data.ts";
import { DetailFields, type Details, detailsToSend, NO_DETAILS } from "./detail-fields.tsx";
import { EntryLink, Facts } from "./parts.tsx";
import styles from "./tasks.module.css";
import { useFocusKept } from "../../shared/use-focus-kept.ts";
import { IMPORTANCE, lasting, repeatsInWords } from "./words.ts";

export function RepeatingPage() {
  const repeating = useQuery(repeatingTasksQuery);
  const settings = useQuery(settingsQuery);
  const list = useFocusKept(repeating.data?.length ?? 0);
  return (
    <Page title="Repeating tasks">
      <Link to="/tasks">All tasks</Link>
      <div ref={list} tabIndex={-1} className={styles.lists}>
        <Loaded from={repeating}>
          {(all) =>
            all.length === 0 ? (
              <p>Nothing repeats yet.</p>
            ) : (
              <ul aria-label="Repeating tasks" className={styles.list}>
                {all.map((each) => (
                  <RepeatingRow key={each.id} repeating={each} />
                ))}
              </ul>
            )
          }
        </Loaded>
      </div>
      <h2>Add a repeating task</h2>
      <p>Each day it is for gets a task of its own, up to a week ahead.</p>
      <Loaded from={settings}>{({ timezone }) => <AddRepeating timezone={timezone} />}</Loaded>
    </Page>
  );
}

function RepeatingRow({ repeating }: { repeating: RepeatingTask }) {
  const say = useSay();
  const tasksChanged = useTasksChanged();
  const stopping = useSave(
    () =>
      answer(
        api.DELETE("/repeating-tasks/{repeating_task_id}", {
          params: { path: { repeating_task_id: repeating.id } },
        }),
      ),
    () => {
      say(`“${repeating.title}” stopped`);
      tasksChanged();
    },
  );
  return (
    <li className={styles.row}>
      <div className={styles.about}>
        <p>{repeating.title}</p>
        <Facts>
          {repeatsInWords(repeating)}
          {`From ${shownDay(repeating.first_day)}`}
          {repeating.deadline_time !== null && `Due by ${repeating.deadline_time.slice(0, 5)}`}
          {repeating.duration_minutes !== null && lasting(repeating.duration_minutes)}
          {repeating.importance !== null && IMPORTANCE[repeating.importance]}
          {repeating.activity}
        </Facts>
        <EntryLink of={repeating} />
      </div>
      <AskFirst
        action="Stop"
        question={`Stop “${repeating.title}”?`}
        keep="Keep it going"
        saving={stopping}
        onConfirm={() => {
          stopping.save(undefined);
        }}
      >
        No more tasks are added. Its open tasks that nothing was done on are deleted; the others
        stay.
      </AskFirst>
    </li>
  );
}

interface Fields extends Details {
  repeats: Schemas["TaskRepeat"];
  firstDay: string;
  deadlineTime: string;
}

function AddRepeating({ timezone }: { timezone: string }) {
  const nothing = (): Fields => ({
    ...NO_DETAILS,
    repeats: "daily",
    firstDay: clockAt(new Date().toISOString(), timezone).slice(0, 10),
    deadlineTime: "",
  });
  const [fields, setFields] = useState(nothing);
  const change = (changed: Partial<Fields>) => {
    setFields((now) => ({ ...now, ...changed }));
  };
  const say = useSay();
  const tasksChanged = useTasksChanged();
  const adding = useSave(
    async (sent: Fields, id) => {
      const { repeats, firstDay, deadlineTime, ...details } = sent;
      const body = {
        ...detailsToSend(details),
        id,
        repeats,
        first_day: firstDay,
        deadline_time: deadlineTime === "" ? null : deadlineTime,
      };
      await answer(api.POST("/repeating-tasks", { body }));
      return sent;
    },
    (added) => {
      say("Repeating task added");
      setFields((now) => (now === added ? nothing() : now)); // the next one may be typed already
      tasksChanged();
    },
  );
  return (
    <Form
      action="Add repeating task"
      saving={adding}
      onSubmit={() => {
        adding.save(fields);
      }}
    >
      <DetailFields value={fields} onChange={change} />
      <ChoiceField
        label="Repeats"
        value={fields.repeats}
        onChange={(repeats) => {
          change({ repeats });
        }}
        choices={[
          { value: "daily", name: "Every day" },
          { value: "weekly", name: "Every week" },
        ]}
      />
      <TextField
        type="date"
        label="First day"
        hint="A weekly task keeps to the weekday of its first day."
        value={fields.firstDay}
        onChange={(firstDay) => {
          change({ firstDay });
        }}
        required
      />
      <TextField
        type="time"
        label="Deadline on its day"
        hint="On the clock of the time zone in your settings."
        value={fields.deadlineTime}
        onChange={(deadlineTime) => {
          change({ deadlineTime });
        }}
      />
    </Form>
  );
}
