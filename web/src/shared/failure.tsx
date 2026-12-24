import { inPlainWords } from "./api/failure.ts";
import { Button } from "./button.tsx";
import styles from "./failure.module.css";

interface Props {
  /** What was thrown, or null when nothing failed. */
  of: unknown;
  onTryAgain?: () => void;
}

/** The one way to show that something failed. It stays until the thing works. */
export function Failure({ of: error, onTryAgain }: Props) {
  return (
    <div role="alert" className={styles.place}>
      {error !== null && (
        <div className={styles.failure}>
          <p>{inPlainWords(error)}</p>
          {onTryAgain && <Button onClick={onTryAgain}>Try again</Button>}
        </div>
      )}
    </div>
  );
}
