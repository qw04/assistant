import { useEffect, useId, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router";

import { answer, api } from "../../../shared/api/client.ts";
import { ApiFailure } from "../../../shared/api/failure.ts";
import { Form } from "../../../shared/form.tsx";
import { useSay } from "../../../shared/messages.tsx";
import { useInstantOf } from "../../../shared/owner-time.tsx";
import { useSave } from "../../../shared/use-save.ts";
import look from "../look.module.css";
import { OneEntry } from "../one-entry.tsx";
import type { Entry } from "../queries.ts";
import { useIsOpen } from "../use-is-open.ts";
import { type ActionDetails, nameOfKind, useLoadAgain } from "./data.ts";
import { DetailFields } from "./detail-fields.tsx";
import { detailsIn, type Fields, NO_FIELDS, TITLE_LENGTH } from "./details.ts";
import styles from "./found.module.css";

export function MakePage() {
  return (
    <OneEntry title="Make a task or reminder">
      {(entry) =>
        entry.deleted_at === null ? (
          <Make entry={entry} />
        ) : (
          <p>This entry is deleted, so nothing more can be made from it.</p>
        )
      }
    </OneEntry>
  );
}

interface Typed {
  words: string;
  fields: Fields;
}

function Make({ entry }: { entry: Entry }) {
  // An entry of one line is mostly about one thing, so that is picked from the start.
  const [words, setWords] = useState(() => (entry.text.includes("\n") ? "" : entry.text));
  const [changes, setChanges] = useState<Partial<Fields>>({});
  const fields = { ...NO_FIELDS, title: asTitle(words), ...changes };
  const navigate = useNavigate();
  const { search } = useLocation();
  const isOpen = useIsOpen();
  const say = useSay();
  const loadAgain = useLoadAgain();
  const toEntry = { pathname: `/journal/${entry.id}`, search };
  const add = useAddAction(entry.id);
  const making = useSave(
    async (typed: Typed) => {
      try {
        return await add(typed);
      } catch (failure) {
        if (failure instanceof ApiFailure) loadAgain(); // part of it may have been saved
        throw failure;
      }
    },
    (made) => {
      say(`${nameOfKind(made)} added`);
      loadAgain();
      if (isOpen.current) void navigate(toEntry, { replace: true });
    },
  );
  return (
    <div className={styles.place}>
      <PickWords text={entry.text} picked={words} onPick={setWords} />
      {words !== "" && (
        <Form
          action={`Add ${fields.kind}`}
          saving={making}
          onSubmit={() => {
            making.save({ words, fields });
          }}
        >
          <DetailFields
            value={fields}
            onChange={(changed) => {
              setChanges((earlier) => ({ ...earlier, ...changed }));
            }}
          />
        </Form>
      )}
      <Link to={toEntry} replace className={look.back}>
        Back to the entry
      </Link>
    </div>
  );
}

/**
 * Gives a function that adds an action and confirms it at once, since the owner filled it in. It is
 * safe to try again after any failure, even with other words or details: that makes no second one.
 */
function useAddAction(entryId: string) {
  const instantOf = useInstantOf();
  // The earlier try, which may have been saved. The API takes a repeat only if it is the same.
  const earlier = useRef<{ id: string; words: string; details: ActionDetails }>(null);
  return async ({ words, fields }: Typed): Promise<ActionDetails> => {
    const details = await detailsIn(fields, instantOf);
    if (earlier.current && earlier.current.words !== words) {
      if (await takeBack(earlier.current.id)) earlier.current = null;
    }
    const { id, details: added } = (earlier.current ??= {
      id: crypto.randomUUID(),
      words,
      details,
    });
    const forgetIfRefused = (...statuses: number[]) => {
      return (failure: unknown) => {
        if (failure instanceof ApiFailure && statuses.includes(failure.status)) {
          earlier.current = null;
        }
        throw failure;
      };
    };
    // Refused, nothing was saved, or it was as it was before and can't be changed this way.
    await answer(
      api.POST("/entries/{entry_id}/actions", {
        params: { path: { entry_id: entryId } },
        body: { id, sentence: words, details: added },
      }),
    ).catch(forgetIfRefused(409, 422));
    await answer(
      api.POST("/actions/{action_id}/confirm", {
        params: { path: { action_id: id } },
        body: { details },
      }),
    ).catch(forgetIfRefused(409));
    return details;
  };
}

/** Dismisses an action that may have been added. False if it was confirmed, so it stays. */
async function takeBack(id: string): Promise<boolean> {
  try {
    await answer(api.POST("/actions/{action_id}/dismiss", { params: { path: { action_id: id } } }));
  } catch (failure) {
    if (failure instanceof ApiFailure && failure.status === 409) return false;
    if (!(failure instanceof ApiFailure && failure.status === 404)) throw failure;
  }
  return true;
}

/** The text of an entry, in which words can be selected with a mouse, a finger or the keyboard. */
function PickWords({
  text,
  picked,
  onPick,
}: {
  text: string;
  picked: string;
  onPick: (words: string) => void;
}) {
  const id = useId();
  const field = useRef<HTMLTextAreaElement>(null);

  // The field isn't `readOnly`, because then many browsers keep the arrow keys from moving in it.
  // Instead it refuses every change. React's `onBeforeInput` misses some, such as deleting.
  useEffect(() => {
    const element = field.current;
    const refuse = (event: Event) => {
      event.preventDefault();
    };
    element?.addEventListener("beforeinput", refuse);
    return () => {
      element?.removeEventListener("beforeinput", refuse);
    };
  }, []);

  // React's own `onSelect` misses changes that no key or mouse button ends, such as those made with
  // the handles on a phone.
  useEffect(() => {
    const noteSelection = () => {
      if (field.current === null || document.activeElement !== field.current) return;
      const { value, selectionStart, selectionEnd } = field.current;
      const selected = value.slice(selectionStart, selectionEnd).trim();
      if (selected !== "") onPick(selected); // a click selects nothing, and undoes no pick
    };
    document.addEventListener("selectionchange", noteSelection);
    return () => {
      document.removeEventListener("selectionchange", noteSelection);
    };
  }, [onPick]);

  return (
    <>
      <div className={styles.words}>
        <label htmlFor={id}>Pick the words it comes from</label>
        <textarea
          ref={field}
          id={id}
          aria-describedby={`${id}-hint`}
          aria-readonly
          inputMode="none" // so that a phone shows no keyboard
          spellCheck={false}
          value={text}
          onChange={() => undefined} // what gets past `beforeinput`, such as handwriting, isn't kept
        />
        <p id={`${id}-hint`} className={styles.hint}>
          Select them as you would to copy them.
        </p>
      </div>
      <p role="status">{picked === "" ? "Nothing is picked yet." : `Picked: “${picked}”`}</p>
    </>
  );
}

/** On one line, without the end of a sentence, and no longer than a title can be. */
function asTitle(words: string): string {
  return words
    .replaceAll(/\s+/g, " ")
    .replace(/[.,;:]$/, "")
    .slice(0, TITLE_LENGTH)
    .trim();
}
