import { type RefObject, useEffect, useRef } from "react";

/**
 * Gives a ref for the element around a list. When a row leaves the list with the button that was
 * just pressed, the focus would go back to the top of the page; this keeps it at the list.
 */
export function useFocusKept(rows: number): RefObject<HTMLDivElement | null> {
  const list = useRef<HTMLDivElement>(null);
  const before = useRef(rows);
  useEffect(() => {
    if (rows < before.current && document.activeElement === document.body) list.current?.focus();
    before.current = rows;
  }, [rows]);
  return list;
}
