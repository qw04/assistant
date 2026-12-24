import type { Page } from "@playwright/test";

import { expect, expectAccessible, expectNoSidewaysScroll, signIn, test } from "./support/test.ts";

const heading = (page: Page) => page.getByRole("heading", { level: 1 });
const signInLink = (page: Page) => page.getByRole("link", { name: "Sign in with Google" });
const signOutEverywhereElse = (page: Page) =>
  page.getByRole("button", { name: "Sign out everywhere else" });
const listed = (page: Page) =>
  page.getByRole("list", { name: "Where you are signed in" }).getByRole("listitem");
const noLongerSignedIn = (page: Page) => page.getByText("You are no longer signed in.");

test.describe("without a sign-in", () => {
  test.beforeEach(async ({ context }) => {
    await context.clearCookies();
  });

  for (const address of ["/app/tasks", "/app/settings/account", "/app/journal/nothing?x=1&y=2"]) {
    test(`${address} leads to the sign-in page and then back`, async ({ page }) => {
      await page.goto(address);
      await expect(heading(page)).toHaveText("Sign in");
      await expect(page.getByRole("navigation")).toBeHidden();
      await signInLink(page).click();
      await page.getByRole("link", { name: "Ada" }).click();
      await expect(page.getByRole("navigation")).toBeVisible();
      await expect(page).toHaveURL(address);
    });
  }

  test("the bare address leads to the first page", async ({ page }) => {
    await page.goto("/");
    await signInLink(page).click();
    await page.getByRole("link", { name: "Ada" }).click();
    await expect(heading(page)).toHaveText("Journal");
  });

  test("someone who hasn't been let in is told so, and can use another account", async ({
    page,
  }) => {
    await page.goto("/app/tasks");
    await signInLink(page).click();
    await page.getByRole("link", { name: "Eve" }).click();
    await expect(page.getByText("You haven't been let in to this assistant.")).toBeVisible();
    await expectNoSidewaysScroll(page);
    await expectAccessible(page);

    await signInLink(page).click();
    await page.getByRole("link", { name: "Ada" }).click();
    await expect(heading(page)).toHaveText("Tasks");
  });

  test("cancelling at Google says so", async ({ page }) => {
    await page.goto("/app/");
    await signInLink(page).click();
    await page.getByRole("link", { name: "Cancel" }).click();
    await expect(page.getByText("You cancelled signing in.")).toBeVisible();
  });

  test("a problem without a name still gets a message", async ({ page }) => {
    await page.goto("/app/sign-in?problem=constructor");
    await expect(page.getByText("Signing in didn't work. Try again.")).toBeVisible();
  });
});

test("if the assistant can't be reached, the app says so and can try again", async ({ page }) => {
  await page.route("**/account", (route) => route.abort());
  await page.goto("/app/tasks");
  await expect(page.getByText("The assistant can't be reached.")).toBeVisible();
  await page.unroute("**/account");
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(heading(page)).toHaveText("Tasks");
});

test.describe("when the sign-in ends while you type", () => {
  test.beforeEach(async ({ page, request }) => {
    await page.goto("/app/gallery.html");
    await page.getByLabel("Title").fill("Practise scales");
    await page.getByLabel("Due").fill("2027-07-09T09:00");
    await expect(page.getByRole("list", { name: "Reminders" })).toBeAttached();
    await request.post("/sign-ins/end-others");
    await page.getByRole("button", { name: "Add reminder" }).click();
    await expect(noLongerSignedIn(page)).toBeVisible();
  });

  test("nothing typed is lost, and it can be saved after signing in again", async ({ page }) => {
    await expect(page.getByLabel("Title")).toHaveValue("Practise scales");
    await expectNoSidewaysScroll(page);
    await expectAccessible(page);

    const opening = page.waitForEvent("popup");
    await page.getByRole("link", { name: "Sign in again in a new tab" }).click();
    const tab = await opening;
    await tab.getByRole("link", { name: "Ada" }).click();
    await expect(heading(tab)).toHaveText("You are signed in");
    await expectAccessible(tab);
    await tab.close();

    await expect(noLongerSignedIn(page)).toBeHidden();
    await expect(page.getByLabel("Title")).toHaveValue("Practise scales");
    await expect(page.getByLabel("Due")).toHaveValue("2027-07-09T09:00");
    await page.getByRole("button", { name: "Add reminder" }).click();
    await expect(page.getByRole("list", { name: "Reminders" })).toContainText("Practise scales");
  });

  test("someone else who signs in doesn't see the page", async ({ page, context }) => {
    await signIn(context.request, "Bob");
    const tab = await context.newPage();
    await tab.goto("/app/signed-in"); // any page of the app tells the others
    await expect(heading(page)).toHaveText("Someone else is signed in");
    await expect(page.getByText("You are now signed in as bob@example.com")).toBeVisible();
    await expect(page.getByLabel("Title")).toHaveCount(0);
    await expectNoSidewaysScroll(page);
    await expectAccessible(page);

    await page.getByRole("button", { name: "Load again" }).click();
    await expect(heading(page)).toHaveText("Shared parts");
    await expect(page.getByLabel("Title")).toHaveValue("");
  });
});

