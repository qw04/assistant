import { answer, api } from "../../shared/api/client.ts";
import { ApiFailure } from "../../shared/api/failure.ts";
import { Page } from "../../shared/page.tsx";
import { BackLink } from "./back-link.tsx";
import { draftOf, forgetDraft, keepDraft } from "./drafts.ts";
import { Editor } from "./editor.tsx";

const DRAFT = "new entry";
/**
 * Kept beside the draft, instead of the id that `useSave` gives, so that trying again makes no
 * second entry even after the page was loaded again.
 */
const DRAFT_ID = "id of new entry";

export function WritePage() {
  return (
    <Page title="Write an entry">
      <BackLink />
      <Editor draft={DRAFT} saved="" send={add} onDone={forgetId} next="/journal" />
    </Page>
  );
}

function forgetId(): void {
  forgetDraft(DRAFT_ID);
}

async function add(text: string): Promise<void> {
  const id = draftOf(DRAFT_ID) ?? crypto.randomUUID();
  keepDraft(DRAFT_ID, id);
  try {
    const entry = await answer(api.POST("/entries", { body: { id, text } }));
    if (entry.deleted_at === null && entry.text_version === 1) return;
  } catch (failure) {
    // The text has changed since an earlier try that was saved. The owner is told, and decides.
    if (failure instanceof ApiFailure && failure.isSavedAlready) forgetId();
    throw failure;
  }
  // An earlier try was saved, and the owner has found that entry and changed or deleted it since.
  // This text isn't in it any more, so it goes in an entry of its own.
  forgetId();
  await add(text);
}
