# Updates

A new version of a Python or npm package waits 7 days before it can be locked, because a poisoned release is usually found within hours or days. `pyproject.toml` (`exclude-newer`) and `web/.npmrc` (`min-release-age`) hold the wait. It counts when a version is chosen; installing uses the lock files as they are.

npm older than 11.10 ignores the wait, so the web app refuses it. Node 24 brings a new enough one.

Every Monday Dependabot opens one pull request with everything that has waited long enough: packages, base images, scanners and GitHub actions. Images and actions are pinned to an exact copy, with the version beside it for people. If one update in it breaks something, comment `@dependabot ignore <name> major version` and it is left out from then on.

Some moves are left for a change of their own:

- **Another Node or Python line, or a new major version of Postgres.** Dependabot doesn't propose these. Postgres can't read an older major version's data, so that one needs the data moved too.
- **uv 0.15 or later.** Dependabot doesn't propose it. The `uv_build` range in every `pyproject.toml` has to allow it, or uv downloads a build tool that no lock file covers.

## When the weekly scan fails

The scan (`.github/workflows/weekly-scan.yml`) looks at the locked packages and inside the container images. It fails only for a known weakness with a fix, or when the scan itself didn't work, and then opens an issue. Run one part here with `scanners/weekly.sh packages`, or `scanners/weekly.sh image <name>` for an image on this computer.

If the fix is a week old, merge Dependabot's pull request or update as usual. If it is newer, and the weakness matters to us, let it through as below. A fix that only an image's maintainers can make goes in `scanners/images.toml` with its reason.

GitHub stops weekly runs after 60 days without any activity in a public repository. Turn it on again under Actions, Weekly scan.

## Letting an urgent fix through

Name the package, so that everything else still waits.

**Python.** In `pyproject.toml`, under `[tool.uv]`, add the line below, then run `uv lock --upgrade-package starlette`. Take the line out again once the version is a week old.

```toml
exclude-newer-package = { starlette = false }
```

**npm.** In `web/`, name the package and any of its own packages that are as new. Nothing is left behind to undo.

```sh
npm install react-router@8.5.6 --min-release-age-exclude=react-router
```

**An image or action.** Change the version and the digest or commit by hand. `docker buildx imagetools inspect <image>:<version>` shows an image's digest.
