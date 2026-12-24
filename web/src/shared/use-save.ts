import { useMutation } from "@tanstack/react-query";
import { useRef } from "react";

import { ApiFailure } from "./api/failure.ts";

export interface Saving<Input> {
  save: (input: Input) => void;
  busy: boolean;
  /** What went wrong with the last try, for `Failure`. Null if nothing did. */
  failure: Error | null;
}

/**
 * Sends a change to the API so that trying again is safe.
 *
 * `send` gets an id that stays the same until the change is saved. Pass it to the API, as the
 * `id` of what is made or as the `Idempotency-Key`: if an answer was lost, the API then knows the
 * next try for the same one and makes no second. While one try is under way, another isn't sent.
 */
export function useSave<Input, Output>(
  send: (input: Input, id: string) => Promise<Output>,
  onSaved: (output: Output) => void,
): Saving<Input> {
  const id = useRef<string>(null);
  const underWay = useRef(false);
  const { mutate, isPending, error } = useMutation({
    mutationFn: (input: Input) => send(input, (id.current ??= crypto.randomUUID())),
    onSuccess: (output) => {
      id.current = null;
      onSaved(output);
    },
    onError: (failure) => {
      if (failure instanceof ApiFailure && failure.isSavedAlready) id.current = null;
    },
    onSettled: () => {
      underWay.current = false;
    },
  });
  return {
    save: (input) => {
      if (underWay.current) return;
      underWay.current = true;
      mutate(input);
    },
    busy: isPending,
    failure: error,
  };
}
