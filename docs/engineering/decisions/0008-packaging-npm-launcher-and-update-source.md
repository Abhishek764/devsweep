# 0008: Single-source version, npm launcher, and a selectable update source

- **Date:** 2026-11-18
- **Status:** accepted
- **Related:** ROADMAP M4; ADR [0005](0005-pypi-name-ownership.md); GitHub issues [#27](https://github.com/Abhishek764/devsweep/issues/27), [#31](https://github.com/Abhishek764/devsweep/issues/31), [#32](https://github.com/Abhishek764/devsweep/issues/32)

## Context

Milestone 4 is packaging and release. Three gaps remained: the version was
duplicated in `pyproject.toml` and `__init__.py` (#31); `update` only ever
installed an unpinned `git+https://…` from `main` (#32); and there was no
story for npm users who expect `npx devsweep` to work.

## Decision

- **One version source.** `src/devsweep/__init__.py` holds `__version__`.
  `pyproject.toml` sets `dynamic = ["version"]` and reads it with
  `[tool.setuptools.dynamic] version = {attr = "devsweep.__version__"}`. The
  release workflow checks the Git tag matches this value.
- **Selectable update source.** `devsweep update --source {github,pypi}`.
  `DEFAULT_SOURCE` stays `github` until a release newer than PyPI 0.2.0 exists
  (ADR 0005); the publishing release flips it to `pypi`. The pip fallback omits
  `--user` inside a virtual environment, where pip rejects it.
- **npm launcher, not a second engine.** `npm/` ships a thin Node launcher with
  no cleanup logic. `lib/resolve.js` is a pure resolver (injected `probe`/
  `which`): an explicit `DEVSWEEP_PYTHON` wins; otherwise a Python that already
  has the matching `devsweep` version; otherwise `uvx`/`pipx` pinned to that
  version; otherwise any installed `devsweep` with a version-mismatch warning;
  otherwise an install-help message and exit 127. `bin/devsweep.js` forwards
  arguments, stdio and exit code unchanged, maps signals, and guards against
  launcher recursion.

## Rejected

- **Reimplementing cleanup in Node.** Two engines means two safety surfaces to
  keep in sync. The launcher only delegates.
- **Vendoring Python in the npm package.** Large, platform-specific, and
  duplicates what `uv`/`pipx` already do well.
- **Switching the default update source to PyPI now.** Blocked on reconciling
  PyPI 0.2.0 (ADR 0005).

## Tests

- `npm/test/resolve.test.js`: resolver preference order, version pinning,
  mismatch warning, no-runtime case, argument/exit forwarding, recursion guard.
  Run with `node --test` from `npm/` (auto-discovery works on Node 18.17+/20/22;
  a bare directory or quoted glob argument is not portable across those).
- `tests/test_updater.py`: PyPI vs GitHub spec selection, `--user` only outside
  a virtualenv, unknown source rejected.
- Release/CI run `python -m build`, `twine check --strict`, and
  `scripts/smoke_install.py` on Ubuntu, Windows and macOS.

## Revisit when

The first PyPI release greater than 0.2.0 ships (flip `DEFAULT_SOURCE`), or the
npm launcher needs a runtime it cannot currently discover.
