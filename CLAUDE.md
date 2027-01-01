# CLAUDE.md

Django app serving a word of the day as an image, from themed dictionaries filled with AI-generated words (OpenRouter). Setup, management commands and deployment are in `README.md`, environment variables in `.env.example`.

## Commands

```bash
# Required once before running tests
uv run django-admin collectstatic --noinput

uv run pytest --cov

# Update image snapshots after rendering changes
uv run pytest --snapshot-update
```

## Gotchas

- `WordProgress` and `Showing` are separate from `Word` and `Dictionary` because the Home Assistant startup import (`loaddata`) resets every field of the rows it loads.
- Images are drawn with Pillow and the bundled DejaVu Sans fonts, so that they render the same on every platform. Snapshots still allow a small pixel difference (`FuzzyPNGSnapshotExtension` in `tests/test_dailyword/conftest.py`).
- Tests fail on any warning.

## Home Assistant app

The repo root doubles as a Home Assistant app repository: `repository.yaml` describes the repository, `config.yaml` the app.

Passing the `BUILD_ARCH`/`BUILD_VERSION` build args turns the image into its Home Assistant variant (runs as root, reads `/data/options.json`).

## Releases

Merging the release-please PR tags the version and publishes the images (`release.yml`, then `publish.yml`). Never edit `CHANGELOG.md`, `.release-please-manifest.json` or the `version` in `config.yaml` by hand.

The jobs in `main.yml` are the required status checks on `main`. CI doesn't run on PRs that only change the files release-please edits (`paths-ignore`), and `release.yml` marks the checks as passed on the release PR:

- When renaming or adding a job, update the list in `release.yml` and the ruleset.
- A PR that only changes `config.yaml` can't be merged, because its checks stay pending: change another file too.
- If the release PR's checks are pending, re-run all jobs of the last Release run on `main`: it rebuilds the PR and marks them again.

Use [Conventional Commits](https://www.conventionalcommits.org/) with a subject of at most 72 characters. Every type ends up in the release notes that users read, and commits without a type are ignored.

## Development policies

- Aim for 100% test coverage when it makes sense.
- For new features, write the tests first.
- Keep this file up to date, but only with what the code and `README.md` don't already show.
