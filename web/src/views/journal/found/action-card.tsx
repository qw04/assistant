import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { AskFirst } from "../../../shared/ask-first.tsx";
import { Button } from "../../../shared/button.tsx";
import { Failure } from "../../../shared/failure.tsx";
import { Form } from "../../../shared/form.tsx";
import { Loaded } from "../../../shared/loaded.tsx";
import { settingsQuery, useInstantOf, When } from "../../../shared/owner-time.tsx";
import type { Saving } from "../../../shared/use-save.ts";
import look from "../look.module.css";
import { Card, type CardProps } from "./card.tsx";
import { type Action, type ActionDetails, type Answer, useAnswerAction } from "./data.ts";
import { DetailFields } from "./detail-fields.tsx";
import { detailsIn, fieldsOf } from "./details.ts";
import styles from "./found.module.css";

export function ActionCard({ action, ...props }: CardProps & { action: Action }) {
  const { details, sentence, status, entry_id } = action;
  return (
    <Card
      {...props}
      title={details.title}
      entryId={entry_id}
      state={status}
      about={
        <>
          <Facts details={details} />
          <blockquote className={styles.quote}>{sentence}</blockquote>
          {details.kind === "reminder" && details.notes && (
            <p className={look.text}>{details.notes}</p>
          )}
        </>
      }
    >
      <ActionAnswers action={action} />
    </Card>
  );
}

const IMPORTANCE = { low: "Low", normal: "Normal", high: "High" };

/** Such as "Task · 15 min · Due Fri 9 Jul 2027, 18:00". */
function Facts({ details }: { details: ActionDetails }) {
  if (details.kind === "reminder") {
    return (
      <p className={look.quiet}>
        Reminder · Due <When at={details.due_at} />
      </p>
    );
  }
  const { duration_minutes: minutes, deadline, importance, activity } = details;
  return (
    <p className={look.quiet}>
      Task
      {minutes && ` · ${minutes.toString()} min`}
      {deadline && (
        <>
          {" · Due "}
          <When at={deadline} />
        </>
      )}
      {importance && ` · ${IMPORTANCE[importance]} importance`}
      {activity && ` · ${activity}`}
    </p>
  );
}

function ActionAnswers({ action }: { action: Action }) {
  const { status, details, made_id, added_without_asking } = action;
  const answering = useAnswerAction(action);
  const kind = details.kind;
  switch (status) {
    case "waiting":
      return <Waiting action={action} answering={answering} />;
    case "confirming":
      return (
        <CutShort
          what={`Adding this ${kind} was cut short.`}
          action="Finish adding"
          saving={answering}
          onFinish={() => {
            answering.save({ step: "confirm" });
          }}
        />
      );
    case "undoing":
      return (
        <CutShort
          what="Undoing this was cut short."
          action="Finish undoing"
          saving={answering}
          onFinish={() => {
            answering.save({ step: "undo" });
          }}
        />
      );
    case "dismissed":
    case "replaced":
      return null; // neither is listed
    case "confirmed":
      return (
        <>
          {added_without_asking && <p>Added without asking you.</p>}
          <div className={styles.buttons}>
            {made_id !== null && (
              <Link to={`/${kind}s/${made_id}`} className={look.back}>
                {`Open the ${kind}`}
              </Link>
            )}
            <AskFirst
              action="Undo"
              question={`Undo “${details.title}”?`}
              keep="Keep it"
              saving={answering}
              onConfirm={() => {
                answering.save({ step: "undo" });
              }}
            >
              {details.kind === "task"
                ? "The task is deleted, with whatever you changed in it, and can’t be brought back."
                : "The reminder is cancelled, unless you completed it already."}
            </AskFirst>
          </div>
        </>
      );
  }
}

function Waiting({ action, answering }: { action: Action; answering: Saving<Answer> }) {
  const { details } = action;
  const [changes, setChanges] = useState(false);
  const settings = useQuery(settingsQuery);
  const kind = details.kind;
  return (
    <>
      <div className={styles.buttons}>
        {!changes && (
          <Button
            look="main"
            busy={answering.busy}
            onClick={() => {
              answering.save({ step: "confirm", details: () => details });
            }}
          >
            {`Add ${kind}`}
          </Button>
        )}
        {/* It stays where it is, and so does the focus. */}
        <Button
          key="change"
          busy={answering.busy}
          onClick={() => {
            setChanges(!changes);
          }}
        >
          {changes ? "Leave it as it was" : "Change"}
        </Button>
        {!changes && (
          <Button
            busy={answering.busy}
            onClick={() => {
              answering.save({ step: "dismiss" });
            }}
          >
            Dismiss
          </Button>
        )}
      </div>
      {changes ? (
        <Loaded from={settings}>
          {({ timezone }) => (
            <ChangeForm details={details} timezone={timezone} answering={answering} />
          )}
        </Loaded>
      ) : (
        <Failure of={answering.failure} />
      )}
    </>
  );
}

function ChangeForm({
  details,
  timezone,
  answering,
}: {
  details: ActionDetails;
  timezone: string;
  answering: Saving<Answer>;
}) {
  const [before] = useState(() => fieldsOf(details, timezone));
  const [fields, setFields] = useState(before);
  const instantOf = useInstantOf();
  // The fields hold no seconds, so a time that wasn't changed is sent as it was.
  const original = details.kind === "reminder" ? details.due_at : details.deadline;
  const instant = async (clock: string) =>
    original && [before.due, before.deadline].includes(clock) ? original : instantOf(clock);
  return (
    <Form
      action={`Add ${fields.kind}`}
      saving={answering}
      onSubmit={() => {
        answering.save({ step: "confirm", details: () => detailsIn(fields, instant) });
      }}
    >
      <DetailFields
        value={fields}
        onChange={(changed) => {
          setFields({ ...fields, ...changed });
        }}
      />
    </Form>
  );
}

function CutShort({
  what,
  action,
  saving,
  onFinish,
}: {
  what: string;
  action: string;
  saving: Saving<never>;
  onFinish: () => void;
}) {
  return (
    <>
      <p>{what}</p>
      <div>
        <Button look="main" busy={saving.busy} onClick={onFinish}>
          {action}
        </Button>
      </div>
      <Failure of={saving.failure} />
    </>
  );
}
