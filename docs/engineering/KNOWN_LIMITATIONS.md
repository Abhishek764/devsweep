# Known limitations

Last reviewed: 2026-12-14.

- **Deletion race:** Final path/identity validation and recursive deletion are separate operations. A concurrent adversary may replace a path in the gap. No atomic cross-platform guarantee is made (#11).
- **Filesystem identity:** Target identity and the filesystem boundary rely on `st_dev`/`st_ino`. Some filesystems (certain FUSE, overlay and network mounts) report unstable or shared values; the boundary then over-skips or cannot tell mounts apart.
- **Protected data:** Targets containing `.git`, the active Python environment or the current directory are refused. Databases or other persistent data inside a recognized target are **not** detected by content (#10 remainder).
- **Global caches:** Validation checks location, not content: a directory at the expected path is assumed to be that tool's cache. Removal uses `rmtree`, not the tool's own command. A cache base that is itself a symlink or junction (e.g. relocated `~/.cache`) is refused; set the `XDG_*`/`LOCALAPPDATA` variable to the real directory instead.
- **Size estimates:** Hard links are counted once **within** a target (#47), but not across targets or caches (for example pnpm store and `node_modules`). Sizes are logical bytes, not allocated blocks or guaranteed reclaimed space.
- **Git behavior:** Git status is cached per repository and project activity per project for one scan (#24); a change made during a scan is not seen until the next one. Unknown status always skips; `--force` does not bypass it.
- **Platform coverage:** Local validation on Windows, Python 3.11. Directory-link tests now use junctions on Windows; 4 tests remain skipped (POSIX-only behaviour, case sensitivity, file symlinks without privilege). Linux results come from CI only. macOS is out of scope and untested.
- **Distribution:** Local version 0.3.0 is not yet on PyPI, which has the maintainer's 0.2.0 (ADR 0005). The npm launcher (ADR 0008) resolves `devsweep==<its version>` through `uvx`/`pipx`, so it only works without a local install once the matching PyPI release exists: publish PyPI before npm. `update` installs from GitHub `main` until `DEFAULT_SOURCE` is switched to `pypi` after that release.
- **CI/release:** Actions are pinned to commit SHAs. The release workflow runs tests, `twine check --strict` and the installed-wheel smoke test before attaching artifacts. PyPI publishing runs only from a manual dispatch with a reviewer-gated `pypi` environment. npm publishing is manual.
