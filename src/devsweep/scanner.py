"""Safe discovery of reclaimable project directories."""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Callable

from .git import git_activity_paths, repository_status
from .ignore import load_devsweep_patterns, matches
from .platform_utils import (
    device_id,
    error_text,
    is_reparse_point,
    is_symlink_or_reparse,
    to_extended_path,
    to_public_path,
)
from .protect import protected_reason
from .sizes import SYMLINK_SKIPPED, path_size
from .targets import TARGET_REGISTRY, TargetSpec, _has_python_marker, evidence_for, marker_matches


@dataclass(frozen=True)
class Skipped:
    path: Path
    reason: str


@dataclass(frozen=True)
class Target:
    type: str
    path: Path
    project: Path
    project_name: str
    size: int
    activity: float
    internal_links: int = 0
    ecosystem: str = ""
    risk: str = ""
    evidence: tuple[str, ...] = ()

    @property
    def age_seconds(self) -> float:
        return max(0.0, time.time() - self.activity) if self.activity else float("inf")


@dataclass
class ScanResult:
    items: list[Target] = field(default_factory=list)
    skipped: list[Skipped] = field(default_factory=list)


def _duration_seconds(value: float | int | timedelta) -> float:
    if isinstance(value, timedelta):
        return max(0.0, value.total_seconds())
    return max(0.0, float(value))


def _name_equal(left: str, right: str) -> bool:
    return left.casefold() == right.casefold() if os.name == "nt" else left == right


def _candidate_spec(path: Path, project: Path) -> TargetSpec | None:
    for spec in TARGET_REGISTRY:
        if _name_equal(path.name, spec.directory) and marker_matches(spec, path, project):
            return spec
    return None


def _project_root(target: Path, project: Path, scan_root: Path, spec: TargetSpec) -> Path:
    """Use the repository root when available, otherwise the nearest marker."""

    current = project
    marker_project = project
    found_python_marker = False
    while True:
        try:
            if (current / ".git").exists() and not (
                spec.marker == "python_project" and found_python_marker
            ):
                return current
            if (
                spec.marker == "python_project"
                and not found_python_marker
                and _has_python_marker(current)
            ):
                marker_project = current
                found_python_marker = True
        except OSError:
            break
        if current == scan_root or current.parent == current:
            break
        current = current.parent
    return marker_project


def _safe_mtime(path: Path) -> float | None:
    try:
        if is_symlink_or_reparse(path):
            return None
        return os.stat(os.fspath(path), follow_symlinks=False).st_mtime
    except OSError:
        return None


def project_activity(project: Path) -> float:
    """Find newest project activity without entering generated targets."""

    newest = 0.0
    for path in git_activity_paths(project):
        value = _safe_mtime(path)
        if value is not None:
            newest = max(newest, value)

    stack = [project]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(to_extended_path(current)) as entries:
                for entry in entries:
                    child = to_public_path(entry.path)
                    name = entry.name.casefold() if os.name == "nt" else entry.name
                    try:
                        if name == ".git":
                            continue
                        if _candidate_spec(child, current) is not None:
                            continue
                        if entry.is_symlink() or is_reparse_point(child):
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(child)
                        elif entry.is_file(follow_symlinks=False):
                            value = _safe_mtime(child)
                            if value is not None:
                                newest = max(newest, value)
                    except OSError:
                        continue
        except OSError:
            continue
    return newest


def _walk_candidates(
    root: Path,
    patterns: tuple[str, ...],
    result: ScanResult,
    *,
    cross_filesystems: bool = False,
) -> list[tuple[TargetSpec, Path, Path]]:
    candidates: list[tuple[TargetSpec, Path, Path]] = []
    root_device = None if cross_filesystems else device_id(root)
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(to_extended_path(current)) as entries:
                for entry in entries:
                    child = to_public_path(entry.path)
                    try:
                        if matches(child, root, patterns):
                            result.skipped.append(Skipped(child, "ignored by pattern"))
                            continue
                        if entry.is_symlink() or is_reparse_point(child):
                            result.skipped.append(Skipped(child, "symlink or junction skipped"))
                            continue
                        if not entry.is_dir(follow_symlinks=False):
                            continue
                        if entry.name == ".git":
                            continue
                        if not cross_filesystems:
                            child_device = device_id(child)
                            if child_device is None or child_device != root_device:
                                reason = (
                                    "filesystem device could not be read"
                                    if child_device is None
                                    else "different filesystem (mount point); use --cross-filesystems"
                                )
                                result.skipped.append(Skipped(child, reason))
                                continue
                        spec = _candidate_spec(child, current)
                        if spec is not None:
                            candidates.append((spec, child, _project_root(child, current, root, spec)))
                            # A detected target is an atomic unit.  Never scan
                            # inside it, even when a type filter excludes it.
                            continue
                        stack.append(child)
                    except OSError as exc:
                        result.skipped.append(Skipped(child, error_text(exc)))
        except OSError as exc:
            result.skipped.append(Skipped(current, error_text(exc)))
    return candidates


