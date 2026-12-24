# Run `just` to list recipes. Install just: https://just.systems

default:
    @just --list

# Start Postgres, run migrations, start the services
up:
    docker compose up --build

# Stop everything (add -v to also delete the database and images)
down *args:
    docker compose --profile test down {{args}}

# Start a Postgres of their own for the tests you run on your machine
db:
    docker compose up -d --wait test-db

# Install everything: Python packages, the web app's packages and the browser its tests use
install:
    uv sync
    npm --prefix web ci
    npm --prefix web exec -- playwright install chromium

# Serve the web app while you change it, on http://localhost:5173/app/ (needs `just up`)
web:
    npm --prefix web run dev

# Lint, format check, type check and tests: the same checks CI runs
check: lint typecheck test check-web

lint:
    uv run ruff check .
    uv run ruff format --check .

typecheck:
    uv run mypy libs services tests

test *args:
    uv run pytest --cov --cov-report=term-missing {{args}}

# The web app's own types, lint, format check and browser tests
check-web:
    npm --prefix web run check

# Fix what ruff, eslint and prettier can fix automatically
fix:
    uv run ruff check --fix .
    uv run ruff format .
    npm --prefix web run fix

# Apply migrations to DATABASE_URL, as the owner of its schemas (`just up` does it by itself)
migrate:
    uv run python -m gateway.migrate

# Scan for committed secrets and vulnerable dependencies
scan:
    docker run --rm -v "$PWD:/repo" ghcr.io/gitleaks/gitleaks:v8.30.1 git /repo --redact --no-banner
    docker run --rm -v "$PWD:/src" ghcr.io/google/osv-scanner:v2.8.0 scan source -r /src
