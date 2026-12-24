import { useHref, useLocation, useNavigate } from "react-router";

/**
 * Gives a function that opens a page once something is saved, unless the owner has gone to
 * another page while waiting for the answer. It opens `address`, or the one it is given.
 */
export function useGoOnTo(address: string): (instead?: string) => void {
  const navigate = useNavigate();
  const thisPage = useHref(useLocation().pathname);
  return (instead) => {
    // The address changes as soon as a link is followed, before the next page is drawn.
    if (window.location.pathname === thisPage) void navigate(instead ?? address);
  };
}
