import type { APIRequestContext, Page } from "@playwright/test";

import { expect, expectAccessible, expectNoSidewaysScroll, test } from "./support/test.ts";

const CANT_REACH = "The assistant can't be reached. Check your connection, then try again.";
const LONG_AGO = "2026-01-05T09:00:00Z";

interface Reminder {
  id: string;
  title: string;
  due_at: string;
}

async function remind(
  request: APIRequestContext,
  title: string,
  due_at: string,
  more: { notes?: string; entry_id?: string } = {},
): Promise<Reminder> {
  const response = await request.post("/reminders", { data: { title, due_at, ...more } });
  expect(response.status()).toBe(201);
  return (await response.json()) as Reminder;
}

async function change(request: APIRequestContext, { id }: Reminder, step: string, data?: object) {
  expect((await request.post(`/reminders/${id}/${step}`, { data })).status()).toBe(200);
}

/** What the planner and the scheduler do every few seconds. */
async function letServicesWork(request: APIRequestContext) {
  expect((await request.post("/test/work")).status()).toBe(204);
}

const section = (page: Page, name: string) => page.getByRole("region", { name });
const row = (page: Page, title: string) => page.getByRole("listitem").filter({ hasText: title });
const messages = (page: Page) => page.getByRole("status", { name: "Messages" });
const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });

test("reminders are listed by whether they have fired, are to come or are dealt with", async ({
  page,
  request,
}) => {
  await remind(request, "Water the plants", LONG_AGO);
  await letServicesWork(request);
  await remind(request, "Renew the passport", "2099-07-09T08:00:00Z");
  await remind(request, "Practise scales", "2099-01-09T09:00:00Z");
  await change(request, await remind(request, "Ring Mum", "2099-02-01T09:00:00Z"), "complete");
  await change(request, await remind(request, "Buy stamps", "2099-03-01T09:00:00Z"), "cancel");

  await page.goto("/app/reminders");
  await expect(section(page, "Fired").getByRole("listitem")).toHaveText([/Water the plants/]);
  // The first one due is first, and the summer one is on the owner's summer time.
  await expect(section(page, "To come").getByRole("listitem")).toHaveText([
    /Practise scales.*Fri 9 Jan 2099, 09:00.*Quick reminder/,
    /Renew the passport.*Thu 9 Jul 2099, 09:00.*Quick reminder/,
  ]);
  await expect(page.getByText("Ring Mum")).toBeHidden();

  await page.getByText("Dealt with (2)").click();
  await expect(section(page, "Dealt with").getByRole("listitem")).toHaveText([
    /Buy stamps.*Cancelled/,
    /Ring Mum.*Completed/,
  ]);
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);

  // It is still open on the way back from one of them.
  await page.getByRole("link", { name: "Ring Mum" }).click();
  await expect(page.getByRole("heading", { level: 2, name: "Ring Mum" })).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("link", { name: "Ring Mum" })).toBeVisible();
});

test("without reminders each list says so", async ({ page }) => {
  await page.goto("/app/reminders");
  await expect(section(page, "Fired")).toContainText("Nothing is waiting for you.");
  await expect(section(page, "To come")).toContainText("Nothing is to come.");
  await expectAccessible(page);
});

test("a block's reminder is told apart from a quick one", async ({ page, request }) => {
  const task = await request.post("/tasks", {
    data: { title: "Write the essay", duration_minutes: 60 },
  });
  const day = new Date(Date.now() + 48 * 60 * 60 * 1000).toISOString().slice(0, 10);
  await request.patch("/settings", {
    data: { timezone: "UTC" },
  });
  const plan = await request.put(`/day-plans/${day}`, {
    data: {
      day,
      base_version: 0,
      blocks: [
        {
          task_id: ((await task.json()) as { id: string }).id,
          starts_at: `${day}T12:00:00Z`,
          ends_at: `${day}T13:00:00Z`,
        },
      ],
    },
  });
  expect(plan.status(), await plan.text()).toBe(200);
  await letServicesWork(request);

  await page.goto("/app/reminders");
  await expect(row(page, "Write the essay")).toContainText("12:00");
  await expect(row(page, "Write the essay")).toContainText("Announces a block");
  await expect(row(page, "Write the essay")).not.toContainText("Quick reminder");
});

