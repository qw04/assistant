import { calendar } from "./calendar/index.tsx";
import { journal } from "./journal/index.tsx";
import { reminders } from "./reminders/index.tsx";
import { settings } from "./settings/index.tsx";
import { tasks } from "./tasks/index.tsx";
import type { View } from "./view.ts";

/** In the order of the navigation. The first one opens when the app does. */
export const views: [View, ...View[]] = [journal, reminders, calendar, tasks, settings];