def scan(
    root: Path | str,
    *,
    older_than: float | int | timedelta = 30 * 86400,
    min_size: int = 0,
    types: Iterable[str] = (),
    excludes: Iterable[str] = (),
    force: bool = False,
    sort: str = "size",
    cross_filesystems: bool = False,
    now: float | None = None,
    progress: Callable[[int], None] | None = None,
    progress_start: Callable[[int], None] | None = None,
) -> ScanResult:
    """Scan *root* while applying all conservative detection rules."""

    scan_root = Path(root).expanduser()
    result = ScanResult()
    try:
        if is_symlink_or_reparse(scan_root):
            result.skipped.append(Skipped(scan_root, "scan root is a symlink or junction"))
            return result
        if not scan_root.exists():
            result.skipped.append(Skipped(scan_root, "path does not exist"))
            return result
        if not scan_root.is_dir():
            result.skipped.append(Skipped(scan_root, "scan root is not a directory"))
            return result
        scan_root = Path(os.path.abspath(os.fspath(scan_root)))
    except OSError as exc:
        result.skipped.append(Skipped(scan_root, error_text(exc)))
        return result

    patterns = load_devsweep_patterns(scan_root, excludes)
    candidates = _walk_candidates(scan_root, patterns, result, cross_filesystems=cross_filesystems)
    if candidates and progress_start:
        progress_start(len(candidates))
    selected_types = set(types)
    threshold = _duration_seconds(older_than)
    current_time = time.time() if now is None else now
    lock = threading.Lock()

    def size_one(candidate: tuple[TargetSpec, Path, Path]) -> tuple[tuple[TargetSpec, Path, Path], int, int]:
        _, target_path, _ = candidate
        links = 0

        def record_error(path: Path, reason: str) -> None:
            nonlocal links
            # Links inside a target are expected (node_modules/.bin, venv
            # interpreters).  They are not followed or counted in size;
            # report them as a count instead of one skipped row each.
            if reason == SYMLINK_SKIPPED:
                links += 1
                return
            with lock:
                result.skipped.append(Skipped(path, reason))

        size = path_size(target_path, on_error=record_error)
        return candidate, size, links

    workers = min(32, max(1, len(candidates)))
    sized: list[tuple[tuple[TargetSpec, Path, Path], int, int]] = []
    if candidates:
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="devsweep-size") as pool:
            for value in pool.map(size_one, candidates):
                sized.append(value)
                if progress:
                    progress(len(sized))

    for (spec, target_path, project), size, links in sized:
        if selected_types and spec.type not in selected_types:
            continue
        if size < min_size:
            continue
        protected = protected_reason(target_path)
        if protected:
            result.skipped.append(Skipped(target_path, f"protected: {protected}"))
            continue
        status = repository_status(project)
        if status == "dirty" and not force:
            result.skipped.append(Skipped(target_path, "git project has uncommitted changes"))
            continue
        if status == "unknown" or (status == "unavailable" and not force):
            result.skipped.append(Skipped(target_path, "git status could not be verified"))
            continue
        activity = project_activity(project)
        age = current_time - activity if activity else float("inf")
        if age < threshold:
            result.skipped.append(Skipped(target_path, "project activity is more recent than --older-than"))
            continue
        result.items.append(
            Target(
                type=spec.type,
                path=target_path,
                project=project,
                project_name=project.name or os.fspath(project),
                size=size,
                activity=activity,
                internal_links=links,
                ecosystem=spec.ecosystem,
                risk=spec.risk,
                evidence=evidence_for(spec),
            )
        )

    def path_order(item: Target) -> tuple[str, str]:
        value = os.fspath(item.path)
        return value.casefold(), value

    if sort == "size":
        result.items.sort(key=lambda item: (-item.size, *path_order(item)))
    elif sort == "age":
        result.items.sort(key=lambda item: (-item.age_seconds, *path_order(item)))
    elif sort == "path":
        result.items.sort(key=path_order)
    else:
        raise ValueError("sort must be size, age, or path")
    return result
