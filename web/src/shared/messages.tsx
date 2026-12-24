import { createContext, type ReactNode, use, useCallback, useEffect, useState } from "react";

import { Button } from "./button.tsx";
import styles from "./messages.module.css";

const SHOWN_FOR_MS = 8000;

const Say = createContext<(text: string) => void>(() => {
  throw new Error("useSay needs a MessagesProvider around it");
});

/**
 * Gives a function that shows a short message for a while, such as "Reminder added".
 * Something that failed doesn't belong here: `Failure` shows it where it happened, and it stays.
 */
export function useSay(): (text: string) => void {
  return use(Say);
}

export function MessagesProvider({ children }: { children: ReactNode }) {
  const [message, setMessage] = useState<{ text: string }>();
  const say = useCallback((text: string) => {
    setMessage({ text });
  }, []);

  useEffect(() => {
    if (message === undefined) return;
    const timer = setTimeout(() => {
      setMessage(undefined);
    }, SHOWN_FOR_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [message]);

  return (
    <Say value={say}>
      {children}
      <div role="status" aria-label="Messages" className={styles.place}>
        {message && (
          <div className={styles.message}>
            <p>{message.text}</p>
            <Button
              onClick={() => {
                setMessage(undefined);
              }}
            >
              Close
            </Button>
          </div>
        )}
      </div>
    </Say>
  );
}
