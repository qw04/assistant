import type { Page } from "@playwright/test";

import { expect, expectAccessible, expectNoSidewaysScroll, test } from "./support/test.ts";

const messages = (page: Page) => page.getByRole("status", { name: "Messages" });
const day = (page: Page, name: string) => page.getByRole("group", { name });
const savePlanning = (page: Page) => page.getByRole("button", { name: "Save planning" });

test.beforeEach(async ({ page }) => {
  await page.goto("/app/settings");
  await expect(savePlanning(page)).toBeVisible();
});

test("planning hours are set for each weekday, or none", async ({ page, request }) => {
  await day(page, "Monday").getByLabel("From").fill("07:30");
  await day(page, "Monday").getByLabel("To").fill("12:00");
  await day(page, "Sunday").getByRole("checkbox").uncheck();
  await expect(day(page, "Sunday")).toContainText("Nothing is planned");
  await savePlanning(page).click();
  await expect(messages(page)).toContainText("Planning settings saved");
  expect(await (await request.get("/settings")).json()).toMatchObject({
    planning_hours: {
      monday: { start: "07:30:00", end: "12:00:00" },
      tuesday: { start: "09:00:00", end: "21:00:00" },
      sunday: null,
    },
  });

  await page.getByRole("link", { name: "Journal" }).click();
  await page.getByRole("link", { name: "Settings" }).click();
  await expect(day(page, "Monday").getByLabel("From")).toHaveValue("07:30");
  await expect(day(page, "Sunday").getByRole("checkbox")).not.toBeChecked();
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);

  // Turned on again, a day without hours starts with those of another day.
  await day(page, "Sunday").getByRole("checkbox").check();
  await expect(day(page, "Sunday").getByLabel("To")).toHaveValue("12:00");
});

test("breaks and block lengths are saved without touching what another device changed", async ({
  page,
  request,
}) => {
  await page.getByLabel("Break between blocks").fill("0");
  await page.getByLabel("Shortest block").fill("30");
  await page.getByLabel("Longest block").fill("120");
  await request.patch("/settings", {
    data: { timezone: "Asia/Kolkata", planning_hours: { friday: null } },
  });
  await savePlanning(page).click();
  await expect(messages(page)).toContainText("Planning settings saved");
  expect(await (await request.get("/settings")).json()).toMatchObject({
    timezone: "Asia/Kolkata",
    planning_hours: { friday: null },
    break_minutes: 0,
    min_block_minutes: 30,
    max_block_minutes: 120,
  });
  await expect(day(page, "Friday")).toContainText("Nothing is planned");

  await savePlanning(page).click();
  await expect(messages(page)).toContainText("Nothing has changed");
});

test("refused values say why next to their fields, and nothing is saved", async ({
  page,
  request,
}) => {
  const before: unknown = await (await request.get("/settings")).json();
  const monday = day(page, "Monday").getByLabel("To");
  const breaks = page.getByLabel("Break between blocks");
  await monday.fill("08:00");
  await breaks.fill("1441");
  await page.getByLabel("Longest block").fill("60");
  await savePlanning(page).click();
  await expect(monday).toHaveAccessibleDescription("End must be after start, on the same day.");
  await expect(monday).toBeFocused();
  await expect(monday).toBeInViewport();
  await expect(breaks).toHaveAccessibleDescription("Input should be less than or equal to 1440.");
  await expect(monday).toHaveValue("08:00");
  expect(await (await request.get("/settings")).json()).toEqual(before);
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);

  await monday.fill("18:00");
  await breaks.fill("5");
  await page.getByLabel("Longest block").fill("20");
  await savePlanning(page).click();
  await expect(page.getByLabel("Longest block")).toHaveAccessibleDescription(
    "The shortest block (25 minutes) must not be longer than the longest (20 minutes).",
  );
  await expect(monday).toHaveAccessibleDescription("");
  expect(await (await request.get("/settings")).json()).toEqual(before);

  await page.getByLabel("Longest block").fill("45");
  await savePlanning(page).click();
  await expect(messages(page)).toContainText("Planning settings saved");
  await expect(page.getByLabel("Longest block")).toHaveAccessibleDescription("");
});

test("a time zone the assistant doesn't know is refused next to its field", async ({ page }) => {
  // A browser can know a newer zone than the assistant does.
  await page.route("**/settings", (route) =>
    route.request().method() === "PATCH"
      ? route.continue({ postData: JSON.stringify({ timezone: "Mars/Olympus_Mons" }) })
      : route.fallback(),
  );
  await page.getByLabel("Time zone").selectOption("Europe/Paris");
  await page.getByRole("button", { name: "Save time zone" }).click();
  await expect(page.getByLabel("Time zone")).toHaveAccessibleDescription(/^Unknown time zone/);
  await expect(page.getByLabel("Time zone")).toHaveValue("Europe/Paris");
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
});

test("a time zone is found by its city's name of today, and once", async ({ page, request }) => {
  const zone = page.getByLabel("Time zone");
  await page.getByRole("button", { name: "Save time zone" }).click();
  await expect(messages(page)).toContainText("Nothing has changed");
  await zone.selectOption("Kolkata (Asia)");
  await page.getByRole("button", { name: "Save time zone" }).click();
  await expect(messages(page)).toContainText("Time zone saved");
  expect(await (await request.get("/settings")).json()).toMatchObject({ timezone: "Asia/Kolkata" });
  await expect(zone.getByRole("option", { name: /Kolkata|Calcutta/ })).toHaveCount(1);
});

