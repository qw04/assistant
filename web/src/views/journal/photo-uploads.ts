import {
  type Mutation,
  useMutation,
  useMutationState,
  useQueryClient,
} from "@tanstack/react-query";

import { answer, api } from "../../shared/api/client.ts";
import { useSay } from "../../shared/messages.tsx";
import { entriesKey } from "./queries.ts";

/** A photo on its way to an entry. Its `id` stays the same, so trying again makes no second one. */
export interface Upload {
  id: string;
  file: File;
}

type Sending = Mutation<unknown, Error, Upload>;

/**
 * The photos being added to an entry, and those that failed. They are kept while the app is open,
 * so that they are still there after going to another page and coming back.
 */
export function usePhotoUploads(entryId: string) {
  const queries = useQueryClient();
  const say = useSay();
  const mutationKey = ["photos", entryId];
  const ofThis = (upload: Upload) => ({
    mutationKey,
    predicate: ({ state }: { state: { variables: unknown } }) =>
      (state.variables as Upload | undefined)?.id === upload.id,
  });
  const forget = (upload: Upload) => {
    for (const found of queries.getMutationCache().findAll(ofThis(upload))) {
      queries.getMutationCache().remove(found);
    }
  };
  const { mutate } = useMutation({
    mutationKey,
    scope: { id: "photos" }, // one after the other, so that a phone's connection isn't shared
    gcTime: Infinity,
    mutationFn: (upload: Upload) => send(entryId, upload),
    onSuccess: async (_, upload) => {
      say("Photo added");
      await queries.invalidateQueries({ queryKey: entriesKey });
      forget(upload);
    },
  });
  const uploads = useMutationState({
    filters: { mutationKey },
    select: (sending) => (sending as Sending).state,
  }).flatMap(({ variables, error }) => (variables ? [{ ...variables, failure: error }] : []));
  return {
    uploads,
    add: (files: File[]) => {
      for (const file of files) mutate({ id: crypto.randomUUID(), file });
    },
    tryAgain: ({ id, file }: Upload) => {
      forget({ id, file });
      mutate({ id, file });
    },
    forget,
  };
}

function send(entryId: string, { id, file }: Upload) {
  return answer(
    api.POST("/entries/{entry_id}/images", {
      params: { path: { entry_id: entryId }, query: { id } },
      headers: { "Content-Type": "application/octet-stream" }, // the API tells the format itself
      body: "", // the file goes instead, which the API's description can't say
      bodySerializer: () => file,
    }),
  );
}
