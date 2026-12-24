import type { APIRequestContext, Page } from "@playwright/test";

import {
  addEvent,
  expectFits,
  FRIDAY_MORNING,
  heading,
  link,
  openBeside,
  setClock,
  setZone,
  timed,
} from "./support/calendar.ts";
import { send } from "./support/send.ts";
import { expect, expectAccessible, test } from "./support/test.ts";

const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });
const said = (page: Page, text: string) =>
  expect(page.getByRole("status", { name: "Messages" })).toContainText(text);
const nothingHere = (page: Page) => page.getByText("Nothing is on this day.");

test.beforeEach(async ({ request }) => {
  await setClock(request, FRIDAY_MORNING);
  await setZone(request, "Europe/London");
});

test("an event is added from its day", async ({ page }) => {
  await page.goto("/app/calendar/day/2027-07-10");
  await link(page, "Add an event").click();
  await expect(heading(page)).toHaveText("Add an event");
  await expectFits(page);
  await page.getByLabel("Title").fill("Dentist");
  await page.getByLabel("Starts").fill("2027-07-11T14:30");
  await expect(page.getByLabel("Ends")).toHaveValue("2027-07-11T15:30"); // it moves along
  await page.getByLabel("Ends").fill("2027-07-11T14:45");
  await button(page, "Add event").click();
  await said(page, "Event added");
  await expect(page).toHaveURL("/app/calendar/day/2027-07-11");
  await expect(timed(page)).toHaveText("Dentist14:30 to 14:45Fixed event");
});

test("a weekly event is added with a last day", async ({ page }) => {
  await page.goto("/app/calendar/week/2027-01-04");
  await link(page, "Add an event").click();
  await page.getByLabel("Title").fill("Choir");
  await page.getByLabel("Every week").check();
  await page.getByLabel("First starts").fill("2027-01-13T19:00");
  await page.getByLabel("Last day").fill("2027-01-20");
  await expectFits(page);
  await button(page, "Add event").click();
  await expect(timed(page)).toHaveText("Choir19:00 to 20:00Fixed event");
  await page.getByRole("link", { name: "Choir" }).click();
  await expect(page.getByText("Every week, until Wed 20 Jan 2027.")).toBeVisible();
  const week3 = await openBeside(page, "/app/calendar/day/2027-01-27");
  await expect(nothingHere(week3)).toBeVisible();
});

test("the end keeps its distance while a start is typed", async ({ page }) => {
  await page.goto("/app/calendar/day/2027-01-09/new-event");
  await page.getByLabel("Ends").fill("2027-01-10T11:30");
  await page.getByLabel("Starts").fill("");
  await expect(page.getByLabel("Ends")).toHaveValue("2027-01-10T11:30");
  await page.getByLabel("Starts").fill("2027-02-01T09:00");
  await expect(page.getByLabel("Ends")).toHaveValue("2027-02-02T11:30");
  await page.getByLabel("Ends").fill("");
  await page.getByLabel("Starts").fill("2027-03-01T09:00");
  await expect(page.getByLabel("Ends")).toHaveValue("");
});

test("an event that makes no sense is refused, and what was typed stays", async ({ page }) => {
  await page.goto("/app/calendar/day/2027-01-09/new-event");
  await page.getByLabel("Title").fill("Backwards");
  await page.getByLabel("Ends").fill("2027-01-09T08:00");
  await button(page, "Add event").click();
  await expect(page.locator("form").getByRole("alert")).toHaveText("It must end after it starts.");
  await expect(page.getByLabel("Title")).toHaveValue("Backwards");
  await expectFits(page);
});

test("adding again after a lost answer adds no second event", async ({ page, request }) => {
  await page.goto("/app/calendar/day/2027-01-09/new-event");
  await page.getByLabel("Title").fill("Dentist");
  await page.route("**/commitments", async (route) => {
    await route.fetch();
    await route.abort();
  });
  await button(page, "Add event").click();
  await expect(page.getByText("The assistant can't be reached.")).toBeVisible();
  await page.unroute("**/commitments");
  await button(page, "Add event").click();
  await said(page, "Event added");
  expect(await (await request.get("/commitments")).json()).toHaveLength(1);
});

