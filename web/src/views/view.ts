import type { ComponentType } from "react";
import type { RouteObject } from "react-router";

/** One of the app's views. Everything under its address belongs to its folder. */
export interface View {
  /** Its address under /app, such as "journal". */
  path: string;
  /** What the navigation calls it. */
  name: string;
  Icon: ComponentType;
  /** Its pages. The one with `index: true` opens from the navigation. */
  routes: RouteObject[];
}
