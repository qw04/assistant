import type { APIRequestContext, Page } from "@playwright/test";

import { expect, expectAccessible, expectNoSidewaysScroll, test } from "./support/test.ts";

const CANT_REACH = "The assistant can't be reached. Check your connection, then try again.";

interface Made {
  id: string;
  entry_id: string;
}

const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });
const list = (page: Page, name: string) => page.getByRole("list", { name, exact: true });
const messages = (page: Page) => page.getByRole("status", { name: "Messages" });

async function make(request: APIRequestContext, title: string, details = {}): Promise<Made> {
  const response = await request.post("/tasks", { data: { title, ...details } });
  expect(response.status()).toBe(201);
  return (await response.json()) as Made;
}

async function repeat(request: APIRequestContext, title: string, details = {}): Promise<Made> {
  const response = await request.post("/repeating-tasks", {
    data: { title, repeats: "daily", first_day: "2026-01-03", ...details },
  });
  expect(response.status()).toBe(201);
  return (await response.json()) as Made;
}

const read = async (request: APIRequestContext, address: string): Promise<unknown> =>
  (await request.get(address)).json();

async function expectUsable(page: Page): Promise<void> {
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
}

/** Someone who uses the keyboard goes on from here, not from the top of the page. */
const focused = (page: Page) => page.locator("main div:focus");

/** Lets the API do what is asked but loses its answers, until the returned function is called. */
async function loseAnswers(page: Page, address: string, method = "POST") {
  await page.route(address, async (route) => {
    if (route.request().method() !== method) return route.fallback();
    await route.fetch();
    await route.abort("connectionreset");
  });
  return () => page.unroute(address);
}

