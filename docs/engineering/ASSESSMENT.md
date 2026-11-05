# Product and engineering assessment

- **Date:** 2026-11-05
- **Baseline:** `main` @ `01b32a4` (before Milestone 1). Windows, Python 3.11: 68 passed, 10 skipped.
- **Compared against:** the product vision in [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md): a safety-first developer storage intelligence and cleanup platform.
- **Method:** read every module in `src/devsweep/`, the tests, CI/release workflows and engineering records, and ran the suite. Findings marked *confirmed* were verified in code; nothing here comes from issue titles alone.

Milestone 1 status for each safety gap is in the last column of section 4.

## 1. Current capabilities

| Command | What it does today |
|---|---|
| `scan [PATH]` | Walks a root without following links. Detects 24 registry targets (`targets.py`), each only with marker evidence: Node (`node_modules`, `.next`, `.nuxt`, `.svelte-kit`, git-ignored `dist`), Python (venvs with `pyvenv.cfg`, bytecode/tool caches), Cargo/Maven `target`, Gradle `build`/`.gradle`, Composer/Go `vendor`, Terraform, .NET `bin`/`obj`, Dart. Sizes targets in parallel, checks Git status and project activity, filters by age/size/type, prints a table or JSON. |
| `clean [PATH]` | Rescans, shows a plan, deletes only with `--yes` or a numbered interactive selection. Revalidates marker, containment, links and inode identity before `rmtree`. |
| `caches` | Lists a fixed table of global caches (npm, Yarn, pnpm, pip, uv, Cargo, Gradle, Go, VS Code, NuGet, JetBrains on Linux; Maven/NuGet packages opt-in) and removes them with `rmtree`. |
| `docker` | `docker system df`; with `--yes`, `docker image prune -f` and `docker builder prune -f`. Never volumes or containers. |
| `update` | Reinstalls from GitHub via pipx, uv or pip. |
| Other | TOML config, `.devsweepignore`, JSON output, progress bar on stderr, hard-link aware sizing (#47). |

## 2. Architectural strengths

- **Evidence before deletion.** A directory name never authorizes cleanup; a registry marker must match (`targets.marker_matches`).
- **Cleanup distrusts the scan.** `cleaner._safe_target` re-derives evidence, containment, link state and identity instead of trusting the `Target` record.
- **Fail-closed Git checks** (ADR 0001), dangerous-root refusal, no traversal through links or reparse points, no descent into detected targets.
- **Small, focused modules** with a data-driven target registry. No premature plugin system.
- **Honest records.** The TOCTOU window and sizing limits were already documented.

## 3. Architectural weaknesses

- **No explicit plan.** `clean()` both plans and executes; the CLI rescans and deletes in one run. A reviewed plan cannot be saved, inspected or checked for staleness.
- **Thin target model.** `TargetSpec` has no ecosystem, risk tier or regeneration cost. `Target` carries no evidence ("why was this detected?").
- **Caches bypass the tools.** `clear_command` is display-only; every cache is removed with `rmtree`.
- **Duplicated version** in `pyproject.toml` and `__init__.py`.
- **Partial quality gates.** Coverage measured for 4 modules; no type checker.

## 4. Safety gaps

| Priority | Gap (confirmed) | Milestone 1 |
|---|---|---|
| P0 | `cli._effective` read `yes`/`force` from `config.toml`. `yes = true` made `clean`, `caches` (every cache) and `docker` delete without any flag. | Fixed — ADR 0002 |
| P0 | Cache paths built from environment variables had no sanity checks (relative values, `XDG_CACHE_HOME=$HOME`, symlinked parents). `caches --yes` and the prompt were all-or-nothing. | Fixed — ADR 0003 |
| P1 | Scanner crossed filesystem/mount boundaries (#13). | Fixed — ADR 0004 |
| P1 | Active Python environment, the running install, or the current directory could be selected. | Fixed (`protect.py`) |
| P1 | A target containing a nested `.git` (vendored repo, checkout named `build`) was not refused. | Fixed (`protect.py`) |
| P1 | Symlinked/junctioned cache base directory (e.g. `~/.cache`) was not checked. Found once Windows junction tests ran. | Fixed — ADR 0003 |
| P2 | `docker --yes` shows no consequences before pruning (#23). | Open |
| P2 | Desktop thumbnails cache is outside product scope. | Removed |
| Known | Path-based TOCTOU between final validation and `rmtree` (#11). | Open (documented) |
| Known | Database/persistent-data content detection (#10 remainder). | Open |

## 5. Functional gaps

- No `plan`, `report` or `history` commands; no risk classification or ecosystem breakdown.
- No stable exit-code contract or JSON `schema_version` (#19, #37).
- Links inside targets flooded the skipped list (#18) — fixed in Milestone 1 (`internal_links`).
- macOS unsupported (#33).

## 6. Performance gaps

- `repository_status()` (a `git` subprocess) and a full `project_activity()` walk run **per candidate**, uncached (#24). Ten `__pycache__` directories in one repository mean ten Git calls and ten tree walks.
- Sizing runs before type and minimum-size filters (#25).
- No benchmark harness; no measured numbers; cancellation is Ctrl-C only.
- Milestone 1 adds one `stat` per traversed directory (filesystem boundary); unmeasured.

## 7. Packaging gaps

- The maintainer owns the PyPI `devsweep` project (0.2.0). The local tree says 0.1.0, so the next release must be newer than 0.2.0, and the contents of 0.2.0 need reconciling (ADR 0005).
- `update` installs unpinned `git+https://…` from `main`, not a released artifact.
- Release workflow builds and publishes a GitHub release without running tests, `twine check` or an installed-wheel smoke test; actions use tags, not SHAs.
- No macOS CI, no npm launcher, uv tool install unverified.

## 8. Product roadmap

See [ROADMAP.md](ROADMAP.md). Summary: **M1** safety hardening (done on branch) → **M2** evidence, risk tiers and an explicit, revalidated plan → **M3** measured scan performance → **M4** packaging and release → **M5** reporting and history → **M6** ecosystem expansion through official tool interfaces.

## 9. Immediate priorities

1. Review and merge the M1 branch after CI passes on Ubuntu and Windows.
2. M2: target evidence and risk tiers, then `plan --out` / `clean --plan` with staleness checks, JSON schema version and exit-code contract.
3. Reconcile PyPI 0.2.0 with this repository before any release.

## 10. Long-term opportunities

Storage intelligence across shared caches (pnpm store vs `node_modules` hard links), project-aware reports, user policies with conservative defaults, an interactive TUI, move-to-trash (#36), and later a GUI built on stable scan/plan APIs.
