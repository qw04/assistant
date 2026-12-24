import type { APIRequestContext, Locator, Page } from "@playwright/test";

import { send } from "./support/send.ts";
import { expect, expectAccessible, expectNoSidewaysScroll, test } from "./support/test.ts";

const DAY = "2027-01-09";
const DAY_PAGE = `/app/calendar/day/${DAY}`;
const FRIDAY_MORNING = "2027-01-08T08:00:00Z";

interface Plan {
  version: number;
  blocks: { id: string; task_id: string; title: string; starts_at: string; ends_at: string }[];
}
const planNow = (request: APIRequestContext) => send<Plan>(request, "GET", `/day-plans/${DAY}`);

/** What the saved plan holds, such as "Scales 09:00 60". */
async function saved(request: APIRequestContext): Promise<string[]> {
  return (await planNow(request)).blocks.map(({ title, starts_at, ends_at }) => {
    const minutes = (Date.parse(ends_at) - Date.parse(starts_at)) / 60_000;
    return `${title} ${starts_at.slice(11, 16)} ${minutes.toString()}`;
  });
}

const at = (clock: string) => `${DAY}T${clock}:00Z`;

async function addTask(request: APIRequestContext, title: string, minutes = 60): Promise<string> {
  const task = { title, duration_minutes: minutes };
  return (await send<{ id: string }>(request, "POST", "/tasks", task)).id;
}

/** Adds a block to the day as another device would, with a new task. */
async function addBlock(
  request: APIRequestContext,
  title: string,
  from: string,
  to: string,
): Promise<string> {
  const task_id = await addTask(request, title);
  const { version, blocks } = await planNow(request);
  const kept = blocks.map(({ task_id, starts_at, ends_at }) => ({ task_id, starts_at, ends_at }));
  const { blocks: now } = await send<Plan>(request, "PUT", `/day-plans/${DAY}`, {
    day: DAY,
    base_version: version,
    blocks: [...kept, { task_id, starts_at: at(from), ends_at: at(to) }],
  });
  return now.find((block) => block.task_id === task_id)?.id ?? "";
}

/** Sets the time for the app and the API. The owner is in London, where it is winter. */
async function itIs(page: Page, request: APIRequestContext, now: string) {
  await send(request, "POST", "/test/clock", { now });
  await page.clock.setFixedTime(now);
}

test.beforeEach(async ({ page, request }) => {
  await itIs(page, request, FRIDAY_MORNING);
  await send(request, "PATCH", "/settings", { timezone: "Europe/London" });
});

async function expectFits(page: Page) {
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
}

const button = (page: Page | Locator, name: string) =>
  page.getByRole("button", { name, exact: true });
const timed = (page: Page) => page.getByRole("list", { name: "With a time" }).getByRole("listitem");
const waiting = (page: Page) =>
  page.getByRole("list", { name: "Waiting for a time" }).getByRole("listitem");
/** Follows the link: loading the page again would lose what the test ran, for the coverage. */
const backToDay = (page: Page) =>
  page.getByRole("link", { name: "Back to Sat 9 Jan 2027" }).click();
const said = (page: Page) => page.getByRole("status", { name: "Messages" });
const alert = (page: Page) => page.getByRole("alert").filter({ hasText: /./ });

async function open(page: Page, title: string) {
  await page.goto(DAY_PAGE);
  await page.getByRole("link", { name: title }).click();
  await expect(page.getByRole("heading", { level: 2 })).toHaveText(title);
}

