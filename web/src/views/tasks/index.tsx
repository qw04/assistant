import { TasksIcon } from "../../shared/icons.tsx";
import { Page } from "../../shared/page.tsx";
import type { View } from "../view.ts";

export const tasks: View = {
  path: "tasks",
  name: "Tasks",
  Icon: TasksIcon,
  routes: [{ index: true, element: <TasksPage /> }],
};

function TasksPage() {
  return (
    <Page title="Tasks">
      <p>Your tasks will be here.</p>
    </Page>
  );
}
