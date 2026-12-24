import type { Page } from "@playwright/test";

import { expect, expectAccessible, expectNoSidewaysScroll, test } from "./support/test.ts";

const VIEWS = [
  { name: "Journal", address: "/app/journal" },
  { name: "Reminders", address: "/app/reminders" },
  { name: "Calendar", address: "/app/calendar" },
  { name: "Tasks", address: "/app/tasks" },
  { name: "Settings", address: "/app/settings" },
];

for (const { name, address } of VIEWS) {
  test(`${name} opens from its own address`, async ({ page }) => {
    await page.goto(address);
    await expect(page.getByRole("heading", { level: 1, name })).toBeInViewport();
    await expect(page).toHaveTitle(`${name} · Assistant`);
    await expect(page.getByRole("link", { name, exact: true })).toHaveAttribute(
      "aria-current",
      "page",
    );
    await expectNoSidewaysScroll(page);
    await expectAccessible(page);
  });
}

test("every view opens from the navigation, and the way back works", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Journal");
  const navigation = page.getByRole("navigation", { name: "Main" });
  await expect(navigation.getByRole("link")).toHaveText(VIEWS.map(({ name }) => name));

  for (const { name, address } of VIEWS.slice(1)) {
    await navigation.getByRole("link", { name }).click();
    await expect(page).toHaveURL(address);
    // A screen reader reads the new page's title, because the focus moves to it.
    await expect(page.getByRole("heading", { level: 1, name })).toBeFocused();
    await expect(navigation.locator("[aria-current=page]")).toHaveText(name);
  }

  await page.goBack();
  await expect(page.getByRole("heading", { level: 1, name: "Tasks" })).toBeFocused();
});

/** Waits for the page to be drawn: a key pressed before that finds nothing to move to. */
async function openForKeyboard(page: Page, address: string): Promise<void> {
  await page.goto(address);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
}

test("the navigation works by keyboard", async ({ page, browserName }) => {
  test.skip(browserName === "webkit", "Safari's Tab key leaves links out unless it is set to");
  await openForKeyboard(page, "/app/journal");
  await page.keyboard.press("Tab");
  const skip = page.getByRole("link", { name: "Skip to the page" });
  await expect(skip).toBeFocused();
  await expect(skip).toBeInViewport();

  await page.keyboard.press("Tab");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Reminders" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { level: 1, name: "Reminders" })).toBeFocused();
});

test("the keyboard can skip the navigation", async ({ page, browserName }) => {
  test.skip(browserName === "webkit", "Safari's Tab key leaves links out unless it is set to");
  await openForKeyboard(page, "/app/journal");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("main")).toBeFocused();
});

test("the navigation is at the bottom of a phone and the side of a laptop", async ({
  page,
  isMobile,
}) => {
  await page.goto("/app/journal");
  const navigation = await page.getByRole("navigation").boundingBox();
  const screen = page.viewportSize();
  if (isMobile) {
    expect(navigation).toMatchObject({ x: 0, width: screen?.width });
    expect((navigation?.y ?? 0) + (navigation?.height ?? 0)).toBeCloseTo(screen?.height ?? 0, 0);
  } else {
    expect(navigation).toMatchObject({ x: 0, y: 0, height: screen?.height });
  }
});

test("light and dark follow the device", async ({ page }) => {
  await page.goto("/app/journal");
  const background = () =>
    page.evaluate(() => getComputedStyle(document.documentElement).backgroundColor);
  await page.emulateMedia({ colorScheme: "light" });
  expect(await background()).toBe("rgb(243, 246, 245)");
  await page.emulateMedia({ colorScheme: "dark" });
  expect(await background()).toBe("rgb(18, 24, 23)");
});

for (const address of ["/app/nothing", "/app/journal/nothing"]) {
  test(`${address} says that no page is there`, async ({ page }) => {
    await page.goto(address);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Page not found");
    await expectAccessible(page);
    await page.getByRole("link", { name: "Open the first page" }).click();
    await expect(page).toHaveURL("/app/journal");
  });
}

test("a page that breaks leaves the navigation working", async ({ page }) => {
  await page.goto("/app/gallery.html");
  await page.getByRole("link", { name: "Open a page that breaks" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("This page stopped working");
  await expectAccessible(page);

  await page.getByRole("link", { name: "Shared parts" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Shared parts");
});

test("a page that breaks can be loaded again", async ({ page }) => {
  await page.goto("/app/gallery.html");
  await page.getByRole("link", { name: "Open a page that breaks" }).click();
  await page.getByRole("button", { name: "Load again" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Shared parts");
});
