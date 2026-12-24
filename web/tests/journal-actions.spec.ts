import type { APIRequestContext, Locator, Page } from "@playwright/test";

import { expect, expectAccessible, expectNoSidewaysScroll, test } from "./support/test.ts";

const CANT_REACH = "The assistant can't be reached. Check your connection, then try again.";
const NOT_WAITING = "That didn’t wait for this answer any more. Nothing was changed.";

const TUNER = { kind: "task", title: "Call the tuner" };
const LESSON = { kind: "reminder", title: "Pay for the lesson", due_at: "2027-07-09T12:30:45Z" };

const button = (page: Page | Locator, name: string) =>
  page.getByRole("button", { name, exact: true });
const card = (page: Page, title: string) => page.getByRole("listitem", { name: title });
const messages = (page: Page) => page.getByRole("status", { name: "Messages" });
const words = (page: Page) => page.getByLabel("Pick the words it comes from");

async function written(request: APIRequestContext, text: string): Promise<string> {
  const answer = await request.post("/entries", { data: { text } });
  expect(answer.status()).toBe(201);
  return ((await answer.json()) as { id: string }).id;
}

/** What a reading may find in an entry whose text is "Call the tuner. Pay for the lesson." */
interface FoundThere {
  actions?: { sentence: string; details: object; add_now: boolean }[];
  new_categories?: string[];
}

const TEXT = "Call the tuner. Pay for the lesson.";
const found = (details: { title: string; [detail: string]: unknown }, add_now = false) => ({
  sentence: `${details.title}.`,
  details,
  add_now,
});

/** Submits a reading of an entry, and gives the ids of its actions. */
async function read(request: APIRequestContext, id: string, there: FoundThere): Promise<string[]> {
  const data = { text_version: 1, category_ids: [], new_categories: [], actions: [], ...there };
  const answer = await request.put(`/entries/${id}/reading`, { data });
  expect(answer.status(), await answer.text()).toBe(200);
  return ((await answer.json()) as { actions: { id: string }[] }).actions.map((each) => each.id);
}

async function list(request: APIRequestContext, address: string): Promise<object[]> {
  return (await (await request.get(address)).json()) as object[];
}

async function expectWellMade(page: Page): Promise<void> {
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
}

/** Picks words as a mouse, a finger or the keyboard would: the browser sees a selection. */
async function pick(field: Locator, picked: string): Promise<void> {
  await field.focus();
  await field.evaluate((element: HTMLTextAreaElement, sought) => {
    const start = element.value.indexOf(sought);
    element.setSelectionRange(start, start + sought.length);
  }, picked);
}

/** Where the selection in a field is, counted in characters. */
function selectionIn(field: Locator) {
  return field.evaluate((element: HTMLTextAreaElement) => ({
    from: element.selectionStart,
    to: element.selectionEnd,
    focused: element === document.activeElement,
  }));
}

test.beforeEach(async ({ request }) => {
  await request.patch("/settings", { data: { timezone: "Asia/Kolkata" } });
});