test("a task is added with only a title, and filled in later", async ({ page, request }) => {
  await request.patch("/settings", { data: { timezone: "Asia/Kolkata" } });
  await page.goto("/app/tasks");
  await expect(page.getByText("No task needs attention.")).toBeVisible();
  await page.getByLabel("New task").fill("Write essay");
  await button(page, "Add task").click();
  await expect(messages(page)).toContainText("Task added");
  await expect(page.getByLabel("New task")).toHaveValue("");
  await expect(list(page, "Needs attention")).toContainText(
    "It can't be planned until you say how long it takes",
  );

  await page.getByRole("link", { name: "Write essay" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Write essay");
  await page.getByLabel("Title").fill("Write the essay");
  await page.getByLabel("How many minutes it takes").fill("90");
  await page.getByLabel("Importance").selectOption("High");
  await page.getByLabel("Activity").fill("writing");
  await page.getByLabel("Deadline").fill("2037-01-10T17:00");
  await button(page, "Save").click();
  await expect(messages(page)).toContainText("Task saved");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Write the essay");
  expect(await read(request, "/tasks")).toMatchObject([
    {
      title: "Write the essay",
      duration_minutes: 90,
      importance: "high",
      activity: "writing",
      deadline: "2037-01-10T11:30:00Z",
    },
  ]);

  await page.getByRole("link", { name: "All tasks" }).click();
  const row = list(page, "Needs attention").getByRole("listitem").first();
  await expect(row).toContainText("Due Sat 10 Jan 2037, 17:00 · 1 h 30 min · High importance");
});

test("details can be taken away again, all but how long it takes", async ({ page, request }) => {
  const { id } = await make(request, "Write essay", {
    duration_minutes: 60,
    importance: "low",
    activity: "writing",
    deadline: "2037-01-10T17:00:00Z",
  });
  await page.goto(`/app/tasks/${id}`);
  await page.getByLabel("Importance").selectOption("Not set");
  await page.getByLabel("Activity").fill("");
  await page.getByLabel("Deadline").fill("");
  await page.getByLabel("How many minutes it takes").fill("");
  await button(page, "Save").click(); // the browser asks for the minutes, and sends nothing
  await expect(page.getByLabel("How many minutes it takes")).toBeFocused();
  await page.getByLabel("How many minutes it takes").fill("45");
  await button(page, "Save").click();
  await expect(messages(page)).toContainText("Task saved");
  expect(await read(request, `/tasks/${id}`)).toMatchObject({
    duration_minutes: 45,
    importance: null,
    activity: null,
    deadline: null,
  });
});

test("saving sends only what was changed", async ({ page, request }) => {
  const { id } = await make(request, "Write essay", { deadline: "2037-01-10T17:00:30Z" });
  await page.goto(`/app/tasks/${id}`);
  await page.getByLabel("Title").fill("Write the essay");
  // Meanwhile, on another device.
  await request.patch(`/tasks/${id}`, { data: { duration_minutes: 60 } });
  await button(page, "Save").click();
  await expect(messages(page)).toContainText("Task saved");
  await expect(page.getByLabel("How many minutes it takes")).toHaveValue("60");
  expect(await read(request, `/tasks/${id}`)).toMatchObject({
    title: "Write the essay",
    duration_minutes: 60,
    deadline: "2037-01-10T17:00:30Z",
  });

  await button(page, "Save").click();
  await expect(messages(page)).toContainText("Nothing to save");
});

test("what was typed is kept when saving a task fails", async ({ page, request }) => {
  const { id } = await make(request, "Write essay");
  await page.goto(`/app/tasks/${id}`);
  await page.getByLabel("How many minutes it takes").fill("6001");
  await button(page, "Save").click();
  await expect(page.getByText("Duration minutes: Input should be less than")).toBeVisible();
  await page.route(`**/tasks/${id}`, (route) => route.abort());
  await page.getByLabel("How many minutes it takes").fill("60");
  await button(page, "Save").click();
  await expect(page.getByText(CANT_REACH)).toBeVisible();
  await expect(page.getByLabel("How many minutes it takes")).toHaveValue("60");
  await page.unroute(`**/tasks/${id}`);
  await button(page, "Save").click();
  await expect(messages(page)).toContainText("Task saved");
});

test("changing back after a lost answer is saved too", async ({ page, request }) => {
  const { id } = await make(request, "Write essay", { duration_minutes: 60 });
  await page.goto(`/app/tasks/${id}`);
  const stopLosing = await loseAnswers(page, `**/tasks/${id}`, "PATCH");
  await page.getByLabel("How many minutes it takes").fill("90");
  await button(page, "Save").click();
  await expect(page.getByText(CANT_REACH)).toBeVisible();
  await stopLosing();
  await page.getByLabel("How many minutes it takes").fill("60");
  await button(page, "Save").click();
  await expect(messages(page)).toContainText("Task saved");
  expect(await read(request, `/tasks/${id}`)).toMatchObject({ duration_minutes: 60 });
});

/** Keeps the answers to changes back until the returned function is called. */
async function holdAnswers(page: Page, address: string) {
  const held = Promise.withResolvers<undefined>();
  await page.route(address, async (route) => {
    if (route.request().method() !== "GET") await held.promise;
    await route.fallback();
  });
  return () => {
    held.resolve(undefined);
  };
}

test("what is typed while saving is kept", async ({ page, request }) => {
  const { id } = await make(request, "Write essay");
  await page.goto(`/app/tasks/${id}`);
  const answerSaving = await holdAnswers(page, `**/tasks/${id}`);
  await page.getByLabel("Title").fill("Write the essay");
  await button(page, "Save").click();
  await page.getByLabel("Activity").fill("writing");
  answerSaving();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Write the essay");
  await expect(page.getByLabel("Activity")).toHaveValue("writing");

  await page.getByRole("link", { name: "All tasks" }).click();
  const answerAdding = await holdAnswers(page, "**/tasks");
  await page.getByLabel("New task").fill("Tidy desk");
  await button(page, "Add task").click();
  await page.getByLabel("New task").fill("Book dentist");
  answerAdding();
  await expect(messages(page)).toContainText("Task added");
  await expect(page.getByLabel("New task")).toHaveValue("Book dentist");
});

test("a late answer doesn't take the owner away from another page", async ({ page, request }) => {
  const { id } = await make(request, "Write essay");
  await page.goto(`/app/tasks/${id}`);
  const letGo = await holdAnswers(page, "**/complete");
  await button(page, "Complete").click();
  await page.getByRole("link", { name: "Settings" }).click();
  letGo();
  await expect(messages(page)).toContainText("“Write essay” completed");
  await expect(page).toHaveURL("/app/settings");
});

test("while a task is being deleted, it is too late to keep it", async ({ page, request }) => {
  const { id } = await make(request, "Write essay");
  await page.goto(`/app/tasks/${id}`);
  const letGo = await holdAnswers(page, `**/tasks/${id}`);
  const dialog = page.getByRole("dialog");
  await button(page, "Delete").click();
  await dialog.getByRole("button", { name: "Delete" }).click();
  await expect(dialog.getByRole("button", { name: "Keep it" })).toHaveAttribute(
    "aria-disabled",
    "true",
  );
  await page.keyboard.press("Escape");
  await expect(dialog).toBeVisible();
  letGo();
  await expect(messages(page)).toContainText("“Write essay” deleted");
});

test("a task that was closed elsewhere shows as closed", async ({ page, request }) => {
  const { id } = await make(request, "Write essay");
  await page.goto(`/app/tasks/${id}`);
  await expect(button(page, "Complete")).toBeVisible();
  await request.post(`/tasks/${id}/cancel`);
  await button(page, "Complete").click();
  await expect(page.getByText("Cannot complete a task that is cancelled.")).toBeVisible();
  await expect(button(page, "Cancel task")).toBeHidden();
});

test("trying to add again after a lost answer makes no second task", async ({ page }) => {
  await page.goto("/app/tasks");
  const stopLosing = await loseAnswers(page, "**/tasks");
  await page.getByLabel("New task").fill("Write essay");
  await button(page, "Add task").click();
  await expect(page.getByText(CANT_REACH)).toBeVisible();
  await expect(page.getByLabel("New task")).toHaveValue("Write essay");

  await stopLosing();
  await button(page, "Add task").click();
  await expect(messages(page)).toContainText("Task added");
  await expect(page.getByRole("link", { name: "Write essay" })).toHaveCount(1);
});

test("tasks that need attention say why in plain words", async ({ page, request }) => {
  const day = new Date(Date.now() + 2 * 24 * 60 * 60 * 1000).toISOString().slice(0, 10);
  await make(request, "Never planned", { duration_minutes: 60 });
  const partly = await make(request, "Partly planned", {
    duration_minutes: 90,
    deadline: `${day}T23:00:00Z`,
  });
  const planned = await make(request, "Planned", { duration_minutes: 30 });
  await make(request, "Too late", { deadline: "2026-01-10T17:00:00Z" });
  const submitted = await request.put(`/day-plans/${day}`, {
    data: {
      day,
      base_version: 0,
      blocks: [
        { task_id: partly.id, starts_at: `${day}T10:00:00Z`, ends_at: `${day}T10:30:00Z` },
        { task_id: planned.id, starts_at: `${day}T14:00:00Z`, ends_at: `${day}T14:30:00Z` },
      ],
    },
  });
  expect(submitted.status(), await submitted.text()).toBe(200);

  await page.goto("/app/tasks");
  const row = (title: string) =>
    list(page, "Needs attention").locator("> li").filter({ hasText: title });
  await expect(row("Never planned").getByRole("listitem")).toHaveText([
    "No time is planned for it",
  ]);
  await expect(row("Partly planned").getByRole("listitem")).toHaveText([
    "1 h of it still isn't planned",
    "Too little time is planned before its deadline",
  ]);
  await expect(row("Too late").getByRole("listitem")).toHaveText([
    "It can't be planned until you say how long it takes",
    "Its deadline has passed",
  ]);
  await expect(list(page, "Other open tasks")).toContainText("Planned");
  await expect(list(page, "Other open tasks").getByRole("listitem")).toHaveCount(1);
  await expectUsable(page);

  await page.getByRole("link", { name: "Partly planned" }).click();
  await expect(page.getByText("1 h of it still isn't planned")).toBeVisible();
});

test("a task is completed from the list", async ({ page, request }) => {
  await make(request, "Write essay");
  await page.goto("/app/tasks");
  const stopLosing = await loseAnswers(page, "**/complete");
  await button(page, "Complete Write essay").click();
  await expect(page.getByText(CANT_REACH)).toBeVisible();
  await stopLosing();
  await button(page, "Complete Write essay").click();
  await expect(messages(page)).toContainText("“Write essay” completed");
  await expect(page.getByText("No task needs attention.")).toBeVisible();
  await expect(focused(page)).toContainText("No task needs attention.");

  await page.getByText("Closed (1)").click();
  await expect(list(page, "Closed")).toContainText("Completed");
  await expectUsable(page);
});

test("a completed task shows what it was, and can't be edited", async ({ page, request }) => {
  const { id } = await make(request, "Write essay", {
    duration_minutes: 120,
    deadline: "2037-01-10T17:00:00Z",
    importance: "normal",
    activity: "writing",
  });
  await page.goto(`/app/tasks/${id}`);
  await button(page, "Complete").click();
  await expect(messages(page)).toContainText("“Write essay” completed");
  await expect(page.getByRole("heading", { level: 1, name: "Tasks" })).toBeFocused();

  await page.goto(`/app/tasks/${id}`);
  await expect(page.getByText("2 h · Due Sat 10 Jan 2037, 17:00 · Normal")).toBeVisible();
  await expect(button(page, "Save")).toBeHidden();
  await expect(button(page, "Complete")).toBeHidden();
  await expect(button(page, "Cancel task")).toBeHidden();
  await expect(button(page, "Delete")).toBeVisible();
  await expectUsable(page);
});

test("cancelling a task asks first", async ({ page, request }) => {
  const { id } = await make(request, "Write essay");
  await page.goto(`/app/tasks/${id}`);
  await button(page, "Cancel task").click();
  await expectUsable(page);
  await page.getByRole("dialog").getByRole("button", { name: "Cancel task" }).click();
  await expect(messages(page)).toContainText("“Write essay” cancelled");
  await page.getByText("Closed (1)").click();
  await expect(list(page, "Closed")).toContainText("Cancelled");
});

test("deleting a task asks first", async ({ page, request }) => {
  const { id } = await make(request, "Write essay");
  await page.goto(`/app/tasks/${id}`);
  const dialog = page.getByRole("dialog", { name: "Delete “Write essay”?" });
  await button(page, "Delete").click();
  await expect(dialog).toBeVisible();
  await expectUsable(page);
  await dialog.getByRole("button", { name: "Keep it" }).click();
  await expect(dialog).toBeHidden();
  await expect(button(page, "Delete")).toBeFocused();
  expect(await read(request, "/tasks")).toHaveLength(1);

  await button(page, "Delete").click();
  const stopLosing = await loseAnswers(page, `**/tasks/${id}`, "DELETE");
  await dialog.getByRole("button", { name: "Delete" }).click();
  await expect(dialog.getByText(CANT_REACH)).toBeVisible();
  await stopLosing();
  await dialog.getByRole("button", { name: "Delete" }).click();
  await expect(messages(page)).toContainText("“Write essay” deleted");
  await expect(page.getByText("No task needs attention.")).toBeVisible();
  expect(await read(request, "/tasks")).toEqual([]);

  await page.goto(`/app/tasks/${id}`);
  await expect(page.getByText("Deleted")).toBeVisible();
  await expectUsable(page);
  await expect(button(page, "Delete")).toBeHidden();
});

test("a task leads to the entry it came from", async ({ page, request }) => {
  const entry = await request.post("/entries", { data: { text: "Essay due soon" } });
  const { id: entryId } = (await entry.json()) as { id: string };
  const { id } = await make(request, "Write essay", { entry_id: entryId });
  await page.goto(`/app/tasks/${id}`);
  await expectUsable(page);
  await page.getByRole("link", { name: "Open the entry it came from" }).click();
  await expect(page).toHaveURL(`/app/journal/${entryId}`);
  await expect(page.getByRole("main")).toContainText("Essay due soon");
});

test("a daily repeating task is added once, though its answer was lost", async ({
  page,
  request,
}) => {
  await request.patch("/settings", { data: { timezone: "Pacific/Honolulu" } });
  await page.goto("/app/tasks");
  await page.getByRole("link", { name: "Repeating tasks" }).click();
  await expect(page.getByText("Nothing repeats yet.")).toBeVisible();
  const today = new Date(Date.now() - 10 * 60 * 60 * 1000).toISOString().slice(0, 10);
  await expect(page.getByLabel("First day")).toHaveValue(today);
  await page.getByLabel("Title").fill("Practise scales");
  await page.getByLabel("How many minutes it takes").fill("30");
  await page.getByLabel("Deadline on its day").fill("20:30");
  const stopLosing = await loseAnswers(page, "**/repeating-tasks");
  await button(page, "Add repeating task").click();
  await expect(page.getByText(CANT_REACH)).toBeVisible();
  await stopLosing();
  await button(page, "Add repeating task").click();
  await expect(messages(page)).toContainText("Repeating task added");
  await expect(list(page, "Repeating tasks").getByRole("listitem")).toHaveCount(1);
  await expect(list(page, "Repeating tasks")).toContainText("Every day");
  await expect(list(page, "Repeating tasks")).toContainText("Due by 20:30 · 30 min");
  await expect(page.getByLabel("Title")).toHaveValue("");
  await expectUsable(page);

  // Today's needs a time; those of the coming days wait, out of the way.
  await page.getByRole("link", { name: "All tasks" }).click();
  await expect(list(page, "Needs attention").locator("> li")).toHaveCount(1);
  await page.getByText("From repeating tasks (6)").click();
  const coming = list(page, "From repeating tasks");
  await expect(coming.getByRole("listitem")).toHaveCount(6);
  await expectUsable(page);
  await coming.getByRole("link").first().click();
  await expect(page.getByRole("link", { name: "From a repeating task" })).toBeVisible();
});

test("a weekly repeating task keeps to its weekday", async ({ page }) => {
  await page.goto("/app/tasks/repeating");
  await page.getByLabel("Repeats").selectOption("Every week");
  await page.getByLabel("First day").fill("2037-01-10");
  await page.getByLabel("Title").fill("Tidy desk");
  await page.getByLabel("Importance").selectOption("Low");
  await page.getByLabel("Activity").fill("housework");
  await button(page, "Add repeating task").click();
  await expect(list(page, "Repeating tasks")).toContainText(
    "Every Saturday · From Sat 10 Jan 2037 · Low importance · housework",
  );
});

test("stopping a repeating task asks first", async ({ page, request }) => {
  await repeat(request, "Practise scales");
  await repeat(request, "Tidy desk");
  await page.goto("/app/tasks/repeating");
  const row = list(page, "Repeating tasks")
    .getByRole("listitem")
    .filter({ hasText: "Practise scales" });
  await row.getByRole("button", { name: "Stop" }).click();
  await expectUsable(page);
  await page
    .getByRole("dialog", { name: "Stop “Practise scales”?" })
    .getByRole("button", { name: "Stop" })
    .click();
  await expect(messages(page)).toContainText("“Practise scales” stopped");
  await expect(row).toHaveCount(0);
  await expect(focused(page)).toContainText("Tidy desk");
  expect(await read(request, "/tasks")).toHaveLength(7); // those of the other one
});

test("a long title fits the screen", async ({ page, request }) => {
  const { id } = await make(request, "Essay".repeat(40), { duration_minutes: 60 });
  for (const address of ["/app/tasks", `/app/tasks/${id}`]) {
    await page.goto(address);
    await expect(page.getByText("No time is planned for it")).toBeVisible();
    await expectUsable(page);
  }
});

test("a task that isn't there says so", async ({ page }) => {
  await page.goto("/app/tasks/00000000-0000-4000-8000-000000000000");
  await expect(page.getByText("Task not found.")).toBeVisible();
  await expectUsable(page);
  await page.getByRole("link", { name: "All tasks" }).click();
  await expect(page.getByText("No task needs attention.")).toBeVisible();
});
