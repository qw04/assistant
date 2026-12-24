import { type ReactNode, useId } from "react";

import styles from "./fields.module.css";

interface Common<Value> {
  label: string;
  value: Value;
  onChange: (value: Value) => void;
  hint?: string;
}

interface TextProps extends Common<string> {
  required?: boolean;
  maxLength?: number;
}

export function TextField({
  type = "text",
  ...props
}: TextProps & { type?: "text" | "number" | "url" | "date" | "time" }) {
  return (
    <Field {...props}>{(control) => <input type={type} autoComplete="off" {...control} />}</Field>
  );
}

export function LongTextField({
  readOnly = false,
  ...props
}: TextProps & {
  /** It keeps the focus and its text, but takes no more, such as while that is saving. */
  readOnly?: boolean;
}) {
  return (
    <Field {...props}>{(control) => <textarea rows={5} readOnly={readOnly} {...control} />}</Field>
  );
}

/** A date and time on the owner's clock. `useInstantOf` turns its value into an instant. */
export function DateTimeField(props: Omit<TextProps, "maxLength">) {
  return <Field {...props}>{(control) => <input type="datetime-local" {...control} />}</Field>;
}

export function ChoiceField<Value extends string>({
  choices,
  onChange,
  ...props
}: Common<Value> & { choices: { value: Value; name: string }[] }) {
  return (
    <Field
      {...props}
      onChange={(text) => {
        const chosen = choices.find(({ value }) => value === text);
        if (chosen) onChange(chosen.value);
      }}
    >
      {(control) => (
        <select {...control}>
          {choices.map(({ value, name }) => (
            <option key={value} value={value}>
              {name}
            </option>
          ))}
        </select>
      )}
    </Field>
  );
}

export function Checkbox({ label, value, onChange, hint }: Common<boolean>) {
  const id = useId();
  return (
    <div className={styles.field}>
      <label className={styles.check}>
        <input
          type="checkbox"
          checked={value}
          aria-describedby={hint === undefined ? undefined : id}
          onChange={(event) => {
            onChange(event.target.checked);
          }}
        />
        {label}
      </label>
      <Hint id={id}>{hint}</Hint>
    </div>
  );
}

interface Control {
  id: string;
  value: string;
  required: boolean;
  maxLength?: number;
  "aria-describedby": string | undefined;
  onChange: (event: { target: { value: string } }) => void;
}

function Field({
  label,
  hint,
  value,
  onChange,
  required = false,
  maxLength,
  children,
}: TextProps & { children: (control: Control) => ReactNode }) {
  const id = useId();
  const hintId = `${id}-hint`;
  return (
    <div className={styles.field}>
      <label htmlFor={id}>{label}</label>
      {children({
        id,
        value,
        required,
        ...(maxLength === undefined ? {} : { maxLength }),
        "aria-describedby": hint === undefined ? undefined : hintId,
        onChange: (event) => {
          onChange(event.target.value);
        },
      })}
      <Hint id={hintId}>{hint}</Hint>
    </div>
  );
}

function Hint({ id, children }: { id: string; children: string | undefined }) {
  if (children === undefined) return null;
  return (
    <p id={id} className={styles.hint}>
      {children}
    </p>
  );
}
