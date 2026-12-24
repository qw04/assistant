import type { ReactNode } from "react";

import { Button } from "./button.tsx";
import { Failure } from "./failure.tsx";
import styles from "./form.module.css";
import type { Saving } from "./use-save.ts";

interface Props {
  children: ReactNode;
  /** What the button says, such as "Add reminder". */
  action: string;
  /** From `useSave`. A failure shows above the button, and the fields keep what was typed. */
  saving: Pick<Saving<never>, "busy" | "failure">;
  onSubmit: () => void;
}

export function Form({ children, action, saving, onSubmit }: Props) {
  return (
    <form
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
