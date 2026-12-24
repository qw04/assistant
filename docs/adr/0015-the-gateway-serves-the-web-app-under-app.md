# The gateway serves the web app, under /app

The web app is React and TypeScript in `web/`, built with Vite. The gateway serves the built files, so the app and the API share one address and one container: sign-in cookies need no cross-site rules, and there is nothing more to deploy. Its pages are under `/app`, such as `/app/reminders`, because the API already answers at `/reminders`, `/tasks` and `/settings`. `/` leads to `/app/`.

The app's API types are made from the API's own description whenever it is checked, and aren't committed. So a change to the API that the app doesn't follow fails the checks, and branches never conflict over a generated file.

The gateway sends a Content-Security-Policy with the app that lets the browser load only the gateway's own files.

`/docs`, the page for trying the API, is built with the app for the same reason: FastAPI's own loads its script from another company, and that script could act as whoever is signed in.

## Considered Options

- **Move the API under `/api`**: the usual layout, but it changes every address the API has, and `/auth/google/callback`, while other work is adding to them.
- **Tell a page from an API call by its `Accept` header**: keeps short addresses, but the same address then means two things, and caches and links get it wrong.
- **A separate web server or static hosting**: useful at a larger scale. Here it adds a second thing to deploy and a second address to trust.
- **Commit the generated types**: they can be read without building, but every branch that changes the API would conflict.

## Consequences

- An API address can never start with `/app`.
- The gateway only serves the app if `WEB_FOLDER` is set, as it is in its image, and doesn't start if that folder holds no built app.
- Showing a photo before it is sent, or anything else that isn't a file of the gateway, needs a change to the policy.
