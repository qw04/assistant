import { type RefObject, useLayoutEffect } from "react";

/**
 * When `leaving` goes away with the focus in it, as with a button that was pressed to answer
 * something, moves the focus to the nearest element around it that has `tabIndex={-1}`.
 * Otherwise the keyboard starts again at the top of the page.
 */
export function useFocusKept(leaving: RefObject<HTMLElement | null>): void {
  useLayoutEffect(() => {
    const element = leaving.current;
    const around = element?.parentElement?.closest<HTMLElement>("[tabindex='-1']");
    return () => {
      if (element?.contains(document.activeElement)) around?.focus();
    };
  }, [leaving]);
}
