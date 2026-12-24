import { type ReactNode, type Ref } from "react";

import styles from "./pills.module.css";

interface PillsProps {
  children: ReactNode;
  className?: string | undefined;
  ref?: Ref<HTMLFieldSetElement>;
}

/** Choices beside each other, all in view. Name them with a `label`, or by what is `labelledBy`. */
export function Pills({
  children,
  className = "",
  label,
  labelledBy,
  ref,
}: PillsProps & { label?: string; labelledBy?: string }) {
  return (
    <fieldset
      ref={ref}
      aria-label={label}
      aria-labelledby={labelledBy}
      className={`${styles.pills ?? ""} ${className}`}
    >
      {children}
    </fieldset>
  );
}

interface PillProps {
  /** One of several can be chosen from radios, any number from checkboxes. */
  type: "radio" | "checkbox";
  name: string;
  checked: boolean;
  onChange: () => void;
  children: ReactNode;
}

export function Pill({ children, ...input }: PillProps) {
  return (
    <label className={styles.pill}>
      <input {...input} />
      {children}
    </label>
  );
}