/** Starts to drag by the grip: with a finger on an iPhone, except in Safari's engine, or the mouse. */
async function pickUp(page: Page, what: Locator, isMobile: boolean) {
  const grip = what.locator("[data-grip]");
  await grip.scrollIntoViewIfNeeded();
  const box = await grip.boundingBox();
  if (!box) throw new Error("there is nothing to drag it by");
  const from = { x: box.x + box.width / 2, y: box.y + box.height / 2 };
  // Playwright can only press, not drag, with a finger. Chromium's own tools can.
  const hasFinger = isMobile && page.context().browser()?.browserType().name() === "chromium";
  const touch = hasFinger ? await page.context().newCDPSession(page) : undefined;
  const point = (type: "touchStart" | "touchMove" | "touchEnd", points: object[]) =>
    touch?.send("Input.dispatchTouchEvent", { type, touchPoints: points as never });
  const moveTo = async (x: number, y: number) => {
    if (touch) await point("touchMove", [{ x, y }]);
    else await page.mouse.move(x, y);
  };
  if (touch) await point("touchStart", [from]);
  else {
    await page.mouse.move(from.x, from.y);
    await page.mouse.down();
  }
  await moveTo(from.x, from.y + 8);
  return {
    from,
    moveTo,
    letGo: async () => {
      if (touch) await point("touchEnd", []);
      else await page.mouse.up();
    },
  };
}

/** Where the day's column shows a time, once the page has scrolled there while dragging. */
async function pointAt(page: Page, clock: string) {
  return page.getByRole("list", { name: "With a time" }).evaluate((column, clock) => {
    const { left, width, top, height } = column.getBoundingClientRect();
    const style = getComputedStyle(column);
    const open = Number(style.getPropertyValue("--open"));
    const close = Number(style.getPropertyValue("--close"));
    const hour = Number(clock.slice(0, 2)) + Number(clock.slice(3)) / 60;
    return { x: left + width / 2, y: top + ((hour - open) / (close - open)) * height };
  }, clock);
}

