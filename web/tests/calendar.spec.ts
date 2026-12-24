import type { APIRequestContext, Locator, Page } from "@playwright/test";

import {
  addEvent,
  expectFits,
  FRIDAY_MORNING,
  heading,
  ics,
  link,
  setClock,
  setZone,
  timed,
} from "./support/calendar.ts";
import { send } from "./support/send.ts";
import { expect, test } from "./support/test.ts";

const ICS = `BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:trip
DTSTART;VALUE=DATE:20270108
DTEND;VALUE=DATE:20270110
SUMMARY:Trip
END:VEVENT
BEGIN:VEVENT
UID:birthday
DTSTART;VALUE=DATE:20270109
DTEND;VALUE=DATE:20270110
SUMMARY:Ada's birthday
END:VEVENT
BEGIN:VEVENT
UID:recital
DTSTART:20270109T150000Z
DTEND:20270109T160000Z
SUMMARY:Recital
END:VEVENT
END:VCALENDAR
`.replaceAll("\n", "\r\n");

const remind = (request: APIRequestContext, title: string, due_at: string) =>
  send(request, "POST", "/reminders", { title, due_at });

/** Plans a day that has no plan yet, with a new task for each block, and gives the blocks' ids. */
async function plan(
  request: APIRequestContext,
  day: string,
  ...lines: [title: string, starts_at: string, ends_at: string][]
): Promise<string[]> {
  const blocks = [];
  for (const [title, starts_at, ends_at] of lines) {
    const task = await send<{ id: string }>(request, "POST", "/tasks", {
      title,
      duration_minutes: 60,
    });
    blocks.push({ task_id: task.id, starts_at, ends_at });
  }
  const made = await send<{ blocks: { id: string }[] }>(request, "PUT", `/day-plans/${day}`, {
    day,
    base_version: 0,
    blocks,
  });
  return made.blocks.map(({ id }) => id);
}

/** Saturday 9 January 2027 with one of everything, seen from the Friday before. */
async function fillSaturday(request: APIRequestContext): Promise<{ scales: string }> {
  await setClock(request, FRIDAY_MORNING);
  await setZone(request, "Europe/London");
  const [scales = ""] = await plan(request, "2027-01-09", [
    "Practise scales",
    "2027-01-09T09:00:00Z",
    "2027-01-09T10:00:00Z",
  ]);
  await addEvent(request, "Dentist", "2027-01-09T11:00:00Z", "2027-01-09T11:15:00Z");
  await addEvent(request, "Night shift", "2027-01-09T22:00:00Z", "2027-01-10T06:00:00Z", {
    repeats: "weekly",
    last_day: "2027-02-06",
  });
  await remind(request, "Bins out", "2027-01-09T18:30:00Z");
  const imported = await request.post("/calendars/file?name=Family", { data: ICS });
  expect(imported.status()).toBe(201);
  return { scales };
}

const allDay = (place: Page | Locator) =>
  place.getByRole("list", { name: "All day" }).getByRole("listitem");
const weekday = (page: Page, name: string) => page.getByRole("region", { name });
const cell = (page: Page, day: string) =>
  page.getByRole("cell").filter({ has: page.getByRole("link", { name: day, exact: true }) });

async function box(of: Locator) {
  const found = await of.boundingBox();
  if (!found) throw new Error("it isn't shown");
  return found;
}

test("a day shows everything in it, each with its kind and time", async ({ page, request }) => {
  await fillSaturday(request);
  await page.goto("/app/calendar/day/2027-01-09");
  await expect(heading(page)).toHaveText("Sat 9 Jan 2027");
  await expect(timed(page)).toHaveText([
    "Practise scales09:00 to 10:00Block",
    "Dentist11:00 to 11:15Fixed event",
    "Recital15:00 to 16:00Imported event",
    "Bins out18:30Reminder",
    "Night shiftfrom 22:00Fixed event",
  ]);
  await expect(allDay(page)).toHaveCount(2);
  await expect(allDay(page).filter({ hasText: "Trip" })).toHaveText("TripAll-day event");
  await expect(page.getByText("Out of date")).toBeHidden();
  await expectFits(page);
});

