# Engineering changelog

## 2026-12-14 - Verification fixes, #11 deletion race and #10 persistent data

- **Request:** Make the project runnable and complete, open the PR, then close #11 and #10.
- **Changes:** PR #48 (items 1-2) and branch `fix/delete-race-and-protected-data` (items 3-4):
  1. Fixes from exercising the CLI: excluded plain files were listed as skipped; unknown `--type`/`--tool` names matched nothing with exit 0; `caches --tool` sized every cache before filtering (over 120 s locally, now 0.4 s); the npm tarball had no LICENSE.
  2. Fixes from CI: `clean --plan` deleted a replaced target on Linux because inode numbers are reused (plan items now record `st_ctime_ns`); a case-sensitivity test assumed every non-Windows filesystem is case-sensitive; the macOS smoke test ran under `/var`, which `clean` refuses.
  3. #11: deletion walks down from the scan root through `O_NOFOLLOW` directory handles (ADR 0009). On Linux a parent swapped for a link after validation made a path-based `rmtree` delete data outside the root; `remove_tree_beneath` refuses it. Global caches use the same mechanism from their base directory.
  4. #10: targets holding database or backup data are protected, and `protect` paths come from `config.toml` (ADR 0010).
- **Measured:** `benchmarks/synthetic_scan.py --repos 20 --files 2000 --repeat 5 --no-git` on WSL Ubuntu, Python 3.12 (220 targets, 40,400 files), minimum per round: before #10 3.87 s / 4.16 s, after 3.99 s / 3.88 s. The name-only content walk is within run-to-run noise next to the stat-per-file sizing walk.
- **Verification:** Windows 11 Python 3.9/3.11/3.13 and WSL Ubuntu Python 3.12 test suites; CI on Ubuntu 24.04, Windows and macOS.
- **Not verified:** a handle-based deletion on Windows (documented limitation, ADR 0009).

## 2026-11-18 - Milestone 4 packaging and first Milestone 5 report