test("a slow answer doesn't take the owner away from where they went", async ({ page }) => {
  await page.goto("/app/calendar/day/2027-01-09/new-event");
  await page.getByLabel("Title").fill("Dentist");
  const { promise: asked, resolve: answerNow } = Promise.withResolvers<undefined>();
  await page.route("**/commitments", async (route) => {
    await asked;
    await route.continue();
  });
  await button(page, "Add event").click();
  await link(page, "Tasks").click();
  await expect(heading(page)).toHaveText("Tasks");
  answerNow(undefined);
  await said(page, "Event added");
  await expect(page).toHaveURL("/app/tasks");
});

test("a weekly event says that a change is for every week, and changes them all", async ({
  page,
  request,
}) => {
  await addEvent(request, "Gym", "2027-01-09T09:00:00Z", "2027-01-09T10:00:00Z", {
    repeats: "weekly",
  });
  await page.goto("/app/calendar/day/2027-01-16");
  await page.getByRole("link", { name: "Gym" }).click();
  await link(page, "Change or delete every week").click();
  await expect(heading(page)).toHaveText("Gym");
  await expect(page.getByText("What you save here changes every week")).toBeVisible();
  await expect(page.getByText("None. Open a week in the calendar to skip it.")).toBeVisible();
  await expectFits(page);

  await button(page, "Save every week").click();
  await said(page, "Nothing to save");
  await page.getByLabel("Title").fill("Swim");
  await page.getByLabel("First starts").fill("2027-01-10T11:00");
  await button(page, "Save every week").click();
  await said(page, "Event saved");
  await expect(heading(page)).toHaveText("Swim");
  for (const day of ["2027-01-10", "2027-01-24"]) {
    const beside = await openBeside(page, `/app/calendar/day/${day}`);
    await expect(timed(beside)).toHaveText("Swim11:00 to 12:00Fixed event");
  }
});

test("a week is skipped and brought back", async ({ page, request }) => {
  await addEvent(request, "Gym", "2027-01-09T09:00:00Z", "2027-01-09T10:00:00Z", {
    repeats: "weekly",
  });
  await page.goto("/app/calendar/day/2027-01-16");
  await page.getByRole("link", { name: "Gym" }).click();
  await expectFits(page);
  await button(page, "Skip this week").click();
  await said(page, "“Gym” skipped this week");
  await expect(page.getByText("It would have started Sat 16 Jan 2027, 09:00.")).toBeVisible();
  await expect(page.getByRole("main").locator(":focus")).toContainText("Skipped this week");
  await expectFits(page);

  await link(page, "Back to Sat 16 Jan 2027").click();
  await expect(nothingHere(page)).toBeVisible();
  await link(page, "Previous day").click();
  await link(page, "Next day").click();
  await page.goBack();
  await page.goBack();
  await page.goBack();
  await button(page, "Bring it back").click();
  await said(page, "“Gym” is back");
  await expect(page.getByText("Sat 16 Jan 2027, 09:00 to 10:00")).toBeVisible();
  await expect(page.getByRole("main").locator(":focus")).toContainText("Every week.");
});

/** A weekly call with two weeks skipped, added when the owner was in another time zone. */
async function addCallFromKolkata(request: APIRequestContext): Promise<string> {
  await setZone(request, "Asia/Kolkata");
  const { id } = await addEvent(
    request,
    "Early call",
    "2027-01-08T20:00:00Z",
    "2027-01-08T21:00:00Z",
    { repeats: "weekly" },
  );
  // On its own clock it starts on Saturdays, but on the owner's new one on Fridays.
  for (const day of ["2027-01-16", "2027-01-23"]) {
    await send(request, "PUT", `/commitments/${id}/skipped-days/${day}`);
  }
  await setZone(request, "Europe/London");
  return id;
}