test("a week shows each of its days, in columns only where there is room", async ({
  page,
  request,
  isMobile,
}) => {
  await fillSaturday(request);
  await page.goto("/app/calendar/week/2027-01-09");
  await expect(heading(page)).toHaveText("Mon 4 Jan to Sun 10 Jan 2027");
  await expect(page.getByRole("region")).toHaveCount(7);
  await expect(weekday(page, "Mon 4 Jan")).toContainText("Nothing");
  await expect(allDay(weekday(page, "Fri 8 Jan"))).toHaveText("TripAll-day event");
  await expect(timed(weekday(page, "Sat 9 Jan"))).toHaveCount(5);
  await expect(timed(weekday(page, "Sun 10 Jan"))).toHaveText("Night shiftuntil 06:00Fixed event");
  await expect(page.getByRole("list", { name: "What the signs mean" })).toContainText("Reminder");

  const [saturday, sunday] = [
    await box(weekday(page, "Sat 9 Jan")),
    await box(weekday(page, "Sun 10 Jan")),
  ];
  if (isMobile) expect(sunday.y).toBeGreaterThanOrEqual(saturday.y + saturday.height);
  else expect(sunday).toMatchObject({ y: saturday.y, height: saturday.height });
  await expectFits(page);
});

test("a month shows whole weeks, and a day in it opens", async ({ page, request }) => {
  await fillSaturday(request);
  await page.goto("/app/calendar/month/2027-01");
  await expect(heading(page)).toHaveText("January 2027");
  await expect(page.getByRole("cell")).toHaveCount(35); // Mon 28 Dec to Sun 31 Jan
  await expect(cell(page, "Mon 28 Dec 2026")).toBeVisible();
  await expect(cell(page, "Fri 8 Jan 2027").getByRole("listitem")).toHaveText(
    "All-day event: Trip",
  );
  const saturday = cell(page, "Sat 9 Jan 2027").getByRole("listitem");
  await expect(saturday).toHaveCount(4);
  await expect(saturday.nth(2)).toHaveText("Block: Practise scales, 09:00 to 10:00");
  await expect(saturday.last()).toHaveText("+4 more");
  await expectFits(page);

  const day = await box(cell(page, "Sat 9 Jan 2027"));
  await page.mouse.click(day.x + day.width - 4, day.y + day.height - 4); // anywhere in the day
  await expect(page).toHaveURL("/app/calendar/day/2027-01-09");
});

test("times are on the owner's clock, not the device's", async ({ page, request }) => {
  await fillSaturday(request);
  await setZone(request, "Asia/Kolkata");
  await page.goto("/app/calendar/day/2027-01-09");
  await expect(timed(page).filter({ hasText: "Practise scales" })).toContainText("14:30 to 15:30");
  await expect(timed(page).filter({ hasText: "Bins out" })).toHaveCount(0);

  await link(page, "Next day").click();
  await expect(timed(page).filter({ hasText: "Bins out" })).toContainText("00:00"); // 18:30 in London
  await expect(timed(page).filter({ hasText: "Night shift" })).toContainText("03:30 to 11:30");
});

test("a day on which the clocks go forward keeps to the clock", async ({ page, request }) => {
  await setZone(request, "Europe/London");
  await addEvent(request, "Church", "2027-03-21T09:00:00Z", "2027-03-21T10:00:00Z", {
    repeats: "weekly",
  });
  await addEvent(request, "Night bus", "2027-03-28T00:30:00Z", "2027-03-28T02:00:00Z");
  await page.goto("/app/calendar/day/2027-03-28");
  await expect(page.getByText("so it has 23 hours")).toBeVisible();
  await expect(timed(page)).toHaveText([
    "Night bus00:30 to 03:00Fixed event",
    "Church09:00 to 10:00Fixed event",
  ]);
});

