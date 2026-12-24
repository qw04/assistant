import { Children, type ReactNode } from "react";

import { Link } from "react-router";

import styles from "./tasks.module.css";

/** Why a task needs attention. */
export function Reasons({ of: reasons }: { of: string[] }) {
  if (reasons.length === 0) return null;
  return (
    <ul className={styles.reasons} aria-label="Why it needs attention">
      {reasons.map((reason) => (
        <li key={reason}>{reason}</li>
      ))}
    </ul>
  );
}

export function EntryLink({ of: { entry_id } }: { of: { entry_id: string } }) {
  return <Link to={`/journal/${entry_id}`}>Open the entry it came from</Link>;
}

/** Small facts in one line. One that is false is left out. */
export function Facts({ children }: { children: ReactNode }) {
  const facts = Children.toArray(children);
  if (facts.length === 0) return null;
  return (
    <p className={styles.facts}>
      {facts.map((fact, place) => (
        <span key={place}>
          {place > 0 && " · "}
          {fact}
        </span>
      ))}
    </p>
  );
}
