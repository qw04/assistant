import { Link } from "react-router";

import { SettingsIcon } from "../../shared/icons.tsx";
import { Page } from "../../shared/page.tsx";
import type { View } from "../view.ts";
import { AccountPage } from "./account/account-page.tsx";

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
  return (
    <Page title="Settings">
      <p>Your time zone, planning hours and add-ons will be here.</p>
      <Link to="account">Your account, and where you are signed in</Link>
    </Page>
  );
}
