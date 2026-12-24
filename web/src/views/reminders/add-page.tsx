import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router";

import { answer, api } from "../../shared/api/client.ts";
import { DateTimeField, LongTextField, TextField } from "../../shared/fields.tsx";
import { Form } from "../../shared/form.tsx";
import { useSay } from "../../shared/messages.tsx";
import { useInstantOf } from "../../shared/owner-time.tsx";
import { Page } from "../../shared/page.tsx";
import { useSave } from "../../shared/use-save.ts";
import { remindersQuery } from "./reminders.ts";

export function AddPage() {
  const [title, setTitle] = useState("");
  const [due, setDue] = useState("");
  const [notes, setNotes] = useState("");
  const instantOf = useInstantOf();
  const queries = useQueryClient();
  const say = useSay();
  const navigate = useNavigate();
  const isOpen = useRef(false);
  useEffect(() => {
    isOpen.current = true;
    return () => {
      isOpen.current = false;
    };
  }, []);
  const adding = useSave(
    async (typed: { title: string; due: string; notes: string }, id) =>
      answer(
        api.POST("/reminders", {
          params: { header: { "idempotency-key": id } },
          body: {
            title: typed.title,
            due_at: await instantOf(typed.due),
            notes: typed.notes === "" ? null : typed.notes,
          },
        }),
      ),
    () => {
      void queries.invalidateQueries({ queryKey: remindersQuery.queryKey });
      say("Reminder added");
      // A slow answer must not take the owner away from where they have gone since.
      if (isOpen.current) void navigate("/reminders");
    },
  );
  return (
    <Page title="Add a reminder">
      <Form
        action="Add reminder"
        saving={adding}
        onSubmit={() => {
          adding.save({ title, due, notes });
        }}
      >
        <TextField label="Title" value={title} onChange={setTitle} required maxLength={200} />
        <DateTimeField label="Due" value={due} onChange={setDue} required />
        <LongTextField label="Notes" value={notes} onChange={setNotes} maxLength={4000} />
      </Form>
    </Page>
  );
}
