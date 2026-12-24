import { NavLink, Outlet } from "react-router";

import type { View } from "../views/view.ts";
import styles from "./frame.module.css";

export function Frame({ views }: { views: View[] }) {
  return (
    <div className={styles.frame}>
      <a className={styles.skip} href="#main">
        Skip to the page
      </a>
      <nav className={styles.nav} aria-label="Main">
        <p className={styles.name}>Assistant</p>
        <ul>
          {views.map(({ path, name, Icon }) => (
            <li key={path}>
              <NavLink to={path}>
                <Icon />
                {name}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
      <main id="main" className={styles.main} tabIndex={-1}>
        <Outlet />
      </main>
    </div>
  );
}
