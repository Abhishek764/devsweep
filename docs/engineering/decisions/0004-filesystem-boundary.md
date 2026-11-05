# 0004: Stay on the scan root's filesystem by default

- **Date:** 2026-11-05
- **Status:** accepted
- **Related:** GitHub issue [#13](https://github.com/Abhishek764/devsweep/issues/13)

## Context

`scanner._walk_candidates()` descended into every non-link directory, including mount points for other filesystems (external drives, network shares, bind mounts, container volumes). A scan of a workspace could therefore traverse, size and offer for deletion data that lives on a different device and may belong to other systems or users. Network filesystems also make traversal slow and their metadata less reliable.

## Options considered

1. Keep current behaviour and document it. Rejected: surprising and unsafe default.
2. Parse mount tables per platform. More precise but platform-specific and still racy.
3. **Chosen:** compare `st_dev` (via `os.stat(..., follow_symlinks=False)`) of each directory with the scan root, as `find -xdev`/`du -x` do. Opt in with `--cross-filesystems`.

## Decision

- `platform_utils.device_id(path)` returns `st_dev` or `None`.
- The scanner skips any directory whose device differs from the root ("different filesystem (mount point); use --cross-filesystems") or whose device cannot be read (fail closed).
- `cleaner._safe_target()` re-checks that the target's device matches the root before deletion.
- `--cross-filesystems` exists on `scan` and `clean` only as a command-line flag (consistent with ADR 0002; it is not read from configuration).

## Trade-offs and implications

- One extra `stat` per directory during traversal (not inside detected targets). Not benchmarked yet (M3).
- Windows volume mount points and junctions are already skipped as reparse points; this rule mainly matters on Linux/macOS and for Windows `st_dev` differences.
- Some filesystems (certain FUSE/overlay setups) report unstable or shared device numbers; the rule then either over-skips (safe) or cannot distinguish mounts (documented in KNOWN_LIMITATIONS).

## Tests

`tests/test_safety.py`: simulated second device is skipped by scan and included with `cross_filesystems=True`; cleaner refuses a target on a different device and allows it when opted in.

## Revisit when

A benchmark shows the extra `stat` is significant, or mount-table data is needed for richer reporting (for example, naming the mounted volume).
