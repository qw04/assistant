import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { type To, useNavigate } from "react-router";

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
  /** Called once all that was typed is saved. */
  onSaved?: () => void;
  /** Where to go then. */
  next: To;
}

/** Takes the text of an entry. What is typed is kept until it is saved, whatever happens. */
export function Editor({ draft, saved, send, onSaved, next }: Props) {
  const text = useDraft(draft) ?? saved;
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
      void queries.invalidateQueries({ queryKey: entriesKey });
      if ((draftOf(draft) ?? saved) !== sent) {
        say("Saved, but not what you typed since. Save again to add that.");
        return;
      }
      forgetDraft(draft);
      onSaved?.();
      say("Entry saved");
      if (isOpen.current) void navigate(next, { replace: true });
    },
  );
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
          onChange={(typed) => {
            if (typed === saved) forgetDraft(draft);
            else keepDraft(draft, typed);
          }}
          required
        />
      </Form>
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
