import { useEffect, useId, useRef } from "react";

import styles from "../../../shared/fields.module.css";

interface Props {
  label: string;
  hint?: string;
  value: File | undefined;
  onChange: (file: File | undefined) => void;
}

/** Takes a calendar file. Set back to undefined, it lets go of the one that was chosen. */
export function CalendarFileField({ label, hint, value, onChange }: Props) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (value === undefined && input.current) input.current.value = "";
  }, [value]);
  return (
    <div className={styles.field}>
      <label htmlFor={id}>{label}</label>
      <input
        ref={input}
        id={id}
        type="file"
        accept=".ics,text/calendar"
        required
        aria-describedby={hint === undefined ? undefined : `${id}-hint`}
        onChange={(event) => {
          onChange(event.target.files?.[0]);
        }}
      />
      {hint !== undefined && (
        <p id={`${id}-hint`} className={styles.hint}>
          {hint}
        </p>
      )}
    </div>
  );
}
