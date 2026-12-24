import { CalendarIcon } from "../../shared/icons.tsx";
import { Page } from "../../shared/page.tsx";
import type { View } from "../view.ts";

export const calendar: View = {
  path: "calendar",
  name: "Calendar",
  Icon: CalendarIcon,
  routes: [{ index: true, element: <CalendarPage /> }],
};

function CalendarPage() {
  return (
    <Page title="Calendar">
      <p>Your days, weeks and months will be here.</p>
    </Page>
  );
}
