import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Navigate, Outlet, useHref, useLocation } from "react-router";

import type { Schemas } from "../shared/api/client.ts";
import { Button, ButtonLink } from "../shared/button.tsx";
import { Loaded } from "../shared/loaded.tsx";
import { Page } from "../shared/page.tsx";
import { accountQuery, googleAddress, isSignedOut } from "../shared/account.ts";
import styles from "./account.module.css";

/** Tells the app's other tabs that this one has found a sign-in, which may be a new one. */
const CHANNEL = "signed-in";

/**
 * Around every page that needs a sign-in. Without one it leads to the sign-in page. If the sign-in
 * ends later, the page stays as it is, with what was typed in it, below a way to sign in again.
 */
export function SignedIn() {
  const account = useQuery(accountQuery);
  const here = useHref(useLocation());

  // Only an answer ends it: a try that gets none leaves it as it was.
  const [hasEnded, setHasEnded] = useState(false);
  const endedNow = account.isSuccess ? false : isSignedOut(account.error) || hasEnded;
  if (endedNow !== hasEnded) setHasEnded(endedNow);

  if (account.data !== undefined) {
    return <WhileOpen account={account.data} hasEnded={endedNow} />;
  }
  if (isSignedOut(account.error)) {
    return <Navigate to={{ pathname: "/sign-in", search: `?${then(here)}` }} replace />;
  }
  return (
    <main className={styles.alone}>
      <Loaded from={account}>{() => null}</Loaded>
    </main>
  );
}

function then(here: string): string {
  return new URLSearchParams({ then: here }).toString();
}

interface Props {
  account: Schemas["AccountOut"];
  hasEnded: boolean;
}

function WhileOpen({ account, hasEnded }: Props) {
  const [openedBy] = useState(account);
  const isSomeoneElse = account.id !== openedBy.id;
  const queries = useQueryClient();

  useEffect(() => {
    const channel = new BroadcastChannel(CHANNEL);
    channel.postMessage(null);
    channel.onmessage = () => void queries.refetchQueries(accountQuery);
    return () => {
      channel.close();
    };
  }, [queries]);

  const hadEnded = useRef(false);
  useEffect(() => {
    // Signed in again: load what couldn't be loaded meanwhile.
    if (hadEnded.current && !hasEnded && !isSomeoneElse) {
      void queries.refetchQueries({ predicate: ({ state }) => state.status === "error" });
    }
    hadEnded.current = hasEnded;
  }, [hasEnded, isSomeoneElse, queries]);

  return (
    <>
      <div role="alert" className={styles.notice}>
        {hasEnded ? (
          <>
            <p>You are no longer signed in. What you typed is still here, but isn't saved yet.</p>
            <ButtonLink href={googleAddress("/app/signed-in")} inNewTab>
              Sign in again in a new tab
            </ButtonLink>
          </>
        ) : (
          isSomeoneElse && (
            <>
              <p>
                You are now signed in as {account.email}, but this page was opened by{" "}
                {openedBy.email}. Copy anything you want to keep, then load the page again.
              </p>
              <Button
                onClick={() => {
                  window.location.reload();
                }}
              >
                Load again
              </Button>
            </>
          )
        )}
      </div>
      <Outlet />
    </>
  );
}

/** Where signing in again leads, in a tab of its own, so that the first one keeps what it has. */
export function SignedInAgainPage() {
  return (
    <main className={styles.alone}>
      <Page title="You are signed in">
        <p>Close this tab to go back to what you were doing.</p>
      </Page>
    </main>
  );
}
