import { createBrowserRouter } from "react-router";

import { frameRoutes } from "./frame/routes.tsx";
import { start } from "./start.tsx";
import { views } from "./views/index.ts";

start(createBrowserRouter(frameRoutes(views), { basename: "/app" }));
