import { useQuery } from "@tanstack/react-query";
import { useEffect, useId, useRef } from "react";
import { Link, useLocation } from "react-router";

import { Loaded } from "../../shared/loaded.tsx";
import { categoriesQuery } from "./categories.ts";
import styles from "./category-picker.module.css";
import look from "./look.module.css";
import { Pill, Pills } from "./pills.tsx";

interface Props {
  /** The id of a category, or "" for all of them. */
  chosen: string;
  onChoose: (id: string) => void;
}

/** The owner's categories, always in view: a row to swipe on a phone, a list on a laptop. */
export function CategoryPicker({ chosen, onChoose }: Props) {
  const { search } = useLocation();
  const query = useQuery(categoriesQuery);
  const picker = useRef<HTMLDivElement>(null);
  const row = useRef<HTMLFieldSetElement>(null);
  const isLoaded = query.data !== undefined;
  const id = useId();

  // The chosen one may be further along than there is room for.
  useEffect(() => {
    const pill = row.current?.querySelector(":checked")?.parentElement;
    const first = row.current?.querySelector("label");
    if (!pill || !first || !row.current || !picker.current) return;
    row.current.scrollLeft = pill.offsetLeft - first.offsetLeft;
    // Not with `scrollIntoView`, which would move the page away from where the owner was.
    picker.current.scrollTop = pill.offsetTop - first.offsetTop;
  }, [isLoaded]);

  return (
    <div ref={picker} className={styles.picker}>
      <div className={styles.top}>
        <p id={id}>Categories</p>
        <Link to={{ pathname: "categories", search }} className={look.back}>
          Add or change
        </Link>
      </div>
      <Loaded from={query}>
        {(categories) =>
          categories.length === 0 ? (
            <p className={look.quiet}>None yet.</p>
          ) : (
            <Pills ref={row} labelledBy={id} className={styles.row}>
              {[{ id: "", name: "All categories", entry_count: undefined }, ...categories].map(
                (category) => (
                  <Pill
                    key={category.id}
                    type="radio"
                    name="category"
                    checked={category.id === chosen}
                    onChange={() => {
                      onChoose(category.id);
                    }}
                  >
                    <span className={styles.name}>{category.name}</span>{" "}
                    <span className={styles.count}>{category.entry_count}</span>
                  </Pill>
                ),
              )}
            </Pills>
          )
        }
      </Loaded>
    </div>
  );
}
