import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router";

import { UnknownPage } from "../../../frame/problem-pages.tsx";
import type { Schemas } from "../../../shared/api/client.ts";
import { Button } from "../../../shared/button.tsx";
import { Failure } from "../../../shared/failure.tsx";
import { Loaded } from "../../../shared/loaded.tsx";
import { settingsQuery, When } from "../../../shared/owner-time.tsx";
import { Page } from "../../../shared/page.tsx";
import { shownDay } from "../../../shared/time.ts";
import { useGoOnTo } from "../../../shared/use-go-on-to.ts";
import { versionsQuery } from "../data.ts";
import type { DayPlan } from "../happenings.ts";
import { addressOf, dayNamed } from "../periods.ts";
import { useRestore } from "./change-plan.ts";
import styles from "./planning.module.css";

type Version = Schemas["DayPlanVersionOut"];

const REASONS: Record<Schemas["PlanReason"], string> = {
  submitted: "Planned",
  restored: "Went back to an earlier version",
  checked_in: "A check-in changed whether the plan holds",
  task_added: "A task was added",
  task_completed: "A task was completed",
  task_cancelled: "A task was cancelled",
  task_deleted: "A task was deleted",
};

export const versionsAddress = (day: string) => `${addressOf("day", day)}/versions`;

/** Every version of a day's plan, the last one first. */
export function VersionsPage() {
  const { named = "" } = useParams();
  const day = dayNamed("day", named);
  return day === undefined ? <UnknownPage /> : <Versions day={day} />;
}

function Versions({ day }: { day: string }) {
  const settings = useQuery(settingsQuery);
  const versions = useQuery(versionsQuery(day));
  return (
    <Page title={`Versions of ${shownDay(day)}`}>
      <Link to={addressOf("day", day)}>{`Back to ${shownDay(day)}`}</Link>
      <p>
        Going back makes a new version, so you can undo that too. Blocks that have started stay as
        they are, and earlier times that have passed don’t come back.
      </p>
      <Loaded from={settings}>
        {({ timezone }) => (
          <Loaded from={versions}>
            {(all) => {
              const plan = { day, timezone, version: all.at(-1)?.version ?? 0 };
              if (all.length === 0) return <p>Nothing was ever planned on this day.</p>;
              return (
                <ol reversed aria-label="Versions" className={styles.versions}>
                  {all.toReversed().map((version) => (
                    <VersionItem key={version.version} version={version} plan={plan} />
                  ))}
                </ol>
              );
            }}
          </Loaded>
        )}
      </Loaded>
    </Page>
  );
}

interface Props {
  version: Version;
  /** The day as it is now. */
  plan: Pick<DayPlan, "day" | "timezone" | "version">;
}

function VersionItem({ version: { version, reason, created_at, blocks }, plan }: Props) {
  const restoring = useRestore(useGoOnTo(addressOf("day", plan.day)));
  return (
    <li>
      <h2>{`Version ${version.toString()}`}</h2>
      <p className={styles.quiet}>
        {REASONS[reason]}, <When at={created_at} />
      </p>
      {blocks.length === 0 ? (
        <p>No blocks.</p>
      ) : (
        <ul aria-label={`Blocks of version ${version.toString()}`}>
          {blocks.map(({ id, title, starts_at, ends_at }) => (
            <li key={id}>
              <When at={starts_at} show="time" /> to <When at={ends_at} show="time" />: {title}
            </li>
          ))}
        </ul>
      )}
      <Failure of={restoring.failure} />
      {version === plan.version ? (
        <p>This is the plan now.</p>
      ) : (
        <div>
          <Button
            busy={restoring.busy}
            onClick={() => {
              restoring.save({
                plan,
                version,
                done: `${shownDay(plan.day)} is back to version ${version.toString()}`,
                nothing: `Nothing changed: no other time of version ${version.toString()} can still come back`,
              });
            }}
          >
            {`Go back to version ${version.toString()}`}
          </Button>
        </div>
      )}
    </li>
  );
}
