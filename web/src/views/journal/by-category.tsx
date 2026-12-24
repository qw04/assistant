import { useInfiniteQuery, useQuery } from "@tanstack/react-query";

import { Button } from "../../shared/button.tsx";
import { Failure } from "../../shared/failure.tsx";
import { Loaded } from "../../shared/loaded.tsx";
import { Cards } from "./cards.tsx";
import styles from "./cards.module.css";
import { categoriesQuery } from "./categories.ts";
import type { Filters } from "./filters.ts";
import { entriesQuery } from "./queries.ts";

const NO_CATEGORY = { id: "", name: "No category" };

/** The entries under each category they are in, newest first in each. */
export function ByCategory({ filters }: { filters: Filters }) {
  const query = useQuery(categoriesQuery);
  return (
    <Loaded from={query}>
      {(categories) =>
        [...categories, NO_CATEGORY]
          .filter(({ id }) => filters.category === "" || id === filters.category)
          .map(({ id, name }) => <Group key={id} id={id} name={name} filters={filters} />)
      }
    </Loaded>
  );
}

function Group({ id, name, filters }: { id: string; name: string; filters: Filters }) {
  const query = useInfiniteQuery(
    entriesQuery({ ...filters, category: id }, { pageSize: 10, withoutCategory: id === "" }),
  );
  const { data, error, isPending, refetch, isFetchNextPageError, isFetchingNextPage } = query;
  return (
    <section aria-labelledby={`category-${id}`} className={styles.group}>
      <h2 id={`category-${id}`}>{name}</h2>
      <Loaded from={{ data, error: isFetchNextPageError ? null : error, isPending, refetch }}>
        {({ pages }) => {
          const entries = pages.flat();
          return entries.length === 0 ? <p>No entries.</p> : <Cards entries={entries} show="all" />;
        }}
      </Loaded>
      {query.hasNextPage && (
        <div>
          <Failure of={isFetchNextPageError ? error : null} />
          <Button busy={isFetchingNextPage} onClick={() => void query.fetchNextPage()}>
            {`More in ${name}`}
          </Button>
        </div>
      )}
    </section>
  );
}
