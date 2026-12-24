import { Link } from "react-router";

import { answer, api } from "../../shared/api/client.ts";
import { ApiFailure } from "../../shared/api/failure.ts";
import { Page } from "../../shared/page.tsx";
import { draftOf, forgetDraft, keepDraft } from "./drafts.ts";
import { Editor } from "./editor.tsx";
import look from "./look.module.css";
import { saveText } from "./queries.ts";

const DRAFT = "new entry";
/** Kept beside the draft, so that trying again makes no second entry, even in a page loaded anew. */
const DRAFT_ID = "id of new entry";

export function WritePage() {
  return (
    <Page title="Write an entry">
      <Link to="/journal" className={look.back}>
        Back to the journal
      </Link>
      <Editor
        draft={DRAFT}
        saved=""
        send={add}
        onSaved={() => {
          forgetDraft(DRAFT_ID);
        }}
        next="/journal"
      />
    </Page>
  );
}

async function add(text: string): Promise<void> {
  const tried = draftOf(DRAFT_ID);
  const earlier = tried === null ? "never saved" : await changeEarlier(tried, text);
  if (earlier === "changed") return;
  const id = tried !== null && earlier === "never saved" ? tried : crypto.randomUUID();
  keepDraft(DRAFT_ID, id);
  await answer(api.POST("/entries", { body: { id, text } }));
}

/**
 * An earlier try may have been saved though its answer was lost. Then this gives that entry the
 * text as it is now, unless the owner has found and deleted it since.
 */
async function changeEarlier(id: string, text: string) {
  try {
    await saveText(id, text);
    return "changed";
  } catch (failure) {
    if (failure instanceof ApiFailure && failure.status === 404) return "never saved";
    if (failure instanceof ApiFailure && failure.status === 409) return "deleted";
    throw failure;
  }
}
