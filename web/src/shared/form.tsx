import { type ReactNode, useEffect, useRef } from "react";

import { Button } from "./button.tsx";
import { Failure } from "./failure.tsx";
import styles from "./form.module.css";
import type { Saving } from "./use-save.ts";

interface Props {
  children: ReactNode;
  /** What the button says, such as "Add reminder". */
  action: string;
  /**
   * From `useSave`. A failure shows above the button, and the fields keep what was typed.
   * One that `reasonsByField` puts next to a field gives that field the focus instead.
   */
  saving: Pick<Saving<never>, "busy" | "failure">;
  onSubmit: () => void;
}

export function Form({ children, action, saving, onSubmit }: Props) {
  const form = useRef<HTMLFormElement>(null);

  // On a phone the refused field can be far above the button that was pressed.
  useEffect(() => {
    if (!saving.busy) form.current?.querySelector<HTMLElement>("[aria-invalid=true]")?.focus();
  }, [saving.busy]);

  return (
    <form
      ref={form}
      className={styles.form}
      onSubmit={(event) => {
        event.preventDefault();
        onSubmit();
      }}
    >
      {children}
      <Failure of={saving.failure} />
      <div>
        <Button look="main" busy={saving.busy}>
          {action}
        </Button>
      </div>
    </form>
  );
}
