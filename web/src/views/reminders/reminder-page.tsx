import { useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link, useParams } from "react-router";

import { answer, api, type Schemas } from "../../shared/api/client.ts";
import { Button } from "../../shared/button.tsx";
import { Failure } from "../../shared/failure.tsx";
import { DateTimeField } from "../../shared/fields.tsx";
import { Form } from "../../shared/form.tsx";
import { Loaded } from "../../shared/loaded.tsx";
import { useSay } from "../../shared/messages.tsx";
import { settingsQuery, useInstantOf, When } from "../../shared/owner-time.tsx";
import { Page } from "../../shared/page.tsx";
import { clockAt } from "../../shared/time.ts";
import { useSave } from "../../shared/use-save.ts";
import {
  historyQuery,
  isOpen,
  kindOf,
  type Reminder,
  remindersQuery,
  STATUS_NAMES,
  useFinish,
  useShowSaved,
} from "./reminders.ts";
import styles from "./reminders.module.css";

const HOUR_MS = 60 * 60 * 1000;

export function ReminderPage() {
  const { id } = useParams();
  const reminders = useQuery(remindersQuery);
  return (
    <Page title="Reminder">
      <Loaded from={reminders}>
        {(all) => {
          const reminder = all.find((each) => each.id === id);
          return reminder ? <Details reminder={reminder} /> : <p>There is no such reminder.</p>;
        }}
      </Loaded>
    </Page>
  );
}

function Details({ reminder }: { reminder: Reminder }) {
  const state = useRef<HTMLParagraphElement>(null);
  return (
    <div className={styles.sections}>
      <div className={styles.section}>
        <h2>{reminder.title}</h2>
        <p>
          Due <When at={reminder.due_at} />
        </p>
        <p ref={state} tabIndex={-1} className={styles.quiet}>
          {`${STATUS_NAMES[reminder.status]} · ${kindOf(reminder)}`}
        </p>
        {reminder.notes !== null && <p className={styles.notes}>{reminder.notes}</p>}
        {reminder.entry_id !== null && (
          <Link to={`/journal/${reminder.entry_id}`}>Open the entry it came from</Link>
        )}
      </div>
      {isOpen(reminder) && (
        <>
          {/* Its buttons go away once it is dealt with, and would take the focus with them. */}
          <Finish id={reminder.id} onFinished={() => state.current?.focus()} />
          <Snooze id={reminder.id} />
        </>
      )}
      <History id={reminder.id} />
    </div>
  );
}

function Finish({ id, onFinished }: { id: string; onFinished: () => void }) {
  const finishing = useFinish(id, onFinished);
  return (
    <div className={styles.section}>
      <div className={styles.buttons}>
        <Button
          look="main"
          busy={finishing.busy}
          onClick={() => {
            finishing.save("complete");
          }}
        >
          Complete
        </Button>
        <Button
          look="danger"
          busy={finishing.busy}
          onClick={() => {
            finishing.save("cancel");
          }}
        >
          Cancel reminder
        </Button>
      </div>
      <Failure of={finishing.failure} />
    </div>
  );
}

function Snooze({ id }: { id: string }) {
  const [inAnHour] = useState(() => new Date(Date.now() + HOUR_MS).toISOString());
  const [typed, setTyped] = useState<string>();
  const settings = useQuery(settingsQuery);
  const until = typed ?? (settings.data ? clockAt(inAnHour, settings.data.timezone) : "");
  const instantOf = useInstantOf();
  const showSaved = useShowSaved();
  const say = useSay();
  const snoozing = useSave(
    async (clock: string) =>
      answer(
        api.POST("/reminders/{reminder_id}/snooze", {
          params: { path: { reminder_id: id } },
          body: { until: await instantOf(clock) },
        }),
      ),
    (snoozed) => {
      showSaved(snoozed);
      say("Reminder snoozed");
    },
  );
  return (
    <Form
      action="Snooze"
      saving={snoozing}
      onSubmit={() => {
        snoozing.save(until);
      }}
    >
      <DateTimeField label="Snooze until" value={until} onChange={setTyped} required />
    </Form>
  );
}

function History({ id }: { id: string }) {
  const history = useQuery(historyQuery(id));
  return (
    <div className={styles.section}>
      <h2>History</h2>
      <Loaded from={history}>
        {(records) => (
          <ol aria-label="History" className={styles.list}>
            {records.map((record, place) => (
              <li key={place}>
                <p>
                  <WhatHappened record={record} />
                </p>
                <p className={styles.quiet}>
                  <When at={record.occurred_at} />
                </p>
              </li>
            ))}
          </ol>
        )}
      </Loaded>
    </div>
  );
}

function WhatHappened({ record }: { record: Schemas["HistoryRecordOut"] }) {
  switch (record.action) {
    case "created":
      return (
        <>
          Added for <When at={record.due_at} />
        </>
      );
    case "snoozed":
      return (
        <>
          Snoozed until <When at={record.due_at} />
        </>
      );
    default:
      return STATUS_NAMES[record.action];
  }
}
