import type { APIRequestContext, Locator, Page } from "@playwright/test";

import {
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
import { expect, test } from "./support/test.ts";

const SECRET = "https://calendar.example.com/private-s3cret/basic.ics";

/** A calendar file with these events, each an hour long. */
function ics(...events: [title: string, start: string][]): string {
  const lines = events.flatMap(([title, start]) => [
    "BEGIN:VEVENT",
    `UID:${title}`,
    `DTSTART:${start}`,
    "DURATION:PT1H",
    `SUMMARY:${title}`,
    "END:VEVENT",
  ]);
  return ["BEGIN:VCALENDAR", "VERSION:2.0", ...lines, "END:VCALENDAR", ""].join("\r\n");
}

const RECITAL = ics(["Recital", "20270109T150000Z"]);
const file = (content: string) => ({
  name: "family.ics",
  mimeType: "text/calendar",
  buffer: Buffer.from(content),
});
const linkLeadsTo = (request: APIRequestContext, content: string | null) =>
  send(request, "POST", "/test/calendar-link", { content });

const from = (page: Page, source: "link" | "file") =>
  page.getByRole("region", { name: `Import from a ${source}` });
const calendars = (page: Page) =>
  page.getByRole("list", { name: "Imported calendars" }).locator("> li");
const button = (place: Page | Locator, name: string) =>
  place.getByRole("button", { name, exact: true });
const said = (page: Page, text: string) =>
  expect(page.getByRole("status", { name: "Messages" })).toContainText(text);

async function importLink(page: Page, name: string, address = SECRET) {
  await from(page, "link").getByLabel("Name").fill(name);
  await from(page, "link").getByLabel("Link").fill(address);
  await button(page, "Import link").click();
}

async function importFile(page: Page, name: string, content: string) {
  await from(page, "file").getByLabel("Name").fill(name);
  await from(page, "file").getByLabel("File").setInputFiles(file(content));
  await button(page, "Import file").click();
}

test.beforeEach(async ({ request }) => {
  await setClock(request, FRIDAY_MORNING);
  await setZone(request, "Europe/London");
});

test("a calendar is imported from a file", async ({ page }) => {
  await page.goto("/app/calendar/day/2027-01-09");
  await link(page, "Imported calendars").click();
  await expect(heading(page)).toHaveText("Imported calendars");
  await expect(page.getByText("None yet.")).toBeVisible();
  await expectFits(page);
  await importFile(page, "Family", RECITAL);
  await said(page, "“Family” imported");
  await expect(calendars(page)).toContainText(
    "From a file · Last read Fri 8 Jan 2027, 08:00 · Shows events until Sun 9 Jan 2028",
  );
  await expect(from(page, "file").getByLabel("Name")).toHaveValue("");
  await expect(from(page, "file").getByLabel("File")).toHaveValue("");
  await page.goBack();
  await expect(timed(page)).toHaveText("Recital15:00 to 16:00Imported event");
});

/** Another device imports a calendar file. */
const importedAs = (request: APIRequestContext, name: string, content: string) =>
  expect(request.post("/calendars/file", { params: { name }, data: content })).resolves.toBeOK();

test("the forms are drawn below the list only once it is known", async ({ page }) => {
  await page.goto("/app/calendar");
  const answered = Promise.withResolvers<undefined>();
  await page.route("**/calendars", async (route) => {
    await answered.promise;
    await route.continue();
  });
  await link(page, "Imported calendars").click();
  await expect(page.getByText("Loading…")).toBeVisible();
  await expect(from(page, "link")).toBeHidden();
  answered.resolve(undefined);
  await expect(page.getByText("None yet.")).toBeVisible();
  await expect(from(page, "link")).toBeVisible();
});

test("a calendar's file is replaced with a newer one", async ({ page, request }) => {
  await importedAs(request, "Family", RECITAL);
  await page.goto("/app/calendar/imported");
  await calendars(page).getByText("Replace with a newer file").click();
  await calendars(page)
    .getByLabel("Newer file")
    .setInputFiles(file(ics(["Recital", "20270109T170000Z"], ["Party", "20270109T190000Z"])));
  await button(calendars(page), "Replace").click();
  await said(page, "“Family” replaced");
  await expect(calendars(page).getByLabel("Newer file")).toHaveValue("");
  await expect(calendars(page)).toHaveCount(1);
  const day = await openBeside(page, "/app/calendar/day/2027-01-09");
  await expect(timed(day)).toHaveText([
    "Recital17:00 to 18:00Imported event",
    "Party19:00 to 20:00Imported event",
  ]);
});

test("a calendar is imported from a link, which is never shown again", async ({
  page,
  request,
}) => {
  await linkLeadsTo(request, RECITAL);
  await page.goto("/app/calendar/imported");
  await importLink(page, "Work", SECRET.replace("https", "webcal"));
  await said(page, "“Work” imported");
  await expect(from(page, "link").getByLabel("Link")).toHaveValue("");
  await expect(calendars(page)).toContainText("From a link · Last read Fri 8 Jan 2027, 08:00");
  await expect(calendars(page).getByText("Replace with a newer file")).toBeHidden();
  await expectFits(page);
  const beside = await openBeside(page, "/app/calendar/imported");
  await expect(calendars(beside)).toHaveCount(1);
  for (const shown of [page, beside]) expect(await shown.content()).not.toContain("s3cret");
});

test("a link that has stopped working says why, and since when", async ({ page, request }) => {
  await linkLeadsTo(request, RECITAL);
  await send(request, "POST", "/calendars/link", { name: "Work", link: SECRET });
  await linkLeadsTo(request, null);
  await setClock(request, "2027-01-08T09:30:00Z");
  await send(request, "POST", "/test/work");
  await page.goto("/app/calendar/imported");
  const work = calendars(page);
  await expect(work).toContainText("Last read Fri 8 Jan 2027, 08:00");
  await expect(work).toContainText(
    "The link has stopped working: the calendar answered with error 404.",
  );
  await expect(work).toContainText("Last tried Fri 8 Jan 2027, 09:30");
  await expectFits(page);
  const day = await openBeside(page, "/app/calendar/day/2027-01-09");
  await expect(timed(day)).toHaveText("Recital15:00 to 16:00Imported event");
});

test("a link that works again says so", async ({ page, request }) => {
  await linkLeadsTo(request, RECITAL);
  await send(request, "POST", "/calendars/link", { name: "Work", link: SECRET });
  await linkLeadsTo(request, null);
  await setClock(request, "2027-01-08T09:30:00Z");
  await send(request, "POST", "/test/work");
  await page.goto("/app/calendar/imported");
  await expect(calendars(page)).toContainText("stopped working");

  await linkLeadsTo(request, RECITAL);
  await setClock(request, "2027-01-08T10:30:00Z");
  await send(request, "POST", "/test/work");
  const later = calendars(await openBeside(page, "/app/calendar/imported"));
  await expect(later).toContainText("Last read Fri 8 Jan 2027, 10:30");
  await expect(later).not.toContainText("stopped working");
});

test("a saved link goes away even if its name was changed meanwhile", async ({ page, request }) => {
  await linkLeadsTo(request, RECITAL);
  await page.goto("/app/calendar/imported");
  const { promise: asked, resolve: answerNow } = Promise.withResolvers<undefined>();
  await page.route("**/calendars/link", async (route) => {
    await asked;
    await route.continue();
  });
  await importLink(page, "Work");
  await from(page, "link").getByLabel("Name").fill("Club");
  answerNow(undefined);
  await said(page, "“Work” imported");
  await expect(from(page, "link").getByLabel("Link")).toHaveValue("");
  await expect(from(page, "link").getByLabel("Name")).toHaveValue("Club");
});

test("importing again after a lost answer adds no second calendar", async ({ page, request }) => {
  await page.goto("/app/calendar/imported");
  await page.route("**/calendars/file?*", async (route) => {
    // Sent from here, because a test can't read a file on its way out of Safari's engine.
    const answer = await request.post(route.request().url(), { data: RECITAL });
    expect(answer.ok()).toBe(true);
    await route.abort();
  });
  await importFile(page, "Family", RECITAL);
  await expect(from(page, "file").getByText("The assistant can't be reached.")).toBeVisible();
  await page.unroute("**/calendars/file?*");
  await button(page, "Import file").click();
  await said(page, "“Family” imported");
  await expect(calendars(page)).toHaveCount(1);
});

test("a calendar that was removed elsewhere goes when it is replaced", async ({
  page,
  request,
}) => {
  await page.goto("/app/calendar/imported");
  await importFile(page, "Family", RECITAL);
  await said(page, "“Family” imported");
  const [{ id }] = (await (await request.get("/calendars")).json()) as [{ id: string }];
  await send(request, "DELETE", `/calendars/${id}`);
  await calendars(page).getByText("Replace with a newer file").click();
  await calendars(page).getByLabel("Newer file").setInputFiles(file(ics()));
  await expectFits(page);
  await button(calendars(page), "Replace").click();
  await expect(page.getByText("None yet.")).toBeVisible();
});

test("events that couldn't be read are listed, with why", async ({ page, request }) => {
  await importedAs(request, "Family", ics(["Recital", "20270109T150000Z"], ["Broken", "soon"]));
  await page.goto("/app/calendar/imported");
  await calendars(page).getByText("1 event couldn’t be read").click();
  await expect(calendars(page).getByRole("listitem")).toHaveText(/^Broken: .+/);
  await expectFits(page);
});

test("it says how many events couldn't be read", async ({ page, request }) => {
  await importedAs(request, "Club", ics(["One", "soon"], ["Two", "later"]));
  await page.goto("/app/calendar/imported");
  await expect(calendars(page).getByText("2 events couldn’t be read")).toBeVisible();
});

test("what can't be read is refused, and what was typed stays", async ({ page }) => {
  await page.goto("/app/calendar/imported");
  await importLink(page, "Work");
  const address = from(page, "link").getByLabel("Link");
  await expect(address).toBeFocused();
  await expect(address).toHaveAccessibleDescription(/The calendar answered with error 404\./);
  await expect(address).toHaveValue(SECRET);
  await expectFits(page);

  await importFile(page, "Family", "Dear diary");
  await expect(from(page, "file").getByRole("alert")).toHaveText(
    "This isn't a calendar file, or it is damaged.",
  );
  await expect(from(page, "file").getByLabel("Name")).toHaveValue("Family");
  await expect(page.getByText("None yet.")).toBeVisible();
});

test("a file that is too big is refused with the reason", async ({ page }) => {
  await page.goto("/app/calendar/imported");
  await importFile(page, "Family", "x".repeat(10_000_001));
  await expect(from(page, "file").getByRole("alert")).toHaveText(
    "The calendar is too big to import.",
  );
});

test("the same calendar again adds no second one, and says so", async ({ page }) => {
  await page.goto("/app/calendar/imported");
  await importFile(page, "Family", RECITAL);
  await said(page, "“Family” imported");
  await button(page, "Close").click(); // on a phone the message is in front of the button
  await importFile(page, "Family again", RECITAL);
  await said(page, "Already imported, as “Family”");
  await expect(calendars(page)).toHaveCount(1);
});

test("a calendar is removed with its events", async ({ page, request }) => {
  await linkLeadsTo(request, RECITAL);
  await page.goto("/app/calendar/imported");
  await importLink(page, "Work");
  await button(calendars(page), "Remove").click();
  const question = page.getByRole("dialog", { name: "Remove “Work”?" });
  await expect(question).toContainText("To import it again, you need its link.");
  await expectFits(page);
  await question.getByRole("button", { name: "Remove" }).click();
  await said(page, "“Work” removed");
  await expect(page.getByText("None yet.")).toBeVisible();
  const day = await openBeside(page, "/app/calendar/day/2027-01-09");
  await expect(day.getByText("Nothing is on this day.")).toBeVisible();
});

test("an imported event can't be changed, and leads to its calendar", async ({ page }) => {
  await page.goto("/app/calendar/imported");
  await importFile(page, "Family", RECITAL);
  await said(page, "“Family” imported");
  const event = await openBeside(page, "/app/calendar/day/2027-01-09");
  await event.getByRole("link", { name: "Recital" }).click();
  await expect(
    event.getByText("Imported event from the calendar “Family”. It can only be changed there."),
  ).toBeVisible();
  await expect(event.getByRole("main").getByRole("button")).toHaveCount(0);
  await link(event, "Imported calendars").click();
  await expect(calendars(event)).toContainText("Family");
});
