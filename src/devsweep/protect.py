"""Targets that are never removed, even when their marker evidence matches.

Detection of database and backup data is defense in depth for common
layouts, not a guarantee: keep backups of anything you cannot recreate.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from .platform_utils import (
    is_reparse_point,
    is_strict_descendant,
    path_key,
    to_extended_path,
    to_public_path,
)


def _active_environments() -> tuple[Path, ...]:
    """Python environments in use by this process or the user's shell."""

    values = [sys.prefix, getattr(sys, "base_prefix", ""), os.environ.get("VIRTUAL_ENV", ""), os.environ.get("CONDA_PREFIX", "")]
    return tuple(Path(value) for value in values if value)


def _is_or_contains(target: Path, other: Path) -> bool:
    try:
        return path_key(target) == path_key(other) or is_strict_descendant(target, other)
    except (OSError, ValueError):
        # If containment cannot be established, treat it as protected.
        return True


# File and directory names (case-insensitive) that only appear in database
# data directories, mapped to the data they belong to.
_DATA_FILES = {
    "pg_version": "PostgreSQL",
    "ibdata1": "MySQL/MariaDB",
    "mysql.ibd": "MySQL/MariaDB",
    "aria_log_control": "MySQL/MariaDB",
    "wiredtiger": "MongoDB",
    "mongod.lock": "MongoDB",
    "dump.rdb": "Redis",
    "appendonly.aof": "Redis",
}
_DATA_DIRECTORIES = {"appendonlydir": "Redis"}
_BACKUP_SUFFIXES = (".bak", ".backup", ".dump")
# Packages ship files with these suffixes that are not databases, so only a
# real SQLite header counts.
_SQLITE_SUFFIXES = (".sqlite", ".sqlite3", ".db", ".db3", ".s3db", ".sl3")
_SQLITE_HEADER = b"SQLite format 3\x00"


def _is_sqlite(path: str) -> bool:
    with open(path, "rb") as stream:
        return stream.read(len(_SQLITE_HEADER)) == _SQLITE_HEADER


def _relative(entry: os.DirEntry, target: Path) -> str:
    return os.path.relpath(to_public_path(entry.path), target)


def persistent_data_reason(target: Path) -> str | None:
    """Return why *target* holds database or backup data, or ``None``.

    Links are never followed.  A directory or candidate file that cannot be
    read protects the target, since its contents cannot be ruled out.
    """

    stack = [target]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(to_extended_path(current)) as entries:
                for entry in entries:
                    name = entry.name.casefold()
                    if entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        child = to_public_path(entry.path)
                        if is_reparse_point(child):
                            continue
                        if name in _DATA_DIRECTORIES:
                            return f"contains {_DATA_DIRECTORIES[name]} data ({_relative(entry, target)})"
                        if name == "_data" and current.parent.name.casefold() == "volumes":
                            return f"contains Docker volume data ({_relative(entry, target)})"
                        stack.append(child)
                    elif name in _DATA_FILES:
                        return f"contains {_DATA_FILES[name]} data ({_relative(entry, target)})"
                    elif name.endswith(_BACKUP_SUFFIXES):
                        return f"contains a backup file ({_relative(entry, target)})"
                    elif name.endswith(_SQLITE_SUFFIXES) and _is_sqlite(entry.path):
                        return f"contains an SQLite database ({_relative(entry, target)})"
        except OSError:
            return f"could not inspect {current} for database or backup data"
    return None


def protected_reason(target: Path, *, protected_paths: tuple[Path, ...] = ()) -> str | None:
    """Return why *target* must be kept, or ``None`` when no rule applies.

    *protected_paths* are user-configured locations: a target inside one, or
    containing one, is kept.
    """

    for protected in protected_paths:
        if _is_or_contains(target, protected):
            return "contains a protected path" if path_key(target) != path_key(protected) else "is a protected path"
        if is_strict_descendant(protected, target):
            return "inside a protected path"
    try:
        if os.path.lexists(os.fspath(target / ".git")):
            return "contains a Git repository"
    except OSError:
        return "could not check for a nested Git repository"
    for environment in _active_environments():
        if _is_or_contains(target, environment):
            return "active Python environment"
    try:
        cwd = Path.cwd()
    except OSError:
        cwd = None
    if cwd is not None and _is_or_contains(target, cwd):
        return "contains the current working directory"
    return persistent_data_reason(target)
