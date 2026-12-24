import { useQuery } from "@tanstack/react-query";
import { type RefObject, useRef, useState } from "react";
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
import { useFocusAfter } from "./use-focus-after.ts";

const MINUTE_MS = 60 * 1000;
const HOUR_MS = 60 * MINUTE_MS;

export function ReminderPage() {
  const { id } = useParams();
  const reminders = useQuery(remindersQuery);
  return (
    <Page title="Reminder">
      <Loaded from={reminders}>
        {(all) => {
          const reminder = all.find((each) => each.id === id);
          return reminder ? (
            <Details reminder={reminder} asOf={reminders.dataUpdatedAt} />
          ) : (
            <p>There is no such reminder.</p>
          );
        }}
      </Loaded>
    </Page>
  );
}

function Details({ reminder, asOf }: { reminder: Reminder; asOf: number }) {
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
      {isOpen(reminder) && <Changes reminder={reminder} asOf={asOf} focusAfter={state} />}
      <History id={reminder.id} />
    </div>
  );
}

/** What can be done to a reminder until it is dealt with. */
function Changes(props: {
  reminder: Reminder;
  asOf: number;
  focusAfter: RefObject<HTMLElement | null>;
}) {
  const place = useRef<HTMLDivElement>(null);
  useFocusAfter(place, props.focusAfter);
  return (
    <div ref={place} className={styles.sections}>
      <Finish id={props.reminder.id} />
      <Snooze reminder={props.reminder} asOf={props.asOf} />
    </div>
  );
}

function Finish({ id }: { id: string }) {
  const finishing = useFinish(id);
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

/** `asOf` is when the reminder was last loaded: a page can stay open for hours. */
function Snooze({ reminder, asOf }: { reminder: Reminder; asOf: number }) {
  const after = Math.max(asOf, Date.parse(reminder.due_at));
  const [suggested, setSuggested] = useState(() => anHourAfter(after));
  if (Date.parse(suggested) <= after) setSuggested(anHourAfter(after));
  const [typed, setTyped] = useState<string>();
  const settings = useQuery(settingsQuery);
  const until = typed ?? (settings.data ? clockAt(suggested, settings.data.timezone) : "");
  const instantOf = useInstantOf();
  const showSaved = useShowSaved();
  const say = useSay();
  const snoozing = useSave(
    async (until: { typed: string | undefined; suggested: string }) =>
      answer(
        api.POST("/reminders/{reminder_id}/snooze", {
          params: { path: { reminder_id: reminder.id } },
          body: {
            until: until.typed === undefined ? until.suggested : await instantOf(until.typed),
          },
        }),
      ),
    (snoozed) => {
      showSaved(snoozed);
      setTyped(undefined);
      say("Reminder snoozed");
    },
  );
  return (
    <Form
      action="Snooze"
      saving={snoozing}
      onSubmit={() => {
        snoozing.save({ typed, suggested });
      }}
    >
      <DateTimeField label="Snooze until" value={until} onChange={setTyped} required />
    </Form>
  );
}

/** To the minute, as the field shows it. */
function anHourAfter(moment: number): string {
  return new Date(Math.floor((moment + HOUR_MS) / MINUTE_MS) * MINUTE_MS).toISOString();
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