test("words picked in an entry become a task", async ({ page, request }) => {
  const id = await written(request, "A slow day.\nCall the tuner before the exam, and rest.");
  await page.goto(`/app/journal/${id}`);
  await page.getByRole("link", { name: "Make a task or reminder" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toBeFocused();

  await pick(words(page), "Call the tuner");
  await expect(page.getByText("Picked: “Call the tuner”")).toBeVisible();
  await expect(page.getByLabel("Title")).toHaveValue("Call the tuner");
  await page.getByLabel("How many minutes it takes").fill("15");
  await page.getByLabel("Deadline").fill("2027-07-09T18:00");
  await expectWellMade(page);
  await page.getByRole("button", { name: "Add task" }).click();

  await expect(page).toHaveURL(`/app/journal/${id}`);
  const made = page.getByRole("listitem").filter({ hasText: "Call the tuner" });
  await expect(made).toContainText("Due Fri 9 Jul 2027, 18:00");
  await expectWellMade(page);
  expect(await list(request, "/tasks")).toMatchObject([
    {
      title: "Call the tuner",
      duration_minutes: 15,
      deadline: "2027-07-09T12:30:00Z",
      entry_id: id,
    },
  ]);
});

test("words are picked with the keyboard and become a reminder", async ({ page, request }) => {
  const id = await written(request, "Rest today.\nPay for the lesson.");
  await page.goto(`/app/journal/${id}/make`);
  await expect(page.getByText("Nothing is picked yet.")).toBeVisible();
  await expect(button(page, "Add task")).toBeHidden();
  await expectWellMade(page);

  const field = words(page);
  await field.focus();
  await expect.poll(() => selectionIn(field)).toEqual({ from: 0, to: 0, focused: true });
  await field.press("ArrowDown");
  await field.press("Home");
  await expect.poll(() => selectionIn(field)).toEqual({ from: 12, to: 12, focused: true });
  await field.press("Shift+End");
  await expect.poll(() => selectionIn(field)).toEqual({ from: 12, to: 31, focused: true });
  const picked = page.getByRole("status").filter({ hasText: /picked/i });
  await expect(picked).toHaveText("Picked: “Pay for the lesson.”");
  await field.press("ArrowLeft");
  await expect(picked).toHaveText("Picked: “Pay for the lesson.”");

  // Nothing can be changed in it.
  await field.press("ControlOrMeta+a");
  await field.press("Backspace");
  await page.keyboard.type("Buy");
  await page.keyboard.insertText("strings");
  await expect(field).toHaveValue("Rest today.\nPay for the lesson.");
  await pick(field, "Pay for the lesson.");
  await expect(picked).toHaveText("Picked: “Pay for the lesson.”");

  await expect(page.getByLabel("Title")).toHaveValue("Pay for the lesson");
  await page.getByLabel("Title").fill("Pay the teacher");
  await page.getByLabel("What to make").selectOption("reminder");
  await expect(page.getByLabel("Title")).toHaveValue("Pay the teacher");
  await page.getByLabel("Due").fill("2027-07-09T18:00");
  await page.getByLabel("Notes").fill("In cash");
  await expectWellMade(page);
  await button(page, "Add reminder").click();

  await expect(messages(page)).toContainText("Reminder added");
  await expect(card(page, "Pay the teacher")).toContainText("In cash");
  await expect(card(page, "Pay the teacher")).toContainText("Due Fri 9 Jul 2027, 18:00");
  expect(await list(request, "/reminders")).toMatchObject([
    { title: "Pay the teacher", due_at: "2027-07-09T12:30:00Z", notes: "In cash", entry_id: id },
  ]);
});

test("trying again after a lost answer makes one task, as it was last typed", async ({
  page,
  request,
}) => {
  const id = await written(request, "Call the tuner");
  await page.goto(`/app/journal/${id}/make`);
  await page.route("**/actions/*/confirm", (route) => route.abort());
  await button(page, "Add task").click();
  await expect(page.getByText(CANT_REACH)).toBeVisible();
  await expect(page.getByLabel("Title")).toHaveValue("Call the tuner");
  await expectWellMade(page);

  await page.unroute("**/actions/*/confirm");
  await page.getByLabel("Title").fill("Call the piano tuner");
  await button(page, "Add task").click();
  await expect(card(page, "Call the piano tuner")).toBeVisible();
  await expect(page.getByRole("main").getByRole("listitem")).toHaveCount(1);
  expect(await list(request, "/tasks")).toMatchObject([{ title: "Call the piano tuner" }]);
  expect(await list(request, "/actions")).toEqual([]);
});

test("details that are refused can be corrected", async ({ page, request }) => {
  const id = await written(request, "Call the tuner");
  await page.goto(`/app/journal/${id}/make`);
  await page.getByLabel("How many minutes it takes").fill("0");
  await button(page, "Add task").click();
  await expect(page.getByText("Duration minutes: ")).toBeVisible();
  await page.getByLabel("How many minutes it takes").fill("10");
  await button(page, "Add task").click();
  await expect(card(page, "Call the tuner")).toContainText("Task · 10 min");
  expect(await list(request, "/tasks")).toHaveLength(1);
});

test("other words picked after a lost answer take the place of the first", async ({
  page,
  request,
}) => {
  const id = await written(request, `Today:\n${TEXT}`);
  await page.goto(`/app/journal/${id}/make`);
  // Neither try gets to the API at first, then only the adding does.
  await page.route("**/actions", (route) => route.abort());
  await page.route("**/actions/*/confirm", (route) => route.abort());
  await pick(words(page), "Today");
  await button(page, "Add task").click();
  await expect(page.getByText(CANT_REACH)).toBeVisible();
  await page.unroute("**/actions");
  await pick(words(page), "Call the tuner.");
  await button(page, "Add task").click();
  await expect.poll(() => list(request, "/actions")).toHaveLength(1);
  await expect(page.getByText(CANT_REACH)).toBeVisible();

  await page.unroute("**/actions/*/confirm");
  await pick(words(page), "Pay for the lesson.");
  await button(page, "Add task").click();
  await expect(page.getByRole("main").getByRole("listitem")).toHaveCount(1);
  await expect(card(page, "Pay for the lesson")).toBeVisible();
  expect(await list(request, "/tasks")).toHaveLength(1);
  expect(await list(request, "/actions")).toEqual([]);
});

for (const [what, change] of [
  ["details", (page: Page) => page.getByLabel("Title").fill("Something else")],
  ["words", (page: Page) => pick(words(page), "tuner")],
] as const) {
  test(`other ${what} after the task was made are only added if asked again`, async ({
    page,
    request,
  }) => {
    const id = await written(request, "Call the tuner");
    await page.goto(`/app/journal/${id}/make`);
    await page.route("**/actions/*/confirm", async (route) => {
      await route.fetch();
      await route.abort("connectionreset");
    });
    await button(page, "Add task").click();
    await expect(page.getByText(CANT_REACH)).toBeVisible();
    await page.unroute("**/actions/*/confirm");

    await change(page);
    await button(page, "Add task").click();
    await expect(page.getByText("This was already saved, as it was before")).toBeVisible();
    expect(await list(request, "/tasks")).toHaveLength(1);
    await expectWellMade(page);
    await button(page, "Add task").click();
    await expect(page.getByRole("main").getByRole("listitem")).toHaveCount(2);
    expect(await list(request, "/tasks")).toHaveLength(2);
  });
}

test("words that were edited away meanwhile are refused, and the new text shows", async ({
  page,
  request,
}) => {
  const id = await written(request, "Call the tuner");
  await page.goto(`/app/journal/${id}/make`);
  await expect(button(page, "Add task")).toBeVisible();
  await request.patch(`/entries/${id}`, { data: { text: "Call the school" } });
  await button(page, "Add task").click();
  await expect(page.getByText("Sentence is not in the entry's text.")).toBeVisible();
  await expect(words(page)).toHaveValue("Call the school");
  await expectWellMade(page);
});

test("nothing more is made from a deleted entry", async ({ page, request }) => {
  const id = await written(request, "Call the tuner");
  await request.delete(`/entries/${id}`);
  await page.goto(`/app/journal/${id}/make`);
  await expect(page.getByText("nothing more can be made from it")).toBeVisible();
  await expectWellMade(page);
  await page.goto(`/app/journal/${id}`);
  await expect(page.getByText("You deleted this entry.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Make a task or reminder" })).toBeHidden();
});

test("one list has everything that waits, and each is answered there", async ({
  page,
  request,
}) => {
  await page.goto("/app/journal");
  await expect(page.getByText("Nothing written yet.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Waiting for your answer" })).toBeHidden();

  const first = await written(request, TEXT);
  await read(request, first, {
    actions: [
      found({ ...TUNER, duration_minutes: 15, importance: "high", activity: "piano" }),
      found(LESSON),
    ],
    new_categories: ["Piano"],
  });
  const second = await written(request, TEXT);
  await read(request, second, { new_categories: ["Money"] });
  await page.reload();
  await page.getByRole("link", { name: "Waiting for your answer (4)" }).click();
  await expect(card(page, "Call the tuner")).toContainText(
    "Task · 15 min · High importance · piano",
  );
  await expect(card(page, "Pay for the lesson")).toContainText("Due Fri 9 Jul 2027, 18:00");
  await expectWellMade(page);

  await button(card(page, "Call the tuner"), "Add task").click();
  await expect(messages(page)).toContainText("Task added");
  await expect(card(page, "Call the tuner")).toBeHidden();
  // The focus stays at the list, so that the keyboard doesn't start again at the top.
  await expect(page.locator(":focus").getByRole("listitem")).toHaveCount(3);

  await button(card(page, "Pay for the lesson"), "Dismiss").click();
  await expect(card(page, "Pay for the lesson")).toBeHidden();
  await button(card(page, "Piano"), "Add category").click();
  await expect(messages(page)).toContainText("Category added");
  await expect(card(page, "Piano")).toBeHidden();
  await button(card(page, "Money"), "Dismiss").click();
  await expect(page.getByText("Nothing is waiting for your answer.")).toBeVisible();
  await expectWellMade(page);

  expect(await list(request, "/tasks")).toMatchObject([
    { title: "Call the tuner", importance: "high", entry_id: first },
  ]);
  expect(await list(request, "/reminders")).toEqual([]);
  expect(await list(request, "/categories")).toMatchObject([{ name: "Piano" }]);
  expect(await list(request, "/entries")).toMatchObject([
    { id: second, categories: [] },
    { id: first, categories: [{ name: "Piano" }] },
  ]);
});

