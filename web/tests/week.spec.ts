/**
 * Ada in London and Bob in Kolkata live through a week in the app, side by side: Monday 22 to
 * Sunday 28 March 2027. The clocks in London go forward on the Sunday; Kolkata's never change.
 */

import type { Page } from "@playwright/test";

import { expectFits, heading, ics, setClock, timed } from "./support/calendar.ts";
import { Person, type Planned } from "./support/person.ts";
import { send } from "./support/send.ts";
import { expect, otherDevice, test, watch } from "./support/test.ts";

/** Everything Ada names. Bob must never see any of it. */
const HERS = {
  sonata: "Practise the sonata",
  essay: "Draft the essay",
  attic: "Tidy the attic",
  bins: "Put the bins out",
  choir: "Choir rehearsal",
  dentist: "Dentist",
  recording: "Record the sonata",
  email: "ada@example.com",
};
/** Everything Bob names. Ada must never see any of it. */
const HIS = {
  bicycle: "Mend the bicycle",
  gate: "Paint the gate",
  plants: "Water the plants",
  landlord: "Ring the landlord",
  club: "Cricket club",
  match: "Match against Howrah",
  email: "bob@example.com",
};

/** As anyone does, by the app's own pages. */
async function signInAsBob(page: Page) {
  await page.goto("/app/");
  await expect(heading(page)).toHaveText("Sign in");
  await expectFits(page);
  await page.getByRole("link", { name: "Sign in with Google" }).click();
  await page.getByRole("link", { name: "Bob" }).click();
  await expect(heading(page)).toHaveText("Journal");
}

// Or a step that goes wrong would wait for as long as the whole week may take.
test.use({ actionTimeout: 10_000 });

