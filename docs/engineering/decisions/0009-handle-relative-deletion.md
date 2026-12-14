# 0009: Delete through directory handles, not paths

- **Date:** 2026-12-14
- **Status:** accepted
- **Related:** GitHub issue [#11](https://github.com/Abhishek764/devsweep/issues/11)

## Context

`cleaner.clean()` validated a target (markers, containment, links, identity) and then called `shutil.rmtree(path)`. `rmtree` does not follow links *inside* the tree, but it resolves the path itself again. If the target or any parent directory between the scan root and the target is replaced with a symlink or junction after validation, the path resolves somewhere else and that directory is deleted. Reproduced on Linux: with `root/app` swapped for a link to `outside/` after validation, a path-based `rmtree` deleted `outside/node_modules`.

## Options considered

1. Shrink the window by validating again just before `rmtree`. Rejected as the only defense: a window remains on every platform.
2. Python 3.11+ `shutil.rmtree(name, dir_fd=...)`. Rejected: DevSweep supports Python 3.9 and 3.10, and only the final component would be handle-relative.
3. **Chosen:** open the scan root and every component down to the target with `O_DIRECTORY | O_NOFOLLOW`, check the opened target's `(st_dev, st_ino)` against the validated identity, then remove the contents with `unlink`/`rmdir(..., dir_fd=...)` and the target relative to its parent handle.

## Decision

- `platform_utils.remove_tree_beneath(root, target, expected)` implements option 3 where `os.open`, `os.unlink` and `os.rmdir` accept `dir_fd` and `os.scandir` accepts a descriptor (Linux, macOS).
- A link, a missing component or a different directory raises `TargetChangedError`; `clean()` reports the item as skipped ("target changed after validation") and deletes nothing for it.
- Windows has no handle-relative deletion in the standard library. There every component from the root down is re-checked for links and reparse points and the target identity is compared immediately before `rmtree`. This narrows the window but does not close it; the gap is recorded in KNOWN_LIMITATIONS.

## Trade-offs and implications

- Recursion depth bounds the tree depth (`RecursionError` becomes an `OSError` failure); real dependency trees are far shallower.
- One open descriptor per directory level during deletion.
- POSIX read-only behavior is unchanged: a directory without write permission fails the deletion and is reported, as before.

## Tests

`tests/test_remove.py`: removes a tree; removes inner links without following them; refuses a target or a parent replaced by a link even when the identity matches the link's destination; refuses a different directory; refuses targets not strictly below the root. `tests/test_cleaner.py`: a parent swapped for a link between validation and deletion leaves outside data intact and is reported as skipped.

## Revisit when

A Windows implementation using handle-based APIs (`NtCreateFile` relative to a directory handle, `FILE_FLAG_OPEN_REPARSE_POINT`, `SetFileInformationByHandle` with `FileDispositionInfoEx`) is worth its ctypes surface.
