# Each service has its own database user

Every service signs in to Postgres as itself and may do only what it needs. The gateway reads and writes rows in all four schemas. The planner does so in `planner` and `reminders`, and reads which accounts there are. The scheduler has only `reminders`. None of them can change a table, make one, or read which migrations have run. `assistant_owner`, which has nothing to do with the **Owner**, owns the schemas and only runs the migrations. The rights are listed in one place, `assistant_database.users`, and every run of the migrations gives them again, so new tables are covered.

No password is in the repository. `docker compose up` runs `database-users` before the migrations. It makes each password once and keeps it in a Docker volume of its own, which only that service can read. The user the database was made with, `assistant`, still exists because Postgres can't be without it, but has no password: only a program inside the database's own container gets in as `assistant`. That is also how `database-users` works, so it needs no secret, repeats safely, and moved the databases from before this decision without anyone typing anything.

A service's statement stops after 30 seconds, its wait for a lock after 5, and a transaction that does nothing after 60. Migrations wait 10 seconds for a lock, and one statement may take as long as it needs.

## Considered Options

- **Passwords in `.env`**: one place to look, but five values to make up by hand before anything starts, and changing one there wouldn't change it in the database.
- **One user without a superuser's powers for all services**: simpler, but a fault in the scheduler would still reach the journal.
- **Keeping the tests' database beside the real one**: one container fewer, but the tests drop every schema, so they need a user that may, on the same server as real data. They have `test-db` instead, which is emptied at every start, and the test helpers refuse a database whose name doesn't end in `_test`.

## Consequences

- A service that needs another schema fails in its tests until `SERVICES` in `assistant_database.users` says so, because the services' tests run with their rights.
- `docker compose down -v` deletes the passwords together with the database. If only the passwords are lost, the next start makes new ones.
- The database is published on this computer only, for development. Hosted, it should not be published at all.
