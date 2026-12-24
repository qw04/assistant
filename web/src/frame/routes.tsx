import { Navigate, type RouteObject } from "react-router";

import type { View } from "../views/view.ts";
import { Frame } from "./frame.tsx";
import { BrokenPage, UnknownPage } from "./problem-pages.tsx";

export function frameRoutes(views: [View, ...View[]]): RouteObject[] {
  return [
    {
      element: <Frame views={views} />,
      children: [
        { index: true, element: <Navigate to={views[0].path} replace /> },
        ...views.map(({ path, routes }) => ({
          path,
          // A page that breaks leaves the navigation working.
          errorElement: <BrokenPage />,
          children: [...routes, { path: "*", element: <UnknownPage /> }],
        })),
        { path: "*", element: <UnknownPage /> },
      ],
    },
  ];
}
