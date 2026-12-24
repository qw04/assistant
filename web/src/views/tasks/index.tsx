import { TasksIcon } from "../../shared/icons.tsx";
import type { View } from "../view.ts";
import { RepeatingPage } from "./repeating-page.tsx";
import { TaskPage } from "./task-page.tsx";
import { TasksPage } from "./tasks-page.tsx";

export const tasks: View = {
  path: "tasks",
  name: "Tasks",
  Icon: TasksIcon,
  routes: [
    { index: true, element: <TasksPage /> },
    { path: "repeating", element: <RepeatingPage /> },
    { path: ":taskId", element: <TaskPage /> },
  ],
};