test("an action is changed before it is confirmed", async ({ page, request }) => {
  const id = await written(request, TEXT);
  await read(request, id, { actions: [found(TUNER), found(LESSON)] });
  await page.goto("/app/journal/waiting");
  const tuner = card(page, "Call the tuner");
  await button(tuner, "Change").click();
  await expect(button(tuner, "Dismiss")).toBeHidden();
  await tuner.getByLabel("Title").fill("Something else");
  await expectWellMade(page);
  await button(tuner, "Leave it as it was").click();
  await expect(tuner).not.toContainText("Something else");

  await button(tuner, "Change").click();
  await expect(tuner.getByLabel("Title")).toHaveValue("Call the tuner");
  await tuner.getByLabel("What to make").selectOption("reminder");
  await tuner.getByLabel("Due").fill("2027-07-10T09:00");
  await button(tuner, "Add reminder").click();
  await expect(tuner).toBeHidden();

  // A time that isn't changed stays as it was, to the second.
  const lesson = card(page, "Pay for the lesson");
  await button(lesson, "Change").click();
  await expect(lesson.getByLabel("Due")).toHaveValue("2027-07-09T18:00");
  await lesson.getByLabel("Title").fill("Pay the teacher");
  await button(lesson, "Add reminder").click();
  await expect(page.getByText("Nothing is waiting for your answer.")).toBeVisible();
  const made = await list(request, "/reminders");
  expect(made).toHaveLength(2);
  expect(made).toContainEqual(
    expect.objectContaining({ title: "Call the tuner", due_at: "2027-07-10T03:30:00Z" }),
  );
  expect(made).toContainEqual(
    expect.objectContaining({ title: "Pay the teacher", due_at: "2027-07-09T12:30:45Z" }),
  );
});

