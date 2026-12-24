import { answer, api } from "../../../shared/api/client.ts";
import { Button } from "../../../shared/button.tsx";
import { Failure } from "../../../shared/failure.tsx";
import { useSay } from "../../../shared/messages.tsx";
import { type FixedEvent, useSaveEvent } from "./events.ts";

/** Undoes skipping one week. `label` says which, where there are several. */
export function BringBack({
  event,
  day,
  label,
}: {
  event: FixedEvent;
  day: string;
  label?: string;
}) {
  const say = useSay();
  const bringing = useSaveEvent(
    () =>
      answer(
        api.DELETE("/commitments/{commitment_id}/skipped-days/{day}", {
          params: { path: { commitment_id: event.id, day } },
        }),
      ),
    () => {
      say(`“${event.title}” is back`);
    },
  );
  return (
    <>
      <Failure of={bringing.failure} />
      <Button
        busy={bringing.busy}
        {...(label !== undefined && { label })}
        onClick={() => {
          bringing.save(undefined);
        }}
      >
        Bring it back
      </Button>
    </>
  );
}
