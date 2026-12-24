import { type ReactNode, useId, useRef } from "react";

import styles from "./ask-first.module.css";
import { Button } from "./button.tsx";
import { Failure } from "./failure.tsx";
import type { Saving } from "./use-save.ts";

interface Props {
  /** What the button says that opens the question, and the one that answers it, such as "Delete". */
  action: string;
  /** Such as "Delete “Write essay”?". */
  question: string;
  /** What will happen, in a sentence or two. */
  children: ReactNode;
  /** The answer that changes nothing, such as "Keep it". */
  keep: string;
  /** From `useSave`. A failure shows inside the question, which stays open. */
  saving: Pick<Saving<never>, "busy" | "failure">;
  onConfirm: () => void;
}

/** A button for something that can't be undone: it asks first. */
export function AskFirst({ action, question, children, keep, saving, onConfirm }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const id = useId();
  return (
    <>
      <Button look="danger" onClick={() => dialog.current?.showModal()}>
        {action}
      </Button>
      <dialog
        ref={dialog}
        className={styles.dialog}
        aria-labelledby={`${id}-question`}
        aria-describedby={`${id}-details`}
      >
        <div className={styles.content}>
          <h2 id={`${id}-question`}>{question}</h2>
          <p id={`${id}-details`}>{children}</p>
          <Failure of={saving.failure} />
          {/* The browser puts the focus on the first button, so that is the safe one. */}
          <div className={styles.answers}>
            <Button onClick={() => dialog.current?.close()}>{keep}</Button>
            <Button look="danger" busy={saving.busy} onClick={onConfirm}>
              {action}
            </Button>
          </div>
        </div>
      </dialog>
    </>
  );
}