test("a task's own details can be changed first", async ({ page, request }) => {
  const id = await written(request, TEXT);
  const details = { ...TUNER, deadline: "2027-07-09T12:30:45Z", duration_minutes: 15 };
  await read(request, id, { actions: [found(details)] });
  await page.goto(`/app/journal/${id}`);
  const tuner = card(page, "Call the tuner");
  await button(tuner, "Change").click();
  await expect(tuner.getByLabel("Deadline")).toHaveValue("2027-07-09T18:00");
  await tuner.getByLabel("How many minutes it takes").fill("20");
  await tuner.getByLabel("Importance").selectOption("Low");
  await tuner.getByLabel("Activity").fill("phone calls");
  await button(tuner, "Add task").click();
  await expect(tuner).toContainText("Task · 20 min");
  expect(await list(request, "/tasks")).toMatchObject([
    {
      duration_minutes: 20,
      deadline: "2027-07-09T12:30:45Z",
      importance: "low",
      activity: "phone calls",
    },
  ]);
});

test("what was added without asking says so, and can be undone", async ({ page, request }) => {
  const id = await written(request, TEXT);
  await read(request, id, { actions: [found(TUNER, true), found(LESSON, true)] });
  expect(await list(request, "/tasks")).toHaveLength(1);
  await page.goto(`/app/journal/${id}`);
  const tuner = card(page, "Call the tuner");
  await expect(tuner).toContainText("Added without asking you.");
  await expect(tuner.getByRole("link", { name: "Open the task" })).toHaveAttribute(
    "href",
    /^\/app\/tasks\/[-0-9a-f]{36}$/,
  );
  await expect(
    card(page, "Pay for the lesson").getByRole("link", { name: "Open the reminder" }),
  ).toHaveAttribute("href", /^\/app\/reminders\/[-0-9a-f]{36}$/);
  await expectWellMade(page);

  await button(tuner, "Undo").click();
  const question = page.getByRole("dialog", { name: "Undo “Call the tuner”?" });
  await expectWellMade(page);
  await button(question, "Undo").click();
  await expect(messages(page)).toContainText("Undone");
  await expect(tuner).toBeHidden();
  expect(await list(request, "/tasks")).toEqual([]);

  await button(card(page, "Pay for the lesson"), "Undo").click();
  await button(page.getByRole("dialog"), "Undo").click();
  await expect(page.getByText("Nothing yet.")).toBeVisible();
  expect(await list(request, "/reminders")).toMatchObject([{ status: "cancelled" }]);
});

