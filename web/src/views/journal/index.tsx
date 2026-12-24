import { JournalIcon } from "../../shared/icons.tsx";
import type { View } from "../view.ts";
import { BrowsePage } from "./browse.tsx";
import { CategoriesPage } from "./categories-page.tsx";
import { EditPage } from "./edit.tsx";
import { EntryPage } from "./entry.tsx";
import { MakePage } from "./found/make.tsx";
import { WaitingPage } from "./found/waiting.tsx";
import { WritePage } from "./write.tsx";

export const journal: View = {
  path: "journal",
  name: "Journal",
  Icon: JournalIcon,
  routes: [
    { index: true, element: <BrowsePage /> },
    { path: "write", element: <WritePage /> },
    { path: "waiting", element: <WaitingPage /> },
    { path: "categories", element: <CategoriesPage /> },
    // Tasks and reminders link to the entry they came from here.
    { path: ":entryId", element: <EntryPage /> },
    { path: ":entryId/edit", element: <EditPage /> },
    { path: ":entryId/make", element: <MakePage /> },
  ],
};
