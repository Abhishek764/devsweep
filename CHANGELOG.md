# Changelog

## Unreleased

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

## 0.1.0 - 2026-10-21

- Initial safety-first scanner, cleaner, cache inventory, and Docker reporting
  commands.
