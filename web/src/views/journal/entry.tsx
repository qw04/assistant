import { useQueryClient } from "@tanstack/react-query";
import { Link, useLocation, useNavigate } from "react-router";

import { answer, api } from "../../shared/api/client.ts";
import { AskFirst } from "../../shared/ask-first.tsx";
import { useSay } from "../../shared/messages.tsx";
import { When } from "../../shared/owner-time.tsx";
import { useSave } from "../../shared/use-save.ts";
import { draftOfChange, forgetDraft } from "./drafts.ts";
import styles from "./entry.module.css";
import { Filing } from "./filing.tsx";
import { FoundInEntry } from "./found/in-entry.tsx";
import look from "./look.module.css";
import { OneEntry } from "./one-entry.tsx";
import { Photos } from "./photos.tsx";
import { Priority } from "./priority.tsx";
import { entriesKey, type Entry } from "./queries.ts";

export function EntryPage() {
  return (
    <OneEntry title="Entry">
      {(entry) => (
        <article className={styles.entry}>
          <p className={look.quiet}>
            <When at={entry.created_at} />
            {entry.kind === "quick" && " · Quick task"}
          </p>
          <p className={look.text}>{entry.text}</p>
          {entry.deleted_at === null && (
            <>
              <Photos entry={entry} />
              <Filing entry={entry} />
              <Priority entry={entry} />
            </>
          )}
          <Buttons entry={entry} />
          {entry.deleted_at === null && <FoundInEntry entryId={entry.id} />}
        </article>
      )}
    </OneEntry>
  );
}

function Buttons({ entry: { id, deleted_at } }: { entry: Entry }) {
  const { search } = useLocation();
  if (deleted_at !== null) return <p>You deleted this entry. Its tasks stay.</p>;
  return (
    <div className={styles.buttons}>
      <Link to={{ pathname: `/journal/${id}/edit`, search }} replace className={look.linkButton}>
        Edit
      </Link>
      <Delete id={id} />
    </div>
  );
}

function Delete({ id }: { id: string }) {
  const { search } = useLocation();
  const navigate = useNavigate();
  const queries = useQueryClient();
  const say = useSay();
  const deleting = useSave(
    () => answer(api.DELETE("/entries/{entry_id}", { params: { path: { entry_id: id } } })),
    () => {
      forgetDraft(draftOfChange(id));
      say("Entry deleted");
      void navigate({ pathname: "/journal", search }, { replace: true });
      void queries.invalidateQueries({ queryKey: entriesKey });
    },
  );
  return (
    <AskFirst
      action="Delete"
      question="Delete this entry?"
      keep="Keep it"
      saving={deleting}
      onConfirm={() => {
        deleting.save(undefined);
      }}
    >
      It goes from your journal. Its tasks and reminders stay.
    </AskFirst>
  );
}
