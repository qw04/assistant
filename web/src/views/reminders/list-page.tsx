import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useId, useRef } from "react";
import { Link, useSearchParams } from "react-router";

import { Button } from "../../shared/button.tsx";
import { Failure } from "../../shared/failure.tsx";
import { Loaded } from "../../shared/loaded.tsx";
import { When } from "../../shared/owner-time.tsx";
import { Page } from "../../shared/page.tsx";
import {
  isOpen,
  kindOf,
  type Reminder,
  remindersQuery,
  STATUS_NAMES,
  useFinish,
} from "./reminders.ts";
import styles from "./reminders.module.css";

export function ListPage() {
  const reminders = useQuery(remindersQuery);
  return (
    <Page title="Reminders">
      <Link to="new" className={styles.add}>
        Add a reminder
      </Link>
      <Loaded from={reminders}>
        {(all) => {
          const firstDueFirst = all.toSorted(
            (one, other) => Date.parse(one.due_at) - Date.parse(other.due_at),
          );
          const withStatus = (status: Reminder["status"]) =>
            firstDueFirst.filter((reminder) => reminder.status === status);
          return (
            <div className={styles.sections}>
              <OpenOnes
                name="Fired"
                none="Nothing is waiting for you."
                reminders={withStatus("fired")}
              />
              <OpenOnes
                name="To come"
                none="Nothing is to come."
                reminders={withStatus("scheduled")}
              />
              <DealtWith
                reminders={firstDueFirst.filter((reminder) => !isOpen(reminder)).reverse()}
              />
            </div>
          );
        }}
      </Loaded>
    </Page>
  );
}

function OpenOnes(props: { name: string; none: string; reminders: Reminder[] }) {
  const id = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  return (
    <section aria-labelledby={id} className={styles.section}>
      <h2 id={id} ref={heading} tabIndex={-1}>
        {props.name}
      </h2>
      {props.reminders.length === 0 ? (
        <p className={styles.quiet}>{props.none}</p>
      ) : (
        <ul className={styles.list}>
          {props.reminders.map((reminder) => (
            <OpenRow
              key={reminder.id}
              reminder={reminder}
              onLeavingWithFocus={() => heading.current?.focus()}
            />
          ))}
        </ul>
      )}
    </section>
  );
}

function OpenRow({
  reminder,
  onLeavingWithFocus,
}: {
  reminder: Reminder;
  onLeavingWithFocus: () => void;
}) {
  const row = useRef<HTMLLIElement>(null);
  const finishing = useFinish(reminder.id, () => {
    if (row.current?.contains(document.activeElement)) onLeavingWithFocus();
  });
  return (
    <li ref={row} className={styles.row}>
      <Summary reminder={reminder}>{kindOf(reminder)}</Summary>
      <Button
        busy={finishing.busy}
        onClick={() => {
          finishing.save("complete");
        }}
      >
        Complete <span className={styles.unseen}>{reminder.title}</span>
      </Button>
      <div className={styles.failure}>
        <Failure of={finishing.failure} />
      </div>
    </li>
  );
}

/** Closed at first, because it only grows. The address says if it is open, so going back keeps it. */
function DealtWith({ reminders }: { reminders: Reminder[] }) {
  const [address, setAddress] = useSearchParams();
  const open = address.has("dealt-with");
  return (
    <section aria-label="Dealt with">
      <details
        open={open}
        onToggle={({ currentTarget }) => {
          if (currentTarget.open === open) return;
          setAddress(currentTarget.open ? { "dealt-with": "" } : {}, { replace: true });
        }}
      >
        <summary
          className={styles.summary}
        >{`Dealt with (${reminders.length.toString()})`}</summary>
        {open && (
          <ul className={styles.list}>
            {reminders.map((reminder) => (
              <li key={reminder.id} className={styles.row}>
                <Summary reminder={reminder}>
                  {`${kindOf(reminder)} · ${STATUS_NAMES[reminder.status]}`}
                </Summary>
              </li>
            ))}
          </ul>
        )}
      </details>
    </section>
  );
}

function Summary({ reminder, children }: { reminder: Reminder; children: ReactNode }) {
  return (
    <div>
      <Link to={reminder.id} className={styles.title}>
        {reminder.title}
      </Link>
      <p>
        Due <When at={reminder.due_at} />
      </p>
      <p className={styles.quiet}>{children}</p>
    </div>
  );
}
