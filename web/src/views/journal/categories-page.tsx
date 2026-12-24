import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";

import { answer, api } from "../../shared/api/client.ts";
import { AskFirst } from "../../shared/ask-first.tsx";
import { Button } from "../../shared/button.tsx";
import { TextField } from "../../shared/fields.tsx";
import { Form } from "../../shared/form.tsx";
import { Loaded } from "../../shared/loaded.tsx";
import { useSay } from "../../shared/messages.tsx";
import { Page } from "../../shared/page.tsx";
import { useSave } from "../../shared/use-save.ts";
import { BackLink } from "./back-link.tsx";
import { addCategory, type Category, categoriesQuery } from "./categories.ts";
import styles from "./categories-page.module.css";
import look from "./look.module.css";
import { entriesKey } from "./queries.ts";
import { useFocusAfterRemoval } from "./use-focus-after-removal.ts";

export function CategoriesPage() {
  const query = useQuery(categoriesQuery);
  const list = useFocusAfterRemoval(query.data?.length ?? 0);
  return (
    <Page title="Categories">
      <BackLink />
      <Add />
      <h2 ref={list} tabIndex={-1}>
        Your categories
      </h2>
      <Loaded from={query}>
        {(categories) =>
          categories.length === 0 ? (
            <p>None yet.</p>
          ) : (
            <ul className={styles.list}>
              {categories.map((category) => (
                <li key={category.id}>
                  <div className={styles.about}>
                    <p className={styles.name}>{category.name}</p>
                    <p className={look.quiet}>{entriesIn(category)}</p>
                  </div>
                  <Rename category={category} />
                  <Delete category={category} />
                </li>
              ))}
            </ul>
          )
        }
      </Loaded>
    </Page>
  );
}

function entriesIn({ entry_count: count }: Category): string {
  if (count === 0) return "No entries";
  return count === 1 ? "1 entry" : `${count.toString()} entries`;
}

/** Says what was done, and shows it wherever categories are. */
function useDone() {
  const queries = useQueryClient();
  const say = useSay();
  return (done: string) => {
    say(done);
    void queries.invalidateQueries({ queryKey: entriesKey });
  };
}

function Add() {
  const [name, setName] = useState("");
  const done = useDone();
  const adding = useSave(
    (wanted: string, id) => addCategory(id, wanted),
    () => {
      setName("");
      done("Category added");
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
      <TextField label="New category" value={name} onChange={setName} required />
    </Form>
  );
}

function Rename({ category: { id, name } }: { category: Category }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [typed, setTyped] = useState(name);
  const done = useDone();
  const renaming = useSave(
    (wanted: string) =>
      answer(
        api.PATCH("/categories/{category_id}", {
          params: { path: { category_id: id } },
          body: { name: wanted },
        }),
      ),
    () => {
      dialog.current?.close();
      done("Category renamed");
    },
  );
  return (
    <>
      <Button
        onClick={() => {
          setTyped(name);
          dialog.current?.showModal();
        }}
      >
        Rename
      </Button>
      <dialog ref={dialog} className={look.dialog} aria-label={`Rename “${name}”`}>
        <div className={look.content}>
          <Form
            action="Save name"
            saving={renaming}
            onSubmit={() => {
              renaming.save(typed);
            }}
          >
            <TextField label="Name" value={typed} onChange={setTyped} required />
          </Form>
          <div>
            <Button onClick={() => dialog.current?.close()}>Cancel</Button>
          </div>
        </div>
      </dialog>
    </>
  );
}

function Delete({ category: { id, name } }: { category: Category }) {
  const done = useDone();
  const deleting = useSave(
    () =>
      answer(api.DELETE("/categories/{category_id}", { params: { path: { category_id: id } } })),
    () => {
      done("Category deleted");
    },
  );
  return (
    <AskFirst
      action="Delete"
      question={`Delete “${name}”?`}
      keep="Keep it"
      saving={deleting}
      onConfirm={() => {
        deleting.save(undefined);
      }}
    >
      Its entries stay in your journal.
    </AskFirst>
  );
}
