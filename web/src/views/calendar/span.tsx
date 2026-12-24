import { useQuery } from "@tanstack/react-query";

import { settingsQuery, When } from "../../shared/owner-time.tsx";
import { dayAt } from "../../shared/time.ts";

/** From when to when, with the day again only if it ends on another one. */
export function Span({ startsAt, endsAt }: { startsAt: string; endsAt: string }) {
  const settings = useQuery(settingsQuery);
  if (startsAt === endsAt) return <When at={startsAt} />;
  const zone = settings.data?.timezone;
  const sameDay = zone !== undefined && dayAt(startsAt, zone) === dayAt(endsAt, zone);
  return (
    <>
      <When at={startsAt} /> to <When at={endsAt} show={sameDay ? "time" : "day and time"} />
    </>
  );
}
