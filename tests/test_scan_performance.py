"""Behavioural tests for the scan optimisations (ADR 0007)."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import pytest

import devsweep.scanner as scanner
from devsweep.scanner import ScanCancelled, scan

OLD = time.time() - 86400 * 60


def _repo_with_python_caches(root: Path, caches: int) -> None:
    (root / ".git").mkdir(parents=True)
    (root / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    for index in range(caches):
        package = root / f"pkg{index}"
        (package / "__pycache__").mkdir(parents=True)
        # No .py file here: a package with its own .py would be its own project.
        (package / "data.txt").write_text("", encoding="utf-8")
        (package / "__pycache__" / "m.pyc").write_bytes(b"c")
    for path in root.rglob("*"):
        if path.is_file():
            os.utime(path, (OLD, OLD))


def test_git_status_runs_once_per_repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _repo_with_python_caches(tmp_path / "repo", caches=5)
    calls: list[Path] = []

    def fake_status(project: Path) -> str:
        calls.append(project)
        return "clean"

    monkeypatch.setattr(scanner, "repository_status", fake_status)
    result = scan(tmp_path)
    assert len(result.items) == 5
    assert len(calls) == 1


def test_project_activity_runs_once_per_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _repo_with_python_caches(tmp_path / "repo", caches=4)
    monkeypatch.setattr(scanner, "repository_status", lambda project: "clean")
    calls: list[Path] = []
    original = scanner.project_activity

    def counting(project: Path) -> float:
        calls.append(project)
        return original(project)

    monkeypatch.setattr(scanner, "project_activity", counting)
    assert len(scan(tmp_path).items) == 4
    assert len(calls) == 1


def test_type_filter_skips_sizing_of_other_types(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _repo_with_python_caches(tmp_path / "repo", caches=2)
    (tmp_path / "repo" / "package.json").write_text("{}", encoding="utf-8")
    (tmp_path / "repo" / "node_modules").mkdir()
    os.utime(tmp_path / "repo" / "package.json", (OLD, OLD))
    monkeypatch.setattr(scanner, "repository_status", lambda project: "clean")
    sized: list[Path] = []
    original = scanner.path_size

    def counting(path: Path, **kwargs):
        sized.append(path)
        return original(path, **kwargs)

    monkeypatch.setattr(scanner, "path_size", counting)
    result = scan(tmp_path, types=("node_modules",))
    assert [item.type for item in result.items] == ["node_modules"]
    assert sized == [tmp_path / "repo" / "node_modules"]


def test_cancel_event_stops_scan(tmp_path: Path) -> None:
    _repo_with_python_caches(tmp_path / "repo", caches=2)
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(ScanCancelled):
        scan(tmp_path, cancel=cancel)
