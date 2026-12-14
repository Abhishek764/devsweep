# Changelog

## 0.3.1 - 2026-12-14

Changed:

- The PyPI and npm package is now `devsweep-tool`, because the PyPI name
  `devsweep` belongs to an unrelated project. The command is still `devsweep`.
  `update --source pypi` and the npm launcher fetch `devsweep-tool`.

## 0.3.0 - 2026-12-14

New:

- `devsweep report [PATH]` summarizes reclaimable space grouped by ecosystem
  and by project and lists the largest targets. It never deletes anything and
  accepts the same filters as `scan`; `--top N` controls the largest list.
  JSON output adds `total_bytes`, `item_count`, `by_ecosystem`, `by_project`,
  and `largest`.
- `devsweep update --source pypi` installs the released PyPI package; the
  default stays `github` until a release newer than PyPI 0.2.0 exists. The pip
  fallback no longer passes `--user` inside a virtual environment.
- An npm launcher (`npm/`) lets `npx devsweep` / `npm i -g devsweep` run the
  Python implementation. It contains no cleanup logic: it finds a Python with
  DevSweep (or bootstraps one via `uvx`/`pipx`) and forwards arguments, stdio
  and exit code unchanged.

Packaging:

- The package version has a single source (`devsweep.__version__`); packaging
  metadata reads it dynamically.
- The release workflow runs tests, `twine check --strict`, and an
  installed-wheel smoke test before building, and matches the tag to the
  package version. PyPI publishing stays a manual, reviewed step.

Safety hardening (Milestone 1). Several defaults are stricter:

- **Breaking:** `yes` and `force` are no longer read from `config.toml`. They
  must be passed on the command line; DevSweep warns if the file sets them.
- **Breaking:** `devsweep caches --yes` now requires `--tool NAME` (repeatable)
  or `--all`; on its own it exits with status 2 and deletes nothing. The
  interactive prompt takes numbers and ranges.
- Global cache paths are validated before listing and again before deletion
  (absolute, not home or a system root, expected location, no symlinked or
  junctioned parents). Refused paths are summarized; details via `--verbose`
  or JSON `rejected`.
- The desktop thumbnails cache is no longer offered.
- Targets that contain a `.git` entry, the active Python environment, or the
  current working directory are never removed and are reported as protected.
- Scan and clean stay on the scan root's filesystem; `--cross-filesystems`
  opts in to other mounts.
- Links inside a target are counted (`internal_links` in JSON) instead of being
  listed one by one as skipped.
- An `--exclude` or `.devsweepignore` pattern that matches plain files no
  longer lists each file as skipped; only excluded directories are reported.
- An unknown `--type` name (on the command line or in `config.toml`) is an
  error (exit 2) that lists the known types, instead of silently matching
  nothing.
- `caches --tool NAME` with an unknown name is an error (exit 2) that lists
  the known tools, before any cache is read.
- Deletion runs through directory handles opened without following links from
  the scan root down (Linux, macOS), so a target or parent replaced by a link
  after validation is skipped instead of redirecting the deletion (#11).
- A target that holds database or backup data (SQLite, PostgreSQL,
  MySQL/MariaDB, MongoDB, Redis, `.bak`/`.backup`/`.dump`, Docker volume data)
  is protected, checked at scan time and again before deletion. `protect` in
  `config.toml` lists further paths to keep (#10).

## 0.1.0 - 2026-10-21

- Initial safety-first scanner, cleaner, cache inventory, and Docker reporting
  commands.
