import type { ReactNode } from "react";

import { Icon } from "../../shared/icons.tsx";
import styles from "./calendar.module.css";
import type { HappeningKind } from "./happenings.ts";

/** What tells the kinds apart: a name and a shape. Their colours only help. */
export const KIND_NAMES: Record<HappeningKind, string> = {
  block: "Block",
  fixed: "Fixed event",
  imported: "Imported event",
  "all-day": "All-day event",
  reminder: "Reminder",
};

const SHAPES: Record<HappeningKind, ReactNode> = {
  block: <rect x="4" y="4" width="16" height="16" rx="3" fill="currentColor" />,
  fixed: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7v5l3.5 2" />
    </>
  ),
  imported: <path d="M12 3v11M7.5 10l4.5 4.5 4.5-4.5M4 16v4.5h16V16" />,
  "all-day": (
    <>
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2" />
    </>
  ),
  reminder: <path d="M6 17V11a6 6 0 0 1 12 0v6l1.5 1.5h-15zM10 21h4" />,
};

/** Its name must be beside it, or be there for screen readers. */
export function KindIcon({ kind }: { kind: HappeningKind }) {
  return (
    <span className={styles.icon}>
      <Icon size={16}>{SHAPES[kind]}</Icon>
    </span>
  );
}

/** What the shapes mean, where there is no room for the names. */
export function Key() {
  return (
    <ul aria-label="What the signs mean" className={styles.key}>
      {(Object.keys(KIND_NAMES) as HappeningKind[]).map((kind) => (
        <li key={kind}>
          <KindIcon kind={kind} />
          {KIND_NAMES[kind]}
        </li>
      ))}
    </ul>
  );
}

/** Marks a day whose plan no longer holds. */
export function OutOfDate({ short = false }: { short?: boolean }) {
  return (
    <span className={styles.outOfDate}>
      <Icon size={16}>
        <path d="M12 3 2 20.5h20zM12 10v4.5M12 17.4v.1" />
      </Icon>
      <span className={short ? styles.unseenOnPhone : undefined}>Out of date</span>
    </span>
  );
}
