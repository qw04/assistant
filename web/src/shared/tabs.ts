/**
 * Whose this tab is. A tab can stay open while the browser's sign-in ends or becomes someone
 * else's, so the page and what the tab keeps belong to the account that opened them.
 */

/** Keeps, beside what the views keep in `sessionStorage`, whose that is. */
const KEPT_FOR = "kept for account";
const CHANNEL = "sign-ins";
/** That a tab has found a sign-in, which may be a new one, or that someone signed out. */
type News = "signed in" | "signed out";

let openedBy: string | null = null;

/** The id of the account that opened this page. Null until that is known. */
export function pageOpenedBy(): string | null {
  return openedBy;
}

/** Makes this page the account's, if it isn't someone's yet, and drops what others typed in it. */
export function openPageFor(accountId: string): void {
  if (openedBy !== null) return;
  openedBy = accountId;
  if (sessionStorage.getItem(KEPT_FOR) === accountId) return;
  sessionStorage.clear();
  sessionStorage.setItem(KEPT_FOR, accountId);
}

/** Calls `then` whenever another tab of this browser tells this. Gives a way to stop. */
export function whenTabsTell(news: News, then: () => void): () => void {
  const channel = new BroadcastChannel(CHANNEL);
  channel.onmessage = ({ data }) => {
    if (data === news) then();
  };
  return () => {
    channel.close();
  };
}

export function tellTabs(news: News): void {
  const channel = new BroadcastChannel(CHANNEL);
  channel.postMessage(news);
  channel.close();
}

/** Once this browser is signed out: empties every tab of the app, this one included. */
export function leaveEveryTab(): void {
  tellTabs("signed out");
  leaveThisTab();
}

/** Forgets all that was typed or loaded here: loading a page anew empties its memory too. */
export function leaveThisTab(): void {
  sessionStorage.clear();
  window.location.replace("/app/sign-in");
}