test.describe("an entry that isn't saved yet", () => {
  const typed = "Nobody else may read this";
  const text = (page: Page) => page.getByLabel("Text");

  test.beforeEach(async ({ page }) => {
    await page.goto("/app/journal/write");
    await text(page).fill(typed);
  });

  test("waits for whoever typed it to sign in again", async ({ page, context, request }) => {
    await request.post("/sign-ins/end-others");
    await page.reload();
    await expect(heading(page)).toHaveText("Sign in");
    await signIn(context.request);
    await page.goto("/app/journal/write");
    await expect(text(page)).toHaveValue(typed);
  });

  test("is gone once someone else signs in in its tab", async ({ page, context, request }) => {
    await request.post("/sign-ins/end-others");
    await page.reload();
    await expect(heading(page)).toHaveText("Sign in");
    for (const who of ["Bob", "Ada"] as const) {
      await signIn(context.request, who);
      await page.goto("/app/journal/write");
      await expect(text(page)).toHaveValue("");
    }
  });

  test("can't be saved as someone else's, but comes back", async ({ page, context }) => {
    await signIn(context.request, "Bob"); // and no page says so
    await page.getByRole("button", { name: "Save entry" }).click();
    await expect(heading(page)).toHaveText("Someone else is signed in");
    await expect(page.getByText(typed)).toHaveCount(0);
    expect(await (await context.request.get("/entries")).json()).toEqual([]);

    await signIn(context.request);
    const tab = await context.newPage();
    await tab.goto("/app/signed-in");
    await expect(text(page)).toHaveValue(typed);
    await page.getByRole("button", { name: "Save entry" }).click();
    await expect(page.getByRole("main").getByRole("listitem")).toContainText(typed);
  });
});

test("losing the connection too doesn't look like being signed in", async ({
  page,
  context,
  request,
}) => {
  await page.goto("/app/settings/account");
  await expect(listed(page)).toHaveCount(2);
  await request.post("/sign-ins/end-others");
  await signOutEverywhereElse(page).click();
  await expect(noLongerSignedIn(page)).toBeVisible();

  let tries = 0;
  await page.route("**/account", (route) => {
    tries += 1;
    return route.abort();
  });
  const tab = await context.newPage();
  await tab.goto("/app/");
  await tab.evaluate(() => {
    new BroadcastChannel("sign-ins").postMessage("signed in");
  });
  await expect.poll(() => tries).toBeGreaterThan(1);
  await expect(noLongerSignedIn(page)).toBeVisible();
});

test("the page to close after signing in again", async ({ page }) => {
  await page.goto("/app/signed-in");
  await expect(heading(page)).toHaveText("You are signed in");
  await expect(page.getByText("Close this tab")).toBeVisible();
});

test("the API's docs send requests as whoever is signed in", async ({ page }) => {
  await page.goto("/docs");
  await page.getByRole("button", { name: "GET /account Read Account" }).click();
  await page.getByRole("button", { name: "Try it out" }).click();
  await page.getByRole("button", { name: "Execute" }).click();
  await expect(page.getByText('"email": "ada@example.com"').first()).toBeVisible();
});

test("the account page shows who and where you are signed in", async ({ page, request }) => {
  await signIn(request); // a third sign-in
  await page.goto("/app/settings");
  await page.getByRole("link", { name: "Your account" }).click();
  await expect(page.getByText("Signed in with Google as Ada, ada@example.com")).toBeVisible();
  await expect(listed(page)).toHaveCount(3);
  await expect(listed(page).filter({ hasText: "This browser" })).toHaveCount(1);
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);

  await listed(page).getByRole("button").first().click();
  await expect(listed(page)).toHaveCount(2);
  await expect(page.getByRole("status", { name: "Messages" })).toContainText("signed out");
  await expect(page.getByRole("heading", { name: "Where you are signed in" })).toBeFocused();

  // On a phone the message covers what is at the bottom until it is closed.
  await page.getByRole("button", { name: "Close" }).click();
  await signOutEverywhereElse(page).click();
  await expect(listed(page)).toHaveCount(1);
  await expect(signOutEverywhereElse(page)).toBeHidden();
  expect((await request.get("/account")).status()).toBe(401);
});

