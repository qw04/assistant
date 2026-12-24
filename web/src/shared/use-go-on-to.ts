import { useEffect, useRef } from "react";
import { type NavigateOptions, type To, useHref, useLocation, useNavigate } from "react-router";

/**
 * Gives a function that opens a page once something is saved, unless the owner has gone to
 * another page while waiting for the answer, even if they came back since. It opens `to`, or
 * the page it is given, if only the answer tells which.
 */
export function useGoOnTo(to: To, options?: NavigateOptions): (instead?: To) => void {
  const navigate = useNavigate();
  const thisPage = useHref(useLocation().pathname);
  const isOpen = useRef(false);
  useEffect(() => {
    isOpen.current = true;
    return () => {
      isOpen.current = false;
    };
  }, []);
  return (instead) => {
    // The address changes as soon as a link is followed, before this page is taken away.
    const isHere = isOpen.current && window.location.pathname === thisPage;
    if (isHere) void navigate(instead ?? to, options);
  };
}
