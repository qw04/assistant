import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Failure } from "../../shared/failure.tsx";
import { Checkbox } from "../../shared/fields.tsx";
import { useSay } from "../../shared/messages.tsx";
import { useSave } from "../../shared/use-save.ts";

interface Props<Saved> {
  label: string;
  hint: string;
  on: boolean;
  send: (on: boolean) => Promise<Saved>;
  /** Puts the API's answer where `on` comes from. */
  onSaved: (saved: Saved) => void;
}

/** A setting that is saved as soon as it is changed. If that fails, it goes back. */
export function Switch<Saved>({ label, hint, on, send, onSaved }: Props<Saved>) {
  const [wanted, setWanted] = useState(on);
  const say = useSay();
  const queries = useQueryClient();
  const changing = useSave(
    async (sent: boolean) => {
      try {
        return { sent, saved: await send(sent) };
      } catch (failure) {
        void queries.invalidateQueries(); // it may be saved, and only the answer lost
        throw failure;
      }
    },
    ({ sent, saved }) => {
      onSaved(saved);
      void queries.invalidateQueries(); // any view can depend on it
      say(`${label}: ${sent ? "on" : "off"}`);
    },
  );
  return (
    <>
      <Checkbox
        label={label}
        hint={hint}
        value={changing.busy ? wanted : on}
        onChange={(value) => {
          if (changing.busy) return;
          setWanted(value);
          changing.save(value);
        }}
      />
      <Failure of={changing.failure} />
    </>
  );
}
