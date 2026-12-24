import { RemindersIcon } from "../../shared/icons.tsx";
import { Page } from "../../shared/page.tsx";
import type { View } from "../view.ts";

export const reminders: View = {
  path: "reminders",
  name: "Reminders",
  Icon: RemindersIcon,
  routes: [{ index: true, element: <RemindersPage /> }],
};

function RemindersPage() {
  return (
    <Page title="Reminders">
      <p>Your reminders will be here.</p>
    </Page>
  );
}
