# 0003: Validate global cache paths and require explicit cache selection

- **Date:** 2026-11-05
- **Status:** accepted
- **Related:** GitHub issues [#8](https://github.com/Abhishek764/devsweep/issues/8), [#12](https://github.com/Abhishek764/devsweep/issues/12), [#39](https://github.com/Abhishek764/devsweep/issues/39); ADR [0001](0001-fail-closed-git-and-cache-scope.md), [0002](0002-destructive-authorization-cli-only.md)

## Context

`caches.cache_specs()` built every path from environment variables (`HOME`, `USERPROFILE`, `XDG_CACHE_HOME`, `XDG_DATA_HOME`, `LOCALAPPDATA`, `APPDATA`, `TEMP`, `NUGET_PACKAGES`) and `clean_caches()` passed it to `shutil.rmtree` after only a symlink check on the final component. Nothing checked that the result was absolute, below a dedicated base, free of symlinked parents, or distinct from the home directory. Examples of unsafe outcomes:

- `XDG_CACHE_HOME=relative` → paths relative to the current directory.
- `XDG_CACHE_HOME=$HOME` → `~/pip`, `~/yarn`, `~/uv`, `~/JetBrains` (possibly user directories) offered for deletion.
- `~/.cache` symlinked elsewhere → deletion follows the parent link.

Cleanup was also all-or-nothing: the interactive prompt asked "Clear all listed caches?" and `caches --yes` cleared every listed cache.

## Options considered

1. Delegate to each tool's own clear command. Preferred long-term (M6) but tools may be missing, versions differ, and several caches have no command. Deferred.
2. Allow-list exact absolute paths. Breaks legitimate XDG/`LOCALAPPDATA` customisation.
3. **Chosen:** keep the table, record how each path was built (`base`, fixed `tail`, `env_base`), and validate the path independently before listing and again before deletion. Make selection explicit.

## Decision

`validate_cache_path(spec)` refuses a cache when the path:

- is not absolute;
- is a dangerous root (`platform_utils.is_dangerous_root`), is the home directory, or contains it;
- comes from an environment base that is the home directory or a system directory;
- has no fixed tail and was not explicitly user-configured (`NUGET_PACKAGES`);
- does not end with its expected tail, or resolves (`realpath`) to a path that does not;
- has a symlink/junction at the final component, any fixed tail parent, or the base directory itself;
- is not a directory.

Relative environment values are ignored in favour of the home-based default, following the XDG base directory rule. `discover_caches()` returns accepted entries and `RejectedCache` reasons; the CLI summarises rejections (details with `--verbose`; JSON `rejected`). `clean_caches()` re-runs validation immediately before `safe_rmtree`.

Selection: `--tool NAME` (repeatable, case-insensitive) filters the list. `--yes` requires `--tool` or `--all`, otherwise exit 2 with nothing deleted. The interactive prompt is numbered and reuses `cleaner.parse_selection`.

The `thumbnails` entry (`~/.cache/thumbnails`) was removed: desktop thumbnail caches are not developer data and fall outside the product scope.

## Trade-offs and implications

- Behaviour change: `caches --yes` alone no longer clears anything. Documented in `CHANGELOG.md` and README.
- A user who deliberately sets `XDG_CACHE_HOME=$HOME` loses cache cleanup for XDG-based entries. Accepted; the alternative risks user directories.
- A relocated cache base (for example `~/.cache` symlinked to another disk) is refused. This fails closed; pointing `XDG_CACHE_HOME` at the real directory restores cleanup. Found when Windows junction tests started running (Stage 6).
- The tail check cannot prove a directory is really the tool's cache (no content fingerprinting). Path-based TOCTOU between validation and `rmtree` remains, as for project targets.

## Tests

`tests/test_caches.py`: relative XDG fallback; `XDG_CACHE_HOME` equal to home rejected; cache containing home rejected; drive-root base rejected; tail mismatch rejected; symlinked `~/.cache` rejected (skipped where symlinks are unavailable); `clean_caches` revalidates; `--yes` alone exits 2; `--tool pip --yes` clears only pip; `--all --yes` clears all; thumbnails absent.

## Revisit when

M6 adds official tool interfaces for cache clearing, or content fingerprints for cache directories become available.