test("after a change of time zone, other views show times in the new one", async ({
  page,
  request,
}) => {
  await request.post("/reminders", {
    data: { title: "Practise scales", due_at: "2027-07-09T03:30:00Z" },
  });
  await page.getByRole("link", { name: "Reminders" }).click();
  await expect(page.getByRole("main")).toContainText("Fri 9 Jul 2027, 04:30");

  await page.getByRole("link", { name: "Settings" }).click();
  await page.getByLabel("Time zone").selectOption("New York (America)");
  await page.getByRole("button", { name: "Save time zone" }).click();
  await expect(messages(page)).toContainText("Time zone saved");
  await page.getByRole("link", { name: "Reminders" }).click();
  await expect(page.getByRole("main")).toContainText("Thu 8 Jul 2027, 23:30");
  expect(await (await request.get("/reminders")).json()).toMatchObject([
    { due_at: "2027-07-09T03:30:00Z" },
  ]);
});

test("another time zone picked while one is saving is kept, to be saved next", async ({ page }) => {
  const held = Promise.withResolvers<undefined>();
  await page.route("**/settings", async (route) => {
    if (route.request().method() === "PATCH") await held.promise;
    await route.continue();
  });
  const zone = page.getByLabel("Time zone");
  await zone.selectOption("Paris (Europe)");
  await page.getByRole("button", { name: "Save time zone" }).click();
  await zone.selectOption("Tokyo (Asia)");
  held.resolve(undefined);
  await expect(messages(page)).toContainText("Time zone saved");
  await expect(zone).toHaveValue("Asia/Tokyo");
});

test("with no hours on any day, a day turned on asks for its times", async ({ page, request }) => {
  const none = Object.fromEntries(
    ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"].map((each) => [
      each,
      null,
    ]),
  );
  await request.patch("/settings", { data: { planning_hours: none } });
  await page.reload();
  await expect(page.getByText("Nothing is planned")).toHaveCount(7);
  await day(page, "Monday").getByRole("checkbox").check();
  await expect(day(page, "Monday").getByLabel("From")).toHaveValue("");
  await savePlanning(page).click();
  await expect(day(page, "Monday").getByLabel("From")).toBeFocused();

  await day(page, "Monday").getByLabel("From").fill("10:00");
  await day(page, "Monday").getByLabel("To").fill("11:00");
  await savePlanning(page).click();
  await expect(messages(page)).toContainText("Planning settings saved");
  expect(await (await request.get("/settings")).json()).toMatchObject({
    planning_hours: { ...none, monday: { start: "10:00:00", end: "11:00:00" } },
  });
});

test("the page says what a change does not do", async ({ page }) => {
  await expect(page.getByText("Changing it moves no block, reminder or commitment")).toBeVisible();
  await expect(page.getByText("Changing them moves no block")).toBeVisible();
});

test("what was changed is kept when saving fails, or while it is saving", async ({
  page,
  request,
}) => {
  const breaks = page.getByLabel("Break between blocks");
  await page.route("**/settings", (route) => route.abort());
  await breaks.fill("15");
  await savePlanning(page).click();
  await expect(page.getByText("The assistant can't be reached.")).toBeVisible();
  await expect(breaks).toHaveValue("15");

  await page.unroute("**/settings");
  const held = Promise.withResolvers<undefined>();
  await page.route("**/settings", async (route) => {
    if (route.request().method() === "PATCH") await held.promise;
    await route.continue();
  });
  await savePlanning(page).click();
  await page.getByLabel("Longest block").fill("75");
  held.resolve(undefined);
  await expect(messages(page)).toContainText("Planning settings saved");
  await expect(page.getByLabel("Longest block")).toHaveValue("75");
  // Only what is still unsaved is sent.
  const sent = page.waitForRequest((each) => each.method() === "PATCH");
  await savePlanning(page).click();
  expect((await sent).postDataJSON()).toEqual({ max_block_minutes: 75 });
  await expect
    .poll(async (): Promise<unknown> => (await request.get("/settings")).json())
    .toMatchObject({ break_minutes: 15, max_block_minutes: 75 });
});

for (const { name, address, saved } of [
  { name: "Always ask first", address: "/settings/journal", saved: { always_ask: true } },
  { name: "Priority", address: "/add-ons", saved: [{ name: "priority", on: false }] },
]) {
  test(`${name} is saved as soon as it is changed, or goes back`, async ({ page, request }) => {
    const box = page.getByRole("checkbox", { name });
    const before = await box.isChecked();
    await page.route(`**${address}{,/*}`, (route) => route.abort());
    await box.click();
    await expect(page.getByText("The assistant can't be reached.")).toBeVisible();
    await expect(box).toBeChecked({ checked: before });
    await expectNoSidewaysScroll(page);
    await expectAccessible(page);

    await page.unroute(`**${address}{,/*}`);
    await box.click();
    await expect(messages(page)).toContainText(`${name}: ${before ? "off" : "on"}`);
    await expect(box).toBeChecked({ checked: !before });
    expect(await (await request.get(address)).json()).toMatchObject(saved);
  });
}

test("a switch shows what was saved when only the answer is lost", async ({ page }) => {
  await page.route("**/settings/journal", async (route) => {
    if (route.request().method() !== "PATCH") return route.fallback();
    await route.fetch();
    await route.abort("connectionreset");
  });
  const box = page.getByRole("checkbox", { name: "Always ask first" });
  await box.click();
  await expect(page.getByText("The assistant can't be reached.")).toBeVisible();
  await expect(box).toBeChecked();
});
