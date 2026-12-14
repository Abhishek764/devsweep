# Roadmap

Updated 2026-11-05 from [ASSESSMENT.md](ASSESSMENT.md). GitHub is authoritative for issue state. Each milestone is a set of small, independently verifiable stages. Nothing is pushed, merged, published or released without maintainer approval.

## M1 — Safety hardening (implemented on `feat/m1-safety-hardening`, not merged)

| Stage | Change | Record |
|---|---|---|
| 1 | `yes`/`force` are command-line only | ADR 0002 |
| 2 | Global cache path validation; `--tool`/`--all`; numbered prompt; thumbnails removed | ADR 0003 (#8, #12, #39 partial) |
| 3 | Protected targets: nested `.git`, active Python env, current directory | #10 partial |
| 4 | Stay on the root's filesystem; `--cross-filesystems` | ADR 0004 (#13) |
| 5 | Links inside targets counted, not listed as skipped | #18 |
| 6 | Windows junction fallback in tests (skips 11 → 4); fixed symlinked cache base | ADR 0003 |

**Before merge:** Ubuntu + Windows CI green on the branch; maintainer review of the breaking changes in `CHANGELOG.md`.

## M2 — Evidence, risk tiers and an explicit plan

- `TargetSpec` gains `ecosystem`, `risk` (`safe`, `review`, `expensive`, `protected`) and a regeneration note; `Target` gains `evidence` (which markers matched).
- `CleanPlan`: selected targets with a fingerprint (path, type, device/inode, size, marker evidence). `devsweep plan --out plan.json` and `devsweep clean --plan plan.json` revalidate every item and refuse stale entries.
- JSON `schema_version`; documented exit codes (#19, #37).
- `docker` dry run lists exact prune commands and consequences (#23).
- **Acceptance:** a plan file never authorizes deletion of anything whose fingerprint changed; tests for each staleness case.

## M3 — Measured scan performance

- Synthetic workspace generator (repos × targets × files) and a benchmark script; record baseline numbers first.
- Cache Git status and project activity per project (#24); filter by type/size before sizing where semantics allow (#25); cooperative cancellation (#26).
- **Acceptance:** before/after numbers in CHANGELOG_ENGINEERING; no claims without them.

## M4 — Packaging and release (implemented on `feat/m1-safety-hardening`, not released)

- Single version source; next version > 0.2.0 (ADR 0005); reconcile PyPI 0.2.0.
- Release gated on tests (Linux, Windows, macOS), `twine check`, installed-wheel smoke test; SHA-pinned actions; PyPI trusted publishing (approval required).
- `update` installs released versions from PyPI instead of `main`.
- Verify `pip install devsweep-tool` and `uv tool install devsweep-tool` in clean environments.
- npm: ADR on a thin launcher (Python discovery, `pipx`/`uv` bootstrap, argument forwarding) versus documenting `uvx devsweep`. No second cleanup engine.

## M5 — Reporting and history

- **Done:** `devsweep report` — breakdown by ecosystem and project plus largest candidates, text and JSON, read-only (ADR 0008 changelog entry).
- Still open: measured reclaimed space (`shutil.disk_usage` delta) next to logical bytes; optional local history of operations, storing as little path information as possible.

## M6 — Ecosystem expansion

- Prefer official interfaces for caches (`npm cache clean`, `pip cache purge`, `uv cache clean`, `go clean -cache`) where present.
- New targets only with marker evidence, a risk tier and fixtures (#35); macOS cache paths (#33).

## Later

Interactive TUI, move-to-trash with recovery log (#36), GUI after the scan/plan APIs are stable, editor/CI integrations only for demonstrated problems.

## Still open from earlier P0/P1 lists

- #11 deletion race: closed on POSIX by handle-relative deletion (ADR 0009); a handle-based Windows implementation remains.
- #10: database and backup content detection and `protect` paths implemented (ADR 0010); other engines need fixtures first.
- #9, #14, #15–#17, #19–#23, #28–#32: verify individually before changing behavior.