- **Request:** Complete the project and make it a strong tool.
- **Changes (branch `feat/m1-safety-hardening`):**
  1. Single-source version (`devsweep.__version__`); `pyproject.toml` reads it dynamically (ADR 0008, #31).
  2. `devsweep update --source {github,pypi}`; default stays `github` until a release newer than PyPI 0.2.0; pip fallback drops `--user` inside a virtualenv (ADR 0008, #32).
  3. npm launcher in `npm/`: pure Python-runtime resolver plus a thin forwarder, no cleanup logic (ADR 0008).
  4. Release workflow gates on tests, `twine check --strict` and an installed-wheel smoke test across Ubuntu/Windows/macOS; tag must match the version. PyPI publish stays manual.
  5. **New command** `devsweep report`: reclaimable space grouped by ecosystem and project plus the largest targets, text and JSON, read-only. This is the first Milestone 5 (reporting) slice and the "explain" step of discover → explain → plan → clean.
- **Fixes found while completing M4:** `node --test <dir>` and `node --test "<glob>"` are not portable across Node 18/20/22 on Windows; the launcher tests now run via `node --test` auto-discovery from `npm/` (package script and CI step updated).
- **Verification (Windows 11, Python 3.11, `.venv`):** `pytest -q` — 132 passed, 4 skipped (was 126/4). `ruff check .` passed. `python -m build` produced `devsweep-0.3.0` from the dynamic version. `npm test` — 9 passed. Manual `report` smoke on a synthetic workspace showed correct ecosystem/project/largest grouping and left files in place.
- **Not verified:** Linux/macOS locally; CI on the branch (not pushed); PyPI ownership and a real `--source pypi` install (blocked on ADR 0005).

## 2026-11-05 - Assessment and Milestone 1 safety hardening

- **Request:** Audit the repository against the product vision, then implement the next milestone in small verifiable stages.
- **Assessment:** [ASSESSMENT.md](ASSESSMENT.md) (capabilities, strengths, weaknesses, safety/functional/performance/packaging gaps, roadmap). Roadmap rewritten as M1–M6 in [ROADMAP.md](ROADMAP.md).
- **Changes (one commit each, branch `feat/m1-safety-hardening`):**
  1. `yes`/`force` never read from config; warning when present (ADR 0002).
  2. Global cache path validation before listing and deletion; `--tool`, `--all`, numbered prompt; `caches --yes` alone exits 2; thumbnails removed (ADR 0003).
  3. `protect.py`: refuse targets containing `.git`, the active Python environment, or the current directory; scanner reports them as protected.
  4. Filesystem boundary via `st_dev`; `--cross-filesystems` on `scan`/`clean` (ADR 0004).
  5. Links inside targets counted as `Target.internal_links` instead of skipped rows (#18).
  6. Test helper falls back to Windows junctions; this exposed and fixed an unchecked symlinked cache base.
  - Also: removed `AUDIT_REPORT.md` (superseded by these records); ADR 0005 records maintainer ownership of PyPI `devsweep`.
- **Behavior changes:** listed under *Unreleased* in `CHANGELOG.md` (two are breaking for scripts: config `yes`/`force`, `caches --yes`).
- **Verification (Windows 11, Python 3.11, fresh `.venv`):** `pytest -q -rs` — 96 passed, 4 skipped (was 68 passed, 10 skipped). `ruff check .` passed. Manual smoke on scratch fixtures: config `yes = true` + `clean` deleted nothing and warned; `caches --yes` exited 2; JSON cache listing unchanged in shape apart from new `rejected`.
- **Not verified:** Linux/macOS locally; CI on the branch (not pushed); the extra `stat` per directory is unbenchmarked; PyPI ownership.

### Handoff

- **Branch:** `feat/m1-safety-hardening` off `main` @ `01b32a4`; 8 local commits, nothing pushed.
- **New code:** `src/devsweep/protect.py`; `caches.validate_cache_path`, `discover_caches`, `select_caches`, `RejectedCache`; `platform_utils.device_id`; `sizes.SYMLINK_SKIPPED`; `scan(..., cross_filesystems=)`, `clean(..., cross_filesystems=)`; CLI `--tool`, `--all`, `--cross-filesystems`; `cli.CLI_ONLY_KEYS`.
- **Next:** push branch and confirm Ubuntu/Windows CI (needs approval); then M2 (target evidence, risk tiers, `plan --out`/`clean --plan`, JSON schema version, exit codes). Open safety items: #11 race, #10 content detection, #23 Docker preview.
- **Pending maintainer actions:** review breaking changes; confirm PyPI ownership and what 0.2.0 was built from.

## 2026-10-30 - Make Windows self-update reliable

- **Problem:** A running uv-managed `devsweep.exe` cannot replace its own tool environment because Windows locks the active `Scripts` directory. The old updater then fell back to an environment without pip.
- **Changes:** uv updates launched from a uv-managed Windows installation are deferred to a detached retry that runs after DevSweep exits; the command reports the scheduled state clearly.
- **Regression coverage:** Added an updater test proving the uv process is not run synchronously when deferral is selected.

## 2026-10-30 - Add an in-place update command

- **Request:** Installed users had no documented way to fetch newer DevSweep releases.
- **Changes:** Added `devsweep update`, which refreshes the GitHub installation through pipx, uv, or the active Python environment and preserves native package-manager download progress. Installers and README now show the command.
- **Verification:** `devsweep update --help`, Ruff, Python compilation, and `git diff --check` passed. No live update was run.

## 2026-10-30 - Scope Python cache activity to the nearest project

- **Problem:** GitHub issue #16 reproduced: when Python projects are nested under a workspace with its own Python marker, the outer marker replaced the nearest project and sibling activity could make a stale cache appear recent.
- **Changes:** Python cache project resolution now retains the nearest Python marker for labels and activity; Git status continues to inspect enclosing repositories.
- **Regression coverage:** Added two sibling Python projects, with recent activity in one and an old cache in the other; the cache remains associated with the stale project.
- **Verification:** Scanner tests: 19 passed, 4 skipped. Ruff and `git diff --check` passed on Windows.

## 2026-10-30 — Git and target-safety corrections

- **Problem:** Open reports #4, #6, #7, and #8 concern Git verification, incidental repository writes, activity detection, and an overly broad Windows JetBrains path. The current source confirmed those gaps.
- **Changes:** `git.py` distinguishes absent Git metadata from unknown status and runs status with optional locks disabled. `scanner.py` fails closed for unknown status (even with force) and only excludes directories positively recognized by a target marker. `caches.py` no longer offers the broad Windows JetBrains directory for deletion.
- **Regression tests:** Added scanner cases for source files under `bin`, unknown Git status under force, and the Git command flags; added Windows cache-target exclusion assertion.
- **Verification:** `.venv\\Scripts\\python.exe -m pytest -q -rs` — 57 passed, 10 skipped. `.venv\\Scripts\\python.exe -m ruff check .` and `python -m pip check` — passed. `python -m build` produced wheel and sdist; a fresh temporary venv installed the wheel and `devsweep --help` succeeded. `twine check` was unavailable because Twine is not installed. `git diff --check` passed with Git line-ending conversion warnings.
- **Distribution finding:** PyPI currently serves a different `devsweep` 0.2.0 project at the requested distribution name. Local metadata remains 0.1.0; publication under this name is blocked pending a naming decision.
- **Limitations:** Tests and wheel install ran on Windows only. The race between final path validation and recursive deletion remains. The remote issue and PR state is recorded in `ISSUE_TRACKER.md`.

## 2026-10-30 — Honor optional configuration values

- **Problem:** GitHub issue #14 reports that settings from the TOML file do not take effect when corresponding CLI options are omitted. `_config_value()` returned the hard-coded default for `None` instead of consulting the config.
- **Changes:** Omitted and false boolean CLI values now fall back to configuration; explicit non-default CLI values retain precedence. Empty `XDG_CONFIG_HOME`/`APPDATA` values fall back to the home-based default instead of creating a relative config path.
- **Regression tests:** Added tests for config-only older-than, minimum size, sort, force, target and exclusion settings; CLI precedence; and empty XDG config home.
- **Verification:** `.venv\\Scripts\\python.exe -m pytest -q -rs` — 60 passed, 10 skipped. Ruff, pip check, and `git diff --check` passed.
- **Limitations:** The issue remains open remotely; other reported config/documentation mismatches have not all been addressed.

## 2026-10-30 — Nested Git state, ignore glob and workflow permissions

- **Problems:** Nested scans missed enclosing Git repositories (#5); `**/dist` failed to match a root-level target (#15); CI did not declare minimal workflow permissions (#30).
- **Changes:** Git status searches `.git` metadata from the project through its ancestors; the ignore matcher handles zero-directory `**/` prefixes; CI now declares `contents: read`.
- **Regression tests:** A scan below a dirty parent repo is skipped; root and nested `**/dist` patterns match; existing wildcard tests remain.
- **Verification:** `.venv\\Scripts\\python.exe -m pytest -q -rs` — 61 passed, 10 skipped. Ruff, pip check, and `git diff --check` passed.
- **Remaining:** Git worktree coverage and full ignore semantics are not implemented. Workflow action references still use major tags instead of immutable commit SHAs. GitHub issue states were not updated.

## 2026-10-30 — Graffiti branding and progress feedback

- **Request:** Add DevSweep graffiti branding on the GitHub landing page, a scan progress bar, and download progress during installation.
- **Changes:** Added `assets/devsweep-graffiti.svg` and placed it at the top of the README. Replaced the CLI's count-only scan indicator with a determinate terminal bar written to stderr; JSON stdout stays clean and non-TTY/quiet runs remain silent. Install scripts label the download/install step and enable pip's native transfer bar; uv/pipx output is passed through.
- **Regression coverage:** Existing TTY JSON scan test now checks that the progress bar reports completion without corrupting JSON. Scanner test verifies total candidate count is supplied to the progress callback.
- **Verification:** Full pytest suite, Ruff, SVG XML parsing, PowerShell parser validation, Bash syntax validation, and `git diff --check` passed on Windows/WSL.
- **Limitations:** Installer transfer bars are provided by pipx/uv/pip and only appear when those tools detect a capable terminal. The installer was syntax-checked, not run against GitHub or a package registry.
