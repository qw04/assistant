import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { answer, api } from "../../shared/api/client.ts";
import { TextField } from "../../shared/fields.tsx";
import { Form } from "../../shared/form.tsx";
import { useSay } from "../../shared/messages.tsx";
import { useSave } from "../../shared/use-save.ts";
import { entriesKey } from "./queries.ts";

interface Props {
  label: string;
  onAdded?: (id: string) => void;
}

export function AddCategory({ label, onAdded }: Props) {
  const [name, setName] = useState("");
  const queries = useQueryClient();
  const say = useSay();
  const adding = useSave(
    (wanted: string, id) => answer(api.POST("/categories", { body: { id, name: wanted } })),
    ({ id }) => {
      setName("");
      say("Category added");
      void queries.invalidateQueries({ queryKey: entriesKey });
      onAdded?.(id);
    },
  );
  return (
    <Form
      action="Add category"
      saving={adding}
      onSubmit={() => {
        adding.save(name);
      }}
    >
      <TextField label={label} value={name} onChange={setName} required />
    </Form>
  );
}
