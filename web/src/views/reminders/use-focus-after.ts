import { type RefObject, useLayoutEffect } from "react";

/**
 * Moves the focus to `next` if `leaving` goes away with it, whether the owner dealt with the
 * reminder here or it changed elsewhere. Otherwise the keyboard starts again at the top.
 * `next` must come before `leaving` on the page, and stay as long as it does.
 */
export function useFocusAfter(
  leaving: RefObject<HTMLElement | null>,
  next: RefObject<HTMLElement | null>,
): void {
  useLayoutEffect(() => {
    const element = leaving.current;
    const nextElement = next.current;
    return () => {
      if (element?.contains(document.activeElement)) nextElement?.focus();
    };
  }, [leaving, next]);
}