test("a reminder that fires while the list is open moves without a reload", async ({
  page,
  request,
}) => {
  await page.clock.install();
  await remind(request, "Water the plants", LONG_AGO);
  await page.goto("/app/reminders");
  await expect(section(page, "To come")).toContainText("Water the plants");

  await letServicesWork(request);
  await page.clock.fastForward("00:15");
  await expect(section(page, "Fired")).toContainText("Water the plants");
  await expect(section(page, "To come")).not.toContainText("Water the plants");
});

test("a reminder is added on the owner's clock", async ({ page, request }) => {
  await page.goto("/app/reminders");
  await page.getByRole("link", { name: "Add a reminder" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Add a reminder" })).toBeFocused();
  await page.getByLabel("Title").fill("Renew the passport");
  await page.getByLabel("Due").fill("2099-07-09T09:00");
  await page.getByLabel("Notes").fill("Bring two photos");
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
  await button(page, "Add reminder").click();

  await expect(page).toHaveURL("/app/reminders");
  await expect(messages(page)).toContainText("Reminder added");
  await expect(row(page, "Renew the passport")).toContainText("Thu 9 Jul 2099, 09:00");
  expect(await (await request.get("/reminders")).json()).toMatchObject([
    { title: "Renew the passport", due_at: "2099-07-09T08:00:00Z", notes: "Bring two photos" },
  ]);
});

test("trying again after a lost answer adds no second reminder", async ({ page, request }) => {
  await page.goto("/app/reminders/new");
  await page.route("**/reminders", async (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    await route.fetch();
    await route.abort("connectionreset");
  });
  await page.getByLabel("Title").fill("Practise scales");
  await page.getByLabel("Due").fill("2099-01-09T09:00");
  await button(page, "Add reminder").click();
  await expect(page.getByText(CANT_REACH)).toBeVisible();
  await expect(page.getByLabel("Title")).toHaveValue("Practise scales");

  await page.unroute("**/reminders");
  await button(page, "Add reminder").click();
  await expect(section(page, "To come").getByRole("listitem")).toHaveCount(1);
  expect(await (await request.get("/reminders")).json()).toMatchObject([{ notes: null }]);
});

test("a reminder is completed from the list, also after a failure", async ({ page, request }) => {
  await remind(request, "Water the plants", LONG_AGO);
  await remind(request, "Ring Mum", LONG_AGO);
  await letServicesWork(request);
  await page.goto("/app/reminders");
  await page.route("**/complete", (route) => route.abort());
  await button(page, "Complete Ring Mum").click();
  await expect(row(page, "Ring Mum")).toContainText(CANT_REACH);
  await expectNoSidewaysScroll(page);

  await page.unroute("**/complete");
  await button(page, "Complete Ring Mum").press("Enter");
  await expect(messages(page)).toContainText("Reminder completed");
  await expect(section(page, "Fired").getByRole("listitem")).toHaveText([/Water the plants/]);
  await expect(page.getByText("Dealt with (1)")).toBeVisible();
  // Its button is gone, so the focus stays near instead of going back to the top.
  await expect(page.getByRole("heading", { name: "Fired" })).toBeFocused();
});

test("a fired reminder is snoozed, and its history says so", async ({ page, request }) => {
  await remind(request, "Water the plants", LONG_AGO, { notes: "The fern\nThe cactus" });
  await letServicesWork(request);
  await page.goto("/app/reminders");
  await page.getByRole("link", { name: "Water the plants" }).click();

  await expect(page.getByRole("heading", { level: 1, name: "Reminder" })).toBeFocused();
  await expect(page.getByText("The fern")).toBeVisible();
  const history = page.getByRole("list", { name: "History" });
  await expect(history.getByRole("listitem")).toHaveText([/^Added/, /^Fired/]);
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);

  await page.getByLabel("Snooze until").fill("2099-07-09T09:00");
  await button(page, "Snooze").click();
  await expect(messages(page)).toContainText("Reminder snoozed");
  await expect(page.getByText("To come")).toBeVisible();
  await expect(history.getByRole("listitem")).toHaveText([
    /^Added/,
    /^Fired/,
    /^Snoozed until Thu 9 Jul 2099, 09:00/,
  ]);
});

test("snoozing suggests an hour from now and refuses a time that has passed", async ({
  page,
  request,
}) => {
  await request.patch("/settings", { data: { timezone: "Asia/Kolkata" } });
  const { id } = await remind(request, "Water the plants", "2099-01-09T09:00:00Z");
  await page.clock.install({ time: "2099-01-01T10:00:00Z" });
  await page.goto(`/app/reminders/${id}`);
  await expect(page.getByLabel("Snooze until")).toHaveValue("2099-01-01T16:30");

  await page.getByLabel("Snooze until").fill("2026-01-01T09:00");
  await button(page, "Snooze").click();
  await expect(page.getByText("Until: must be in the future.")).toBeVisible();
});

for (const { action, says, status } of [
  { action: "Complete", says: "Reminder completed", status: "Completed" },
  { action: "Cancel reminder", says: "Reminder cancelled", status: "Cancelled" },
]) {
  test(`${action} deals with a reminder for good`, async ({ page, request }) => {
    const { id } = await remind(request, "Water the plants", "2099-01-09T09:00:00Z");
    await page.goto(`/app/reminders/${id}`);
    await button(page, action).press("Enter");
    await expect(messages(page)).toContainText(says);
    await expect(page.getByText(`${status} · Quick reminder`)).toBeFocused();
    await expect(page.getByRole("list", { name: "History" }).getByRole("listitem")).toHaveText([
      /^Added/,
      new RegExp(`^${status}`),
    ]);
    await expect(button(page, "Complete")).toBeHidden();
    await expect(button(page, "Snooze")).toBeHidden();
    await expectAccessible(page);
  });
}

test("a reminder dealt with elsewhere says why it can't be changed", async ({ page, request }) => {
  const reminder = await remind(request, "Water the plants", "2099-01-09T09:00:00Z");
  await page.clock.install();
  await page.goto(`/app/reminders/${reminder.id}`);
  await expect(button(page, "Complete")).toBeVisible();
  await change(request, reminder, "cancel");
  await button(page, "Complete").click();
  await expect(page.getByText("Cannot complete a reminder that is cancelled.")).toBeVisible();
  await page.clock.fastForward("00:15");
  await expect(page.getByText("Cancelled · Quick reminder")).toBeVisible();
});

test("the entry a reminder came from opens from it", async ({ page, request }) => {
  const entry = await request.post("/entries", { data: { text: "The plants look dry" } });
  const entryId = ((await entry.json()) as { id: string }).id;
  const from = await remind(request, "Water the plants", "2099-01-09T09:00:00Z", {
    entry_id: entryId,
  });
  const without = await remind(request, "Ring Mum", "2099-01-09T09:00:00Z");
  const link = page.getByRole("link", { name: "Open the entry it came from" });

  await page.goto(`/app/reminders/${without.id}`);
  await expect(page.getByRole("heading", { level: 2, name: "Ring Mum" })).toBeVisible();
  await expect(link).toBeHidden();

  await page.goto(`/app/reminders/${from.id}`);
  await link.click();
  await expect(page).toHaveURL(`/app/journal/${entryId}`);
});

test("an address without a reminder says so", async ({ page }) => {
  await page.goto("/app/reminders/00000000-0000-4000-8000-000000000000");
  await expect(page.getByText("There is no such reminder.")).toBeVisible();
  await expectAccessible(page);
});
