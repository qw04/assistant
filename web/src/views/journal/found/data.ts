import { queryOptions, useQueryClient } from "@tanstack/react-query";

import { answer, api, type Schemas } from "../../../shared/api/client.ts";
import { ApiFailure } from "../../../shared/api/failure.ts";
import { useSay } from "../../../shared/messages.tsx";
import { type Saving, useSave } from "../../../shared/use-save.ts";
import { entriesKey } from "../queries.ts";

export type Action = Schemas["ActionOut"];
export type ActionDetails = Schemas["ActionDetails"];
export type Suggestion = Schemas["CategorySuggestionOut"];

/** Something found in an entry: an action, or a category that a reading suggests. */
export type Found =
  { what: "action"; action: Action } | { what: "category"; suggestion: Suggestion };

/** What was found in one entry and matters still. One that isn't deleted, or the API refuses. */
export const foundInQuery = (entryId: string) =>
  queryOptions({
    queryKey: [...entriesKey, "found", entryId],
    queryFn: async () => {
      const { actions, suggested_categories: suggestions } = await answer(
        api.GET("/entries/{entry_id}/reading/inputs", { params: { path: { entry_id: entryId } } }),
      );
      return oldestFirst(
        actions.filter(({ status }) => status !== "dismissed"),
        suggestions.filter(({ status }) => status === "waiting"),
      );
    },
  });

/** Everything in any entry that waits for an answer, or whose answer was cut short. */
export const waitingQuery = queryOptions({
  queryKey: [...entriesKey, "waiting"],
  queryFn: async () => {
    const [actions, suggestions] = await Promise.all([
      answer(api.GET("/actions")),
      answer(api.GET("/category-suggestions")),
    ]);
    return oldestFirst(actions, suggestions);
  },
});

/** The order never depends on the answers, so that nothing moves when one is given. */
function oldestFirst(actions: Action[], suggestions: Suggestion[]): Found[] {
  const at = (found: Found) =>
    Date.parse((found.what === "action" ? found.action : found.suggestion).created_at);
  return [
    ...actions.map((action): Found => ({ what: "action", action })),
    ...suggestions.map((suggestion): Found => ({ what: "category", suggestion })),
  ].sort((one, other) => at(one) - at(other));
}

export const nameOfKind = ({ kind }: Pick<ActionDetails, "kind">) =>
  kind === "task" ? "Task" : "Reminder";

export type Answer =
  /** Left out, it is made with the details that were confirmed before. */
  | { step: "confirm"; details?: () => ActionDetails | Promise<ActionDetails> }
  | { step: "dismiss" }
  | { step: "undo" };

export function useAnswerAction({ id, details }: Action): Saving<Answer> {
  const params = { params: { path: { action_id: id } } };
  return useAnswer(async (given: Answer) => {
    switch (given.step) {
      case "confirm": {
        const wanted = (await given.details?.()) ?? null;
        await answer(
          api.POST("/actions/{action_id}/confirm", { ...params, body: { details: wanted } }),
        );
        return `${nameOfKind(wanted ?? details)} added`;
      }
      case "dismiss":
        await answer(api.POST("/actions/{action_id}/dismiss", params));
        return "Dismissed";
      case "undo":
        await answer(api.POST("/actions/{action_id}/undo", params));
        return "Undone";
    }
  });
}

export function useAnswerSuggestion({ id }: Suggestion): Saving<"accept" | "dismiss"> {
  const params = { params: { path: { suggestion_id: id } } };
  return useAnswer(async (given) => {
    if (given === "accept") {
      await answer(api.POST("/category-suggestions/{suggestion_id}/accept", params));
      return "Category added";
    }
    await answer(api.POST("/category-suggestions/{suggestion_id}/dismiss", params));
    return "Dismissed";
  });
}

/** `send` gives what to say once it worked. */
function useAnswer<Given>(send: (given: Given) => Promise<string>): Saving<Given> {
  const say = useSay();
  const loadAgain = useLoadAgain();
  return useSave(
    async (given: Given) => {
      try {
        return await send(given);
      } catch (failure) {
        // It was answered elsewhere, or this answer was saved but cut short.
        if (failure instanceof ApiFailure) loadAgain();
        // Then it may leave the page, and what is said beside it would go too.
        if (failure instanceof ApiFailure && failure.status === 409) {
          say("That didn’t wait for this answer any more. Nothing was changed.");
        }
        throw failure;
      }
    },
    (done) => {
      say(done);
      loadAgain();
    },
  );
}

/** An answer can change tasks, reminders, day plans, categories and entries: all is loaded again. */
export function useLoadAgain(): () => void {
  const queries = useQueryClient();
  return () => void queries.invalidateQueries();
}