test("two people live through a week", async ({ page, browser, playwright, request }) => {
  test.setTimeout(600_000); // it takes about 4 minutes in Safari's engine, and GitHub is slower
  const bobsDevice = await otherDevice(playwright, "Bob");
  const bobsBrowser = await browser.newContext(); // of the same kind as Ada's
  const bobs = await bobsBrowser.newPage();
  const expectNothingWrong = watch(bobs);
  await signInAsBob(bobs);
  const ada = new Person(page, Object.values(HIS));
  const bob = new Person(bobs, Object.values(HERS));

  await page.goto("/app/");

  /** Time passes, with the planner and the scheduler at work for both, who then open the app. */
  const itIs = async (now: string) => {
    // Once before, as blocks planned since the last time get their reminders within seconds.
    const letServicesWork = () =>
      Promise.all([request, bobsDevice].map((device) => send(device, "POST", "/test/work")));
    await letServicesWork();
    await setClock(request, now);
    await letServicesWork();
    for (const each of [ada, bob]) {
      await each.page.clock.setFixedTime(now);
      await each.goTo("Tasks");
    }
  };

  await test.step("Monday: entries with photos become tasks, planned and done", async () => {
    await itIs("2027-03-22T07:00:00Z"); // 12:30 for Bob
    const sonata = { title: HERS.sonata, at: "09:00" };
    const bicycle = { title: HIS.bicycle, at: "14:00" };
    const start = async (
      who: Person,
      zone: string,
      text: string,
      first: Planned,
      minutes: number,
    ) => {
      await who.livesIn(zone);
      await who.writesOfTask(text, first.title, minutes);
      await who.goTo("Calendar");
      await who.plans(first);
      await who.look();
    };
    await Promise.all([
      start(ada, "Europe/London", `A new term.\n${HERS.sonata} before Sunday.`, sonata, 60),
      start(bob, "Asia/Kolkata", `${HIS.bicycle}, its chain is off.\nThen rest.`, bicycle, 45),
    ]);

    await itIs("2027-03-22T10:15:00Z"); // 15:45 for Bob
    const finish = async (who: Person, { title, at }: Planned, minutes: number) => {
      await who.completesReminder(title, `Mon 22 Mar 2027, ${at}`);
      await who.checksIn({ title, at }, "Done", minutes);
      await who.completesTask(title);
    };
    await Promise.all([finish(ada, sonata, 55), finish(bob, bicycle, 40)]);
  });

  await test.step("Tuesday: Ada's essay overruns", async () => {
    await itIs("2027-03-23T07:00:00Z");
    const essay = { title: HERS.essay, at: "09:00" };
    const attic = { title: HERS.attic, at: "10:40" };
    await ada.addsTask(HERS.essay, 90);
    await ada.addsTask(HERS.attic, 30);
    await ada.addsReminder(HERS.bins, "2027-03-23T19:00");
    await bob.addsReminder(HIS.landlord, "2027-03-23T19:00");
    await ada.goTo("Calendar");
    await ada.plans(essay);
    await ada.plans(attic);

    await itIs("2027-03-23T11:20:00Z");
    await ada.checksIn(essay, "I need more time", 115);
    await ada.needsLonger(240);
    await ada.goTo("Calendar");
    await expect(page.getByRole("region", { name: "Out of date" })).toContainText(
      `"${HERS.essay}" took 115 minutes and ran into "${HERS.attic}"`,
    );
    await ada.look();
    await ada.checksIn(attic, "I didn’t start");
    await ada.goTo("Calendar");
    await ada.plans({ title: HERS.attic, at: "14:00" });
    await expect(page.getByRole("region", { name: "Out of date" })).toBeHidden();

    await itIs("2027-03-23T14:00:00Z"); // 19:30 for Bob, whose reminder is the first to fire
    await bob.completesReminder(HIS.landlord, "Tue 23 Mar 2027, 19:00");
    await ada.goTo("Reminders");
    await page.reload(); // or this could be the list as it was in the morning
    await expect(page.getByRole("region", { name: "To come" })).toContainText(HERS.bins);
    await itIs("2027-03-23T19:05:00Z");
    await ada.checksIn({ title: HERS.attic, at: "14:00" }, "Done", 30);
    await ada.completesTask(HERS.attic);
    await ada.completesReminder(HERS.bins, "Tue 23 Mar 2027, 19:00");
  });

  await test.step("Wednesday: Bob misses a block, and plans it again", async () => {
    await itIs("2027-03-24T07:00:00Z");
    await bob.addsTask(HIS.gate, 60);
    await bob.goTo("Calendar");
    await bob.plans({ title: HIS.gate, at: "15:00" });

    await itIs("2027-03-24T12:00:00Z"); // 17:30 for him
    await bob.checksIn({ title: HIS.gate, at: "15:00" }, "I didn’t start");
    await bob.goTo("Calendar");
    await expect(bobs.getByRole("region", { name: "Out of date" })).toContainText(
      `"${HIS.gate}" didn't start`,
    );
    await bob.look();
    await bob.plans({ title: HIS.gate, at: "19:00" });
    await expect(bobs.getByRole("region", { name: "Out of date" })).toBeHidden();

    await itIs("2027-03-24T14:45:00Z");
    await bob.checksIn({ title: HIS.gate, at: "19:00" }, "Done", 60);
    await bob.completesTask(HIS.gate);
  });

  await test.step("Thursday: fixed and imported events", async () => {
    await itIs("2027-03-25T07:00:00Z");
    const bobImports = async () => {
      await bob.importsCalendar(HIS.club, ics([HIS.match, "20270325T103000Z"]));
      await bob.goTo("Calendar");
      await expect(timed(bobs)).toHaveText(`${HIS.match}16:00 to 17:00Imported event`);
      await bob.opens({ title: HIS.match, at: "16:00" });
      await bob.look();
    };
    const adaIsInterrupted = async () => {
      await ada.goTo("Calendar");
      await ada.plans({ title: HERS.essay, at: "14:00" });
      await ada.addsEvent(HERS.dentist, "2027-03-25T14:15");
      await expect(page.getByRole("region", { name: "Out of date" })).toContainText(
        `"${HERS.essay}" overlaps "${HERS.dentist}"`,
      );
      await ada.look();
      await ada.press("Take it out");
      await ada.plans({ title: HERS.essay, at: "16:00" });
      await ada.opens({ title: HERS.dentist, at: "14:15" });
      await ada.look();
      await ada.addsEvent(HERS.choir, "2027-03-21T17:00", true);
      await ada.follow("Weekly events");
      await ada.follow(HERS.choir);
      await ada.look();
    };
    await Promise.all([bobImports(), adaIsInterrupted()]);
  });

  await test.step("Friday: Ada goes back to an earlier plan", async () => {
    await itIs("2027-03-26T07:00:00Z");
    await ada.goTo("Calendar");
    await ada.plans({ title: HERS.essay, at: "10:00" });
    await ada.opens({ title: HERS.essay, at: "10:00" });
    await page.getByLabel("Starts at").fill("15:00");
    await ada.look();
    await ada.press("Move");
    await expect(ada.inDay({ title: HERS.essay, at: "15:00" })).toBeVisible();
    await ada.follow("Earlier versions of this day");
    await ada.look();
    await ada.press("Go back to version 1");
    await ada.isTold("Fri 26 Mar 2027 is back to version 1");
    await expect(ada.inDay({ title: HERS.essay, at: "10:00" })).toBeVisible();

    await itIs("2027-03-26T11:00:00Z");
    await ada.checksIn({ title: HERS.essay, at: "10:00" }, "Done", 45);
    await ada.completesTask(HERS.essay);
  });

  await test.step("Saturday: Ada plans the day on which the clocks change", async () => {
    await itIs("2027-03-27T10:00:00Z");
    await bob.addsReminder(HIS.plants, "2027-03-28T09:00");
    await ada.addsTask(HERS.recording, 60);
    await ada.goTo("Calendar");
    await ada.follow("Next day");
    await expect(page.getByText("so it has 23 hours")).toBeVisible();
    await ada.plans({ title: HERS.recording, at: "09:00" });
    await ada.look();
  });

  await test.step("Sunday: 09:00 comes an hour sooner for Ada, and not for Bob", async () => {
    await itIs("2027-03-28T03:30:00Z");
    await bob.completesReminder(HIS.plants, "Sun 28 Mar 2027, 09:00");
    await itIs("2027-03-28T07:55:00Z");
    await ada.goTo("Reminders");
    await expect(page.getByRole("region", { name: "To come" })).toContainText(HERS.recording);
    await itIs("2027-03-28T08:00:00Z");
    await ada.completesReminder(HERS.recording, "Sun 28 Mar 2027, 09:00");
    await ada.goTo("Calendar");
    await expect(timed(page)).toHaveText([
      `${HERS.recording}09:00 to 10:00Block`,
      `${HERS.choir}17:00 to 18:00Fixed event`,
    ]);
    await bob.goTo("Calendar");
    await expect(timed(bobs)).toHaveText(`${HIS.plants}09:00Reminder`);
    await expect(bobs.getByText("The clocks change")).toBeHidden();

    await itIs("2027-03-28T09:05:00Z");
    await ada.checksIn({ title: HERS.recording, at: "09:00" }, "Done", 65);
    await ada.completesTask(HERS.recording);
  });

  await test.step("After the week each finds only their own", async () => {
    await Promise.all([
      ada.looksBack([HERS.recording, HERS.essay, HERS.attic, HERS.sonata]),
      bob.looksBack([HIS.gate, HIS.bicycle]),
    ]);
    const [hers, his] = await Promise.all([ada.addressesOfTheirs(), bob.addressesOfTheirs()]);
    for (const view of ["journal", "tasks", "reminders", "calendar"]) {
      expect(hers.join(), "or there is nothing for Bob to try").toContain(`/app/${view}/`);
      expect(his.join(), "or there is nothing for Ada to try").toContain(`/app/${view}/`);
    }
    await Promise.all([ada.findsNothingAt(his), bob.findsNothingAt(hers)]);
    for (const [owner, stranger] of [
      [ada, bob],
      [bob, ada],
    ] as const) {
      expect(owner.photos).toHaveLength(1);
      for (const photo of owner.photos) {
        expect((await owner.page.request.get(photo)).status()).toBe(200);
        expect((await stranger.page.request.get(photo)).status()).toBe(404);
      }
    }
  });
  expectNothingWrong();
  await bobsBrowser.close();
  await bobsDevice.dispose();
});
