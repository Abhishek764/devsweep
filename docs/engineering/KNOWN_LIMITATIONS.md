# Known limitations

Last reviewed: 2026-11-05.

- **Deletion race:** Final path/identity validation and recursive deletion are separate operations. A concurrent adversary may replace a path in the gap. No atomic cross-platform guarantee is made (#11).
- **Filesystem identity:** Target identity and the filesystem boundary rely on `st_dev`/`st_ino`. Some filesystems (certain FUSE, overlay and network mounts) report unstable or shared values; the boundary then over-skips or cannot tell mounts apart.
- **Protected data:** Targets containing `.git`, the active Python environment or the current directory are refused. Databases or other persistent data inside a recognized target are **not** detected by content (#10 remainder).
- **Global caches:** Validation checks location, not content: a directory at the expected path is assumed to be that tool's cache. Removal uses `rmtree`, not the tool's own command. A cache base that is itself a symlink or junction (e.g. relocated `~/.cache`) is refused; set the `XDG_*`/`LOCALAPPDATA` variable to the real directory instead.
- **Size estimates:** Hard links are counted once **within** a target (#47), but not across targets or caches (for example pnpm store and `node_modules`). Sizes are logical bytes, not allocated blocks or guaranteed reclaimed space.
- **Git behavior:** Git status and project activity are computed per candidate and not cached (#24). Unknown status always skips; `--force` does not bypass it.
- **Platform coverage:** Local validation on Windows, Python 3.11. Directory-link tests now use junctions on Windows; 4 tests remain skipped (POSIX-only behaviour, case sensitivity, file symlinks without privilege). Linux results come from CI only. macOS is out of scope and untested.
- **Distribution:** Local version 0.1.0 is behind the maintainer's PyPI 0.2.0 (ADR 0005). Wheel install verified on Windows on 2026-10-30; `uv tool install` from PyPI not verified. No npm launcher. `update` installs from GitHub `main`, not a release.
- **CI/release:** Actions use major-version tags. The release workflow does not run tests before publishing a GitHub release. PyPI publishing is disabled in the checked-in file.
