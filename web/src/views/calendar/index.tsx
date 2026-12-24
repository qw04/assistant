import { CalendarIcon } from "../../shared/icons.tsx";
import type { View } from "../view.ts";
import { AllDayEventPage, BlockPage, CommitmentPage } from "./details.tsx";
import { AddEventPage } from "./fixed/add-page.tsx";
import { EventPage } from "./fixed/event-page.tsx";
import { WeeklyEventsPage } from "./fixed/weekly-page.tsx";
import { ImportedPage } from "./imported/imported-page.tsx";
import { AddPage } from "./planning/add-page.tsx";
import { VersionsPage } from "./planning/versions-page.tsx";
import { PeriodPage } from "./period-page.tsx";

export const calendar: View = {
  path: "calendar",
  name: "Calendar",
  Icon: CalendarIcon,
  routes: [
    { index: true, element: <PeriodPage kind="day" /> },
    { path: "day/:named", element: <PeriodPage kind="day" /> },
    { path: "week/:named?", element: <PeriodPage kind="week" /> },
    { path: "month/:named?", element: <PeriodPage kind="month" /> },
    { path: "day/:named/blocks/:id", element: <BlockPage /> },
    { path: "day/:named/add/:taskId", element: <AddPage /> },
    { path: "day/:named/versions", element: <VersionsPage /> },
    { path: "day/:named/commitments/:id", element: <CommitmentPage /> },
    { path: "day/:named/all-day/:id", element: <AllDayEventPage /> },
    { path: "day/:named/new-event", element: <AddEventPage /> },
    { path: "events", element: <WeeklyEventsPage /> },
    { path: "events/:id", element: <EventPage /> },
    { path: "imported", element: <ImportedPage /> },
  ],
};
