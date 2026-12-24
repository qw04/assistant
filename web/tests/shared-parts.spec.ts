import type { Page } from "@playwright/test";

import { expect, expectAccessible, expectNoSidewaysScroll, test } from "./support/test.ts";

const CANT_REACH = "The assistant can't be reached. Check your connection, then try again.";

async function fillIn(page: Page, title: string, due = "2027-07-09T09:00") {
  await page.getByLabel("Title").fill(title);
  await page.getByLabel("Due").fill(due);
}

const add = (page: Page) => page.getByRole("button", { name: "Add reminder" });
const reminders = (page: Page) => page.getByRole("list", { name: "Reminders" });
const messages = (page: Page) => page.getByRole("status", { name: "Messages" });

/** Lets the API do what is asked but loses its answers, until the returned function is called. */
async function loseAnswers(page: Page): Promise<() => Promise<void>> {
  await page.route("**/reminders", async (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    await route.fetch();
    await route.abort("connectionreset");
  });
  return () => page.unroute("**/reminders");
}

test.beforeEach(async ({ page }) => {
  await page.goto("/app/gallery.html");
  await expect(reminders(page)).toBeAttached();
});

test("the shared parts are accessible and fit the screen", async ({ page }) => {
  await fillIn(page, "Practise scales");
  await add(page).click();
  await expect(messages(page)).toContainText("Reminder added");
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
});

test("times are shown and taken on the owner's clock, not the device's", async ({
  page,
  request,
}) => {
  await request.patch("/settings", { data: { timezone: "Asia/Kolkata" } });
  await page.reload();
  await fillIn(page, "Practise scales", "2027-07-09T09:00");
  await add(page).click();
  await expect(reminders(page)).toHaveText("Practise scales: Fri 9 Jul 2027, 09:00");

  // Changed on another device, while this page is open.
  await request.patch("/settings", { data: { timezone: "Europe/London" } });
  await fillIn(page, "Practise arpeggios", "2027-07-09T10:00");
  await add(page).click();
  await expect(reminders(page)).toContainText("Practise arpeggios: Fri 9 Jul 2027, 10:00");
  expect(await (await request.get("/reminders")).json()).toMatchObject([
    { due_at: "2027-07-09T03:30:00Z" },
    { due_at: "2027-07-09T09:00:00Z" },
  ]);
});

test("without the owner's time zone a time says which clock it is on", async ({
  page,
  request,
}) => {
  await request.post("/reminders", {
    data: { title: "Practise scales", due_at: "2027-07-09T03:30:00Z" },
  });
  await page.route("**/settings", (route) => route.abort());
  await page.reload();
  await expect(reminders(page)).toHaveText("Practise scales: Fri 9 Jul 2027, 03:30 UTC");
});

test("a message says that it was saved, and goes away", async ({ page }) => {
  await page.clock.install();
  await fillIn(page, "One");
  await add(page).click();
  await expect(messages(page)).toContainText("Reminder added");
  await messages(page).getByRole("button", { name: "Close" }).click();
  await expect(messages(page)).toBeEmpty();

  await fillIn(page, "Two");
  await add(page).click();
  await expect(messages(page)).toContainText("Reminder added");
  await page.clock.fastForward("00:10");
  await expect(messages(page)).toBeEmpty();
});

test("what was typed is kept when saving fails, and trying again saves it", async ({ page }) => {
  await page.route("**/reminders", (route) => route.abort());
  await fillIn(page, "Practise scales");
  await add(page).click();
  await expect(page.getByRole("alert").filter({ hasText: CANT_REACH })).toBeVisible();
  await expect(page.getByLabel("Title")).toHaveValue("Practise scales");
  await expectAccessible(page);

  await page.unroute("**/reminders");
  await add(page).click();
  await expect(reminders(page).getByRole("listitem")).toHaveCount(1);
  await expect(page.getByText(CANT_REACH)).toBeHidden();
  await expect(page.getByLabel("Title")).toHaveValue("");
});

