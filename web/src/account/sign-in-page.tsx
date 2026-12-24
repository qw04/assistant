import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { useSearchParams } from "react-router";

import { ButtonLink } from "../shared/button.tsx";
import { Page } from "../shared/page.tsx";
import styles from "./account.module.css";
import { googleAddress } from "../shared/account.ts";

/** What the gateway calls each problem (services/gateway/src/gateway/accounts.py). */
const PROBLEMS = new Map([
  [
    "not-let-in",
    "You haven't been let in to this assistant. Ask whoever runs it to let in the address of your Google account, or sign in with another one.",
  ],
  ["cancelled", "You cancelled signing in."],
  ["over", "That took too long, or was started in another browser. Sign in again."],
  ["bad-answer", "Google's answer couldn't be trusted, so you weren't signed in. Try again."],
  ["no-answer", "Google didn't answer. Try again in a moment."],
  ["too-often", "There were too many tries to sign in. Wait 15 minutes, then try again."],
  ["not-set-up", "Signing in with Google isn't set up yet. The README says how."],
]);

export function SignInPage() {
  const [asked] = useSearchParams();
  const problem = asked.get("problem");

  // Nothing the last person loaded stays behind for whoever goes back from here.
  const queries = useQueryClient();
  useEffect(() => {
    queries.clear();
  }, [queries]);

  return (
    <main className={styles.alone}>
      <Page title="Sign in">
        {problem !== null && (
          <p role="alert" className={styles.problem}>
            {PROBLEMS.get(problem) ?? "Signing in didn't work. Try again."}
          </p>
        )}
        <p>This is a personal assistant, for people who have been let in.</p>
        <ButtonLink look="main" href={googleAddress(asked.get("then") ?? "")}>
          Sign in with Google
        </ButtonLink>
      </Page>
    </main>
  );
}
