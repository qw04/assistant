import "swagger-ui-dist/swagger-ui.css";

import swagger from "swagger-ui-dist/swagger-ui-es-bundle.js";

import { answer, api } from "../shared/api/client.ts";
import { openPageFor, pageOpenedBy, whenTabsTell } from "../shared/tabs.ts";

/** Null if nobody is signed in, or it can't be told. */
async function whoIsSignedIn(): Promise<string | null> {
  try {
    return (await answer(api.GET("/account"))).id;
  } catch {
    return null;
  }
}

const loadAgain = () => {
  window.location.reload();
};

const opener = await whoIsSignedIn();
if (opener !== null) openPageFor(opener);

// The API's own description, with a way to send requests as whoever is signed in. It is built in
// here because FastAPI's page for this loads its script from another company, and a script on this
// address can do all that the person signed in can.
swagger({
  url: "/openapi.json",
  dom_id: "#api",
  requestInterceptor: (request) => {
    const openedBy = pageOpenedBy();
    if (openedBy !== null) request.headers["X-Opened-By"] = openedBy;
    return request;
  },
});

// What was typed and answered here goes with whoever it was for.
whenTabsTell("signed out", loadAgain);
whenTabsTell("signed in", () => {
  void whoIsSignedIn().then((now) => {
    if (now !== null && now !== pageOpenedBy()) loadAgain();
  });
});
