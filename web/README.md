# The web app

React and TypeScript, built with Vite and served by the gateway under `/app` ([ADR 0015](../docs/adr/0015-the-gateway-serves-the-web-app-under-app.md)). It holds no rules of its own: the backend checks everything.

```sh
npm run dev         # http://localhost:5173/app/, with the gateway on :8000 (`just up`)
npm run api-types   # after a change to the API
npm run check       # types, lint, format and every test; needs Postgres (`just db`)
npm run build:test && npx playwright test -g "a message"   # some tests
npm test -- --shard=1/6   # the first of six parts of all tests; CI runs parts side by side
npm run coverage          # the coverage of all parts, once every part's coverage/.cache is in one
```

The development server needs a sign-in too. Sign in at http://localhost:8000 first: the browser is then signed in on both. Signing in at :5173 works too, but Google sends you back to :8000.

Every page of a view is only shown to someone signed in (`src/account/`). When a sign-in ends, the page stays as it is with a message above it, so a view has nothing to do for that. If someone else signs in, the page is taken off the screen, and the API refuses what it still sends. Keep what must outlast loading the page again in `sessionStorage`, never in `localStorage`: `src/shared/tabs.ts` empties it in every tab when someone signs out, and when another account opens a page in the tab.

## Add to a view

Each view owns its folder in `src/views/` and every address under its own, such as `/app/journal/...`. Put its pages in the `routes` of its `index.tsx`, each inside a `Page`, which sets the title and moves the focus; `wide` gives it all of a laptop's width. Only a new view needs a change to `src/views/index.ts`.

Use the shared parts, shown on one page at `/app/gallery.html` in the development server:

| For                           | Use                                                                                                                                             |
| ----------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| Calling the API               | `answer(api.GET("/reminders"))` from `shared/api/client.ts`, with its types in `Schemas`                                                        |
| Loading                       | `useQuery` or `useInfiniteQuery`, shown with `Loaded`: loading, failing, trying again                                                           |
| Saving                        | `useSave`, which gives an id to send so that trying again makes no second one                                                                   |
| Opening a page once it saved  | `useGoOnTo`, which doesn't if the owner went elsewhere meanwhile                                                                                |
| Forms                         | `Form` with the fields in `shared/fields.tsx`; what was typed stays if saving fails. `reasonsByField` puts a refusal next to its field          |
| Keeping the focus             | `useFocusKept`, around a list whose rows can go away with the button that was pressed                                                           |
| Asking before something final | `AskFirst`: a button that opens a question, and shows a failure inside it                                                                       |
| Dates and times               | `When` to show one, `shownDay` for a whole day, `DateTimeField` and `useInstantOf` to take one. Always on the owner's clock, never the device's |
| Buttons                       | `Button`, or `ButtonLink` for a link out of the app                                                                                             |
| Who is signed in              | `useQuery(accountQuery)` from `shared/account.ts`                                                                                               |
| Saying that something worked  | `useSay`                                                                                                                                        |
| Saying that something failed  | `Failure`, which `Form` and `Loaded` already hold                                                                                               |
| Whether an add-on is on       | `addOnsQuery` from `shared/add-ons.ts`                                                                                                          |
| Colours and spacing           | The variables in `src/base.css`, which cover light and dark                                                                                     |

## Tests

They use the app in a real browser, against the real gateway and Postgres, at laptop and iPhone sizes. Import `test` from `tests/support/test.ts`: it empties the database before each test and signs Ada in, and fails a test that loads anything from another address. `page` is her browser, and `request` the API as she uses it on another device. `signIn` signs in Bob, who must see nothing of hers. `POST /test/clock` with `{"now": "2027-07-09T03:30:00Z"}` sets the time for the API until the test ends. `POST /test/cut-short/<action id>` saves an answer to an action as if the gateway stopped halfway. Nothing fires reminders or gives blocks theirs until a test sends `POST /test/work`. Call `expectAccessible` and `expectNoSidewaysScroll` for every page and state you add. The device's time zone is Auckland, so a time shown on the wrong clock fails.

`tests/week.spec.ts` has Ada and Bob live through a whole week side by side, only by the app's own pages; `tests/support/person.ts` is what each of them does there. It takes minutes, so put a check of one page in that page's own tests. `npx playwright test week --project=laptop` runs it at one size.
