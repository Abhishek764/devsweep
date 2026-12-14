from __future__ import annotations

import errno
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC = PROJECT_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


def try_create_symlink(link: Path, target: Path, *, target_is_directory: bool = False) -> bool:
    """Create a test symlink, returning false only for known unsupported environments."""

    try:
        link.symlink_to(target, target_is_directory=target_is_directory)
    except NotImplementedError:
        return False
    except OSError as exc:
        if os.name == "nt":
            unavailable = getattr(exc, "winerror", None) == 1314
        else:
            unavailable = exc.errno in {
                errno.EACCES,
                errno.EPERM,
                getattr(errno, "ENOSYS", -1),
                getattr(errno, "ENOTSUP", -1),
                getattr(errno, "EOPNOTSUPP", -1),
            }
        if not unavailable:
            raise
        if os.name == "nt" and target_is_directory:
            # Junctions need no privilege and are reparse points, which is
            # what the Windows safety checks guard against.
            return _try_create_junction(link, target)
        return False
    return True


def _try_create_junction(link: Path, target: Path) -> bool:
    import subprocess

    completed = subprocess.run(
        ["cmd", "/c", "mklink", "/J", os.fspath(link), os.fspath(target.resolve())],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return completed.returncode == 0 and os.path.lexists(link)
