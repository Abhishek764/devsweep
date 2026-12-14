# Engineering decision log

Historical rationale for existing design choices is unknown unless a record below cites evidence. New records are in `decisions/`.

| ID | Date | Status | Decision |
|---|---|---|---|
| [0001](decisions/0001-fail-closed-git-and-cache-scope.md) | 2026-10-30 | accepted | Fail closed when Git status is unknown, disable optional Git locks, identify activity from actual cleanup targets, and omit the broad Windows JetBrains data path. |
| [0002](decisions/0002-destructive-authorization-cli-only.md) | 2026-11-05 | accepted | `yes` and `force` are never read from the configuration file. |
| [0003](decisions/0003-global-cache-validation-and-selection.md) | 2026-11-05 | accepted | Validate global cache paths before listing and before deletion; require `--tool` or `--all` with `caches --yes`; drop the thumbnails cache. |
| [0004](decisions/0004-filesystem-boundary.md) | 2026-11-05 | accepted | Scan and clean stay on the scan root's filesystem unless `--cross-filesystems` is passed. |
| [0005](decisions/0005-pypi-name-ownership.md) | 2026-11-05 | superseded by 0011 | PyPI `devsweep` belongs to this project; next release must be newer than 0.2.0. Supersedes the #27 "name collision" blocker notes. |
| [0006](decisions/0006-target-evidence-and-plans.md) | 2026-11-05 | accepted | Targets carry ecosystem, risk tier and marker evidence; `plan` writes a reviewable file that `clean --plan` re-validates item by item. |
| [0007](decisions/0007-scan-performance.md) | 2026-11-05 | accepted | Cache Git status per repository and activity per project for one scan, filter types before sizing, and support cooperative cancellation. |
| [0008](decisions/0008-packaging-npm-launcher-and-update-source.md) | 2026-11-18 | accepted | One version source in `__init__.py`, a thin npm launcher with no cleanup logic, and `update --source` (`github` or `pypi`). |
| [0009](decisions/0009-handle-relative-deletion.md) | 2026-12-14 | accepted | Delete targets through directory handles opened with `O_NOFOLLOW` from the scan root down, so a path replaced after validation cannot redirect deletion; Windows re-checks every component instead. |
| [0010](decisions/0010-persistent-data-protection.md) | 2026-12-14 | accepted | Keep any target whose tree holds database or backup data (SQLite by header, PostgreSQL, MySQL/MariaDB, MongoDB, Redis, backups, Docker volumes) and honor `protect` paths from `config.toml`. |
| [0011](decisions/0011-distribution-name-devsweep-tool.md) | 2026-12-14 | accepted | PyPI `devsweep` belongs to another maintainer: publish as `devsweep-tool` on PyPI and npm; the command stays `devsweep`. Supersedes 0005. |
