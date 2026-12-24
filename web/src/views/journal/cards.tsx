import { useQuery } from "@tanstack/react-query";
import { Link, useLocation } from "react-router";

import { settingsQuery, When } from "../../shared/owner-time.tsx";
import { clockAt } from "../../shared/time.ts";
import styles from "./cards.module.css";
import look from "./look.module.css";
import { LEVELS, levelOf } from "./priority.tsx";
import type { Entry } from "./queries.ts";

/** Entries under the day each was written on. */
export function Days({ entries }: { entries: Entry[] }) {
  // Without the owner's time zone, `When` says that its days are UTC's.
  const timeZone = useQuery(settingsQuery).data?.timezone ?? "UTC";
  const days = Map.groupBy(entries, ({ created_at }) => clockAt(created_at, timeZone).slice(0, 10));
  return [...days].map(([day, written]) => (
    <section key={day} aria-labelledby={`day-${day}`} className={styles.group}>
      <h2 id={`day-${day}`}>{written[0] && <When at={written[0].created_at} show="day" />}</h2>
      <Cards entries={written} show="time" />
    </section>
  ));
}

/** Entries under their priority, highest first. */
export function ByPriority({ entries }: { entries: Entry[] }) {
  const byLevel = Map.groupBy(entries, levelOf);
  return [...LEVELS, { value: undefined, name: "No" }].map(({ value, name }) => {
    const ranked = byLevel.get(value);
    if (ranked === undefined) return null;
    return (
      <section key={name} aria-labelledby={`level-${name}`} className={styles.group}>
        <h2 id={`level-${name}`}>{name} priority</h2>
        <Cards entries={ranked} show="all" />
      </section>
    );
  });
}

/** Shows `all` of when each was written, or only the `time` if its day is said above. */
export function Cards({ entries, show }: { entries: Entry[]; show: "all" | "time" }) {
  return (
    <ul>
      {entries.map((entry) => (
        <li key={entry.id}>
          <Card entry={entry} show={show} />
        </li>
      ))}
    </ul>
  );
}

function Card({ entry, show }: { entry: Entry; show: "all" | "time" }) {
  const { search } = useLocation();
  const { id, text, kind, created_at, categories, images } = entry;
  const level = LEVELS.find(({ value }) => value === levelOf(entry));
  const facts = [
    kind === "quick" && "Quick task",
    level && `${level.name} priority`,
    images.length > 0 && (images.length === 1 ? "1 photo" : `${images.length.toString()} photos`),
    categories.map(({ name }) => name).join(", "),
  ].filter(Boolean);
  return (
    <Link to={{ pathname: id, search }} className={styles.card}>
      <span className={styles.excerpt}>{excerpt(text)}</span>
      <span className={look.quiet}>
        <When at={created_at} show={show === "time" ? "time" : "day and time"} />
        {facts.map((fact) => ` · ${String(fact)}`)}
      </span>
    </Link>
  );
}

const EXCERPT_LENGTH = 280;

/** The start of a text. The card cuts it to a few lines, but a screen reader reads all of it. */
function excerpt(text: string): string {
  if (text.length <= EXCERPT_LENGTH) return text;
  // By whole characters, because an emoji can't be cut in half.
  const characters = [...new Intl.Segmenter().segment(text.slice(0, 2 * EXCERPT_LENGTH))];
  const start = characters.slice(0, EXCERPT_LENGTH).map(({ segment }) => segment);
  return `${start.join("")}…`;
}
