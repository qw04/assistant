# Run `just` to list recipes. Install just: https://just.systems

default:
    @just --list

# Start Postgres, run migrations, start gateway and scheduler
up:
    docker compose up --build

# Stop everything (add -v to also delete the database volume)
down *args:
    docker compose down {{args}}

# Start only Postgres, for running tests on your machine
db:
    docker compose up -d --wait db

# Lint, format check, type check and tests: the same checks CI runs
check: lint typecheck test

lint:
    uv run ruff check .
    uv run ruff format --check .

typecheck:
    uv run mypy libs services

test *args:
    uv run pytest --cov --cov-report=term-missing {{args}}

# Fix what ruff can fix automatically
fix:
    uv run ruff check --fix .
    uv run ruff format .

# Apply migrations to DATABASE_URL
migrate:
    uv run python -m assistant_reminders.migrate

# Scan for committed secrets and vulnerable dependencies
scan:
    docker run --rm -v "$PWD:/repo" ghcr.io/gitleaks/gitleaks:v8.30.1 git /repo --redact --no-banner
    docker run --rm -v "$PWD:/src" ghcr.io/google/osv-scanner:v2.8.0 scan source -r /src
