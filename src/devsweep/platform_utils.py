"""Small platform-specific helpers used by the safety boundary."""

from __future__ import annotations

import ctypes
import errno
import os
import shutil
import sys
from ctypes import wintypes
from pathlib import Path

FILE_ATTRIBUTE_REPARSE_POINT = 0x0400


def to_extended_path(path: Path | str) -> str:
    """Return a Windows long-path spelling, or the normal spelling elsewhere."""

    value = os.fspath(path)
    if os.name != "nt":
        return value
    if value.startswith("\\\\?\\"):
        return value
    absolute = os.path.abspath(value)
    if absolute.startswith("\\\\"):
        return "\\\\?\\UNC\\" + absolute[2:]
    return "\\\\?\\" + absolute


def to_public_path(path: Path | str) -> Path:
    """Strip Windows long-path prefixes from paths exposed by filesystem APIs."""

    value = os.fspath(path)
    if value.startswith("\\\\?\\UNC\\"):
        value = "\\\\" + value[8:]
    elif value.startswith("\\\\?\\"):
        value = value[4:]
    return Path(value)


def is_reparse_point(path: Path) -> bool:
    """Detect Windows junctions/reparse points without traversing them."""

    if os.name != "nt":
        return False
    return _windows_is_reparse_point(path)


def _windows_is_reparse_point(path: Path) -> bool:
    """Read Windows attributes; split out so Win32 behavior can be unit tested elsewhere."""

    try:
        get_attributes = ctypes.windll.kernel32.GetFileAttributesW
        get_attributes.argtypes = [wintypes.LPCWSTR]
        get_attributes.restype = wintypes.DWORD
        attributes = get_attributes(to_extended_path(path))
        if attributes == 0xFFFFFFFF:
            try:
                return os.path.lexists(os.fspath(path))
            except OSError:
                return True
        return bool(attributes & FILE_ATTRIBUTE_REPARSE_POINT)
    except AttributeError:
        return False
    except OSError:
        # An inability to identify a Windows directory is handled by callers
        # as an unsafe/skip condition rather than risking a deletion.
        return True


def is_symlink_or_reparse(path: Path) -> bool:
    try:
        return path.is_symlink() or is_reparse_point(path)
    except OSError:
        return True


def device_id(path: Path | str) -> int | None:
    """Return the filesystem device of *path* without following links."""

    try:
        return os.stat(to_extended_path(path), follow_symlinks=False).st_dev
    except (OSError, ValueError):
        return None


def path_key(path: Path | str) -> str:
    """Normalize a path for containment comparisons (case-insensitive on Windows)."""

    value = os.path.abspath(os.fspath(to_public_path(path)))
    return os.path.normcase(os.path.normpath(value))


def resolved_key(path: Path | str) -> str:
    """Normalize a real path, resolving existing links for safety checks."""

    return path_key(Path(os.path.realpath(os.fspath(to_public_path(path)))))


def is_strict_descendant(root: Path, target: Path) -> bool:
    """Return true only when target is below root, never when it equals root."""

    root_key = resolved_key(root)
    target_key = resolved_key(target)
    if root_key == target_key:
        return False
    try:
        return os.path.commonpath((root_key, target_key)) == root_key
    except ValueError:
        # Different Windows drives cannot be descendants.
        return False


def is_dangerous_root(root: Path) -> bool:
    """Identify roots where an accidental clean would be disproportionately risky."""

    try:
        absolute = Path(os.path.abspath(os.fspath(root)))
        key = path_key(absolute)
        home = path_key(Path.home())
        if key == home:
            return True
        if os.name == "nt":
            drive, _ = os.path.splitdrive(str(absolute))
            drive_root = path_key(Path(drive + os.sep)) if drive else ""
            if drive_root and key == drive_root:
                return True
            forbidden = (
                Path(os.environ.get("WINDIR", r"C:\Windows")),
                Path(os.environ.get("ProgramFiles", r"C:\Program Files")),
                Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")),
            )
        else:
            if key == path_key(Path(os.sep)):
                return True
            forbidden = (Path("/usr"), Path("/etc"), Path("/bin"), Path("/var"))
        for item in forbidden:
            forbidden_key = path_key(item)
            try:
                if key == forbidden_key or os.path.commonpath((forbidden_key, key)) == forbidden_key:
                    return True
            except ValueError:
                continue
        return False
    except (OSError, ValueError):
        return True


def enable_virtual_terminal_processing() -> bool:
    """Enable ANSI processing on Windows consoles when possible."""

    if os.name != "nt":
        return True
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        return bool(kernel32.SetConsoleMode(handle, mode.value | 0x0004))
    except (AttributeError, OSError, ValueError):
        return False


