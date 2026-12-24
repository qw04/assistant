import { useQueryClient } from "@tanstack/react-query";
import { useLocation } from "react-router";

import { draftOfChange, useDraft } from "./drafts.ts";
import { Editor } from "./editor.tsx";
import look from "./look.module.css";
import { OneEntry } from "./one-entry.tsx";
import { type Entry, entryQuery, saveText } from "./queries.ts";

export function EditPage() {
  return (
    <OneEntry title="Edit entry">
      {(entry) =>
        entry.deleted_at === null ? <Edit entry={entry} /> : <TooLate entryId={entry.id} />
      }
    </OneEntry>
  );
}

function Edit({ entry: { id, text } }: { entry: Entry }) {
  const queries = useQueryClient();
  const { search } = useLocation();
  return (
    <Editor
      draft={draftOfChange(id)}
      saved={text}
      send={async (changed) => {
        queries.setQueryData(entryQuery(id).queryKey, await saveText(id, changed));
      }}
      next={{ pathname: `/journal/${id}`, search }}
    />
  );
}

/** The entry was deleted, perhaps on another device while it was being edited on this one. */
function TooLate({ entryId }: { entryId: string }) {
  const typed = useDraft(draftOfChange(entryId));
  return (
    <>
      <p>This entry is deleted, so it can’t be changed.</p>
      {typed !== null && (
        <>
          <h2>What you typed</h2>
          <p className={look.text}>{typed}</p>
        </>
      )}
    </>
  );
}
