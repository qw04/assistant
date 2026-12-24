import { useSearchParams } from "react-router";

export const PROGRESSES = [
  { value: undefined, name: "All" },
  { value: "open", name: "Still to do" },
  { value: "all_done", name: "All done" },
  { value: "nothing_to_do", name: "Nothing to do" },
] as const;

export type Order = "newest" | "priority" | "category";

/** Which entries to show, and in which order. Together, they let through what each of them would. */
export interface Filters {
  progress: (typeof PROGRESSES)[number]["value"];
  /** Days on the owner's clock, such as "2027-01-09", or "" for no limit. Both are included. */
  from: string;
  to: string;
  /** Whether to show the one-line entries of quick tasks too. */
  quick: boolean;
  /** The id of the only category to show, or "" for no limit. */
  category: string;
  order: Order;
}

const ORDERS: Order[] = ["newest", "priority", "category"];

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
    category: search.get("category") ?? "",
    order: ORDERS.find((order) => order === search.get("order")) ?? "newest",
  };
  return {
    filters,
    change: (changes: Partial<Filters>) => {
      const { progress = "", quick, order, ...others } = { ...filters, ...changes };
      const all = {
        progress,
        ...others,
        quick: quick ? "yes" : "",
        order: order === "newest" ? "" : order,
      };
      const set = Object.entries(all).filter(([, value]) => value !== "");
      // At once, because until then the fields would go back to what they held.
      setSearch(set, { replace: true, preventScrollReset: true, flushSync: true });
    },
  };
}
