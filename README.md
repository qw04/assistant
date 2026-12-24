# Assistant

A personal assistant that organises your schedule and reminds you of things, controlled by chat and voice. This repository holds the backend (Python services on FastAPI, Postgres, deployed to AWS) and the web app (React and TypeScript).

Right now it has three working paths. Create a reminder over HTTP, and the scheduler fires it at its due time. Add tasks, submit a plan for the day, and each block in it gets a reminder at its start. Import a calendar, and plans have to work around its events. Nothing chooses the times yet: a plan has to be submitted (ADR 0007). Everything that happens to a reminder is kept and can be read at `GET /reminders/{id}/history`.

## Run it

Needs Docker, [uv](https://docs.astral.sh/uv/) and optionally [just](https://just.systems).

```sh
cp .env.example .env          # add the two values from Google, as below
just up                       # Postgres, migrations, gateway on :8000, planner, scheduler
```

On Windows, see [below](#on-windows). The app and the database can be opened only from the computer they run on.

You sign in with Google, so the app has to be registered there once, in the [Google Cloud console](https://console.cloud.google.com/auth/overview):

1. Create a project and fill in its consent screen: an app name and a contact address, for external users. Leave it in testing, add no permissions beyond name and email address, and add yourself as a test user.
2. Create an OAuth client of the type "Web application", with the redirect address `http://localhost:8000/auth/google/callback`.
3. Put what it gives you in `.env` as `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`, and nowhere else.

There is no sign-up. Let yourself in by the address of your Google account; the first person let in gets everything saved so far:

```sh
docker compose run --rm gateway python -m gateway.let_in ada@example.com
```

Then open http://localhost:8000 and sign in. More under [Accounts](#accounts).

### On Windows

You need only [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/), running, and [Git](https://git-scm.com/download/win). In PowerShell:

```powershell
git clone https://github.com/qw04/assistant.git
cd assistant
copy .env.example .env        # then add the two values from Google to .env, as above
docker compose up --build
```

`docker compose up --build` is what `just up` runs. Leave that window open, and let yourself in from a second one, in the same folder, with the `docker compose run` command above. Ctrl+C in the first window stops the app and keeps your data. Never add `-v` to `docker compose down`: that deletes it.

### The database's users

Each service has its own database user, and `docker compose up --build` makes them and their passwords before the services start. There is nothing to set or write down (ADR 0016).

It also moves a database made by an earlier version. Your data stays, and you can repeat it safely. Make a copy first:

```powershell
docker compose stop
docker compose up -d --wait db
docker compose exec db pg_dump -U assistant -Fc -f /tmp/before.dump assistant
docker compose cp db:/tmp/before.dump before.dump
docker compose exec db rm /tmp/before.dump
git pull
docker compose up --build
```

`before.dump` holds everything but the photos, which have a volume of their own that isn't touched. Keep it somewhere private and delete it once all is well. To see that the old password no longer works, run this in a second window and type it when asked. It must say `password authentication failed`:

```powershell
docker compose exec db psql -h db -U assistant
```

To put the copy back, which replaces everything saved since:

```powershell
docker compose stop
docker compose up -d --wait db
docker compose cp before.dump db:/tmp/before.dump
docker compose exec db pg_restore -U assistant -d assistant --clean --if-exists /tmp/before.dump
docker compose up --build
```

To look into the database yourself, use `docker compose exec db psql -U assistant`, which needs no password. A program on your computer can reach it at `localhost:5432` as `assistant_gateway`, with the password that `docker compose exec gateway cat /run/database/password` shows.

## Use the API

Most of the app's pages are still empty, so the API does more than the app. Once you are signed in, http://localhost:8000/docs sends requests as you, from the same browser. The examples below say what to send. To create a reminder:

```http
POST /reminders
Idempotency-Key: first

{"title": "Practise scales", "due_at": "2027-01-09T09:00:00Z"}
```

Or add a task and submit a day plan that gives it time (use a day that is still to come):

```http
POST /tasks

{"title": "Practise scales", "duration_minutes": 60}

PUT /day-plans/2027-01-09

{"day": "2027-01-09", "base_version": 0, "blocks": [{"task_id": "<id>", "starts_at": "2027-01-09T10:00:00Z", "ends_at": "2027-01-09T11:00:00Z"}]}
```

`POST /commitments` adds something fixed, such as a lecture, once or every week. A plan that overlaps one is refused, and one added over a planned block makes that day's plan say it is out of date and which block clashes.

`PATCH /commitments/{id}` changes its title, times or repeat in every week, past ones included. A weekly one can have a `last_day`. `PUT /commitments/{id}/skipped-days/2027-01-16` leaves out the week in which it starts on that day, and `DELETE` on the same address brings it back.

Import a calendar from an .ics file, or from a calendar's own link (https:// or webcal://), which is read again every hour:

```http
POST /calendars/file?name=Mine

<the file calendar.ics>

POST /calendars/link

{"name": "Work", "link": "https://example.com/private/basic.ics"}
```

Its events count as commitments for the year ahead, and all-day ones are shown without blocking time. The original calendar is never changed. For a newer export of the same file, use `PUT /calendars/{id}/file`. `GET /calendars` says when each was last read and why one has stopped working. A private link works like a password, so it is never logged or shown again (ADR 0008).

`GET /day-plans?first_day=2027-01-04&last_day=2027-02-14` gives every day in a range of up to 42 days, each as `GET /day-plans/{day}` gives it.

`GET /day-plans/2027-01-09/inputs` gives everything needed to plan that day: the current plan and its version, the tasks in it, the day's commitments, the tasks waiting and the rules. `POST /day-plans/2027-01-09/plan` is the slot for code that plans the day; none exists yet, so it answers 503. A plan that breaks a rule is refused with every problem listed.

Change a task with `PATCH /tasks/{id}`, finish it with `POST /tasks/{id}/complete`, give up on it with `POST /tasks/{id}/cancel`, or remove it with `DELETE /tasks/{id}`. Finishing, cancelling or deleting takes its blocks that haven't started out of the day plans. Editing leaves blocks where they are.

A task needs only a title: `duration_minutes`, `deadline`, `importance` (`low`, `normal` or `high`) and `activity` can come later, but it can't be planned without a duration. `GET /attention` lists the open tasks the day plans don't cover, or whose deadline has passed, and why. `POST /blocks/{id}/pin` makes every submitted plan keep that block as it is; `/unpin` undoes it.

`POST /repeating-tasks` adds something to do every day or every week, such as daily practice. Each day gets a task of its own, up to a week ahead, which waits for a time like any other:

```http
POST /repeating-tasks

{"title": "Practise scales", "repeats": "daily", "first_day": "2027-01-09", "duration_minutes": 60, "deadline_time": "20:30", "activity": "piano practice"}
```

Change, cancel or delete one of its tasks under `/tasks` and the others stay as they are. One that still needs time when the next one's day comes gets the status `lapsed`, so missed ones don't pile up (ADR 0009). `DELETE /repeating-tasks/{id}` stops it.

Once a block has started, say what happened with `PUT /blocks/{id}/check-in`: `done`, `need_more_time` or `didnt_start`, and `actual_minutes` for how long it really took. Send it again to correct it; `GET /blocks/{id}/check-ins` keeps every answer. The day plan shows each block's planned minutes and how far over the real time was. A block that didn't start, or ran into the next one, makes its day say that it is out of date and why, until a new plan is submitted. `GET /real-times?activity=piano%20practice` lists how long each block of an activity really took.

Write in your journal with `POST /entries`. `GET /entries` lists what you wrote, newest first and 50 at a time; for the next page, send the last entry's id as `before`. `first_day` and `last_day` limit it to days in your time zone. The one-line entries made for tasks you add directly are left out unless you send `include_quick=true`:

```http
GET /entries?first_day=2027-01-04&last_day=2027-01-10
```

File entries under your own categories: add one with `POST /categories`, then send every category an entry should be in to `PUT /entries/{id}/categories`, such as `{"category_ids": ["..."]}`. `GET /entries?category_id=...` lists the entries in one. Deleting a category keeps its entries.

Add-ons give entries extra fields and a way to sort by them (ADR 0013). The first is `priority`, which you set by hand to `low`, `normal` or `high`:

```http
PUT /entries/<id>/add-ons/priority

{"level": "high"}
```

`DELETE` on the same address clears it. `GET /entries?sort=priority` lists high ones first and those without a priority last. A task made from the entry starts with that importance unless you give it its own. `GET /add-ons` lists the add-ons, and `PUT /add-ons/priority` with `{"on": false}` turns one off: its fields and sorting are hidden and its data is kept until you turn it on again.

`GET /entries?progress=open` lists the entries that still have something to do: an action waiting for your answer, an open task or quick reminder, or a repeating task you haven't stopped. `all_done` lists those where something was completed and nothing is open, and `nothing_to_do` the rest. A cancelled, lapsed or deleted task counts for nothing. It works together with the days and the category.

`PATCH /entries/{id}` changes the text, and `DELETE /entries/{id}` takes an entry out of the list. Its tasks stay either way.

Add an image to an entry by sending the file. JPEG, PNG, WebP and HEIC are accepted, up to 20 MB each and 20 to an entry. With your own `id`, sending it again after a dropped connection is safe:

```http
POST /entries/<id>/images?id=<a new id>

<the file photo.heic>
```

The entry lists its `images`. `GET /entries/{id}/images/{image_id}` gives the image, and `DELETE` on the same address removes it and its file for good. Deleting an entry stops its images being served but keeps their files, as it keeps the text. The files are in `IMAGES_FOLDER`, `data/images` unless you set it, or a volume of their own under `just up`.

An entry can hold actions: things in it that may need doing. Add one by hand with `POST /entries/{id}/actions`: the sentence it comes from, word for word, and the task or quick reminder it could become. `GET /actions` lists the ones waiting for your answer:

```http
POST /entries/<id>/actions

{"sentence": "The tuner opens at nine.", "details": {"kind": "reminder", "title": "Ring the tuner", "due_at": "2027-01-11T09:00:00Z"}}
```

`POST /actions/{id}/confirm` makes the task or reminder, linked to the entry; send `details` to change them first. `POST /actions/{id}/dismiss` turns it down. Either can be repeated safely. `POST /actions/{id}/undo` takes back a confirmed one: its task is deleted or its reminder cancelled, and it counts as dismissed. A reminder you make yourself can name an entry too, with `entry_id`.

`PUT /entries/{id}/reading` takes everything found in an entry at once: its categories, new ones to suggest, and its actions, each of which is added now or asks first. `GET /entries/{id}/reading/inputs` gives everything needed to make one:

```http
PUT /entries/<id>/reading

{"text_version": 1, "category_ids": [], "new_categories": ["Piano"], "actions": [{"sentence": "The tuner opens at nine.", "details": {"kind": "reminder", "title": "Ring the tuner", "due_at": "2027-01-11T09:00:00Z"}, "add_now": false}]}
```

A reading that breaks a rule, or is of older text, is refused with every problem listed. Reading again replaces only what you haven't answered. `GET /category-suggestions` lists the new categories to `/accept` or `/dismiss`. `PATCH /settings/journal` with `{"always_ask": true}` makes every action ask first. `POST /entries/{id}/read` is the slot for code that reads the entry; none exists yet, so it answers 503 (ADR 0012).

`GET /settings` shows your time zone, planning hours, breaks and block lengths, and `PATCH /settings` changes the ones you send:

```http
PATCH /settings

{"timezone": "Asia/Kolkata", "break_minutes": 15, "planning_hours": {"saturday": {"start": "10:00", "end": "14:00"}, "sunday": null}}
```

Submitted plans are checked against them. A change moves no block: a day whose plan breaks a new rule says that it is out of date and which block breaks it. Everything is meant to be shown in the one time zone you set, and only you change it (ADR 0010).

Undo a plan with `POST /day-plans/{day}/restore`, which brings back an earlier version from `GET /day-plans/{day}/versions` as a new one. Blocks that have started stay as they are.

### Accounts

Let someone else in with the same command. `--undo` takes back a mistyped address until someone has signed in with it. Everyone sees only what is their own.

Under Settings, "Your account" shows where you are signed in, signs out any of those, or all the others at once. A sign-in lasts until it hasn't been used for 30 days. If one ends while you are typing, the page keeps what you typed and offers to sign in again.

In the API: `GET /account` says who is signed in, `GET /sign-ins` where, `DELETE /sign-ins/{id}` ends one, `POST /sign-ins/end-others` ends the rest and `POST /auth/sign-out` ends this one. Signing in needs a browser: open `/auth/google`. How it works is in ADR 0014.

## Develop

```sh
just install                  # Python packages, the web app's packages and a browser for its tests
just db                       # a Postgres of its own for the tests, on :5433
just check                    # lint, types, tests, for the backend and the web app (CI also runs `just scan` and builds images)
```

This needs Node 24 as well. How updates are taken, and what to do when the weekly scan fails: [docs/updates.md](docs/updates.md). To report a security problem: [SECURITY.md](SECURITY.md).

To change the web app, run `just up` and `just web`, then open http://localhost:5173/app/. More in [web/README.md](web/README.md).

## Layout

| Path | What it is |
|---|---|
| `web` | The web app, served by the gateway under `/app` |
| `services/gateway` | HTTP API: signing in, reminders, journal entries, their readings, categories, add-ons and actions, tasks, repeating tasks, commitments, calendars, day plans and settings |
| `services/planner` | For every account: keeps the reminders of blocks in line with the day plans, reads imported calendars again every hour or after a change of time zone, and adds the tasks of repeating ones |
| `services/scheduler` | Fires due reminders, emits `reminder.due` |
| `libs/accounts` | The accounts domain: who was let in, signing in with Google, and where people are signed in |
| `libs/reminders` | The reminders domain: lifecycle, storage, migrations |
| `libs/journal` | The journal domain: entries, their images, categories, add-ons and possible actions, and the checks on a reading |
| `libs/planner` | The planner domain: tasks, repeating tasks, commitments, imported calendars, day plans, the owner's settings and what a plan must respect |
| `libs/ical` | Fetches .ics calendars from links and reads them into events |
| `libs/database` | Postgres plumbing the domain libraries share: engine, migrations, change numbers, and the database's users and their rights |
| `libs/events` | Versioned event contracts |
| `libs/observability` | Logging set-up shared by services |
| `docs/adr` | Decisions and why |
| `docs/models` | The reminder lifecycle, day plans with check-ins, and the life of an action, model-checked with TLA+ |
| `docs/deploy/aws.md` | The AWS target |

Quality bar: [CONSTRAINTS.md](CONSTRAINTS.md). Terms: [GLOSSARY.md](GLOSSARY.md).
