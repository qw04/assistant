import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { answer, api, type Schemas } from "../shared/api/client.ts";
import { AskFirst } from "../shared/ask-first.tsx";
import { Button, ButtonLink } from "../shared/button.tsx";
import {
  Checkbox,
  ChoiceField,
  DateTimeField,
  FileField,
  LongTextField,
  TextField,
} from "../shared/fields.tsx";
import { Form } from "../shared/form.tsx";
import { Loaded } from "../shared/loaded.tsx";
import { useSay } from "../shared/messages.tsx";
import { useInstantOf, When } from "../shared/owner-time.tsx";
import { Page } from "../shared/page.tsx";
import { useSave } from "../shared/use-save.ts";

const remindersKey = ["reminders"];

export function Gallery() {
  return (
    <Page title="Shared parts">
      <h2>Load, show a time, and fail</h2>
      <Reminders />
      <h2>Save safely</h2>
      <AddReminder />
      <h2>Other fields and buttons</h2>
      <Others />
      <Link to="broken">Open a page that breaks</Link>
    </Page>
  );
}

function Reminders() {
  const reminders = useQuery({
    queryKey: remindersKey,
    queryFn: () => answer(api.GET("/reminders")),
  });
  return (
    <Loaded from={reminders}>
      {(all) => (
        <ul aria-label="Reminders">
          {all.map(({ id, title, due_at }) => (
            <li key={id}>
              {title}: <When at={due_at} />
            </li>
          ))}
        </ul>
      )}
    </Loaded>
  );
}

function AddReminder() {
  const [title, setTitle] = useState("");
  const [due, setDue] = useState("");
  const say = useSay();
  const instantOf = useInstantOf();
  const queries = useQueryClient();
  const adding = useSave(
    async (reminder: { title: string; due: string }, id) => {
      const body: Schemas["ReminderIn"] = {
        title: reminder.title,
        due_at: await instantOf(reminder.due),
      };
      return answer(
        api.POST("/reminders", { params: { header: { "idempotency-key": id } }, body }),
      );
    },
    () => {
      say("Reminder added");
      setTitle("");
      setDue("");
      void queries.invalidateQueries({ queryKey: remindersKey });
    },
  );
  return (
    <Form
      action="Add reminder"
      saving={adding}
      onSubmit={() => {
        adding.save({ title, due });
      }}
    >
      <TextField label="Title" value={title} onChange={setTitle} required />
      <DateTimeField
        label="Due"
        hint="On your clock, wherever you are."
        value={due}
        onChange={setDue}
        required
      />
    </Form>
  );
}

function Others() {
  const [notes, setNotes] = useState("");
  const [importance, setImportance] = useState<"low" | "high">("low");
  const [file, setFile] = useState<File>();
  const [asks, setAsks] = useState(false);
  const [presses, setPresses] = useState(0);
  const forgetting = useSave(
    () => Promise.resolve(),
    () => {
      setPresses(0);
    },
  );
  return (
    <>
      <LongTextField label="Notes" value={notes} onChange={setNotes} maxLength={20} />
      <ChoiceField
        label="Importance"
        value={importance}
        onChange={setImportance}
        choices={[
          { value: "low", name: "Low" },
          { value: "high", name: "High" },
        ]}
      />
      <TextField
        type="number"
        label="Refused by the API"
        value="-1"
        onChange={() => undefined}
        problem="It must be more than 0."
      />
      <FileField label="Calendar file" accept=".ics" value={file} onChange={setFile} />
      <Checkbox
        label="Always ask first"
        hint="Nothing is added without your answer."
        value={asks}
        onChange={setAsks}
      />
      <Button
        look="danger"
        onClick={() => {
          setPresses(presses + 1);
        }}
      >
        Delete
      </Button>
      <AskFirst
        action="Forget presses"
        question="Forget how often you pressed?"
        keep="Keep them"
        saving={forgetting}
        onConfirm={() => {
          forgetting.save(undefined);
        }}
      >
        This can't be undone.
      </AskFirst>
      <ButtonLink href="/docs">Open the API</ButtonLink>
      <p>
        {`${notes}, ${importance}, ${asks ? "asks" : "adds"}, pressed ${presses.toString()} times`}
      </p>
    </>
  );
}
