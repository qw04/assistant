import { type RefObject, useEffect, useRef } from "react";

/** Whether the owner is still on the page, or has gone elsewhere while something was saving. */
export function useIsOpen(): RefObject<boolean> {
  const isOpen = useRef(false);
  useEffect(() => {
    isOpen.current = true;
    return () => {
      isOpen.current = false;
    };
  }, []);
  return isOpen;
}
