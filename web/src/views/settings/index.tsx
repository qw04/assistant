import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";

import { SettingsIcon } from "../../shared/icons.tsx";
import { Loaded } from "../../shared/loaded.tsx";
import { settingsQuery } from "../../shared/owner-time.tsx";
import { Page } from "../../shared/page.tsx";
import type { View } from "../view.ts";
import { AccountPage } from "./account/account-page.tsx";
import { AddOns } from "./add-ons.tsx";
import { AlwaysAsk } from "./always-ask.tsx";
import { PlanningRules } from "./planning-rules.tsx";
import styles from "./settings.module.css";
import { TimeZone } from "./time-zone.tsx";

export const settings: View = {
  path: "settings",
  name: "Settings",
  Icon: SettingsIcon,
  routes: [
    { index: true, element: <SettingsPage /> },
    { path: "account", element: <AccountPage /> },
  ],
};

function SettingsPage() {
  const query = useQuery(settingsQuery);
  return (
    <Page title="Settings">
      <Loaded from={query}>
        {(current) => (
          <div className={styles.together}>
            <section className={styles.section}>
              <h2>Time zone</h2>
              <TimeZone current={current.timezone} />
            </section>
            <section className={styles.section}>
              <h2>Planning</h2>
              <PlanningRules current={current} />
            </section>
          </div>
        )}
      </Loaded>
      <section className={styles.section}>
        <h2>Journal</h2>
        <AlwaysAsk />
      </section>
      <section className={styles.section}>
        <h2>Add-ons</h2>
        <AddOns />
      </section>
      <section className={styles.section}>
        <h2>Account</h2>
        <Link to="account">Your account, and where you are signed in</Link>
      </section>
    </Page>
  );
}
