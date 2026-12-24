import { type ReactNode, useId, useRef } from "react";
import { Link, useLocation } from "react-router";

import look from "../look.module.css";
import styles from "./found.module.css";
import { useFocusKept } from "./use-focus-kept.ts";

export interface CardProps {
  linksToEntry: boolean;
}

/** One thing that was found, with its answers as the children. */
export function Card({
  title,
  entryId,
  linksToEntry,
  about,
  state,
  children,
}: CardProps & {
  title: string;
  entryId: string;
  about: ReactNode;
  /** Another one brings other answers. The focus then goes to the card. */
  state: string;
  children: ReactNode;
}) {
  const id = useId();
  const card = useRef<HTMLLIElement>(null);
  const { search } = useLocation();
  const Title = linksToEntry ? "h2" : "h3"; // an entry has a heading above its own
  useFocusKept(card);
  return (
    <li ref={card} tabIndex={-1} aria-labelledby={id} className={styles.card}>
      <Title id={id}>{title}</Title>
      {about}
      {linksToEntry && (
        <Link to={{ pathname: `/journal/${entryId}`, search }} className={look.back}>
          Open the entry
        </Link>
      )}
      <Answers key={state}>{children}</Answers>
    </li>
  );
}

function Answers({ children }: { children: ReactNode }) {
  const place = useRef<HTMLDivElement>(null);
  useFocusKept(place);
  return (
    <div ref={place} className={styles.answers}>
      {children}
    </div>
  );
}
