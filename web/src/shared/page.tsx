import { type ReactNode, useEffect, useRef } from "react";
import { useLocation } from "react-router";

import styles from "./page.module.css";

/** A page of a view: its title, for the screen, the browser tab and screen readers. */
export function Page({ title, children }: { title: string; children: ReactNode }) {
  const heading = useRef<HTMLHeadingElement>(null);
  const openedFirst = useLocation().key === "default";

  // Following a link inside the app loads nothing, so a screen reader hears of the new page
  // only if the focus moves to it. When the app has just been opened the browser does that.
  useEffect(() => {
    if (!openedFirst) heading.current?.focus();
  }, [openedFirst]);

  return (
    <div className={styles.page}>
      <title>{`${title} · Assistant`}</title>
      <h1 ref={heading} tabIndex={-1}>
        {title}
      </h1>
      {children}
    </div>
  );
}
