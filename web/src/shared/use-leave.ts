import { useHref, useLocation, useNavigate } from "react-router";

/** Opens another page, unless the owner has gone to one while waiting for an answer. */
export function useLeave(): (to: string) => void {
  const navigate = useNavigate();
  const thisPage = useHref(useLocation().pathname);
  return (to) => {
    // The address changes as soon as a link is followed, before the next page is drawn.
    if (window.location.pathname === thisPage) void navigate(to);
  };
}
