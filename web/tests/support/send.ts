import { type APIRequestContext, expect } from "@playwright/test";

/** Sends something to the API as the owner's other devices would, and gives its answer. */
export async function send<Answer = unknown>(
  request: APIRequestContext,
  method: "POST" | "PUT" | "PATCH" | "DELETE" | "GET",
  path: string,
  data?: object,
): Promise<Answer> {
  const response = await request.fetch(path, { method, ...(data && { data }) });
  expect(response.ok(), await response.text()).toBe(true);
  return (await (response.status() === 204 ? undefined : response.json())) as Answer;
}
