import { AxeBuilder } from "@axe-core/playwright";
import {
  type APIRequestContext,
  test as base,
  expect,
  type Page,
  type PlaywrightWorkerArgs,
} from "@playwright/test";

import { addCoverage, measuresCoverage } from "./coverage.ts";
import { GATEWAY } from "./gateway.ts";

export { expect };

type Playwright = PlaywrightWorkerArgs["playwright"];

interface Fixtures {
  /** For every test: an empty database but for Ada, whose browser is signed in. */
  signedIn: undefined;
  /** Fails a test whose pages load anything from elsewhere, or break without saying so. */
  watched: undefined;
}

/** Every browser test starts from this one. */
export const test = base.extend<Fixtures>({
  signedIn: [
    async ({ context }, use) => {
      expect((await context.request.post("/test/empty")).status()).toBe(204);
      await signIn(context.request);
      await use(undefined);
    },
    { auto: true },
  ],

  /** The API, as Ada uses it on another device: `page` has a sign-in of its own. */
  request: async ({ playwright }, use) => {
    const request = await otherDevice(playwright, "Ada");
    await use(request);
    await request.dispose();
  },

  watched: [
    async ({ page }, use) => {
      const expectNothingWrong = watch(page);
      await use(undefined);
      expectNothingWrong();
    },
    { auto: true },
  ],

  page: async ({ page, browserName }, use) => {
    const measured = measuresCoverage && browserName === "chromium";
    if (measured) await page.coverage.startJSCoverage({ resetOnNavigation: false });
    await use(page);
    if (measured) await addCoverage(await page.coverage.stopJSCoverage());
  },
});

/**
 * Watches a page. Call what it gives at the end: that fails if the page loaded anything from another
 * address, or if the browser refused something. `page` is watched already.
 */
export function watch(page: Page): () => void {
  const elsewhere: string[] = [];
  const refused: string[] = [];
  page.on("request", (request) => {
    if (!request.url().startsWith(`${GATEWAY.url}/`)) elsewhere.push(request.url());
  });
  page.on("console", (message) => {
    if (message.text().includes("Content Security Policy")) refused.push(message.text());
  });
  return () => {
    expect(elsewhere, "loaded from another address").toEqual([]);
    expect(refused, "refused by the browser").toEqual([]);
  };
}

/** Lets someone in, and gives the API as they use it on a device without a page. */
export async function otherDevice({ request }: Playwright, who: "Ada" | "Bob") {
  const device = await request.newContext({
    baseURL: GATEWAY.url,
    extraHTTPHeaders: { Origin: GATEWAY.url }, // as the app's own pages send
  });
  await signIn(device, who);
  return device;
}

/** Lets someone in and signs them in, without the pages for it. */
export async function signIn(request: APIRequestContext, who: "Ada" | "Bob" = "Ada") {
  expect((await request.post("/test/sign-in", { params: { who } })).status()).toBe(204);
}

/** Fails on every serious or critical accessibility problem of the page, in light and in dark. */
export async function expectAccessible(page: Page): Promise<void> {
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    const { violations } = await new AxeBuilder({ page }).analyze();
    const serious = violations
      .filter(({ impact }) => impact === "serious" || impact === "critical")
      .map(({ id, nodes }) => `${id}: ${nodes.map(({ html }) => html).join(" ")}`);
    expect(serious, `accessibility problems in ${colorScheme}`).toEqual([]);
  }
}

/** Fails if the page is wider than the screen. */
export async function expectNoSidewaysScroll(page: Page): Promise<void> {
  const [content, screen] = await page.evaluate(
    () => [document.documentElement.scrollWidth, document.documentElement.clientWidth] as const,
  );
  expect(content).toBeLessThanOrEqual(screen);
}
