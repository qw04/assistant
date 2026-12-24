import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router";

import { UnknownPage } from "../../../frame/problem-pages.tsx";
import { answer, api } from "../../../shared/api/client.ts";
import { Form } from "../../../shared/form.tsx";
import { Loaded } from "../../../shared/loaded.tsx";
import { useSay } from "../../../shared/messages.tsx";
import { settingsQuery, useInstantOf } from "../../../shared/owner-time.tsx";
import { Page } from "../../../shared/page.tsx";
import { dayAt, shownDay } from "../../../shared/time.ts";
import { addressOf, dayNamed } from "../periods.ts";
import { useGoOnTo } from "../../../shared/use-go-on-to.ts";
import { EventFields, type Fields } from "./event-fields.tsx";
import { useSaveEvent } from "./events.ts";

export function AddEventPage() {
  const { named = "" } = useParams();
  const day = dayNamed("day", named);
  const settings = useQuery(settingsQuery);
  if (day === undefined) return <UnknownPage />;
  return (
    <Page title="Add an event">
      <Link to={addressOf("day", day)}>{`Back to ${shownDay(day)}`}</Link>
      <p>Something at a fixed time, which plans work around.</p>
      <Loaded from={settings}>{({ timezone }) => <AddEvent day={day} zone={timezone} />}</Loaded>
    </Page>
  );
}

function AddEvent({ day, zone }: { day: string; zone: string }) {
  const [fields, setFields] = useState<Fields>({
    title: "",
    starts: `${day}T09:00`,
    ends: `${day}T10:00`,
    weekly: false,
    lastDay: "",
  });
  const instantOf = useInstantOf();
  const say = useSay();
  const goOnTo = useGoOnTo(addressOf("day", day));
  const adding = useSaveEvent(
    async ({ title, starts, ends, weekly, lastDay }: Fields, id) =>
      answer(
        api.POST("/commitments", {
          body: {
            id,
            title,
            starts_at: await instantOf(starts),
            ends_at: await instantOf(ends),
            ...(weekly && { repeats: "weekly", last_day: lastDay || null }),
          },
        }),
      ),
    (_, event) => {
      say("Event added");
      goOnTo(addressOf("day", dayAt(event.starts_at, zone)));
    },
  );
  return (
    <Form
      action="Add event"
      saving={adding}
      onSubmit={() => {
        adding.save(fields);
      }}
    >
      <EventFields
        value={fields}
        onChange={(changed) => {
          setFields((now) => ({ ...now, ...changed }));
        }}
      />
    </Form>
  );
}
