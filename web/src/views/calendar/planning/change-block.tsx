import { answer, api, type Schemas } from "../../../shared/api/client.ts";
import { ApiFailure } from "../../../shared/api/failure.ts";
import { Button } from "../../../shared/button.tsx";
import { Failure } from "../../../shared/failure.tsx";
import { useSay } from "../../../shared/messages.tsx";
import { clockAt, shownDay } from "../../../shared/time.ts";
import { useGoOnTo } from "../../../shared/use-go-on-to.ts";
import { useSave } from "../../../shared/use-save.ts";
import { hasStarted, useNow } from "../data.ts";
import type { DayPlan } from "../happenings.ts";
import { addressOf } from "../periods.ts";
import {
  lasting,
  spanFrom,
  timesWith,
  useCalendarChanged,
  useChangePlan,
  useShowBlock,
} from "./change-plan.ts";
import { CheckIn } from "./check-in.tsx";
import styles from "./planning.module.css";
import { TimeForm } from "./time-form.tsx";

interface Props {
  block: Schemas["BlockOut"];
  plan: DayPlan;
}

/** What can be done with a block: before it starts, change it; from then on, say how it went. */
export function ChangeBlock({ block, plan }: Props) {
  const now = useNow();
  if (block.check_in !== null || hasStarted(block, now)) {
    return <CheckIn block={block} day={plan.day} />;
  }
  return (
    <>
      <Pin block={block} plan={plan} />
      {!block.pinned && (
        <>
          <Move block={block} plan={plan} />
          <TakeOut block={block} plan={plan} />
        </>
      )}
    </>
  );
}

function Pin({ block: { id, pinned, title }, plan: { day } }: Props) {
  const say = useSay();
  const calendarChanged = useCalendarChanged();
  const showBlock = useShowBlock(day);
  const params = { path: { block_id: id } };
  const pinning = useSave(
    async (pin: boolean) => {
      try {
        return await answer(
          pin
            ? api.POST("/blocks/{block_id}/pin", { params })
            : api.POST("/blocks/{block_id}/unpin", { params }),
        );
      } catch (error) {
        // It left the day meanwhile, so what is on the screen is out of date.
        if (error instanceof ApiFailure && error.isRefusal) calendarChanged();
        throw error;
      }
    },
    (block) => {
      say(`“${title}” ${block.pinned ? "pinned" : "unpinned"}`);
      showBlock(id, block);
    },
  );
  return (
    <div className={styles.section}>
      {!pinned && <p>Pin it to keep it here whenever the day is planned again.</p>}
      <Failure of={pinning.failure} />
      <div>
        <Button
          busy={pinning.busy}
          onClick={() => {
            pinning.save(!pinned);
          }}
        >
          {pinned ? "Unpin" : "Pin"}
        </Button>
      </div>
    </div>
  );
}

function Move({ block, plan }: Props) {
  const moving = useChangePlan(useGoOnTo(addressOf("day", plan.day)));
  const startNow = clockAt(block.starts_at, plan.timezone).slice("2027-01-09T".length);
  return (
    <section aria-labelledby="move" className={styles.section}>
      <h3 id="move">Move it</h3>
      <TimeForm
        plan={plan}
        action="Move"
        start={startNow}
        minutes={block.planned_minutes}
        saving={moving}
        onSubmit={(start, minutes) => {
          const { task_id, title, starts_at } = block;
          // Only its length changed. The clock can't tell when it starts if it says that twice.
          const span =
            start === startNow ? lasting(starts_at, minutes) : spanFrom(plan, start, minutes);
          moving.save({
            plan,
            times: timesWith(plan, { out: block.id, put: { task_id, title, ...span } }),
            done: `“${title}” moved`,
          });
        }}
      />
    </section>
  );
}

function TakeOut({ block: { id, title }, plan }: Props) {
  const removing = useChangePlan(useGoOnTo(addressOf("day", plan.day)));
  return (
    <section aria-labelledby="take-out" className={styles.section}>
      <h3 id="take-out">Take it out</h3>
      <p>Its task stays, and waits for another time.</p>
      <Failure of={removing.failure} />
      <div>
        <Button
          look="danger"
          busy={removing.busy}
          onClick={() => {
            removing.save({
              plan,
              times: timesWith(plan, { out: id }),
              done: `“${title}” taken out of ${shownDay(plan.day)}`,
            });
          }}
        >
          Take it out of the day
        </Button>
      </div>
    </section>
  );
}