test("a day on which the clocks go back shows both times it is half past one", async ({
  page,
  request,
}) => {
  await setZone(request, "Europe/London");
  await remind(request, "First", "2027-10-31T00:30:00Z");
  await remind(request, "Second", "2027-10-31T01:30:00Z");
  await addEvent(request, "Night bus", "2027-10-31T00:45:00Z", "2027-10-31T01:15:00Z");
  await addEvent(request, "Late", "2027-10-31T23:50:00Z", "2027-11-01T00:00:00Z");
  await page.goto("/app/calendar/day/2027-10-31");
  await expect(page.getByText("so it has 25 hours")).toBeVisible();
  await expect(timed(page)).toHaveText([
    "First01:30Reminder",
    "Night bus01:45 to 01:15Fixed event",
    "Second01:30Reminder",
    "Late23:50 to 00:00Fixed event",
  ]);
  await expectNoneCovered(page);
  await expectFits(page);
});

/** Fails if one thing in a day lies over another. */
async function expectNoneCovered(page: Page) {
  const boxes = await Promise.all((await timed(page).all()).map(box));
  for (const [place, one] of boxes.entries()) {
    for (const other of boxes.slice(place + 1)) {
      const apart =
        one.x + one.width <= other.x + 1 ||
        other.x + other.width <= one.x + 1 ||
        one.y + one.height <= other.y + 1 ||
        other.y + other.height <= one.y + 1;
      expect(apart, JSON.stringify([one, other])).toBe(true);
    }
  }
}

test("an event ends at midnight even where the clocks skip it", async ({ page, request }) => {
  await setZone(request, "America/Santiago");
  await addEvent(request, "Party", "2027-09-05T02:00:00Z", "2027-09-05T04:00:00Z");
  await page.goto("/app/calendar/day/2027-09-04");
  await expect(timed(page)).toHaveText("Party22:00 to 01:00Fixed event");
});

test("a weekly event that lasts almost until its next week opens the right one", async ({
  page,
  request,
}) => {
  await setZone(request, "Europe/London");
  await addEvent(request, "On call", "2027-01-04T22:00:00Z", "2027-01-11T06:00:00Z", {
    repeats: "weekly",
  });
  await page.goto("/app/calendar/day/2027-01-11");
  await expect(timed(page)).toHaveText([
    "On calluntil 06:00Fixed event",
    "On callfrom 22:00Fixed event",
  ]);
  await page.getByRole("link", { name: "On call" }).last().click();
  await expect(page.getByText("Mon 11 Jan 2027, 22:00 to Mon 18 Jan 2027, 06:00")).toBeVisible();
  await page.goBack();
  await page.getByRole("link", { name: "On call" }).first().click();
  await expect(page.getByText("Mon 4 Jan 2027, 22:00 to Mon 11 Jan 2027, 06:00")).toBeVisible();
});

test("things at the same time are side by side", async ({ page, request }) => {
  await setZone(request, "Europe/London");
  await addEvent(request, "Fair", "2027-01-09T09:00:00Z", "2027-01-09T12:00:00Z");
  await addEvent(request, "Talk", "2027-01-09T09:30:00Z", "2027-01-09T10:00:00Z");
  await addEvent(request, "Lunch", "2027-01-09T11:00:00Z", "2027-01-09T13:00:00Z");
  await addEvent(request, "Film", "2027-01-09T14:00:00Z", "2027-01-09T16:00:00Z");
  await page.goto("/app/calendar/day/2027-01-09");
  await expect(timed(page)).toHaveCount(4);
  await expectNoneCovered(page);
  await expectFits(page);

  const [fair, talk, lunch, film] = await Promise.all((await timed(page).all()).map(box));
  expect(lunch?.x).toBe(talk?.x); // free again once the talk is over
  expect(film?.width).toBeCloseTo(2 * (fair?.width ?? 0), 0);
  expect(film?.height).toBeCloseTo((2 / 3) * (fair?.height ?? 0), 0);
});

