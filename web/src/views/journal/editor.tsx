import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { type To, useNavigate } from "react-router";

import { AskFirst } from "../../shared/ask-first.tsx";
import { Button } from "../../shared/button.tsx";
import { LongTextField } from "../../shared/fields.tsx";
import { Form } from "../../shared/form.tsx";
import { useSay } from "../../shared/messages.tsx";
import { useSave } from "../../shared/use-save.ts";
import { draftOf, forgetDraft, keepDraft, useDraft } from "./drafts.ts";
import styles from "./editor.module.css";
import { entriesKey } from "./queries.ts";

interface Props {
  /** The name of the draft that keeps what is typed until it is saved. */
  draft: string;
  /** The text as it is saved now. */
  saved: string;
  send: (text: string) => Promise<unknown>;
  /** Called once the text is saved or discarded. */
  onDone?: () => void;
  /** Where to go then. */
  next: To;
}

/** Takes the text of an entry. What is typed is kept until it is saved, whatever happens. */
export function Editor({ draft, saved, send, onDone, next }: Props) {
  const typed = useDraft(draft);
  const text = typed ?? saved;
  const isOpen = useIsOpen();
  const navigate = useNavigate();
  const queries = useQueryClient();
  const say = useSay();
  const saving = useSave(
    async (sent: string) => {
      await send(sent);
      return sent;
    },
    (sent) => {
      // Someone who left while it was saving may have come back and typed something else.
      if (draftOf(draft) === sent) forgetDraft(draft);
      onDone?.();
      say("Entry saved");
      void queries.invalidateQueries({ queryKey: entriesKey });
      if (isOpen.current) void navigate(next, { replace: true });
    },
  );
  const leave = () => {
    forgetDraft(draft);
    onDone?.();
    void navigate(next, { replace: true });
  };
  return (
    <div className={styles.editor}>
      <Form
        action="Save entry"
        saving={saving}
        onSubmit={() => {
          saving.save(text);
        }}
      >
        <LongTextField
          label="Text"
          value={text}
          onChange={(changed) => {
            if (changed === saved) forgetDraft(draft);
            else keepDraft(draft, changed);
          }}
          readOnly={saving.busy}
          required
        />
      </Form>
      {typed === null ? (
        <Button busy={saving.busy} onClick={leave}>
          Cancel
        </Button>
      ) : (
        <AskFirst
          action="Discard"
          question="Discard what you typed?"
          keep="Keep writing"
          saving={{ busy: saving.busy, failure: null }}
          onConfirm={leave}
        >
          It isn’t saved, and can’t be brought back.
        </AskFirst>
      )}
    </div>
  );
}

/** Whether the owner is still on the page, or has gone elsewhere while something was saving. */
function useIsOpen() {
  const isOpen = useRef(false);
  useEffect(() => {
    isOpen.current = true;
    return () => {
      isOpen.current = false;
    };
  }, []);
  return isOpen;
}
