# Assistant

A personal assistant that organises your schedule and reminds you of things, controlled by chat and voice. This repository is the backend: Python services on FastAPI, Postgres, deployed to AWS.

Right now it has one working path: create a reminder over HTTP, and the scheduler fires it at its due time. Everything that happens to a reminder is kept and can be read at `GET /reminders/{id}/history`.

## Run it

Needs Docker, [uv](https://docs.astral.sh/uv/) and optionally [just](https://just.systems).

```sh
cp .env.example .env          # set API_TOKEN to a long random string
just up                       # Postgres, migrations, gateway on :8000, scheduler
```

Then open http://localhost:8000/docs, or:

```sh
export API_TOKEN=dev-token    # or the value in your .env
curl -X POST localhost:8000/reminders \
  -H "Authorization: Bearer $API_TOKEN" -H "Content-Type: application/json" \
  -H "Idempotency-Key: first" \
  -d '{"title": "Practise scales", "due_at": "2027-01-09T09:00:00Z"}'
```

(`dev-token` is the compose default when `API_TOKEN` is unset. Set a real token in `.env` before exposing port 8000 beyond your machine.)

## Develop

```sh
uv sync                       # create .venv with every package
just db                       # Postgres only, for tests
just check                    # lint, types, tests (CI also runs `just scan` and builds images)
```

## Layout

| Path | What it is |
|---|---|
| `services/gateway` | HTTP API: auth and reminders |
| `services/scheduler` | Fires due reminders, emits `reminder.due` |
| `libs/reminders` | The reminders domain: lifecycle, storage, migrations |
| `libs/events` | Versioned event contracts |
| `libs/observability` | Logging set-up shared by services |
| `docs/adr` | Decisions and why |
| `docs/models` | The reminder lifecycle, model-checked with TLA+ |
| `docs/deploy/aws.md` | The AWS target |

Quality bar: [CONSTRAINTS.md](CONSTRAINTS.md). Terms: [GLOSSARY.md](GLOSSARY.md).
