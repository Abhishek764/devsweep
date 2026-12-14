# 0007: Per-scan caching, early type filter and cooperative cancellation

- **Date:** 2026-11-05
- **Status:** accepted
- **Related:** GitHub issues [#24](https://github.com/Abhishek764/devsweep/issues/24), [#25](https://github.com/Abhishek764/devsweep/issues/25), [#26](https://github.com/Abhishek764/devsweep/issues/26)

## Context

`scan()` ran `repository_status()` (one `git status` subprocess) and `project_activity()` (a full project walk) once **per target**, and sized every candidate before applying the `--type` filter. Issue #24 predicted this was slow; there were no measurements.

## Measurement first

`benchmarks/synthetic_scan.py` builds a workspace of Git repositories, each with a `node_modules` and several `__pycache__` packages, ages every file, and times `scan()` while counting calls. Same workspace, same machine (Windows 11, Python 3.11.9, NTFS SSD), 20 repositories, 220 targets, 4,400 files, `--repeat 3`, minimum time:

| Version | Time | `git status` calls | activity walks |
|---|---|---|---|
| Before (commit `895ef9b`) | 11.26 s | 220 | 220 |
| After | 1.58 s | 20 | 220* |

\*Each benchmark package contains a `.py` file, so the scanner correctly treats it as its own Python project; those walks are small. In a repository where many targets share one project, activity walks drop to one per project (covered by tests).

## Decision

- **Git status per repository.** `git.repository_root()` finds the nearest `.git`; status is cached per repository root for the duration of one scan. `git status --porcelain` describes the whole worktree regardless of the subdirectory, so the cached value is identical.
- **Activity per project.** Cached by normalized project path for one scan.
- **Type filter before sizing.** `--type` does not depend on size, so non-matching candidates are dropped before the sizing thread pool. `--min-size` still needs the size.
- **Cooperative cancellation.** `scan(cancel=threading.Event)` checks the event per directory and per sized target and raises `ScanCancelled`; pending sizing work is cancelled (`shutdown(cancel_futures=True)`). Scanning is read-only, so cancelling leaves nothing half-done. Ctrl-C keeps working as before.

Caches live only inside one `scan()` call. Cleanup and plan execution never reuse them, so a status that changes between scan and clean is still seen.

## Rejected

- **Persistent caches across runs:** stale data would undermine the safety checks.
- **Parallel Git calls:** unnecessary once calls are per repository; would make output order and resource use harder to reason about.

## Tests

`tests/test_scan_performance.py`: one status call for five targets in one repository; one activity walk for four targets in one project; type filter avoids sizing other types; a set cancel event raises `ScanCancelled`. The existing progress test now expects no sizing for filtered-out types.

## Revisit when

Benchmarks on Linux/macOS or network filesystems show a different bottleneck (for example, the extra `stat` per directory from ADR 0004).