test("a waiting task is put into a day without dragging", async ({ page, request }) => {
  await addTask(request, "Essay", 45);
  const thesis = await addTask(request, "Thesis", 300);
  await send(request, "PATCH", `/tasks/${thesis}`, { deadline: at("17:00") });
  await page.goto(DAY_PAGE);
  await expect(waiting(page)).toHaveCount(2);
  await expect(waiting(page).last()).toContainText(
    "300 minutes to plan, due Sat 9 Jan 2027, 17:00",
  );
  await expect(waiting(page).first()).toContainText("45 minutes to plan");
  await expectFits(page);

  await page.getByRole("link", { name: "Choose a time for “Thesis”" }).click();
  await expect(page.getByLabel("Minutes")).toHaveValue("90"); // the longest block
  await page.goBack();
  await page.getByRole("link", { name: "Choose a time for “Essay”" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Plan a task on Sat 9 Jan 2027");
  await expect(page.getByLabel("Minutes")).toHaveValue("45");
  await expect(page.getByLabel("Starts at")).toHaveValue(""); // the app picks no time
  await expect(page.getByText("planning hours are 09:00 to 21:00")).toBeVisible();
  await expectFits(page);

  await page.getByLabel("Starts at").fill("10:15");
  await button(page, "Put it in the day").click();
  await expect(page).toHaveURL(DAY_PAGE);
  await expect(said(page)).toContainText("“Essay” planned on Sat 9 Jan 2027");
  await expect(timed(page)).toHaveText("Essay10:15 to 11:00Block");
  await expect(waiting(page)).toHaveCount(1);
  expect(await saved(request)).toEqual(["Essay 10:15 45"]);
});

test("a refused plan says every reason, and the day stays as it was", async ({ page, request }) => {
  await addBlock(request, "Scales", "09:00", "10:00");
  await addTask(request, "Essay");
  await send(request, "POST", "/commitments", {
    title: "Dentist",
    starts_at: at("08:00"),
    ends_at: at("08:45"),
  });
  await page.goto(DAY_PAGE);
  await page.getByRole("link", { name: "Choose a time for “Essay”" }).click();
  await page.getByLabel("Starts at").fill("08:30");
  await page.getByLabel("Minutes").fill("100");
  await button(page, "Put it in the day").click();
  await expect(alert(page)).toHaveText(
    "“Essay” at 08:30 must be inside planning hours, 09:00 to 21:00. " +
      "“Essay” at 08:30 must be at most 90 minutes long. " +
      '“Essay” at 08:30 must not overlap "Dentist", 08:00 to 08:45. ' +
      "“Scales” at 09:00 must start at least 10 minutes after a block.",
  );
  await expect(page.getByLabel("Starts at")).toHaveValue("08:30");
  await expectFits(page);
  expect(await saved(request)).toEqual(["Scales 09:00 60"]);
});

test("a refusal says which other day a block is too close to", async ({ page, request }) => {
  await addBlock(request, "Scales", "19:00", "20:00");
  await addTask(request, "Essay");
  await send(request, "PATCH", "/settings", {
    timezone: "Asia/Kolkata", // where that is on Sunday, from 00:30
    planning_hours: { sunday: { start: "00:00", end: "21:00" } },
  });
  await page.goto("/app/calendar/day/2027-01-10");
  await page.getByRole("link", { name: "Choose a time for “Essay”" }).click();
  await page.getByLabel("Starts at").fill("01:35");
  await button(page, "Put it in the day").click();
  await expect(alert(page)).toHaveText(
    '“Essay” at 01:35 must be at least 10 minutes from "Scales" in the plan for Sat 9 Jan 2027, 00:30 to 01:30.',
  );
  await expectFits(page);
});

test("a day without planning hours says so", async ({ page, request }) => {
  await addTask(request, "Essay");
  await send(request, "PATCH", "/settings", { planning_hours: { saturday: null } });
  await page.goto(DAY_PAGE);
  await page.getByRole("link", { name: "Choose a time for “Essay”" }).click();
  await expect(page.getByText("This weekday has no planning hours.")).toBeVisible();
  await expectFits(page);
});

test("a task that no longer waits can't be put into a day", async ({ page, request }) => {
  const id = await addTask(request, "Essay");
  await send(request, "POST", `/tasks/${id}/complete`);
  await page.goto(`${DAY_PAGE}/add/${id}`);
  await expect(page.getByText("This task isn’t waiting for a time on this day.")).toBeVisible();
  await expectFits(page);
});

test("a day that is over takes no tasks", async ({ page, request }) => {
  await addTask(request, "Essay");
  await page.goto("/app/calendar/day/2027-01-07");
  await expect(page.getByText("Nothing is on this day.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Waiting for a time" })).toBeHidden();
});

test("a block is moved and taken out without dragging", async ({ page, request }) => {
  await addBlock(request, "Scales", "09:00", "10:00");
  await addBlock(request, "Essay", "11:00", "12:00");
  await open(page, "Scales");
  await expect(page.getByLabel("Starts at")).toHaveValue("09:00");
  await expectFits(page);
  await page.getByLabel("Starts at").fill("14:30");
  await page.getByLabel("Minutes").fill("60");
  await button(page, "Move").click();
  await expect(page).toHaveURL(DAY_PAGE);
  await expect(timed(page)).toHaveText(["Essay11:00 to 12:00Block", "Scales14:30 to 15:30Block"]);
  await button(page, "Close").click(); // the message, which covers the end of a phone's screen

  await page.getByRole("link", { name: "Essay" }).click();
  await button(page, "Take it out of the day").click();
  await expect(page).toHaveURL(DAY_PAGE);
  await expect(said(page)).toContainText("“Essay” taken out of Sat 9 Jan 2027");
  await expect(timed(page)).toHaveCount(1);
  await expect(waiting(page)).toContainText("Essay");
  expect(await saved(request)).toEqual(["Scales 14:30 60"]);
});

test("a change made elsewhere meanwhile is never overwritten", async ({ page, request }) => {
  await addBlock(request, "Scales", "09:00", "10:00");
  await open(page, "Scales");
  await addBlock(request, "Essay", "11:00", "12:00");
  await page.getByLabel("Starts at").fill("14:00");
  await button(page, "Move").click();
  await expect(alert(page)).toContainText("changed elsewhere meanwhile, so nothing was saved");
  await expectFits(page);
  expect(await saved(request)).toEqual(["Scales 09:00 60", "Essay 11:00 60"]);

  // It has loaded the day as it is now, so trying again keeps the other change.
  await button(page, "Move").click();
  await expect(page).toHaveURL(DAY_PAGE);
  expect(await saved(request)).toEqual(["Essay 11:00 60", "Scales 14:00 60"]);
});

test("a form says if the day changed elsewhere while it was open", async ({ page, request }) => {
  await addBlock(request, "Scales", "09:00", "10:00");
  await open(page, "Scales");
  await page.getByLabel("Minutes").fill("45");
  await addBlock(request, "Essay", "11:00", "12:00");
  await page.clock.runFor("01:30");
  await expect(page.getByText("changed elsewhere since you opened this")).toBeVisible();
  await expect(page.getByLabel("Minutes")).toHaveValue("45");
  await expectFits(page);
  await button(page, "Move").click();
  await expect(page).toHaveURL(DAY_PAGE);
  expect(await saved(request)).toEqual(["Scales 09:00 45", "Essay 11:00 60"]);
});

test("blocks that no longer fit are taken out together", async ({ page, request }) => {
  await addBlock(request, "Scales", "09:00", "10:00");
  await addBlock(request, "Essay", "10:30", "11:30");
  await addBlock(request, "Laundry", "15:00", "16:00");
  await send(request, "POST", "/commitments", {
    title: "Trip on 2027-99-99",
    starts_at: at("09:00"),
    ends_at: at("12:00"),
  });
  await open(page, "Scales");
  await button(page, "Take it out of the day").click();
  await expect(alert(page)).toHaveText(
    '“Essay” at 10:30 must not overlap "Trip on 2027-99-99", 09:00 to 12:00.',
  );
  await backToDay(page);
  await expect(page.getByText("are refused too: “Scales”, “Essay”.")).toBeVisible();
  await expectFits(page);
  await button(page, "Take them out").click();
  await expect(timed(page)).toHaveCount(2);
  await expect(waiting(page)).toHaveCount(2);
  expect(await saved(request)).toEqual(["Laundry 15:00 60"]);
});

test("trying again after a lost answer plans a task once", async ({ page, request }) => {
  await addTask(request, "Essay");
  await page.goto(DAY_PAGE);
  await page.getByRole("link", { name: "Choose a time for “Essay”" }).click();
  await page.route(`**/day-plans/${DAY}`, async (route) => {
    await route.fetch();
    await route.abort();
  });
  await page.getByLabel("Starts at").fill("10:00");
  await button(page, "Put it in the day").click();
  await expect(alert(page)).toContainText("can't be reached");
  await page.unroute(`**/day-plans/${DAY}`);
  await button(page, "Put it in the day").click();
  await expect(page).toHaveURL(DAY_PAGE);
  expect(await saved(request)).toEqual(["Essay 10:00 60"]);
});

test("a block is pinned and unpinned", async ({ page, request }) => {
  await addBlock(request, "Scales", "09:00", "10:00");
  await open(page, "Scales");
  await button(page, "Pin").press("Enter");
  await expect(page.getByText("Pinned, so a new plan for the day has to keep it")).toBeVisible();
  await expect(button(page, "Move")).toBeHidden(); // until it is unpinned
  await expect(button(page, "Unpin")).toBeFocused();
  await expectFits(page);

  await backToDay(page);
  await expect(timed(page)).toContainText("Pinned");
  await expect(timed(page).locator("[data-grip]")).toHaveCount(0);
  await expectFits(page);
  await page.getByRole("link", { name: "Scales" }).click();
  await button(page, "Unpin").click();
  await expect(button(page, "Move")).toBeVisible();
});

test("a block that left the day meanwhile can't be pinned", async ({ page, request }) => {
  await addBlock(request, "Scales", "09:00", "10:00");
  await open(page, "Scales");
  await send(request, "PUT", `/day-plans/${DAY}`, { day: DAY, base_version: 1, blocks: [] });
  await button(page, "Pin").click();
  await expect(page.getByText("This is no longer in Sat 9 Jan 2027.")).toBeVisible();
});

test("a task is dragged onto the day", async ({ page, request, isMobile }) => {
  await addBlock(request, "Scales", "09:00", "10:00");
  await addTask(request, "Essay", 30);
  await page.goto(DAY_PAGE);
  // So that neither the task nor where it goes is at an edge of the screen, which would scroll.
  await waiting(page)
    .first()
    .evaluate((task) => {
      window.scrollTo(0, window.scrollY + task.getBoundingClientRect().top - 100);
    });
  const drag = await pickUp(page, waiting(page).first(), isMobile);
  await expect(page.getByText("Drop it on the day, at the time you want")).toBeVisible();
  const to = await pointAt(page, "10:16");
  await drag.moveTo(to.x, to.y);
  await expect(page.getByText("Essay, 10:15 to 10:45")).toBeVisible();
  await drag.letGo();
  await expect(said(page)).toContainText("“Essay” planned at 10:15");
  await expect(timed(page)).toHaveText(["Scales09:00 to 10:00Block", "Essay10:15 to 10:45Block"]);
  expect(await saved(request)).toEqual(["Scales 09:00 60", "Essay 10:15 30"]);
});

test("a block is dragged to another time, and out of the day", async ({
  page,
  request,
  isMobile,
}) => {
  await addBlock(request, "Practise scales", "09:00", "10:00");
  await page.goto(DAY_PAGE);
  let drag = await pickUp(page, timed(page), isMobile);
  const [nine, ten] = [await pointAt(page, "09:00"), await pointAt(page, "10:00")];
  await drag.moveTo(drag.from.x, drag.from.y + ten.y - nine.y);
  await expect(page.getByText("Practise scales, 10:00 to 11:00")).toBeVisible();
  await expectFits(page);
  await drag.letGo();
  await expect(timed(page)).toHaveText("Practise scales10:00 to 11:00Block");
  await expect(page).toHaveURL(DAY_PAGE); // letting go doesn't open it

  // Also while the message shows, which on a phone is as wide as it can be with this title.
  await expect(said(page)).toContainText("moved to 10:00");
  drag = await pickUp(page, timed(page), isMobile);
  const out = await page.getByText("Drop here to take it out of the day").boundingBox();
  await drag.moveTo((out?.x ?? 0) + 40, (out?.y ?? 0) + 10);
  await drag.letGo();
  await expect(said(page)).toContainText("“Practise scales” taken out");
  await expect(waiting(page)).toContainText("Practise scales");
  expect(await saved(request)).toEqual([]);
});

test("a refused drag says why, and the block stays", async ({ page, request, isMobile }) => {
  await addBlock(request, "Scales", "09:00", "10:00");
  await addBlock(request, "Essay", "11:00", "12:00");
  await page.goto(DAY_PAGE);
  const drag = await pickUp(page, timed(page).first(), isMobile);
  const [nine, ten] = [await pointAt(page, "09:00"), await pointAt(page, "10:30")];
  await drag.moveTo(drag.from.x, drag.from.y + ten.y - nine.y);
  await drag.letGo();
  await expect(alert(page)).toHaveText(
    "“Essay” at 11:00 must start at least 10 minutes after a block.",
  );
  await expect(alert(page)).toBeInViewport();
  await expect(timed(page)).toHaveText(["Scales09:00 to 10:00Block", "Essay11:00 to 12:00Block"]);
  await expectFits(page);
});

test("a drag is given up with Escape, or by letting go beside the day", async ({
  page,
  request,
  isMobile,
}) => {
  await addBlock(request, "Scales", "09:00", "10:00");
  await page.goto(DAY_PAGE);
  let drag = await pickUp(page, timed(page), isMobile);
  await page.keyboard.press("a");
  await expect(page.getByText("Drop here to take it out of the day")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByText("Drop here to take it out of the day")).toBeHidden();
  await drag.letGo();

  if (!isMobile) {
    // Letting go of the mouse over the block's own link doesn't open it either.
    const link = await page.getByRole("link", { name: "Scales" }).boundingBox();
    await page.mouse.move((link?.x ?? 0) + 40, (link?.y ?? 0) + 15);
    await page.mouse.down();
    await page.mouse.move((link?.x ?? 0) + 40, (link?.y ?? 0) + 30);
    await expect(page.getByText("Drop here to take it out of the day")).toBeVisible();
    await page.keyboard.press("Escape");
    await page.mouse.up();
  }

  drag = await pickUp(page, timed(page), isMobile);
  await drag.moveTo(2, drag.from.y);
  await drag.letGo();
  await expect(page.getByText("Drop here to take it out of the day")).toBeHidden();
  await expect(page).toHaveURL(DAY_PAGE);
  expect((await planNow(request)).version).toBe(1);
});

test("the page scrolls while something is dragged to its edge", async ({
  page,
  request,
  isMobile,
}) => {
  await addBlock(request, "Scales", "09:00", "10:00");
  await page.goto("/app/calendar/month/2027-01");
  await page.getByRole("link", { name: "Sat 9 Jan 2027" }).click();
  const drag = await pickUp(page, timed(page), isMobile);
  const bar = await page.getByText("Drop here to take it out of the day").boundingBox();
  const scrolled = () => page.evaluate(() => window.scrollY);
  const before = await scrolled();
  await drag.moveTo(drag.from.x, (bar?.y ?? 0) - 40);
  await expect.poll(scrolled).toBeGreaterThan(before + 50);
  const lower = await scrolled();
  await drag.moveTo(drag.from.x, 10);
  await expect.poll(scrolled).toBeLessThan(lower);
  await page.goBack(); // leaving the page ends it
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("January 2027");
  await drag.letGo();
  expect((await planNow(request)).version).toBe(1);
});

test("an earlier version of a day is seen and brought back", async ({ page, request }) => {
  await addBlock(request, "Scales", "09:00", "10:00");
  await page.goto(DAY_PAGE);
  await expect(timed(page)).toHaveCount(1);
  await expect(page.getByRole("link", { name: "Earlier versions" })).toBeHidden();
  await send(request, "PUT", `/day-plans/${DAY}`, { day: DAY, base_version: 1, blocks: [] });
  await page.reload();
  await page.getByRole("link", { name: "Earlier versions of this day" }).click();
  await expect(page.getByRole("list", { name: "Versions" }).getByRole("heading")).toHaveText([
    "Version 2",
    "Version 1",
  ]);
  await expect(page.getByText("This is the plan now.")).toBeVisible();
  await expect(page.getByRole("list", { name: "Blocks of version 1" })).toHaveText(
    "09:00 to 10:00: Scales",
  );
  await expectFits(page);

  // Something fixed is there by now, so it is refused.
  const { id } = await send<{ id: string }>(request, "POST", "/commitments", {
    title: "Dentist",
    starts_at: at("09:30"),
    ends_at: at("10:30"),
  });
  await button(page, "Go back to version 1").click();
  await expect(alert(page)).toHaveText(
    'The block at 09:00 must not overlap "Dentist", 09:30 to 10:30.',
  );
  await expectFits(page);
  await send(request, "DELETE", `/commitments/${id}`);
  await button(page, "Go back to version 1").click();
  await expect(page).toHaveURL(DAY_PAGE);
  await expect(said(page)).toContainText("Sat 9 Jan 2027 is back to version 1");
  await expect(timed(page)).toHaveText("Scales09:00 to 10:00Block");
});

test("going back says so if nothing can come back", async ({ page, request }) => {
  await addBlock(request, "Scales", "09:00", "10:00");
  await send(request, "PUT", `/day-plans/${DAY}`, { day: DAY, base_version: 1, blocks: [] });
  await itIs(page, request, at("12:00"));
  await page.goto(`${DAY_PAGE}/versions`);
  await button(page, "Go back to version 1").click();
  await expect(said(page)).toContainText("no other time of version 1 can still come back");
});

test("a block at a time the clock says twice stays there when only its length changes", async ({
  page,
  request,
}) => {
  await send(request, "PATCH", "/settings", {
    planning_hours: { sunday: { start: "00:00", end: "21:00" } },
  });
  await itIs(page, request, "2027-10-30T08:00:00Z");
  const task_id = await addTask(request, "Stars");
  const day = "2027-10-31";
  const block = { task_id, starts_at: `${day}T01:15:00Z`, ends_at: `${day}T02:15:00Z` };
  await send(request, "PUT", `/day-plans/${day}`, { day, base_version: 0, blocks: [block] });
  await page.goto(`/app/calendar/day/${day}`);
  await page.getByRole("link", { name: "Stars" }).click();
  await expect(page.getByLabel("Starts at")).toHaveValue("01:15");
  await page.getByLabel("Minutes").fill("30");
  await button(page, "Move").click();
  await expect(page).toHaveURL(`/app/calendar/day/${day}`);
  const { blocks } = await send<Plan>(request, "GET", `/day-plans/${day}`);
  expect(blocks.map(({ starts_at }) => Date.parse(starts_at))).toEqual([
    Date.parse(block.starts_at),
  ]);
});

test("a day that was never planned has no versions", async ({ page }) => {
  await page.goto(`${DAY_PAGE}/versions`);
  await expect(page.getByText("Nothing was ever planned on this day.")).toBeVisible();
  await expectFits(page);
});

for (const address of ["day/2027-02-30/versions", "day/9/add/1"]) {
  test(`there is no page at calendar/${address}`, async ({ page }) => {
    await page.goto(`/app/calendar/${address}`);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Page not found");
  });
}

test("a block is checked in once it has started", async ({ page, request }) => {
  await addBlock(request, "Scales", "09:00", "10:00");
  await open(page, "Scales");
  await expect(button(page, "Check in")).toBeHidden(); // it hasn't started
  await itIs(page, request, at("10:05"));
  await page.reload();
  await expect(button(page, "Move")).toBeHidden();
  await expect(page.getByLabel("Minutes it took")).toHaveValue("60");
  await expectFits(page);
  await page.getByLabel("Minutes it took").fill("0");
  await button(page, "Check in").click();
  await expect(page.getByLabel("Minutes it took")).toBeFocused();
  await expect(page.getByText("greater than or equal to 1")).toBeVisible();
  await page.getByLabel("Minutes it took").fill("55");
  await button(page, "Check in").click();
  await expect(said(page)).toContainText("Check-in saved");
  await expect(page.getByText("Done. It took 55 minutes. Planned for 60 minutes.")).toBeVisible();
});

test("a check-in is corrected, and the day changed after it", async ({ page, request }) => {
  const scales = await addBlock(request, "Scales", "09:00", "10:00");
  await addBlock(request, "Essay", "10:30", "11:30");
  await itIs(page, request, at("10:05"));
  await send(request, "PUT", `/blocks/${scales}/check-in`, { outcome: "done", actual_minutes: 55 });
  await open(page, "Scales");
  await page.getByLabel("What happened").selectOption("I need more time");
  await expect(page.getByText("This adds no time by itself.")).toBeVisible();
  await button(page, "Correct it").click();
  await expect(page.getByText("Needs more time. It took 55 minutes.")).toBeVisible();

  await page.getByLabel("What happened").selectOption("I didn’t start");
  await expect(page.getByLabel("Minutes it took")).toBeHidden();
  await button(page, "Correct it").click();
  await expect(page.getByText("Didn’t start. Planned for 60 minutes.")).toBeVisible();
  await expect(page.getByText("The day’s plan is out of date because of this")).toBeVisible();
  await expectFits(page);

  // The day has a new version since, which the next change builds on.
  await backToDay(page);
  await expect(timed(page).locator("[data-grip]")).toHaveCount(1); // only what hasn't started
  await expect(waiting(page)).toContainText("Scales"); // again, and above the day on a phone
  await page.getByRole("link", { name: "Essay" }).click();
  await page.getByLabel("Starts at").fill("12:00");
  await button(page, "Move").click();
  await expect(page).toHaveURL(DAY_PAGE);
  expect(await saved(request)).toEqual(["Scales 09:00 60", "Essay 12:00 60"]);
});

test("a check-in is refused if the block has not started for the API", async ({
  page,
  request,
}) => {
  await addBlock(request, "Scales", "09:00", "10:00");
  await page.clock.setFixedTime(at("10:05")); // the device is ahead of the API
  await open(page, "Scales");
  await button(page, "Check in").click();
  await expect(alert(page)).toHaveText("The block hasn't started yet.");
  await expectFits(page);
});
