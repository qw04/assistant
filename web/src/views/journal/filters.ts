import { useSearchParams } from "react-router";

export const PROGRESSES = [
  { value: undefined, name: "All" },
  { value: "open", name: "Still to do" },
  { value: "all_done", name: "All done" },
  { value: "nothing_to_do", name: "Nothing to do" },
] as const;

/** Which entries to show. Together, they let through what each of them would. */
export interface Filters {
  progress: (typeof PROGRESSES)[number]["value"];
  /** Days on the owner's clock, such as "2027-01-09", or "" for no limit. Both are included. */
  from: string;
  to: string;
  /** Whether to show the one-line entries of quick tasks too. */
  quick: boolean;
}

/**
 * The filters are kept in the page's address, so that they are still there after opening an entry
 * and coming back, or loading the page again.
 */
export function useFilters() {
  const [search, setSearch] = useSearchParams();
  const filters: Filters = {
    progress: PROGRESSES.find(({ value }) => value === search.get("progress"))?.value,
    from: search.get("from") ?? "",
    to: search.get("to") ?? "",
    quick: search.has("quick"),
  };
  return {
    filters,
    change: (changes: Partial<Filters>) => {
      const { progress = "", from, to, quick } = { ...filters, ...changes };
      const all = { progress, from, to, quick: quick ? "yes" : "" };
      const set = Object.entries(all).filter(([, value]) => value !== "");
      // At once, because until then the fields would go back to what they held.
      setSearch(set, { replace: true, preventScrollReset: true, flushSync: true });
    },
  };
}
