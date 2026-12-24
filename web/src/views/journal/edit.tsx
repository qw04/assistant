import { useQueryClient } from "@tanstack/react-query";
import { useLocation, useNavigate } from "react-router";

import { Button } from "../../shared/button.tsx";
import { draftOfChange, forgetDraft, useDraft } from "./drafts.ts";
import { Editor } from "./editor.tsx";
import { OneEntry } from "./one-entry.tsx";
import { type Entry, entryQuery, saveText } from "./queries.ts";

export function EditPage() {
  return (
    <OneEntry title="Edit entry">
      {(entry) => (entry.deleted_at === null ? <Edit entry={entry} /> : <p>It is deleted.</p>)}
    </OneEntry>
  );
}

function Edit({ entry: { id, text } }: { entry: Entry }) {
  const queries = useQueryClient();
  const navigate = useNavigate();
  const { search } = useLocation();
  const draft = draftOfChange(id);
  const isChanged = useDraft(draft) !== null;
  const entryPage = { pathname: `/journal/${id}`, search };
  return (
    <>
      <Editor
        draft={draft}
        saved={text}
        send={async (changed) => {
          queries.setQueryData(entryQuery(id).queryKey, await saveText(id, changed));
        }}
        next={entryPage}
      />
      <div>
        <Button
          onClick={() => {
            forgetDraft(draft);
            void navigate(entryPage, { replace: true });
          }}
        >
          {isChanged ? "Discard changes" : "Cancel"}
        </Button>
      </div>
    </>
  );
}