test("signing out leads to the sign-in page and leaves nothing behind", async ({ page }) => {
  await page.goto("/app/journal/write");
  await page.getByLabel("Text").fill("Dear diary");
  await page.goto("/app/settings/account");
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(heading(page)).toHaveText("Sign in");
  expect(await page.evaluate(() => JSON.stringify(sessionStorage))).not.toContain("Dear diary");
  await page.goBack();
  await expect(heading(page)).toHaveText("Sign in");
  await expect(page.getByText("ada@example.com")).toBeHidden();
});

test("the API's docs can't be used for whoever signs in after", async ({ page, context }) => {
  await page.goto("/docs");
  await page.getByRole("button", { name: "GET /account Read Account" }).click();
  await page.getByRole("button", { name: "Try it out" }).click();
  await signIn(context.request, "Bob"); // and no page says so
  await page.getByRole("button", { name: "Execute" }).click();
  await expect(page.getByText("this page was opened by another account").first()).toBeVisible();

  const tab = await context.newPage();
  await tab.goto("/app/signed-in");
  await expect(page.getByRole("button", { name: "Execute" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "GET /account Read Account" })).toBeVisible();
});

test("signing out also clears a tab that waits on the sign-in page", async ({
  page,
  context,
  request,
}) => {
  const waiting = await context.newPage();
  await waiting.goto("/app/journal/write");
  await waiting.getByLabel("Text").fill("Dear diary");
  await request.post("/sign-ins/end-others");
  await waiting.reload();
  await expect(heading(waiting)).toHaveText("Sign in");

  await signIn(context.request);
  await page.goto("/app/settings/account");
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(heading(page)).toHaveText("Sign in");
  await expect
    .poll(() => waiting.evaluate(() => JSON.stringify(sessionStorage)))
    .not.toContain("Dear diary");
});

test("a message goes with the page it was about", async ({ page, context }) => {
  await page.goto("/app/tasks");
  await page.getByLabel("New task").fill("Buy a ring");
  await page.getByRole("button", { name: "Add task" }).click();
  await page.getByRole("button", { name: "Complete Buy a ring" }).click();
  const message = page.getByRole("status", { name: "Messages" });
  await expect(message).toContainText("Buy a ring");
  await signIn(context.request, "Bob");
  const tab = await context.newPage();
  await tab.goto("/app/signed-in");
  await expect(heading(page)).toHaveText("Someone else is signed in");
  await expect(page.getByText("Buy a ring")).toHaveCount(0);
});

test("signing out reaches every tab", async ({ page, context }) => {
  const journal = await context.newPage();
  await journal.goto("/app/journal/write");
  await journal.getByLabel("Text").fill("Dear diary");
  const docs = await context.newPage();
  await docs.goto("/docs");
  await docs.getByRole("button", { name: "GET /account Read Account" }).click();
  await docs.getByRole("button", { name: "Try it out" }).click();
  await docs.getByRole("button", { name: "Execute" }).click();
  await expect(docs.getByText('"email": "ada@example.com"').first()).toBeVisible();

  await page.goto("/app/settings/account");
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(heading(page)).toHaveText("Sign in");
  await expect(heading(journal)).toHaveText("Sign in");
  expect(await journal.evaluate(() => JSON.stringify(sessionStorage))).not.toContain("Dear diary");
  await expect(docs.getByText("ada@example.com")).toHaveCount(0);
  await expect(docs.getByRole("button", { name: "GET /account Read Account" })).toBeVisible();
});

test("the account page does without what isn't known", async ({ page }) => {
  // Google may leave out the name, and a browser needn't say what it is.
  await page.route("/account", async (route) => {
    const account = (await (await route.fetch()).json()) as object;
    await route.fulfill({ json: { ...account, name: null } });
  });
  await page.route("/sign-ins", async (route) => {
    const [signIn] = (await (await route.fetch()).json()) as object[];
    await route.fulfill({ json: [{ ...signIn, browser: null }] });
  });
  await page.goto("/app/settings/account");
  await expect(page.getByText("Signed in with Google as ada@example.com")).toBeVisible();
  await expect(listed(page)).toHaveCount(1);
  await expect(listed(page)).toContainText("Unknown browser");
});
