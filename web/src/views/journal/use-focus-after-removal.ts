import { useEffect, useRef } from "react";

/**
 * Gives a ref for the heading of a list. When something in the list goes away and takes the
 * focus with it, the heading gets it, so that a keyboard or screen reader isn't sent to the top.
 */
export function useFocusAfterRemoval(count: number) {
  const heading = useRef<HTMLHeadingElement>(null);
  const before = useRef(count);
  useEffect(() => {
    if (count < before.current && document.activeElement === document.body) {
      heading.current?.focus({ preventScroll: true });
    }
    before.current = count;
  }, [count]);
  return heading;
}
