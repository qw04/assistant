import { queryOptions, useQueryClient } from "@tanstack/react-query";

import { answer, api, type Schemas } from "../../shared/api/client.ts";
import { reasonInWords } from "./words.ts";

export type Task = Schemas["TaskOut"];
export type RepeatingTask = Schemas["RepeatingTaskOut"];

/** A task and, in plain words, why it needs attention. No reasons: it doesn't. */
export interface TaskWithReasons {
  task: Task;
  reasons: string[];
}

const all = ["tasks"];

export const tasksQuery = queryOptions({
  queryKey: [...all, "list"],
  queryFn: async () => {
    const [tasks, attention] = await Promise.all([answer(api.GET("/tasks")), whatNeedsAttention()]);
    const attentive = new Set(attention.map(({ task }) => task.id));
    const others = tasks.filter(({ id }) => !attentive.has(id));
    const open = others.filter(({ status }) => status === "open");
    return {
      attention,
      open: open.filter((task) => task.repeating_task_id === null),
      repeated: open.filter((task) => task.repeating_task_id !== null),
      // The last one closed first: closing it was its last change.
      closed: others
        .filter(({ status }) => status !== "open")
        .sort((one, other) => other.change_number - one.change_number),
    };
  },
});

export const taskQuery = (id: string) =>
  queryOptions({
    queryKey: [...all, "one", id],
    queryFn: async (): Promise<TaskWithReasons> => {
      const [task, attention] = await Promise.all([
        answer(api.GET("/tasks/{task_id}", { params: { path: { task_id: id } } })),
        whatNeedsAttention(),
      ]);
      return { task, reasons: attention.find((each) => each.task.id === id)?.reasons ?? [] };
    },
  });

export const repeatingTasksQuery = queryOptions({
  queryKey: [...all, "repeating"],
  queryFn: () => answer(api.GET("/repeating-tasks")),
});

/** Gives a function that loads everything about tasks again, after any change to one. */
export function useTasksChanged(): () => void {
  const queries = useQueryClient();
  return () => void queries.invalidateQueries({ queryKey: all });
}

async function whatNeedsAttention(): Promise<TaskWithReasons[]> {
  const found = await answer(api.GET("/attention"));
  const now = new Date();
  return found.map(({ task, reasons }) => ({
    task,
    reasons: reasons.map((reason) => reasonInWords(reason, task, now)),
  }));
}
