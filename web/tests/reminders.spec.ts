import type { APIRequestContext, Page } from "@playwright/test";

import { GATEWAY } from "./support/gateway.ts";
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

async function expectFits(page: Page) {
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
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
  await expectFits(page);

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
  await expectFits(page);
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
  await expectFits(page);
});

test("a reminder that fires while the list is open moves without a reload", async ({
  page,
  request,
}) => {
  await page.clock.install();
  await remind(request, "Water the plants", LONG_AGO);
  await page.goto("/app/reminders");
  await expect(section(page, "To come")).toContainText("Water the plants");

  await page.getByRole("link", { name: "Water the plants" }).focus();
  await letServicesWork(request);
  await page.clock.fastForward("00:15");
  await expect(section(page, "Fired")).toContainText("Water the plants");
  await expect(section(page, "To come")).not.toContainText("Water the plants");
  await expect(page.getByRole("heading", { name: "To come" })).toBeFocused();
});

test("a reminder is added on the owner's clock", async ({ page, request }) => {
  await page.goto("/app/reminders");
  await page.getByRole("link", { name: "Add a reminder" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Add a reminder" })).toBeFocused();
  await page.getByLabel("Title").fill("Renew the passport");
  await page.getByLabel("Due").fill("2099-07-09T09:00");
  await page.getByLabel("Notes").fill("Bring two photos");
  await expectFits(page);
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
  await expectFits(page);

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
  await expectFits(page);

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
  await expectFits(page);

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

test("snoozing suggests an hour after it is due, or after now once that has passed", async ({
  page,
  request,
}) => {
  await request.patch("/settings", { data: { timezone: "Asia/Kolkata" } });
  const { id } = await remind(request, "Water the plants", "2099-01-01T10:00:00Z");
  await page.clock.install({ time: "2099-01-01T08:00:00Z" });
  await page.goto(`/app/reminders/${id}`);
  const until = page.getByLabel("Snooze until");
  await expect(until).toHaveValue("2099-01-01T16:30");

  // The page stays open past the suggested time.
  await page.clock.fastForward("04:00:00");
  await expect(until).toHaveValue("2099-01-01T18:30");
  await button(page, "Snooze").click();
  await expect(messages(page)).toContainText("Reminder snoozed");
  await expect(page.getByText("Due Thu 1 Jan 2099, 18:30")).toBeVisible();
});

test("the suggested time is right when the clocks go back over it", async ({ page, request }) => {
  await request.patch("/settings", { data: { timezone: "Europe/London" } });
  // An hour later the clock says 01:10 for the second time.
  const { id } = await remind(request, "Water the plants", "2027-10-31T00:10:00Z");
  await page.goto(`/app/reminders/${id}`);
  await expect(page.getByLabel("Snooze until")).toHaveValue("2027-10-31T01:10");
  await button(page, "Snooze").click();
  await expect(messages(page)).toContainText("Reminder snoozed");
  expect(await (await request.get(`/reminders/${id}`)).json()).toMatchObject({
    due_at: "2027-10-31T01:10:00Z",
  });
});

test("snoozing to a time that has passed is refused", async ({ page, request }) => {
  const { id } = await remind(request, "Water the plants", "2099-01-09T09:00:00Z");
  await page.goto(`/app/reminders/${id}`);
  await page.getByLabel("Snooze until").fill("2026-01-01T09:00");
  await button(page, "Snooze").click();
  await expect(page.getByText("Until: must be in the future.")).toBeVisible();
  await expectFits(page);
});

test("a slow answer to adding leaves the owner on the page they opened since", async ({ page }) => {
  // Holds the answer back in the page itself, to let it in before the next page is drawn.
  await page.addInitScript(() => {
    const send = window.fetch.bind(window);
    window.fetch = async (...request) => {
      const answer = await send(...request);
      if (answer.status === 201) {
        await new Promise((letIn) => {
          document.addEventListener("let-in", letIn, { once: true });
          document.body.dataset.held = "yes";
        });
      }
      return answer;
    };
  });
  await page.goto("/app/reminders/new");
  await page.getByLabel("Title").fill("Practise scales");
  await page.getByLabel("Due").fill("2099-01-09T09:00");
  await button(page, "Add reminder").click();
  await expect(page.locator("body[data-held]")).toBeAttached();
  await page.getByRole("link", { name: "Tasks" }).evaluate((tasks: HTMLElement) => {
    tasks.click();
    document.dispatchEvent(new Event("let-in"));
  });
  await expect(messages(page)).toContainText("Reminder added");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Tasks");
  await expect(page).toHaveURL("/app/tasks");
});

test("a first load that fails stays on the screen until it is tried again", async ({ page }) => {
  await page.clock.install();
  let asked = 0;
  // Only the API: the page itself is at /app/reminders.
  await page.route(`${GATEWAY.url}/reminders`, async (route) => {
    asked += 1;
    await route.fulfill({ status: 429, json: { detail: "too many requests" } });
  });
  await page.goto("/app/reminders");
  await expect(page.getByText("Too many requests.")).toBeVisible();
  await page.clock.fastForward("01:00");
  expect(asked).toBe(1);

  await page.unroute(`${GATEWAY.url}/reminders`);
  await button(page, "Try again").click();
  await expect(page.getByText("Nothing is to come.")).toBeVisible();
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
    await expectFits(page);
  });
}

test("a reminder dealt with elsewhere says why it can't be changed", async ({ page, request }) => {
  const reminder = await remind(request, "Water the plants", "2099-01-09T09:00:00Z");
  await page.clock.install();
  await page.goto(`/app/reminders/${reminder.id}`);
  await expect(button(page, "Complete")).toBeVisible();
  await change(request, reminder, "cancel");
  await button(page, "Complete").press("Enter");
  await expect(page.getByText("Cannot complete a reminder that is cancelled.")).toBeVisible();
  await expectFits(page);
  await page.clock.fastForward("00:15");
  await expect(page.getByText("Cancelled · Quick reminder")).toBeFocused();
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
  await expect(page.getByText("The plants look dry")).toBeVisible();
});

test("an address without a reminder says so", async ({ page }) => {
  await page.goto("/app/reminders/00000000-0000-4000-8000-000000000000");
  await expect(page.getByText("There is no such reminder.")).toBeVisible();
  await expectFits(page);
});
