import { JournalIcon } from "../../shared/icons.tsx";
import type { View } from "../view.ts";
import { BrowsePage } from "./browse.tsx";
import { EditPage } from "./edit.tsx";
import { EntryPage } from "./entry.tsx";
import { WritePage } from "./write.tsx";

export const journal: View = {
  path: "journal",
  name: "Journal",
  Icon: JournalIcon,
  routes: [
    { index: true, element: <BrowsePage /> },
    { path: "write", element: <WritePage /> },
    // Tasks and reminders link to the entry they came from here.
    { path: ":entryId", element: <EntryPage /> },
    { path: ":entryId/edit", element: <EditPage /> },
  ],
};
