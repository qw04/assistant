import { useHref, useLocation, useNavigate } from "react-router";

/**
 * Gives a function that opens a page once something is saved, unless the owner has gone to
 * another page while waiting for the answer.
 */
export function useGoOnTo(address: string): () => void {
  const navigate = useNavigate();
  const thisPage = useHref(useLocation().pathname);
  return () => {
    // The address changes as soon as a link is followed, before the next page is drawn.
    if (window.location.pathname === thisPage) void navigate(address);
  };
}
