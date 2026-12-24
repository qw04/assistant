# The web app

React and TypeScript, built with Vite and served by the gateway under `/app` ([ADR 0015](../docs/adr/0015-the-gateway-serves-the-web-app-under-app.md)). It holds no rules of its own: the backend checks everything.

```sh
npm run dev         # http://localhost:5173/app/, with the gateway on :8000 (`just up`)
npm run api-types   # after a change to the API
npm run check       # types, lint, format and every test; needs Postgres (`just db`)
npm run build:test && npx playwright test -g "a message"   # some tests
```

Until sign-in exists, the development server adds `API_TOKEN` from the root `.env` to what the app asks the API. The built app never holds it, so at http://localhost:8000/app/ a view that needs data says that you aren't signed in.

## Add to a view

Each view owns its folder in `src/views/` and every address under its own, such as `/app/journal/...`. Put its pages in the `routes` of its `index.tsx`, each inside a `Page`, which sets the title and moves the focus. Only a new view needs a change to `src/views/index.ts`.

Use the shared parts, all of them on one page at `/app/gallery.html` in the development server:

| For                                       | Use                                                                                                                                             |
| ----------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| Calling the API                           | `answer(api.GET("/reminders"))` from `shared/api/client.ts`, with its types in `Schemas`                                                        |
| Loading                                   | `useQuery` or `useInfiniteQuery`, shown with `Loaded`: loading, failing, trying again                                                           |
| Saving                                    | `useSave`, which gives an id to send so that trying again makes no second one                                                                   |
| Forms                                     | `Form` with the fields in `shared/fields.tsx`; what was typed stays if saving fails                                                             |
| Dates and times                           | `When` to show one, `shownDay` for a whole day, `DateTimeField` and `useInstantOf` to take one. Always on the owner's clock, never the device's |
| Saying that something worked              | `useSay`                                                                                                                                        |
| Saying that something failed              | `Failure`, which `Form` and `Loaded` already hold                                                                                               |
| Room for something beside the main column | `Page` with `wide`                                                                                                                              |
| Whether an add-on is on                   | `addOnsQuery` from `shared/add-ons.ts`                                                                                                          |
| Colours and spacing                       | The variables in `src/base.css`, which cover light and dark                                                                                     |

## Tests

They use the app in a real browser, against the real gateway and Postgres, at laptop and iPhone sizes. Import `test` from `tests/support/test.ts`: it empties the database before each test, gives access to the API, and fails a test that loads anything from another address. `POST /test/clock` with `{"now": "2027-07-09T03:30:00Z"}` sets the time for the API until the test ends. Nothing fires reminders or gives blocks theirs until a test sends `POST /test/work`. Call `expectAccessible` and `expectNoSidewaysScroll` for every page and state you add. The device's time zone is Auckland, so a time shown on the wrong clock fails.
