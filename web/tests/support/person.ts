import type { Locator, Page } from "@playwright/test";

import { expectFits, file, heading, link, openBeside, timed } from "./calendar.ts";
import { cards, messages, picture } from "./journal.ts";
import { expect } from "./test.ts";

export interface Planned {
  title: string;
  /** What the clock says when it starts, such as "09:00". */
  at: string;
}

/** What a page says if what its address names isn't there, or isn't theirs. */
const GONE = /no longer in|isn’t waiting|no such|not found/i;

/** An address with the id of something in it, which one account has and nobody else. */
const OF_ONE_THING = /\/[0-9a-f]{8}-[0-9a-f-]{27}(\/|$)/;

/** Someone who uses the app, and only the app, as they would: by its links, forms and buttons. */
export class Person {
  /** Every page seen so far that is about one thing of theirs. */
  private readonly addresses = new Set<string>();

  /** `strange` is what they must never see, since it is someone else's. */
  constructor(
    readonly page: Page,
    private readonly strange: readonly string[],
  ) {}

  /** Checks the page they are on: it is usable, and holds nothing of anyone else's. */
  async look() {
    await expect(this.page.getByText("Loading…")).toHaveCount(0);
    await expect(heading(this.page)).toBeVisible();
    await this.seesNothingStrange();
    await expectFits(this.page);
    const { pathname } = new URL(this.page.url());
    if (OF_ONE_THING.test(pathname)) this.addresses.add(pathname);
  }

  async seesNothingStrange() {
    const all = (await this.page.locator("body").innerText()).toLowerCase();
    expect(this.strange.filter((words) => all.includes(words.toLowerCase()))).toEqual([]);
  }

  async goTo(view: "Journal" | "Calendar" | "Tasks" | "Reminders" | "Settings") {
    const main = this.page.getByRole("navigation", { name: "Main" });
    await main.getByRole("link", { name: view }).click();
    await expect(heading(this.page)).toHaveText(view);
  }

  async press(button: string) {
    await this.page.getByRole("button", { name: button, exact: true }).click();
  }

  /** Follows a link to another page, and waits for that page. */
  async follow(name: string | RegExp) {
    const before = await heading(this.page).innerText();
    await this.page.getByRole("link", { name, exact: true }).click();
    await expect(heading(this.page)).not.toHaveText(before);
  }

  async isTold(message: string) {
    await expect(messages(this.page)).toContainText(message);
  }

  async livesIn(zone: string) {
    await this.goTo("Settings");
    await this.look();
    await this.page.getByLabel("Time zone").selectOption(zone);
    await this.press("Save time zone");
    await this.isTold("Time zone saved");
  }

  /** Writes an entry with a photo, and makes a task of the words in it that name one. */
  async writesOfTask(text: string, task: string, minutes: number) {
    const { page } = this;
    await this.goTo("Journal");
    await this.look();
    await this.follow("Write an entry");
    await page.getByLabel("Text").fill(text);
    await this.look();
    await this.press("Save entry");
    await cards(page).getByRole("link").first().click();
    await page.getByLabel("Add photos").setInputFiles(await picture(page, "photo.jpg"));
    await expect(page.getByRole("button", { name: "Open Photo 1" })).toBeVisible();
    await this.look();

    await this.follow("Make a task or reminder");
    const words = page.getByLabel("Pick the words it comes from");
    await words.focus();
    await words.evaluate((field: HTMLTextAreaElement, sought) => {
      const start = field.value.indexOf(sought);
      field.setSelectionRange(start, start + sought.length);
    }, task);
    await expect(page.getByLabel("Title")).toHaveValue(task);
    await page.getByLabel("How many minutes it takes").fill(minutes.toString());
    await this.look();
    await this.press("Add task");
    await expect(page.getByRole("listitem", { name: task })).toBeVisible();
    await this.look();
  }

  /** From a block's page, says that its task takes longer than thought. */
  async needsLonger(minutes: number) {
    await this.follow("Open its task");
    await this.page.getByLabel("How many minutes it takes").fill(minutes.toString());
    await this.press("Save");
    await this.isTold("Task saved");
    await this.look();
  }

  async addsTask(title: string, minutes: number) {
    await this.goTo("Tasks");
    await this.page.getByLabel("New task").fill(title);
    await this.press("Add task");
    await expect(link(this.page, title)).toBeVisible();
    await this.look();
    await this.follow(title);
    await this.page.getByLabel("How many minutes it takes").fill(minutes.toString());
    await this.press("Save");
    await this.isTold("Task saved");
    await this.look();
  }

  async addsReminder(title: string, due: string) {
    await this.goTo("Reminders");
    await this.follow("Add a reminder");
    await this.page.getByLabel("Title").fill(title);
    await this.page.getByLabel("Due").fill(due);
    await this.look();
    await this.press("Add reminder");
    await this.isTold("Reminder added");
  }

