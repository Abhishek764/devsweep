# 0006: Target risk tiers, evidence and reviewable plan files

- **Date:** 2026-11-05
- **Status:** accepted
- **Related:** GitHub issues [#19](https://github.com/Abhishek764/devsweep/issues/19), [#20](https://github.com/Abhishek764/devsweep/issues/20), [#23](https://github.com/Abhishek764/devsweep/issues/23), [#37](https://github.com/Abhishek764/devsweep/issues/37)

## Context

Every target looked equally disposable: the output gave no reason for a detection and no idea of the cost of removing it (a `__pycache__` versus a hand-built virtual environment). Cleanup could not be reviewed separately from execution: `clean` rescanned and deleted in one run, so the plan a user approved existed only on screen. The interactive prompt asked for item numbers without showing numbers (#20). JSON had no version and exit codes were undocumented (#19, #37). `docker` listed nothing before pruning (#23).

## Decision

**Metadata.** `TargetSpec` gains `ecosystem`, `risk` and `regenerate`. Risk tiers describe removal cost, not permission:

| Tier | Meaning | Examples |
|---|---|---|
| `safe` | Cache rebuilt automatically | `__pycache__`, `.next`, `.gradle` |
| `review` | Build output; rebuilt by the project's build | `target`, `build`, `dist`, `.tox` |
| `expensive` | Dependencies; needs reinstall/download | `node_modules`, venvs, `vendor` |

Each marker rule has a readable evidence string (`MARKER_EVIDENCE`); `_spec()` refuses entries without a known tier or evidence. Targets carry `ecosystem`, `risk`, `evidence`.

**Plans.** `plan.py` defines a versioned JSON plan (`kind: devsweep-plan`, `schema_version: 1`) with the root, creation time, selection policy, and per item: path, project, type, size, `st_dev`/`st_ino`, ecosystem, risk, evidence. `devsweep plan --out FILE [--select ...]` writes one atomically (temporary file + `os.replace`). `devsweep clean --plan FILE` is a dry run unless `--yes`.

Executing a plan treats the file as untrusted:

1. Parse strictly (types, absolute paths, known kind/version); otherwise exit 2.
2. Refuse plans older than 7 days or dated in the future, plans for a different root, and dangerous roots.
3. Per item, mark stale when the path is gone, its device, inode or change time (`st_ctime_ns`) changed (Linux reuses inode numbers, so device and inode alone cannot detect a replaced directory), its repository is now dirty/unknown, or its project became active within the plan's `older_than`.
4. Pass the remaining items to the normal `cleaner.clean()`, which re-checks containment, markers, protection, filesystem device, links and identity.

**Contracts.** Exit codes 0/1/2/130 are constants in `cli.py` and documented in the README. Every JSON document starts with `schema_version: 1`; adding fields does not bump it. Target JSON adds `absolute_path`, `ecosystem`, `risk`, `evidence`. The clean preview is numbered; `docker` lists its exact prune commands and effects.

## Options rejected

- **Signing plan files:** protects against nothing the revalidation does not already cover, and needs key management.
- **Size-drift staleness:** sizes change for harmless reasons (a cache grows); identity and activity are better signals.
- **Risk tiers that change behaviour (for example, refusing `expensive` without a flag):** deferred until users have seen the tiers; would be a separate decision.

## Trade-offs

- Plans store absolute paths; they are local files the user chose to write and are never uploaded.
- A plan made with `--force` keeps that policy when executed; that is what the user reviewed.
- `cli.py` grew; it is organised into parsing, rendering and command sections, with shared `_run_scan`, `_interactive`, `_ask_selection` and `_emit_json` helpers.

## Tests

`tests/test_targets.py` (registry invariants, metadata on results); `tests/test_plan.py` (round trip; seven malformed-plan cases; plan deletes nothing; dry run vs `--yes`; replaced target; activity after plan; old plan; other root; edited plan cannot escape its root; `--select`; `schema_version` on every command's JSON; Docker preview).
