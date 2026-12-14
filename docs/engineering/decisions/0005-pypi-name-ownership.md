# 0005: The PyPI `devsweep` project belongs to this repository

- **Date:** 2026-11-05
- **Status:** superseded by [0011](0011-distribution-name-devsweep-tool.md): the ownership check failed
- **Supersedes:** the "distribution name collision / release blocker" notes for [#27](https://github.com/Abhishek764/devsweep/issues/27) in CHANGELOG_ENGINEERING (2026-10-30), ISSUE_TRACKER and ROADMAP. Those entries are kept as history.

## Context

The 2026-10-30 review found an existing `devsweep` 0.2.0 on PyPI with a different summary and no project URLs, and treated it as an unrelated project that blocked publication under this name. On 2026-11-05 the maintainer stated that the PyPI project is theirs and belongs to this repository.

## Decision

- Keep `devsweep` as the distribution, import package and command name.
- The checked-in version (0.1.0) is behind the published 0.2.0. The next release must use a version greater than 0.2.0.
- Before any release: confirm ownership in the PyPI account, find out what source 0.2.0 was built from, and add project URLs to the published metadata (already present in `pyproject.toml`).

## Not verified

Ownership could not be checked from this session (no PyPI credentials). The 0.2.0 summary still differs from `pyproject.toml`.

## Revisit when

The ownership check fails, or 0.2.0 turns out to contain code that is not in this repository.