test("a day whose plan is out of date is marked, and says why", async ({ page, request }) => {
  await setClock(request, FRIDAY_MORNING);
  await setZone(request, "Europe/London");
  const [scales] = await plan(
    request,
    "2027-01-09",
    ["Scales", "2027-01-09T09:00:00Z", "2027-01-09T10:00:00Z"],
    ["Essay", "2027-01-09T14:00:00Z", "2027-01-09T15:00:00Z"],
  );
  await setClock(request, "2027-01-09T11:00:00Z");
  await send(request, "PUT", `/blocks/${scales ?? ""}/check-in`, { outcome: "didnt_start" });
  await addEvent(request, "Dentist", "2027-01-09T14:30:00Z", "2027-01-09T15:30:00Z");

  await page.goto("/app/calendar/month/2027-01");
  await expect(page.getByRole("cell").filter({ hasText: "Out of date" })).toHaveCount(1);
  await expect(cell(page, "Sat 9 Jan 2027")).toContainText("Out of date");
  await expectFits(page);

  await page.goto("/app/calendar/week/2027-01-04");
  await expect(page.getByText("Out of date")).toHaveCount(1);
  await expect(weekday(page, "Sat 9 Jan")).toContainText("Out of date");
  await expectFits(page);

  await link(page, "Sat 9 Jan").click();
  const why = page.getByRole("region", { name: "Out of date" });
  await expect(why.getByRole("listitem")).toHaveText([
    '"Essay" overlaps "Dentist"',
    '"Scales" didn\'t start',
  ]);
  await expectFits(page);

  await page.getByRole("link", { name: /^Scales/ }).click();
  await expect(page.getByText("The day’s plan is out of date because of this block")).toBeVisible();
  await expect(page.getByRole("listitem").filter({ hasText: "didn't start" })).toBeVisible();
  await expect(page.getByText("Didn’t start. Planned for 60 minutes.")).toBeVisible();
  await expectFits(page);
});

test("each day, week and month has its own address, which can be reloaded", async ({ page }) => {
  await page.goto("/app/calendar/day/2026-12-31");
  await link(page, "Next day").click();
  await expect(heading(page)).toHaveText("Fri 1 Jan 2027");
  await expect(heading(page)).toBeFocused();
  await expect(page).toHaveURL("/app/calendar/day/2027-01-01");

  await link(page, "Week").click();
  await expect(page).toHaveURL("/app/calendar/week/2026-12-28");
  await link(page, "Previous week").click();
  await expect(page).toHaveURL("/app/calendar/week/2026-12-21");
  await page.reload();
  await expect(heading(page)).toHaveText("Mon 21 Dec to Sun 27 Dec 2026");

  await page.goBack();
  await expect(heading(page)).toHaveText("Mon 28 Dec 2026 to Sun 3 Jan 2027");
  await link(page, "Month").click();
  await expect(page).toHaveURL("/app/calendar/month/2026-12");
  await expect(link(page, "Month")).toHaveAttribute("aria-current", "page");
  await link(page, "Next month").click();
  await expect(page).toHaveURL("/app/calendar/month/2027-01");
  await page.reload();
  await expect(heading(page)).toHaveText("January 2027");
});

test("the calendar opens on the owner's today, and moves on at midnight", async ({
  page,
  request,
}) => {
  await setZone(request, "Europe/London");
  await page.clock.install({ time: new Date("2027-01-09T23:58:30Z") }); // Sunday in Auckland
  await page.goto("/app/calendar");
  await expect(page.getByText("Sat 9 Jan 2027")).toBeVisible();
  await link(page, "Week").click();
  await expect(weekday(page, "Sat 9 Jan")).toContainText("Today");
  await expect(link(page, "Sat 9 Jan")).toHaveAttribute("aria-current", "date");
  await expectFits(page);

  // From the week it is now, the other views open on today and not on Monday.
  await link(page, "Day").click();
  await expect(page).toHaveURL("/app/calendar/day/2027-01-09");
  await link(page, "Next day").click();
  await link(page, "Next day").click();
  await expect(heading(page)).toHaveText("Mon 11 Jan 2027");
  await link(page, "Today").click();
  await expect(page).toHaveURL("/app/calendar");
  await page.clock.runFor("02:00");
  await expect(page.getByText("Sun 10 Jan 2027")).toBeVisible();

  await page.goto("/app/calendar/week");
  await expect(heading(page)).toHaveText("This week");
  await expect(page.getByText("Mon 4 Jan to Sun 10 Jan 2027")).toBeVisible();
  await link(page, "Month").click();
  await link(page, "Next month").click();
  await link(page, "This month").click();
  await expect(heading(page)).toHaveText("This month");
  await expect(link(page, "Sun 10 Jan 2027")).toHaveAttribute("aria-current", "date");
  await expectFits(page);
});

