import { JournalIcon } from "../../shared/icons.tsx";
import { Page } from "../../shared/page.tsx";
import type { View } from "../view.ts";

export const journal: View = {
  path: "journal",
  name: "Journal",
  Icon: JournalIcon,
  routes: [{ index: true, element: <JournalPage /> }],
};

function JournalPage() {
  return (
    <Page title="Journal">
      <p>Your entries will be here.</p>
    </Page>
  );
}