test("a skipped week can be found and brought back without knowing its day", async ({
  page,
  request,
}) => {
  await addCallFromKolkata(request);
  await addEvent(request, "Dentist", "2027-01-08T10:00:00Z", "2027-01-08T11:00:00Z");
  await page.goto("/app/calendar");
  await link(page, "Weekly events").click();
  const weekly = page.getByRole("list", { name: "Weekly events" }).getByRole("listitem");
  await expect(weekly).toHaveText(
    "Early callFirst Fri 8 Jan 2027, 20:00 to 21:00 · 2 weeks skipped",
  );
  await expectFits(page);
  await link(page, "Early call").click();
  await expect(page.getByText("This event keeps to the clock in Asia/Kolkata.")).toBeVisible();
  await button(page, "Bring it back on Fri 15 Jan 2027").click();
  const skipped = page.getByRole("region", { name: "Skipped weeks" });
  await expect(skipped.getByRole("listitem")).toHaveCount(1);
  await expect(skipped).toBeFocused();
  await expectFits(page);

  await link(page, "All weekly events").click();
  await expect(weekly).toContainText("1 week skipped");
});

test("a skipped week is found by its day on the owner's clock", async ({ page, request }) => {
  const id = await addCallFromKolkata(request);
  await page.goto(`/app/calendar/day/2027-01-22/commitments/${id}`);
  await button(page, "Bring it back").click();
  await expect(page.getByText("Fri 22 Jan 2027, 20:00 to 21:00")).toBeVisible();
  await button(page, "End after this week").click();
  await expect(page.getByText("Every week, until Fri 22 Jan 2027.")).toBeVisible();
  await button(page, "Skip this week").click();
  await expect(page.getByText("It would have started Fri 22 Jan 2027, 20:00.")).toBeVisible();
});

test("a weekly event is ended after a week, and goes on again without a last day", async ({
  page,
  request,
}) => {
  await addEvent(request, "Gym", "2027-01-09T09:00:00Z", "2027-01-09T10:00:00Z", {
    repeats: "weekly",
  });
  await page.goto("/app/calendar/day/2027-01-16");
  await page.getByRole("link", { name: "Gym" }).click();
  await button(page, "End after this week").click();
  await said(page, "“Gym” ends after this week");
  await expect(page.getByText("Every week, until Sat 16 Jan 2027.")).toBeVisible();
  await expect(button(page, "End after this week")).toBeHidden();
  await expect(page.getByRole("main").locator(":focus")).toContainText("Skip this week");

  await link(page, "Change or delete every week").click();
  await expect(page.getByLabel("Last day")).toHaveValue("2027-01-16");
  await page.getByLabel("Last day").fill("");
  await button(page, "Save every week").click();
  await said(page, "Event saved");
  const nextWeek = await openBeside(page, "/app/calendar/day/2027-01-23");
  await expect(timed(nextWeek)).toHaveText("Gym09:00 to 10:00Fixed event");
});

test("an event becomes weekly, and happens once again", async ({ page, request }) => {
  const { id } = await addEvent(request, "Gym", "2027-01-09T09:00:00Z", "2027-01-09T10:00:00Z");
  await page.goto(`/app/calendar/events/${id}`);
  await expect(page.getByText("changes every week")).toBeHidden();
  await page.getByLabel("Every week").check();
  await page.getByLabel("Last day").fill("2027-01-08");
  await button(page, "Save").click();
  await expect(page.getByRole("alert").filter({ hasText: "last day" })).toHaveText(
    "Its last day must not be before its first, 2027-01-09 in Europe/London.",
  );
  await page.getByLabel("Last day").fill("2027-01-30");
  await button(page, "Save").click();
  await expect(page.getByText("What you save here changes every week")).toBeVisible();

  await page.getByLabel("Last day").fill("2027-02-06"); // it no longer counts
  await page.getByLabel("Every week").uncheck();
  await expect(page.getByText("It will happen only once, when it first starts.")).toBeVisible();
  await expectFits(page);
  await button(page, "Save every week").click();
  await link(page, "Back to Sat 9 Jan 2027").click();
  await expect(timed(page)).toHaveText("Gym09:00 to 10:00Fixed event");
  await link(page, "Weekly events").click();
  await expect(page.getByText("None yet.")).toBeVisible();
  await expectAccessible(page);
});