test("a change made elsewhere comes in by itself", async ({ page, request }) => {
  await setZone(request, "Europe/London");
  await page.clock.install({ time: new Date("2027-01-09T12:00:00Z") });
  await page.goto("/app/calendar");
  await expect(page.getByText("Nothing is on this day.")).toBeVisible();
  await addEvent(request, "Dentist", "2027-01-09T14:00:00Z", "2027-01-09T15:00:00Z");
  await page.clock.runFor("01:30");
  await expect(timed(page)).toHaveText("Dentist14:00 to 15:00Fixed event");
});

for (const address of [
  "day/2027-02-30",
  "day/tomorrow",
  "week/9",
  "month/2027-13",
  "day/9/blocks/1",
]) {
  test(`there is no page at calendar/${address}`, async ({ page }) => {
    await page.goto(`/app/calendar/${address}`);
    await expect(heading(page)).toHaveText("Page not found");
  });
}

test("a block opens on a page of its own", async ({ page, request }) => {
  const { scales } = await fillSaturday(request);
  await page.goto("/app/calendar/day/2027-01-09");
  await page.getByRole("link", { name: "Practise scales" }).click();
  await expect(page).toHaveURL(`/app/calendar/day/2027-01-09/blocks/${scales}`);
  await expect(page.getByRole("heading", { level: 2 })).toHaveText("Practise scales");
  await expect(page.getByText("Sat 9 Jan 2027, 09:00 to 10:00")).toBeVisible();
  await expect(page.getByText("Planned for 60 minutes.")).toBeVisible();
  await expect(link(page, "Open its task")).toHaveAttribute("href", /^\/app\/tasks\/[0-9a-f-]+$/);
  await expect(page.getByText("Pinned")).toBeHidden();
  await expectFits(page);

  await send(request, "POST", `/blocks/${scales}/pin`);
  await setClock(request, "2027-01-09T10:30:00Z");
  await send(request, "PUT", `/blocks/${scales}/check-in`, { outcome: "done", actual_minutes: 1 });
  await page.reload();
  await expect(page.getByText("Pinned")).toBeVisible();
  await expect(page.getByText("Done. It took 1 minute. Planned for 60 minutes.")).toBeVisible();
  await link(page, "Back to Sat 9 Jan 2027").click();
  await expect(page).toHaveURL("/app/calendar/day/2027-01-09");
});

test("an event opens on a page of its own, which says where it comes from", async ({
  page,
  request,
}) => {
  await fillSaturday(request);
  await page.goto("/app/calendar/day/2027-01-09");
  await page.getByRole("link", { name: "Night shift" }).click();
  await expect(page.getByText("Sat 9 Jan 2027, 22:00 to Sun 10 Jan 2027, 06:00")).toBeVisible();
  await expect(page.getByText("Fixed event, added by you")).toBeVisible();
  await expect(page.getByText("Every week, until Sat 6 Feb 2027.")).toBeVisible();
  await expectFits(page);

  await page.goBack();
  await page.getByRole("link", { name: "Recital" }).click();
  await expect(page.getByText("Sat 9 Jan 2027, 15:00 to 16:00")).toBeVisible();
  await expect(page.getByText("Imported event from the calendar “Family”.")).toBeVisible();
  await expectFits(page);

  await page.goBack();
  await page.getByRole("link", { name: "Trip" }).click();
  await expect(page.getByText("Fri 8 Jan 2027 to Sat 9 Jan 2027")).toBeVisible();
  await expect(page.getByText("All-day event from the calendar “Family”.")).toBeVisible();
  await expectFits(page);

  await page.goBack();
  await page.getByRole("link", { name: "Ada's birthday" }).click();
  await expect(page.getByRole("main").getByText("Sat 9 Jan 2027", { exact: true })).toBeVisible();
});

