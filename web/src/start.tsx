import "./base.css";

import { QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import type { createBrowserRouter } from "react-router";
import { RouterProvider } from "react-router/dom";

import { newQueryClient } from "./shared/account.ts";
import { leaveThisTab, whenTabsTell } from "./shared/tabs.ts";

/** Puts a set of pages on the screen, with everything the shared parts need around them. */
export function start(router: ReturnType<typeof createBrowserRouter>): void {
  const root = document.getElementById("root");
  if (root === null) throw new Error("the page has no #root");
  whenTabsTell("signed out", leaveThisTab); // on the sign-in page too: its tab may keep a draft
  createRoot(root).render(
    <StrictMode>
      <QueryClientProvider client={newQueryClient()}>
        <RouterProvider router={router} />
      </QueryClientProvider>
    </StrictMode>,
  );
}