test("an event is deleted once the owner is sure", async ({ page, request }) => {
  await addEvent(request, "Dentist", "2027-01-09T09:00:00Z", "2027-01-09T10:00:00Z");
  const { id } = await addEvent(request, "Gym", "2027-01-09T11:00:00Z", "2027-01-09T12:00:00Z", {
    repeats: "weekly",
  });
  await page.goto("/app/calendar/day/2027-01-09");
  await page.getByRole("link", { name: "Dentist" }).click();
  await link(page, "Change or delete it").click();
  await button(page, "Delete").click();
  const question = page.getByRole("dialog", { name: "Delete “Dentist”?" });
  await expectFits(page);
  await question.getByRole("button", { name: "Keep it" }).click();
  await button(page, "Delete").click();
  await question.getByRole("button", { name: "Delete" }).click();
  await said(page, "“Dentist” deleted");
  await expect(page).toHaveURL("/app/calendar/day/2027-01-09");
  await expect(timed(page)).toHaveCount(1);

  await page.getByRole("link", { name: "Gym" }).click();
  await link(page, "Change or delete every week").click();
  await button(page, "Delete").click();
  const weekly = page.getByRole("dialog", { name: "Delete “Gym”?" });
  await expect(weekly).toContainText("Every week of it leaves your calendar");
  await weekly.getByRole("button", { name: "Delete" }).click();
  await expect(page).toHaveURL("/app/calendar/events");
  const deleted = await openBeside(page, `/app/calendar/events/${id}`);
  await expect(deleted.getByText("This event was deleted.")).toBeVisible();
  await expect(button(deleted, "Delete")).toBeHidden();
});

test("a change to an event that was deleted elsewhere says so", async ({ page, request }) => {
  const { id } = await addEvent(request, "Gym", "2027-01-09T09:00:00Z", "2027-01-09T10:00:00Z", {
    repeats: "weekly",
  });
  await page.goto(`/app/calendar/events/${id}`);
  await page.getByLabel("Title").fill("Swim");
  await send(request, "DELETE", `/commitments/${id}`);
  await button(page, "Save every week").click();
  await expect(page.getByText("This event was deleted.")).toBeVisible();
  await expect(page.getByRole("main").locator(":focus")).toContainText("This event was deleted.");
});

test("a week skipped after what became the last day can't be brought back", async ({
  page,
  request,
}) => {
  const { id } = await addEvent(request, "Gym", "2027-01-09T09:00:00Z", "2027-01-09T10:00:00Z", {
    repeats: "weekly",
  });
  await send(request, "PUT", `/commitments/${id}/skipped-days/2027-01-23`);
  await send(request, "PATCH", `/commitments/${id}`, { last_day: "2027-01-16" });
  await page.goto(`/app/calendar/day/2027-01-23/commitments/${id}`);
  await expect(page.getByText("This is no longer in Sat 23 Jan 2027.")).toBeVisible();
  await link(page, "Back to Sat 23 Jan 2027").click();
  await link(page, "Weekly events").click();
  await expect(page.getByRole("listitem").filter({ hasText: "Gym" })).toHaveText(
    "GymFirst Sat 9 Jan 2027, 09:00 to 10:00, until Sat 16 Jan 2027",
  );
  await link(page, "Gym").click();
  await expect(page.getByText("None. Open a week in the calendar to skip it.")).toBeVisible();

  // Its last week would be on the 17th now, which is after the last day.
  await page.getByLabel("First starts").fill("2027-01-10T09:00");
  await expect(page.getByText("Its last day stays Sat 16 Jan 2027")).toBeVisible();
  await page.getByLabel("Last day").fill("2027-01-17");
  await expect(page.getByText("Its last day stays")).toBeHidden();
});

test("a failed change to a week says so until another works", async ({ page, request }) => {
  const { id } = await addEvent(request, "Gym", "2027-01-09T09:00:00Z", "2027-01-09T10:00:00Z", {
    repeats: "weekly",
  });
  await page.goto(`/app/calendar/day/2027-01-09/commitments/${id}`);
  await page.route("**/skipped-days/*", (route) => route.abort());
  await button(page, "Skip this week").click();
  await expect(page.getByText("The assistant can't be reached.")).toBeVisible();
  await button(page, "End after this week").click();
  await expect(page.getByText("Every week, until Sat 9 Jan 2027.")).toBeVisible();
  await expect(page.getByText("The assistant can't be reached.")).toBeHidden();
});

test("there is no page to add an event on a day that isn't one", async ({ page }) => {
  await page.goto("/app/calendar/day/2027-02-30/new-event");
  await expect(heading(page)).toHaveText("Page not found");
});
