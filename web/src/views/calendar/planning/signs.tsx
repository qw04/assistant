import { Icon } from "../../../shared/icons.tsx";
import styles from "./planning.module.css";
import { GRIP } from "./use-drag.ts";

/** Only for a mouse or finger: the link beside it leads to the same without dragging. */
export function Grip() {
  return (
    <span aria-hidden="true" className={styles.grip} {...GRIP}>
      <Icon size={20}>
        <path d="M9 6v.01M15 6v.01M9 12v.01M15 12v.01M9 18v.01M15 18v.01" strokeWidth="3" />
      </Icon>
    </span>
  );
}

export function Pinned() {
  return (
    <span className={styles.pinned}>
      <Icon size={16}>
        <path d="M9 3h6l-1 7 3 3H7l3-3zM12 13v8" />
      </Icon>
      <span className={styles.unseen}>Pinned</span>
    </span>
  );
}
