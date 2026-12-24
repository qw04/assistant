import { RemindersIcon } from "../../shared/icons.tsx";
import type { View } from "../view.ts";
import { AddPage } from "./add-page.tsx";
import { ListPage } from "./list-page.tsx";
import { ReminderPage } from "./reminder-page.tsx";

export const reminders: View = {
  path: "reminders",
  name: "Reminders",
  Icon: RemindersIcon,
  routes: [
    { index: true, element: <ListPage /> },
    { path: "new", element: <AddPage /> },
    { path: ":id", element: <ReminderPage /> },
  ],
};
