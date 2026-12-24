import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { answer, api } from "../../shared/api/client.ts";
import { Failure } from "../../shared/failure.tsx";
import { TextField } from "../../shared/fields.tsx";
import { Form } from "../../shared/form.tsx";
import { Loaded } from "../../shared/loaded.tsx";
import { useSay } from "../../shared/messages.tsx";
import { useSave } from "../../shared/use-save.ts";
import { addCategory, categoriesQuery } from "./categories.ts";
import styles from "./entry.module.css";
import { Pill, Pills } from "./pills.tsx";
import type { Entry } from "./queries.ts";
import { useChoice } from "./use-choice.ts";

/** Puts an entry in any of the owner's categories, or in a new one. */
export function Filing({ entry }: { entry: Entry }) {
  const query = useQuery(categoriesQuery);
  const { choose, saving, failure } = useChoice(entry, "categories", (ids: string[]) =>
    answer(
      api.PUT("/entries/{entry_id}/categories", {
        params: { path: { entry_id: entry.id } },
        body: { category_ids: ids },
      }),
    ),
  );
  const filed = saving ? saving.choice : entry.categories.map(({ id }) => id);
  return (
    <section className={styles.part}>
      <h2 id="categories">Categories</h2>
      <Loaded from={query}>
        {(categories) =>
          categories.length > 0 && (
            <Pills labelledBy="categories">
              {categories.map(({ id, name }) => (
                <Pill
                  key={id}
                  type="checkbox"
                  name="category"
                  checked={filed.includes(id)}
                  onChange={() => {
                    choose(
                      filed.includes(id) ? filed.filter((each) => each !== id) : [...filed, id],
                    );
                  }}
                >
                  {name}
                </Pill>
              ))}
            </Pills>
          )
        }
      </Loaded>
      <Failure of={failure} />
      <NewCategory
        onAdded={(id) => {
          choose([...filed, id]);
        }}
      />
    </section>
  );
}

function NewCategory({ onAdded }: { onAdded: (id: string) => void }) {
  const [name, setName] = useState("");
  const say = useSay();
  const adding = useSave(
    (wanted: string, id) => addCategory(id, wanted),
    (added) => {
      setName("");
      say(`Added the category ${added.name}`);
      onAdded(added.id);
    },
  );
  return (
    <details>
      <summary>New category</summary>
      <Form
        action="Add category"
        saving={adding}
        onSubmit={() => {
          adding.save(name);
        }}
      >
        <TextField label="Name" value={name} onChange={setName} required />
      </Form>
    </details>
  );
}
