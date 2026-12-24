import { CalendarIcon } from "../../shared/icons.tsx";
import type { View } from "../view.ts";
import { AllDayEventPage, BlockPage, EventPage } from "./details.tsx";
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
    { path: "day/:named/events/:id", element: <EventPage /> },
    { path: "day/:named/all-day/:id", element: <AllDayEventPage /> },
  ],
};
