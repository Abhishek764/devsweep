# 0002: Destructive authorization is command-line only

- **Date:** 2026-11-05
- **Status:** accepted
- **Related:** GitHub issues [#12](https://github.com/Abhishek764/devsweep/issues/12), [#14](https://github.com/Abhishek764/devsweep/issues/14)

## Context

`cli._effective()` read every common option from `config.toml`, including `yes` and `force`. The README documented both as supported keys. A configuration file containing `yes = true` therefore made `devsweep clean`, `devsweep caches` (every listed cache) and `devsweep docker` (image and builder prune) destructive without a prompt or any flag on the command line. A persistent file silently changed a read-only-looking command into a deletion.

## Options considered

1. Keep reading the keys and print a warning. Rejected: the deletion still happens.
2. Read them only for some subcommands. Rejected: inconsistent and hard to explain.
3. Never read `yes`/`force` from configuration; warn when present. **Chosen.**

## Decision

`CLI_ONLY_KEYS = ("yes", "force")` in `cli.py`. `_config_value()` returns the hard default for these keys when the flag is omitted. `main()` prints one stderr warning naming any ignored keys. Other configuration keys keep their existing precedence (explicit CLI value, then config, then default).

## Trade-offs and implications

- Behaviour change for anyone relying on `force`/`yes` in configuration; documented in `CHANGELOG.md` and README.
- Scripts must pass `--yes` explicitly, which is the intended audit trail.
- Warning goes to stderr so JSON stdout stays parseable.

## Tests

`tests/test_cli.py`: `_effective` ignores config `yes`/`force`; config `yes` + `clean` deletes nothing and warns; config `yes` + `caches` leaves the cache; config `yes` + `docker` calls `docker_cleanup(yes=False)`.

## Revisit when

A future policy feature needs persistent preferences for destructive behaviour. It must then be an explicit, separately named opt-in with its own ADR, not a reuse of `yes`.
