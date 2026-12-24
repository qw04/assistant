import { useSyncExternalStore } from "react";

/**
 * What was typed but isn't saved yet. The browser keeps it for this tab, through loading the page
 * again, and forgets it when the tab is closed, so that no journal text stays on the device. It is
 * only for the account that typed it: `shared/tabs.ts` drops it when another one opens a page here.
 */

const watching = new Set<() => void>();

const keyOf = (name: string) => `draft:${name}`;

/** The name of the draft of a change to an entry. */
export const draftOfChange = (entryId: string) => `change to ${entryId}`;

/** The text of a draft, or null if there is none. */
export function draftOf(name: string): string | null {
  return sessionStorage.getItem(keyOf(name));
}

export function keepDraft(name: string, text: string): void {
  sessionStorage.setItem(keyOf(name), text);
  tellAll();
}

export function forgetDraft(name: string): void {
  sessionStorage.removeItem(keyOf(name));
  tellAll();
}

export function useDraft(name: string): string | null {
  return useSyncExternalStore(watch, () => draftOf(name));
}

function watch(onChange: () => void): () => void {
  watching.add(onChange);
  return () => {
    watching.delete(onChange);
  };
}

function tellAll(): void {
  for (const tell of watching) tell();
}
