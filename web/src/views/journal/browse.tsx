import { useInfiniteQuery, type UseInfiniteQueryResult, useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router";

import { Button } from "../../shared/button.tsx";
import { Failure } from "../../shared/failure.tsx";
import { Checkbox, ChoiceField, TextField } from "../../shared/fields.tsx";
import { Loaded } from "../../shared/loaded.tsx";
import { Page } from "../../shared/page.tsx";
import styles from "./browse.module.css";
import { ByCategory } from "./by-category.tsx";
import { ByPriority, Days } from "./cards.tsx";
import { categoriesQuery } from "./categories.ts";
import { CategoryPicker } from "./category-picker.tsx";
import { type Filters, type Order, PROGRESSES, useFilters } from "./filters.ts";
import { WaitingLink } from "./found/waiting.tsx";
import look from "./look.module.css";
import { Pill, Pills } from "./pills.tsx";
import { usePriorityIsOn } from "./priority.tsx";
import { entriesQuery } from "./queries.ts";

const NO_FILTERS = { progress: undefined, from: "", to: "", category: "" };

export function BrowsePage() {
  const { filters: asked, change } = useFilters();
  const categories = useQuery(categoriesQuery).data;
  const priorityIsOn = usePriorityIsOn();
  // The address may be from before a category was deleted or priority was turned off.
  const filters: Filters = {
    ...asked,
    category: categories?.some(({ id }) => id === asked.category) === false ? "" : asked.category,
    order: asked.order === "priority" && !priorityIsOn ? "newest" : asked.order,
  };
  const { progress, from, to, category, order } = filters;
  const onShowAll =
    progress || from || to || category
      ? () => {
          change(NO_FILTERS);
        }
      : undefined;
  // Other filters give another list, which starts at its top.
  const key = JSON.stringify(filters);
  const { search } = useLocation();
  return (
    <Page title="Journal" wide>
      <Link to={{ pathname: "write", search }} className={look.linkButton}>
        Write an entry
      </Link>
      <WaitingLink />
      <div className={styles.browse}>
        <Statuses
          chosen={progress}
          onChoose={(status) => {
            change({ progress: status });
          }}
        />
        <CategoryPicker
          chosen={category}
          onChoose={(id) => {
            change({ category: id });
          }}
        />
        <FilterBar filters={filters} onChange={change} withPriority={priorityIsOn === true} />
        <div>
          {order === "category" ? (
            <ByCategory key={key} filters={filters} />
          ) : (
            <Entries key={key} filters={filters} onShowAll={onShowAll} />
          )}
        </div>
      </div>
    </Page>
  );
}

function Statuses({
  chosen,
  onChoose,
}: {
  chosen: Filters["progress"];
  onChoose: (status: Filters["progress"]) => void;
}) {
  return (
    <Pills label="Which entries">
      {PROGRESSES.map(({ value, name }) => (
        <Pill
          key={name}
          type="radio"
          name="progress"
          checked={chosen === value}
          onChange={() => {
            onChoose(value);
          }}
        >
          {name}
        </Pill>
      ))}
    </Pills>
  );
}

function FilterBar({
  filters,
  onChange,
  withPriority,
}: {
  filters: Filters;
  onChange: (changes: Partial<Filters>) => void;
  withPriority: boolean;
}) {
  const { from, to, quick, order } = filters;
  const orders: { value: Order; name: string }[] = [
    { value: "newest", name: "Newest first" },
    ...(withPriority ? [{ value: "priority", name: "Highest priority first" } as const] : []),
    { value: "category", name: "Grouped by category" },
  ];
  // Open from the start if one of its filters is set, so that none of them is hidden.
  const [startsOpen] = useState(from !== "" || to !== "" || quick);
  return (
    <div className={styles.filters}>
      <div className={styles.order}>
        <ChoiceField
          label="Order"
          value={order}
          choices={orders}
          onChange={(chosen) => {
            onChange({ order: chosen });
          }}
        />
      </div>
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
              {filters.order === "priority" ? (
                <ByPriority entries={entries} />
              ) : (
                <Days entries={entries} />
              )}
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
