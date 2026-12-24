import type { ReactNode } from "react";

import styles from "./button.module.css";

interface Props {
  children: ReactNode;
  /** Left out, the button submits the form it is in. */
  onClick?: () => void;
  look?: "main" | "plain" | "danger";
  /** Its work is under way: it keeps the focus, but does nothing until that is done. */
  busy?: boolean;
}

export function Button({ children, onClick, look = "plain", busy = false }: Props) {
  return (
    <button
      type={onClick === undefined ? "submit" : "button"}
      className={[styles.button, styles[look]].join(" ")}
      aria-disabled={busy}
      onClick={(event) => {
        if (busy) event.preventDefault();
        else onClick?.();
      }}
    >
      {children}
    </button>
  );
}
