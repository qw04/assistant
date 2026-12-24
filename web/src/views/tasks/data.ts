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

const tasksKey = ["tasks"];

export const tasksQuery = queryOptions({
  queryKey: [...tasksKey, "list"],
  queryFn: async () => {
    const [tasks, attention] = await Promise.all([answer(api.GET("/tasks")), whatNeedsAttention()]);
    const attentive = new Set(attention.map(({ task }) => task.id));
    const others = tasks.filter(({ id }) => !attentive.has(id));
    const open = others.filter(({ status }) => status === "open");
    return {
      attention,
      open: open.filter((task) => task.repeating_task_id === null),
      occurrences: open.filter((task) => task.repeating_task_id !== null),
      // The last one closed first: closing it was its last change.
      closed: others
        .filter(({ status }) => status !== "open")
        .sort((one, other) => other.change_number - one.change_number),
    };
  },
});

export const taskQuery = (id: string) =>
  queryOptions({
    queryKey: [...tasksKey, "one", id],
    queryFn: async (): Promise<TaskWithReasons> => {
      const [task, attention] = await Promise.all([
        answer(api.GET("/tasks/{task_id}", { params: { path: { task_id: id } } })),
        whatNeedsAttention(),
      ]);
      return { task, reasons: attention.find((each) => each.task.id === id)?.reasons ?? [] };
    },
  });

export const repeatingTasksQuery = queryOptions({
  queryKey: [...tasksKey, "repeating"],
  queryFn: () => answer(api.GET("/repeating-tasks")),
});

export const canComplete = ({ status, deleted_at }: Task) =>
  deleted_at === null && (status === "open" || status === "lapsed");

/** Gives a function that loads everything about tasks again, after any change to one. */
export function useTasksChanged(): () => void {
  const queries = useQueryClient();
  return () => void queries.invalidateQueries({ queryKey: tasksKey });
}

/** Gives a function that shows a task as the API just answered it, until it is loaded again. */
export function useShowTask(): (task: Task) => void {
  const queries = useQueryClient();
  return (task) => {
    queries.setQueryData(taskQuery(task.id).queryKey, (shown) => shown && { ...shown, task });
  };
}

async function whatNeedsAttention(): Promise<TaskWithReasons[]> {
  const found = await answer(api.GET("/attention"));
  const now = new Date();
  return found.map(({ task, reasons }) => ({
    task,
    reasons: reasons.map((reason) => reasonInWords(reason, task, now)),
  }));
}
