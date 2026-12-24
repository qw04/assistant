import { createMemoryRouter } from "react-router";

import { frameRoutes } from "../frame/routes.tsx";
import { JournalIcon } from "../shared/icons.tsx";
import { start } from "../start.tsx";
import { settings } from "../views/settings/index.tsx";
import type { View } from "../views/view.ts";
import { Gallery } from "./gallery.tsx";

/**
 * Every shared part on one page, for whoever builds a view and for the tests. It is in the
 * development server (/app/gallery.html) and the build for tests, never in the real app.
 * The settings are beside it, to see the parts follow a change of time zone.
 */
const gallery: View = {
  path: "gallery",
  name: "Shared parts",
  Icon: JournalIcon,
  routes: [
    { index: true, element: <Gallery /> },
    { path: "broken", element: <Broken /> },
  ],
};

start(createMemoryRouter(frameRoutes([gallery, settings])));

function Broken(): never {
  throw new Error("a page that breaks, to see that the frame doesn't");
}
