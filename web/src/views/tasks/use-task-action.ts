import { answer, api } from "../../shared/api/client.ts";
import { ApiFailure } from "../../shared/api/failure.ts";
import { useSay } from "../../shared/messages.tsx";
import { useSave } from "../../shared/use-save.ts";
import { type Task, useTasksChanged } from "./data.ts";

/** What can be done with a task as a whole. None of it can be undone. */
const ACTIONS = {
  complete: {
    done: "completed",
    send: (task_id: string) =>
      api.POST("/tasks/{task_id}/complete", { params: { path: { task_id } } }),
  },
  cancel: {
    done: "cancelled",
    send: (task_id: string) =>
      api.POST("/tasks/{task_id}/cancel", { params: { path: { task_id } } }),
  },
  delete: {
    done: "deleted",
    send: (task_id: string) => api.DELETE("/tasks/{task_id}", { params: { path: { task_id } } }),
  },
};

export function useTaskAction(task: Task, name: keyof typeof ACTIONS, onDone?: () => void) {
  const { done, send } = ACTIONS[name];
  const say = useSay();
  const tasksChanged = useTasksChanged();
  const { save, busy, failure } = useSave(
    async () => {
      try {
        return await answer(send(task.id));
      } catch (error) {
        // It was closed or deleted elsewhere, so what is on the screen is out of date.
        if (error instanceof ApiFailure && error.isRefusal) tasksChanged();
        throw error;
      }
    },
    () => {
      say(`“${task.title}” ${done}`);
      onDone?.();
      tasksChanged();
    },
  );
  return {
    busy,
    failure,
    run: () => {
      save(undefined);
    },
  };
}
