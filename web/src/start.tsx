import "./base.css";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import type { createBrowserRouter } from "react-router";
import { RouterProvider } from "react-router/dom";

import { queryDefaults } from "./shared/api/client.ts";
import { MessagesProvider } from "./shared/messages.tsx";

/** Puts a set of pages on the screen, with everything the shared parts need around them. */
export function start(router: ReturnType<typeof createBrowserRouter>): void {
  const root = document.getElementById("root");
  if (root === null) throw new Error("the page has no #root");
  createRoot(root).render(
    <StrictMode>
      <QueryClientProvider client={new QueryClient({ defaultOptions: queryDefaults })}>
        <MessagesProvider>
          <RouterProvider router={router} />
        </MessagesProvider>
      </QueryClientProvider>
    </StrictMode>,
  );
}