  /** Puts a waiting task into the day that is open. */
  async plans({ title, at }: Planned) {
    await this.follow(`Choose a time for “${title}”`);
    await this.page.getByLabel("Starts at").fill(at);
    await this.look();
    await this.press("Put it in the day");
    await this.isTold(`“${title}” planned`);
    await expect(this.inDay({ title, at })).toBeVisible();
  }

  inDay({ title, at }: Planned) {
    return timed(this.page).filter({ hasText: `${title}${at}` });
  }

  async opens(planned: Planned) {
    await this.inDay(planned).getByRole("link").click();
    await expect(this.page.getByRole("heading", { level: 2 })).toHaveText(planned.title);
  }

  /** Says how a block of today went. Without minutes it never started. */
  async checksIn(
    planned: Planned,
    what: "Done" | "I need more time" | "I didn’t start",
    minutes?: number,
  ) {
    await this.goTo("Calendar");
    await this.opens(planned);
    await this.page.getByLabel("What happened").selectOption(what);
    if (minutes !== undefined) {
      await this.page.getByLabel("Minutes it took").fill(minutes.toString());
    }
    await this.look();
    await this.press("Check in");
    await this.isTold("Check-in saved");
    await this.look();
  }

  async completesTask(title: string) {
    await this.goTo("Tasks");
    await this.press(`Complete ${title}`);
    await expect(this.page.getByRole("button", { name: `Complete ${title}` })).toHaveCount(0);
  }

  /** Looks at everything that is theirs, and finds what they closed this week. */
  async looksBack(closed: string[]) {
    await this.goTo("Tasks");
    await this.page.getByText(/^Closed/).click();
    await expect(this.page.getByRole("list", { name: "Closed" }).getByRole("link")).toHaveText(
      closed,
    );
    await this.look();
    await this.follow("Repeating tasks");
    await this.look();
    await this.goTo("Reminders");
    await this.page.getByText(/^Dealt with/).click();
    await this.look();
    await this.goTo("Journal");
    await this.look();
    await this.follow("Add or change");
    await this.look();
    await this.goTo("Calendar");
    await this.look();
    await this.follow("Weekly events");
    await this.look();
    await this.goTo("Calendar");
    await this.follow(/^Imported/);
    await this.look();
    await this.goTo("Calendar");
    await this.follow("Week");
    await this.look();
    await this.follow("Month");
    await this.look();
    await this.goTo("Settings");
    await this.follow("Your account, and where you are signed in");
    await this.look();
  }

  /** Finds a reminder that has fired, and deals with it. */
  async completesReminder(title: string, due: string) {
    const fired = this.page.getByRole("region", { name: "Fired" });
    await this.goTo("Reminders");
    await expect(fired.getByRole("listitem").filter({ hasText: title })).toContainText(due);
    await this.look();
    await fired.getByRole("link", { name: title }).click();
    await expect(this.page.getByRole("list", { name: "History" })).toContainText("Fired");
    await this.look();
    await this.press("Complete");
    await this.isTold("Reminder completed");
  }

  /** Adds an event of an hour, starting from today in the calendar. */
  async addsEvent(title: string, starts: string) {
    await this.goTo("Calendar");
    await this.follow("Add an event");
    await this.page.getByLabel("Title").fill(title);
    await this.page.getByLabel("Starts").fill(starts);
    await this.look();
    await this.press("Add event");
    await this.isTold("Event added");
  }

  async addsWeeklyEvent(title: string, firstStarts: string) {
    await this.goTo("Calendar");
    await this.follow("Add an event");
    await this.page.getByLabel("Title").fill(title);
    await this.page.getByLabel("Every week").check();
    await this.page.getByLabel("First starts").fill(firstStarts);
    await this.look();
    await this.press("Add event");
    await this.isTold("Event added");
  }

  async importsCalendar(name: string, content: string) {
    const from = this.page.getByRole("region", { name: "Import from a file" });
    await this.goTo("Calendar");
    await this.follow(/^Imported/);
    await from.getByLabel("Name").fill(name);
    await from.getByLabel("File").setInputFiles(file(content));
    await this.look();
    await this.press("Import file");
    await this.isTold(`“${name}” imported`);
    await this.look();
  }

  /** The pages seen that still show something of theirs: a moved block, for one, has a new one. */
  async addressesOfTheirs(): Promise<string[]> {
    const theirs: string[] = [];
    await this.openEach(this.addresses, async (main, address) => {
      if (!GONE.test(await main.innerText())) theirs.push(address);
    });
    return theirs;
  }

  /** Opens addresses that are someone else's. */
  async findsNothingAt(addresses: string[]) {
    await this.openEach(addresses, (main) => expect(main).toContainText(GONE));
  }

  private async openEach(
    addresses: Iterable<string>,
    look: (main: Locator, address: string) => Promise<void>,
  ) {
    const beside = await openBeside(this.page, "/app/");
    for (const address of addresses) {
      await beside.goto(address);
      await expect(heading(beside)).toBeVisible();
      await expect(beside.getByText("Loading…")).toHaveCount(0);
      await look(beside.getByRole("main"), address);
    }
    await beside.close();
  }
}
