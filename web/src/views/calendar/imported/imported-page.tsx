import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { answer, api } from "../../../shared/api/client.ts";
import { AskFirst } from "../../../shared/ask-first.tsx";
import { FileField } from "../../../shared/fields.tsx";
import { Form } from "../../../shared/form.tsx";
import { Loaded } from "../../../shared/loaded.tsx";
import { useSay } from "../../../shared/messages.tsx";
import { settingsQuery, When } from "../../../shared/owner-time.tsx";
import { Page } from "../../../shared/page.tsx";
import { shownDay } from "../../../shared/time.ts";
import { useFocusKept } from "../../../shared/use-focus-kept.ts";
import styles from "../calendar.module.css";
import { useSaveInCalendar } from "../data.ts";
import {
  asFile,
  CALENDAR_FILES,
  type ImportedCalendar,
  importedCalendarsQuery,
} from "./calendars.ts";
import { ImportFile, ImportLink } from "./import-forms.tsx";

export function ImportedPage() {
  const calendars = useQuery(importedCalendarsQuery);
  const settings = useQuery(settingsQuery); // for the times in the list
  // The forms are below the list, so they would move if they were drawn before it.
  const isDrawn = settings.data !== undefined && calendars.data !== undefined;
  const list = useFocusKept(calendars.data?.length ?? 0);
  return (
    <Page title="Imported calendars">
      <Link to="/calendar">Calendar</Link>
      <p>
        Calendars kept elsewhere, shown among your own events. They can only be changed where they
        come from, and nothing is ever sent back.
      </p>
      <div ref={list} tabIndex={-1} className={styles.sections}>
        <Loaded from={settings}>
          {() => (
            <Loaded from={calendars}>
              {(all) =>
                all.length === 0 ? (
                  <p>None yet.</p>
                ) : (
                  <ul aria-label="Imported calendars" className={styles.rows}>
                    {all.map((calendar) => (
                      <li key={calendar.id} className={styles.row}>
                        <OneCalendar calendar={calendar} />
                      </li>
                    ))}
                  </ul>
                )
              }
            </Loaded>
          )}
        </Loaded>
      </div>
      {isDrawn && (
        <>
          <section aria-labelledby="import-link" className={styles.sections}>
            <h2 id="import-link">Import from a link</h2>
            <p>It is read again every hour, so it stays up to date.</p>
            <ImportLink />
          </section>
          <section aria-labelledby="import-file" className={styles.sections}>
            <h2 id="import-file">Import from a file</h2>
            <p>It stays as it is until you replace it with a newer file.</p>
            <ImportFile />
          </section>
        </>
      )}
    </Page>
  );
}

function OneCalendar({ calendar }: { calendar: ImportedCalendar }) {
  const isLink = calendar.source === "link";
  return (
    <div className={styles.section}>
      <h2>{calendar.name}</h2>
      <p className={styles.quiet}>
        {isLink ? "From a link" : "From a file"} · Last read <When at={calendar.read_at} /> · Shows
        events until {shownDay(calendar.read_until)}
      </p>
      {calendar.failure !== null && (
        <div className={styles.notice}>
          <p>
            {isLink ? "The link has stopped working" : "The file can’t be read any more"}
            {`: ${calendar.failure}.`}
          </p>
          <p>
            Last tried <When at={calendar.checked_at} />. It is tried again every hour, and until it
            works its events stay as they were.
          </p>
        </div>
      )}
      <Unreadable events={calendar.unreadable_events} />
      {!isLink && <ReplaceFile calendar={calendar} />}
      <div>
        <Remove calendar={calendar} />
      </div>
    </div>
  );
}

function Unreadable({ events }: { events: ImportedCalendar["unreadable_events"] }) {
  if (events.length === 0) return null;
  return (
    <details>
      <summary className={styles.summary}>
        {events.length === 1
          ? "1 event couldn’t be read"
          : `${events.length.toString()} events couldn’t be read`}
      </summary>
      <ul>
        {events.map(({ title, reason }, place) => (
          <li key={place}>{`${title}: ${reason}`}</li>
        ))}
      </ul>
    </details>
  );
}

function ReplaceFile({ calendar }: { calendar: ImportedCalendar }) {
  const [file, setFile] = useState<File>();
  const say = useSay();
  const replacing = useSaveInCalendar(
    async (sent: File) => {
      const path = { calendar_id: calendar.id };
      await answer(api.PUT("/calendars/{calendar_id}/file", { params: { path }, ...asFile(sent) }));
      return sent;
    },
    (sent) => {
      say(`“${calendar.name}” replaced`);
      setFile((now) => (now === sent ? undefined : now));
    },
  );
  return (
    <details>
      <summary className={styles.summary}>Replace with a newer file</summary>
      <Form
        action="Replace"
        saving={replacing}
        onSubmit={() => {
          if (file !== undefined) replacing.save(file);
        }}
      >
        <FileField
          accept={CALENDAR_FILES}
          required
          label="Newer file"
          hint="Its events are added, changed and removed to match."
          value={file}
          onChange={setFile}
        />
      </Form>
    </details>
  );
}

function Remove({ calendar }: { calendar: ImportedCalendar }) {
  const say = useSay();
  const removing = useSaveInCalendar(
    () =>
      answer(
        api.DELETE("/calendars/{calendar_id}", { params: { path: { calendar_id: calendar.id } } }),
      ),
    () => {
      say(`“${calendar.name}” removed`);
    },
  );
  return (
    <AskFirst
      action="Remove"
      question={`Remove “${calendar.name}”?`}
      keep="Keep it"
      saving={removing}
      onConfirm={() => {
        removing.save(undefined);
      }}
    >
      {`Its events leave your calendar. The original isn’t touched.${calendar.source === "link" ? " To import it again, you need its link." : ""}`}
    </AskFirst>
  );
}
