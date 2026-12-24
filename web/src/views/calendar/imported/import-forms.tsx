import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { answer, api } from "../../../shared/api/client.ts";
import { reasonsByField } from "../../../shared/api/failure.ts";
import { TextField } from "../../../shared/fields.tsx";
import { Form } from "../../../shared/form.tsx";
import { useSay } from "../../../shared/messages.tsx";
import { useSave } from "../../../shared/use-save.ts";
import { CALENDAR_KEY } from "../data.ts";
import { asFile, type ImportedCalendar } from "./calendars.ts";
import { CalendarFileField } from "./file-field.tsx";

/** Like `useSave`, for a new calendar. It says so if the same one was imported before. */
function useImport<Input>(
  send: (input: Input, id: string) => Promise<ImportedCalendar>,
  onSaved: (sent: Input) => void,
) {
  const queries = useQueryClient();
  const say = useSay();
  return useSave(
    async (sent: Input, id) => ({ sent, id, calendar: await send(sent, id) }),
    ({ sent, id, calendar }) => {
      const isNew = calendar.id === id;
      say(isNew ? `“${calendar.name}” imported` : `Already imported, as “${calendar.name}”`);
      onSaved(sent);
      void queries.invalidateQueries({ queryKey: CALENDAR_KEY });
    },
  );
}

interface NewLink {
  name: string;
  link: string;
}

export function ImportLink() {
  const [fields, setFields] = useState<NewLink>({ name: "", link: "" });
  const importing = useImport(
    (sent: NewLink, id) => answer(api.POST("/calendars/link", { body: { ...sent, id } })),
    (sent) => {
      // The next one may be typed already.
      setFields((now) => (now === sent ? { name: "", link: "" } : now));
    },
  );
  const { reasons, rest } = reasonsByField(importing.failure, ["name", "link"]);
  return (
    <Form
      action="Import link"
      saving={{ busy: importing.busy, failure: rest }}
      onSubmit={() => {
        importing.save(fields);
      }}
    >
      <TextField
        label="Name"
        value={fields.name}
        onChange={(name) => {
          setFields({ ...fields, name });
        }}
        problem={reasons.name}
        required
        maxLength={200}
      />
      <TextField
        type="url"
        label="Link"
        hint="It starts with https:// or webcal://. Such a link works like a password, so it is never shown again once it is saved."
        value={fields.link}
        onChange={(link) => {
          setFields({ ...fields, link });
        }}
        problem={reasons.link}
        required
        maxLength={2000}
      />
    </Form>
  );
}

interface NewFile {
  name: string;
  file: File | undefined;
}

export function ImportFile() {
  const [fields, setFields] = useState<NewFile>({ name: "", file: undefined });
  const importing = useImport(
    ({ name, file }: { name: string; file: File }, id) =>
      answer(api.POST("/calendars/file", { params: { query: { name, id } }, ...asFile(file) })),
    (sent) => {
      setFields((now) =>
        now.name === sent.name && now.file === sent.file ? { name: "", file: undefined } : now,
      );
    },
  );
  const { reasons, rest } = reasonsByField(importing.failure, ["name"]);
  return (
    <Form
      action="Import file"
      saving={{ busy: importing.busy, failure: rest }}
      onSubmit={() => {
        const { name, file } = fields;
        if (file !== undefined) importing.save({ name, file });
      }}
    >
      <TextField
        label="Name"
        value={fields.name}
        onChange={(name) => {
          setFields({ ...fields, name });
        }}
        problem={reasons.name}
        required
        maxLength={200}
      />
      <CalendarFileField
        label="File"
        hint="An .ics file, which most calendar apps can export."
        value={fields.file}
        onChange={(file) => {
          setFields({ ...fields, file });
        }}
      />
    </Form>
  );
}
