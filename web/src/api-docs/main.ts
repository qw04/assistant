import "swagger-ui-dist/swagger-ui.css";

import swagger from "swagger-ui-dist/swagger-ui-es-bundle.js";

import { listenToTabs } from "../shared/tabs.ts";

// The API's own description, with a way to send requests as whoever is signed in. It is built in
// here because FastAPI's page for this loads its script from another company, and a script on this
// address can do all that the person signed in can.
swagger({ url: "/openapi.json", dom_id: "#api" });

listenToTabs({
  onSignedOut: () => {
    window.location.reload(); // the answers shown here go too
  },
});
