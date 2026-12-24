import { Link, useLocation } from "react-router";

import look from "./look.module.css";

/** Leads to the list with the filters it had when this page was opened from it. */
export function BackLink() {
  const { search } = useLocation();
  return (
    <Link to={{ pathname: "/journal", search }} className={look.back}>
      Back to the journal
    </Link>
  );
}
