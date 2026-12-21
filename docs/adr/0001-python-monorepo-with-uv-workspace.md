# Python monorepo with a uv workspace

All services live in one repository as members of one uv workspace with one lock file: each deployable is a folder under `services/`, and code shared between them is a library under `libs/`. One repository keeps cross-service changes in one pull request and lets CI build only the services a change touches; one lock file means every service runs the same dependency versions. Services import only from `libs/`, never from each other, so any service can later move to its own repository.
