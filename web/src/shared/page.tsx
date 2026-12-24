import { type ReactNode, useEffect, useRef } from "react";
import { useLocation } from "react-router";

import styles from "./page.module.css";

/** The address of the page that was shown last, or undefined when the app has just opened. */
let shownLast: string | undefined;

interface Props {
  title: string;
  children: ReactNode;
  /** For a page with something beside its main column, if the screen has room for both. */
  wide?: boolean;
}

/** A page of a view: its title, for the screen, the browser tab and screen readers. */
export function Page({ title, children, wide = false }: Props) {
  const heading = useRef<HTMLHeadingElement>(null);
  const { pathname } = useLocation();

  // Following a link inside the app loads nothing, so a screen reader hears of the new page
  // only if the focus moves to it. When the app has just been opened the browser does that.
  // The frame decides how far the page is scrolled.
  useEffect(() => {
    if (shownLast !== undefined && shownLast !== pathname) {
      heading.current?.focus({ preventScroll: true });
    }
    shownLast = pathname;
  }, [pathname]);

  return (
    <div className={styles.page} data-wide={wide}>
      <title>{`${title} · Assistant`}</title>
      <h1 ref={heading} tabIndex={-1}>
        {title}
      </h1>
      {children}
    </div>
  );
}
