# 0011: Publish as `devsweep-tool`; the command stays `devsweep`

- **Date:** 2026-12-14
- **Status:** accepted
- **Supersedes:** [0005](0005-pypi-name-ownership.md)
- **Related:** ADR [0008](0008-packaging-npm-launcher-and-update-source.md); GitHub issue [#27](https://github.com/Abhishek764/devsweep/issues/27)

## Context

ADR 0005 assumed the PyPI project `devsweep` belonged to this repository and
asked for that to be checked before release. The check failed. On 2026-12-14
the PyPI project page listed a single maintainer, `elclaudioabierto`, and
described a different tool ("devsweep (dc)"). The maintainer's own PyPI account
owns no projects, so it cannot upload to `devsweep`. This is the collision the
#27 notes described before ADR 0005 replaced them.

The names `devsweep-tool`, `devsweeper` and `sweepdev` were free on both PyPI
and npm. `devsweep-cli` was taken on PyPI and `dev-sweep` on npm. The
maintainer chose `devsweep-tool`.

## Decision

- The PyPI distribution and the npm package are both `devsweep-tool`.
- The import package (`devsweep`), the console command (`devsweep`) and the
  npm `bin` name (`devsweep`) do not change. Users install `devsweep-tool` and
  run `devsweep`.
- The npm launcher still imports and runs the `devsweep` module, but asks
  `uvx`/`pipx` for `devsweep-tool==<its version>`.
- `devsweep update --source pypi` installs `devsweep-tool`.
- The first release on the new name is 0.3.0. The 0.2.0 on the old name is not
  ours and sets no lower bound.

## Consequences

- Installing `devsweep` from PyPI gets the unrelated project. The README and the
  launcher's install help name `devsweep-tool` explicitly.
- If both distributions are installed in one environment they fight over the
  `devsweep` module and command, if the other project uses the same import
  name. The launcher's mismatched-version warning makes that visible.

## Revisit when

The `devsweep` name on PyPI becomes available, for example through a PEP 541
transfer.
