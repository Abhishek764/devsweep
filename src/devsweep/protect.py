"""Targets that are never removed, even when their marker evidence matches."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from .platform_utils import is_strict_descendant, path_key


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


def protected_reason(target: Path) -> str | None:
    """Return why *target* must be kept, or ``None`` when no rule applies."""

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
    return None