test("an answer that was cut short is finished, and makes one task", async ({ page, request }) => {
  const id = await written(request, TEXT);
  const [action = ""] = await read(request, id, { actions: [found(TUNER)] });
  await request.post(`/test/cut-short/${action}`, { data: { step: "confirm" } });
  expect(await list(request, "/tasks")).toEqual([]);

  await page.goto(`/app/journal/${id}`);
  const tuner = card(page, "Call the tuner");
  await expect(tuner).toContainText("Adding this task was cut short.");
  await expectWellMade(page);
  await button(tuner, "Finish adding").click();
  await expect(button(tuner, "Undo")).toBeVisible();
  await expect(tuner).toBeFocused();
  expect(await list(request, "/tasks")).toHaveLength(1);

  await request.post(`/test/cut-short/${action}`, { data: { step: "undo" } });
  await page.goto("/app/journal/waiting");
  await expect(tuner).toContainText("Undoing this was cut short.");
  await expectWellMade(page);
  await button(tuner, "Finish undoing").click();
  await expect(page.getByText("Nothing is waiting for your answer.")).toBeVisible();
  expect(await list(request, "/tasks")).toEqual([]);
});

test("an answer that breaks off on the server leaves a way to finish it", async ({
  page,
  request,
}) => {
  const id = await written(request, TEXT);
  const [action = ""] = await read(request, id, { actions: [found(TUNER)] });
  await page.route("**/actions/*/confirm", async (route) => {
    await request.post(`/test/cut-short/${action}`, { data: { step: "confirm" } });
    await route.fulfill({ status: 500, body: "Internal Server Error" });
  });
  await page.goto("/app/journal/waiting");
  await button(page, "Add task").click();
  await expect(button(page, "Finish adding")).toBeVisible();
  await page.unroute("**/actions/*/confirm");
  await button(page, "Finish adding").click();
  await expect(page.getByText("Nothing is waiting for your answer.")).toBeVisible();
  expect(await list(request, "/tasks")).toHaveLength(1);
});

test("an answer that didn't arrive can be given again", async ({ page, request }) => {
  const id = await written(request, TEXT);
  await read(request, id, { actions: [found(TUNER)], new_categories: ["Piano"] });
  await page.goto("/app/journal/waiting");
  await expect(page.getByRole("main").getByRole("listitem")).toHaveCount(2);
  await page.route("**/{actions,category-suggestions}/**", (route) => route.abort());
  await button(card(page, "Piano"), "Add category").click();
  await expect(card(page, "Piano")).toContainText(CANT_REACH);
  await button(card(page, "Call the tuner"), "Add task").click();
  await expect(card(page, "Call the tuner")).toContainText(CANT_REACH);
  await expectWellMade(page);

  await page.unroute("**/{actions,category-suggestions}/**");
  await button(card(page, "Piano"), "Add category").click();
  await expect(card(page, "Piano")).toBeHidden();
  await button(card(page, "Call the tuner"), "Add task").click();
  await expect(page.getByText("Nothing is waiting for your answer.")).toBeVisible();
});

test("an answer given on another device first stays", async ({ page, request }) => {
  const id = await written(request, TEXT);
  const [action = ""] = await read(request, id, { actions: [found(TUNER)] });
  await page.goto("/app/journal/waiting");
  await expect(button(page, "Add task")).toBeVisible();
  await request.post(`/actions/${action}/dismiss`);
  await button(page, "Add task").click();
  await expect(messages(page)).toContainText(NOT_WAITING);
  await expect(page.getByText("Nothing is waiting for your answer.")).toBeVisible();
  expect(await list(request, "/tasks")).toEqual([]);
});

test("a list of what waits that can't be loaded says so", async ({ page }) => {
  await page.route("**/actions", (route) => route.abort());
  await page.goto("/app/journal");
  await page.getByRole("link", { name: "Waiting for your answer" }).click();
  await expect(page.getByText(CANT_REACH)).toBeVisible();
  await expectWellMade(page);
});
