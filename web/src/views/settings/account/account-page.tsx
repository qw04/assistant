import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef } from "react";
import { useNavigate } from "react-router";

import { accountQuery } from "../../../shared/account.ts";
import { answer, api, type Schemas } from "../../../shared/api/client.ts";
import { Button } from "../../../shared/button.tsx";
import { Failure } from "../../../shared/failure.tsx";
import { Loaded } from "../../../shared/loaded.tsx";
import { useSay } from "../../../shared/messages.tsx";
import { When } from "../../../shared/owner-time.tsx";
import { Page } from "../../../shared/page.tsx";
import { useSave } from "../../../shared/use-save.ts";
import styles from "./account-page.module.css";
import { browserName } from "./browser-name.ts";

const signInsQuery = queryOptions({
  queryKey: ["sign-ins"],
  queryFn: () => answer(api.GET("/sign-ins")),
});

export function AccountPage() {
  const account = useQuery(accountQuery);
  return (
    <Page title="Your account">
      <Loaded from={account}>
        {({ name, email }) => (
          <p>
            Signed in with Google as {name === null ? "" : `${name}, `}
            {email}
          </p>
        )}
      </Loaded>
      <SignOut />
      <SignIns />
    </Page>
  );
}

function SignOut() {
  const navigate = useNavigate();
  const signingOut = useSave(
    () => answer(api.POST("/auth/sign-out")),
    () => {
      sessionStorage.clear(); // drafts, which the next person in this tab must not see
      void navigate("/sign-in");
    },
  );
  return (
    <>
      <Button
        busy={signingOut.busy}
        onClick={() => {
          signingOut.save(undefined);
        }}
      >
        Sign out
      </Button>
      <Failure of={signingOut.failure} />
    </>
  );
}

function SignIns() {
  const signIns = useQuery(signInsQuery);
  const heading = useRef<HTMLHeadingElement>(null);
  const queries = useQueryClient();
  const say = useSay();
  const ended = async (what: string) => {
    await queries.invalidateQueries(signInsQuery);
    heading.current?.focus(); // the button went away, and would take the focus with it
    say(what);
  };
  return (
    <>
      <h2 ref={heading} tabIndex={-1} className={styles.heading}>
        Where you are signed in
      </h2>
      <p>If you don't know one of these or have lost the device, sign it out.</p>
      <Loaded from={signIns}>
        {(all) => (
          <div className={styles.signIns}>
            <ul className={styles.list} aria-label="Where you are signed in">
              {all.map((signIn) => (
                <SignIn key={signIn.id} signIn={signIn} onEnded={ended} />
              ))}
            </ul>
            {all.some(({ current }) => !current) && <EndOthers onEnded={ended} />}
          </div>
        )}
      </Loaded>
    </>
  );
}

type OnEnded = (what: string) => Promise<void>;

function SignIn({ signIn, onEnded }: { signIn: Schemas["SignInOut"]; onEnded: OnEnded }) {
  const { id, current, browser, last_used_at, signed_in_at } = signIn;
  const name = browserName(browser);
  const ending = useSave(
    () => answer(api.DELETE("/sign-ins/{sign_in_id}", { params: { path: { sign_in_id: id } } })),
    () => void onEnded(`${name} signed out`),
  );
  return (
    <li>
      <div>
        <p className={styles.name}>{name}</p>
        <p className={styles.times}>
          {current ? "This browser" : <LastUsed at={last_used_at} />}
          {", signed in "}
          <When at={signed_in_at} show="day" />
        </p>
      </div>
      {!current && (
        <Button
          busy={ending.busy}
          label={`Sign out ${name}`}
          onClick={() => {
            ending.save(undefined);
          }}
        >
          Sign out
        </Button>
      )}
      <Failure of={ending.failure} />
    </li>
  );
}

function LastUsed({ at }: { at: string }) {
  return (
    <>
      Last used <When at={at} />
    </>
  );
}

function EndOthers({ onEnded }: { onEnded: OnEnded }) {
  const ending = useSave(
    () => answer(api.POST("/sign-ins/end-others")),
    () => void onEnded("Signed out everywhere else"),
  );
  return (
    <>
      <Button
        look="danger"
        busy={ending.busy}
        onClick={() => {
          ending.save(undefined);
        }}
      >
        Sign out everywhere else
      </Button>
      <Failure of={ending.failure} />
    </>
  );
}
