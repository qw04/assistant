import { useInfiniteQuery, type UseInfiniteQueryResult, useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router";

import { Button } from "../../shared/button.tsx";
import { Failure } from "../../shared/failure.tsx";
import { Checkbox, TextField } from "../../shared/fields.tsx";
import { Loaded } from "../../shared/loaded.tsx";
import { settingsQuery, When } from "../../shared/owner-time.tsx";
import { Page } from "../../shared/page.tsx";
import { clockAt } from "../../shared/time.ts";
import styles from "./browse.module.css";
import { type Filters, PROGRESSES, useFilters } from "./filters.ts";
import { WaitingLink } from "./found/waiting.tsx";
import look from "./look.module.css";
import { entriesQuery, type Entry } from "./queries.ts";

const NO_FILTERS: Filters = { progress: undefined, from: "", to: "", quick: false };

export function BrowsePage() {
  const { filters, change } = useFilters();
  const { progress, from, to } = filters;
  const { search } = useLocation();
  return (
    <Page title="Journal">
      <Link to={{ pathname: "write", search }} className={look.linkButton}>
        Write an entry
      </Link>
      <WaitingLink />
      <FilterBar filters={filters} onChange={change} />
      <Entries
        // Other filters give another list, which starts at its top.
        key={JSON.stringify(filters)}
        filters={filters}
        onShowAll={
          progress || from || to
            ? () => {
                change({ ...NO_FILTERS, quick: filters.quick });
              }
            : undefined
        }
      />
    </Page>
  );
}

function FilterBar({
  filters,
  onChange,
}: {
  filters: Filters;
  onChange: (changes: Partial<Filters>) => void;
}) {
  const { progress, from, to, quick } = filters;
  // Open from the start if one of its filters is set, so that none of them is hidden.
  const [startsOpen] = useState(from !== "" || to !== "" || quick);
  return (
    <div className={styles.filters}>
      <fieldset aria-label="Which entries" className={styles.progress}>
        {PROGRESSES.map(({ value, name }) => (
          <label key={name}>
            <input
              type="radio"
              name="progress"
              checked={progress === value}
              onChange={() => {
                onChange({ progress: value });
              }}
            />
            {name}
          </label>
        ))}
      </fieldset>
      <details open={startsOpen}>
        <summary>Days and quick tasks</summary>
        <div className={styles.more}>
          <div className={styles.days}>
            <TextField
              type="date"
              label="From"
              value={from}
              onChange={(day) => {
                onChange({ from: day });
              }}
            />
            <TextField
              type="date"
              label="To"
              value={to}
              onChange={(day) => {
                onChange({ to: day });
              }}
            />
          </div>
          <Checkbox
            label="Show quick tasks"
            hint="Each task you add directly makes a one-line entry."
            value={quick}
            onChange={(shown) => {
              onChange({ quick: shown });
            }}
          />
        </div>
      </details>
    </div>
  );
}

function Entries({
  filters,
  onShowAll,
}: {
  filters: Filters;
  onShowAll: (() => void) | undefined;
}) {
  const query = useInfiniteQuery(entriesQuery(filters));
  const { data, error, isPending, refetch, isFetchNextPageError } = query;
  // If older ones can't be loaded, `Older` says so, where they would have been.
  return (
    <Loaded from={{ data, error: isFetchNextPageError ? null : error, isPending, refetch }}>
      {({ pages }) => {
        const entries = pages.flat();
        if (entries.length > 0) {
          return (
            <>
              <Days entries={entries} />
              {query.hasNextPage && <Older query={query} loaded={entries.length} />}
            </>
          );
        }
        if (onShowAll === undefined) return <p>Nothing written yet.</p>;
        return (
          <div className={styles.none}>
            <p>No entries match.</p>
            <Button onClick={onShowAll}>Show all entries</Button>
          </div>
        );
      }}
    </Loaded>
  );
}

function Days({ entries }: { entries: Entry[] }) {
  // Without the owner's time zone, `When` says that its days are UTC's.
  const timeZone = useQuery(settingsQuery).data?.timezone ?? "UTC";
  const days = Map.groupBy(entries, ({ created_at }) => clockAt(created_at, timeZone).slice(0, 10));
  return [...days].map(([day, written]) => (
    <section key={day} aria-labelledby={`day-${day}`} className={styles.day}>
      <h2 id={`day-${day}`}>{written[0] && <When at={written[0].created_at} show="day" />}</h2>
      <ul>
        {written.map((entry) => (
          <li key={entry.id}>
            <Card entry={entry} />
          </li>
        ))}
      </ul>
    </section>
  ));
}

function Card({ entry: { id, text, kind, created_at } }: { entry: Entry }) {
  const { search } = useLocation();
  return (
    <Link to={{ pathname: id, search }} className={styles.card}>
      <span className={styles.excerpt}>{excerpt(text)}</span>
      <span className={look.quiet}>
        <When at={created_at} show="time" />
        {kind === "quick" && " · Quick task"}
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

/** Loads older entries when it comes near the screen. The button is there if that fails. */
function Older({
  query: { fetchNextPage, isFetching, isFetchingNextPage, isFetchNextPageError, error },
  loaded,
}: {
  query: UseInfiniteQueryResult;
  /** How many entries are above it. */
  loaded: number;
}) {
  const place = useRef<HTMLDivElement>(null);

  // Looks again after each page, because a short one may leave this on the screen.
  useEffect(() => {
    if (isFetching || isFetchNextPageError || place.current === null) return;
    const watcher = new IntersectionObserver(
      (changes) => {
        if (changes.some(({ isIntersecting }) => isIntersecting)) void fetchNextPage();
      },
      { rootMargin: "50%" },
    );
    watcher.observe(place.current);
    return () => {
      watcher.disconnect();
    };
  }, [fetchNextPage, isFetching, isFetchNextPageError, loaded]);

  return (
    <div ref={place} className={styles.older}>
      <Failure of={isFetchNextPageError ? error : null} />
      <Button busy={isFetchingNextPage} onClick={() => void fetchNextPage()}>
        {isFetchingNextPage ? "Loading older entries…" : "Load older entries"}
      </Button>
    </div>
  );
}
