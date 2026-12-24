import { SettingsIcon } from "../../shared/icons.tsx";
import { Page } from "../../shared/page.tsx";
import type { View } from "../view.ts";

export const settings: View = {
  path: "settings",
  name: "Settings",
  Icon: SettingsIcon,
  routes: [{ index: true, element: <SettingsPage /> }],
};

function SettingsPage() {
  return (
    <Page title="Settings">
      <p>Your time zone, planning hours and add-ons will be here.</p>
    </Page>
  );
}