def supports_unicode(stream: object) -> bool:
    encoding = getattr(stream, "encoding", None) or ""
    return "utf" in encoding.lower()


# ---------------------------------------------------------------------------
# Shared helpers: rmtree with read-only retry, error text formatting
# ---------------------------------------------------------------------------


def _read_only_retry_onexc(func, path: str, exc: BaseException) -> None:
    """``onexc`` handler for Python >= 3.12."""
    if os.name != "nt":
        raise exc
    try:
        os.chmod(path, 0o700)
        func(path)
    except OSError as new_exc:
        raise new_exc from exc


def _read_only_retry_onerror(func, path: str, exc_info) -> None:
    """``onerror`` handler for Python < 3.12."""
    if os.name != "nt":
        raise exc_info[1]
    try:
        os.chmod(path, 0o700)
        func(path)
    except OSError as exc:
        raise exc from exc_info[1]


def safe_rmtree(path: Path | str) -> None:
    """Remove a directory tree, retrying read-only files on Windows.

    Uses ``onexc`` on Python >= 3.12 and ``onerror`` on older versions to
    avoid the deprecation warning introduced in 3.12 and the removal in 3.14.
    """
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_read_only_retry_onexc)
    else:
        shutil.rmtree(path, onerror=_read_only_retry_onerror)


class TargetChangedError(OSError):
    """The path no longer leads to the directory that was validated."""


_DIRECTORY_FLAGS = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
_HANDLE_RELATIVE_DELETE = (
    hasattr(os, "O_DIRECTORY")
    and hasattr(os, "O_NOFOLLOW")
    and {os.open, os.rmdir, os.unlink} <= os.supports_dir_fd
    and os.scandir in os.supports_fd
)


def remove_tree_beneath(root: Path, target: Path, expected: tuple[int, int]) -> None:
    """Delete *target*, a directory strictly below *root*, without following links.

    *expected* is the ``(st_dev, st_ino)`` of the target when it was validated.
    On POSIX every component from *root* down is opened with ``O_NOFOLLOW``
    and the tree is removed relative to those handles, so replacing the target
    or any parent with a link after validation cannot redirect the deletion.
    Windows has no handle-relative deletion in Python; there every component
    is re-checked immediately before ``rmtree``, which narrows the window but
    does not close it.  Raises :class:`TargetChangedError` when the path no
    longer leads to the validated directory.
    """

    root = Path(os.path.abspath(os.fspath(root)))
    target = Path(os.path.abspath(os.fspath(target)))
    try:
        parts = target.relative_to(root).parts
    except ValueError:
        raise TargetChangedError(f"{target} is not below {root}") from None
    if not parts or any(part in (os.curdir, os.pardir) for part in parts):
        raise TargetChangedError(f"{target} is not strictly below {root}")
    if not _HANDLE_RELATIVE_DELETE:
        current = root
        for part in parts:
            current = current / part
            if is_symlink_or_reparse(current):
                raise TargetChangedError(f"{current} is a symlink or junction")
        info = os.stat(to_extended_path(target), follow_symlinks=False)
        if (info.st_dev, info.st_ino) != expected:
            raise TargetChangedError(f"{target} was replaced after validation")
        safe_rmtree(to_extended_path(target))
        return

    handles = [os.open(root, _DIRECTORY_FLAGS)]
    try:
        for part in parts:
            try:
                handles.append(os.open(part, _DIRECTORY_FLAGS, dir_fd=handles[-1]))
            except OSError as exc:
                if exc.errno in (errno.ELOOP, errno.ENOTDIR, errno.ENOENT):
                    raise TargetChangedError(f"{target} no longer leads to a real directory: {exc}") from exc
                raise
        info = os.fstat(handles[-1])
        if (info.st_dev, info.st_ino) != expected:
            raise TargetChangedError(f"{target} was replaced after validation")
        try:
            _clear_directory(handles[-1])
        except RecursionError:
            raise OSError(f"{target} is nested too deeply to delete safely") from None
        os.rmdir(parts[-1], dir_fd=handles[-2])
    finally:
        for handle in reversed(handles):
            os.close(handle)


def _clear_directory(handle: int) -> None:
    with os.scandir(handle) as entries:
        children = [(entry.name, entry.is_dir(follow_symlinks=False)) for entry in entries]
    for name, is_directory in children:
        if not is_directory:
            os.unlink(name, dir_fd=handle)
            continue
        child = os.open(name, _DIRECTORY_FLAGS, dir_fd=handle)
        try:
            _clear_directory(child)
        finally:
            os.close(child)
        os.rmdir(name, dir_fd=handle)


def error_text(exc: BaseException) -> str:
    """Return a human-readable one-line description of a filesystem error."""
    if isinstance(exc, PermissionError):
        return "permission denied"
    return str(exc) or exc.__class__.__name__