test("trying again after a lost answer makes no second one", async ({ page }) => {
  const stopLosing = await loseAnswers(page);
  await fillIn(page, "Practise scales");
  await add(page).click();
  await expect(page.getByText(CANT_REACH)).toBeVisible();

  await stopLosing();
  await add(page).click();
  await expect(messages(page)).toContainText("Reminder added");
  await expect(reminders(page).getByRole("listitem")).toHaveCount(1);

  // The next one is a new one, even if it says the same.
  await fillIn(page, "Practise scales");
  await add(page).click();
  await expect(reminders(page).getByRole("listitem")).toHaveCount(2);
});

test("a change made after a lost answer is not mistaken for the first try", async ({ page }) => {
  const stopLosing = await loseAnswers(page);
  await fillIn(page, "Practise scales");
  await add(page).click();
  await expect(page.getByText(CANT_REACH)).toBeVisible();

  await stopLosing();
  await page.getByLabel("Title").fill("Practise arpeggios");
  await add(page).click();
  await expect(page.getByText("This was already saved, as it was before")).toBeVisible();
  await add(page).click();
  await expect(reminders(page).getByRole("listitem")).toHaveCount(2);
});

test("pressing twice while it is saving sends it once", async ({ page }) => {
  let sent = 0;
  const held = Promise.withResolvers<undefined>();
  await page.route("**/reminders", async (route) => {
    if (route.request().method() === "POST") {
      sent += 1;
      await held.promise;
    }
    await route.continue();
  });
  await fillIn(page, "Practise scales");
  await add(page).dblclick();
  await expect(add(page)).toHaveAttribute("aria-disabled", "true");
  await page.getByLabel("Title").press("Enter");
  held.resolve(undefined);
  await expect(messages(page)).toContainText("Reminder added");
  expect(sent).toBe(1);
});

test("a refusal gives the API's reason", async ({ page }) => {
  await fillIn(page, " "); // the browser takes a space for a title; the API doesn't
  await add(page).click();
  await expect(page.getByText("Title is empty.")).toBeVisible();
});

test("a list that can't be loaded says so and can be tried again", async ({ page }) => {
  let answers: { status: number; json?: unknown; body?: string } = { status: 500, body: "Oops" };
  await page.route("**/reminders", (route) => route.fulfill(answers));
  await page.reload();
  await expect(page.getByText("Loading…")).toBeVisible();
  await expect(page.getByText("Something went wrong in the assistant. Try again.")).toBeVisible();

  answers = { status: 401, json: { detail: "not signed in" } };
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("You aren't signed in.")).toBeVisible();

  await page.unroute("**/reminders");
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(reminders(page)).toBeAttached();
  await expect(page.getByText("You aren't signed in.")).toBeHidden();
});

test("the other fields and buttons take what the owner enters", async ({ page }) => {
  await page.getByLabel("Notes").fill("slowly");
  await page.getByLabel("Importance").selectOption("High");
  await page.getByLabel("Always ask first").check();
  await page.getByRole("button", { name: "Delete" }).click();
  await expect(page.getByText("slowly, high, asks, pressed 1 times")).toBeVisible();
});

test("a button that asks first does nothing until it is told to", async ({ page }) => {
  const forget = page.getByRole("button", { name: "Forget presses" });
  const question = page.getByRole("dialog", { name: "Forget how often you pressed?" });
  await page.getByRole("button", { name: "Delete" }).click();
  await forget.click();
  await expect(question.getByRole("button", { name: "Keep them" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(question).toBeHidden();
  await expect(page.getByText("pressed 1 times")).toBeVisible();

  await forget.click();
  await question.getByRole("button", { name: "Forget presses" }).click();
  await expect(question).toBeHidden();
  await expect(page.getByText("pressed 0 times")).toBeVisible();
});
