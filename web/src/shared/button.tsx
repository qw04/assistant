import type { ReactNode } from "react";

import styles from "./button.module.css";

interface Props {
  children: ReactNode;
  /** Left out, the button submits the form it is in. */
  onClick?: () => void;
  look?: "main" | "plain" | "danger";
  /** Its work is under way: it keeps the focus, but does nothing until that is done. */
  busy?: boolean;
  /** What a screen reader calls it, if what it shows needs its place on the screen to be clear. */
  label?: string;
}

export function Button({ children, onClick, look = "plain", busy = false, label }: Props) {
  return (
    <button
      type={onClick === undefined ? "submit" : "button"}
      className={[styles.button, styles[look]].join(" ")}
      aria-disabled={busy}
      aria-label={label}
      onClick={(event) => {
        if (busy) event.preventDefault();
        else onClick?.();
      }}
    >
      {children}
    </button>
  );
}

interface LinkProps extends Pick<Props, "children" | "look"> {
  href: string;
  inNewTab?: boolean;
}

/** A link out of the app that looks like a button. Use `Link` for a page of the app. */
export function ButtonLink({ children, href, look = "plain", inNewTab = false }: LinkProps) {
  return (
    <a
      className={[styles.button, styles[look]].join(" ")}
      href={href}
      target={inNewTab ? "_blank" : undefined}
    >
      {children}
    </a>
  );
}