test("an event that was deleted meanwhile says so", async ({ page, request }) => {
  await setZone(request, "Europe/London");
  const { id } = await addEvent(request, "Gym", "2027-01-09T09:00:00Z", "2027-01-09T10:00:00Z", {
    repeats: "weekly",
  });
  await page.goto(`/app/calendar/day/2027-01-16/commitments/${id}`);
  await expect(page.getByText("Every week.")).toBeVisible();
  await send(request, "DELETE", `/commitments/${id}`);
  await page.reload();
  await expect(page.getByText("This is no longer in Sat 16 Jan 2027.")).toBeVisible();
  await expectFits(page);
});

test("a block that a change of time zone moved is on the day it is now in", async ({
  page,
  request,
}) => {
  await setClock(request, FRIDAY_MORNING);
  await setZone(request, "Europe/London");
  await plan(request, "2027-01-09", ["Scales", "2027-01-09T19:00:00Z", "2027-01-09T20:00:00Z"]);
  await setZone(request, "Asia/Kolkata");

  await page.goto("/app/calendar/day/2027-01-09");
  await expect(timed(page)).toHaveCount(0);
  await expect(page.getByRole("region", { name: "On another day" })).toContainText(
    "Scales, Sun 10 Jan 2027, 00:30",
  );
  await expectFits(page);
  await link(page, "Next day").click();
  await expect(timed(page)).toHaveText("Scales00:30 to 01:30Block");
  await page.getByRole("link", { name: "Scales" }).click();
  await expect(page.getByText("Sun 10 Jan 2027, 00:30 to 01:30")).toBeVisible();
});

test("an event that goes on for days fills those in the middle", async ({ page, request }) => {
  await setZone(request, "Europe/London");
  await addEvent(request, "Conference", "2027-01-08T09:00:00Z", "2027-01-10T17:00:00Z");
  await page.goto("/app/calendar/day/2027-01-09");
  await expect(timed(page)).toHaveText("Conferencethe whole dayFixed event");
});

/** Another device imports a calendar with 103 events on one day, a minute apart. */
async function importFullDay(request: APIRequestContext) {
  const events = Array.from({ length: 103 }, (_, n): [string, string] => {
    const start = new Date(Date.UTC(2027, 0, 9, 8, n)).toISOString().slice(0, 19);
    return [`Event ${n.toString()}`, `${start.replaceAll(/[-:]/g, "")}Z`];
  });
  const data = ics(...events);
  await expect(
    request.post("/calendars/file", { params: { name: "Full" }, data }),
  ).resolves.toBeOK();
}

test("a day with more events than it can show says so", async ({ page, request }) => {
  await importFullDay(request);
  await page.goto("/app/calendar/day/2027-01-09");
  await expect(page.getByText("too many events to show them all. Left out: 3.")).toBeVisible();
  await expect(timed(page)).toHaveCount(100);
  await expectFits(page);
});

test("a month counts the events that a day leaves out", async ({ page, request }) => {
  await importFullDay(request);
  await page.goto("/app/calendar/month/2027-01");
  await expect(page.getByRole("cell").filter({ hasText: "+100" })).toBeVisible();
  await expectFits(page);
});

test("a week marks a day with more events than it can show", async ({ page, request }) => {
  await importFullDay(request);
  await page.goto("/app/calendar/week/2027-01-04");
  await expect(page.getByText("3 more left out")).toBeVisible();
  await expectFits(page);
});

test("without the owner's time zone the calendar says why it can't show today", async ({
  page,
}) => {
  await page.route("**/settings", (route) => route.abort());
  await page.goto("/app/calendar");
  await expect(page.getByText("The assistant can't be reached.")).toBeVisible();
  await expectFits(page);
  await page.unroute("**/settings");
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("Nothing is on this day.")).toBeVisible();
});
