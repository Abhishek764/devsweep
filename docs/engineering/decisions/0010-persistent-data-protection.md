# 0010: Protect targets that hold database or backup data

- **Date:** 2026-12-14
- **Status:** accepted
- **Related:** GitHub issue [#10](https://github.com/Abhishek764/devsweep/issues/10)

## Context

A target is offered for deletion when its marker evidence matches (for example `node_modules` next to `package.json`). The name and marker say nothing about what is inside. A bind-mounted database directory, a local SQLite file or a backup can live inside a directory that matches a target rule, and deleting it is not reproducible. M1 protections covered only a nested `.git`, the active Python environment and the current directory.

## Options considered

1. Name-only rules for directories such as `pgdata` or `mysql`. Rejected: data directories can have any name, and the rule says nothing about what is inside a matched target.
2. **Chosen:** inspect each target's tree for files and directories that only appear in database data or backups, and let users list paths to protect.
3. Detect every database engine. Rejected as a claim: the list covers common layouts and is documented as defense in depth.

## Decision

- `protect.persistent_data_reason(target)` walks the target without following links or junctions and protects it when it contains:
  - SQLite: a file ending in `.sqlite`, `.sqlite3`, `.db`, `.db3`, `.s3db` or `.sl3` **whose header is `SQLite format 3\0`** (packages ship non-database files with these suffixes);
  - PostgreSQL `PG_VERSION`; MySQL/MariaDB `ibdata1`, `mysql.ibd`, `aria_log_control`; MongoDB `WiredTiger`, `mongod.lock`; Redis `dump.rdb`, `appendonly.aof`, `appendonlydir`;
  - backups ending in `.bak`, `.backup` or `.dump`;
  - Docker volume data (`volumes/<name>/_data`).
  Names match case-insensitively on every platform.
- A directory or candidate file that cannot be read protects the target ("could not inspect ... for database or backup data"): uncertainty means skip.
- `config.toml` accepts `protect = ["/abs/path", "~/path"]`. A target that is, contains or is inside one of these paths is kept. Relative entries are an error (exit 2). Reading this key from the file is safe under ADR 0002 because it can only prevent deletion.
- The check runs in `scan` and again in `clean` immediately before deletion, so data that appears after the scan (or after `plan`) is still caught.

## Trade-offs and implications

- One extra name-only walk of each candidate target per scan and per clean. Measured with `benchmarks/synthetic_scan.py` (see CHANGELOG_ENGINEERING).
- False positives keep a target: a package that ships a real SQLite fixture makes its `node_modules` undeletable until the user removes it by hand. This is the intended direction of error.
- Engines and layouts outside the list are not detected; KNOWN_LIMITATIONS says so.

## Tests

`tests/test_protect.py`: one fixture per engine and for backups and Docker volumes; a `.db` file without a SQLite header does not protect; links are not followed; an unreadable subdirectory protects (POSIX); user-protected paths cover inside and above; `scan` reports the target as protected; `clean` skips a target that gained a database after the scan; `protect` in config applies to `scan` and relative entries are rejected.

## Revisit when

A real false positive from a common package appears (then narrow the rule for that layout, never widen deletion), or another engine's on-disk marker is requested with a fixture.
