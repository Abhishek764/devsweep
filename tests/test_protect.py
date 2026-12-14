from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from devsweep.cleaner import clean
from devsweep.cli import main
from devsweep.protect import protected_reason
from devsweep.scanner import scan

SQLITE_HEADER = b"SQLite format 3\x00" + b"\x00" * 84
OLD = 1_000_000


def _project(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "package.json").write_text("{}", encoding="utf-8")
    os.utime(root / "package.json", (OLD, OLD))
    target = root / "node_modules"
    (target / "pkg").mkdir(parents=True)
    (target / "pkg" / "index.js").write_text("x", encoding="utf-8")
    return target


def _put(target: Path, relative: str, content: bytes = b"data") -> None:
    path = target / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


@pytest.mark.parametrize(
    ("relative", "content", "kind"),
    (
        ("pkg/app.sqlite", SQLITE_HEADER, "SQLite"),
        ("pkg/state.db", SQLITE_HEADER, "SQLite"),
        ("pgdata/PG_VERSION", b"16\n", "PostgreSQL"),
        ("mysql/ibdata1", b"data", "MySQL"),
        ("mariadb/aria_log_control", b"data", "MySQL"),
        ("mongo/WiredTiger", b"data", "MongoDB"),
        ("redis/dump.rdb", b"REDIS0011", "Redis"),
        ("redis/appendonly.aof", b"*2", "Redis"),
        ("backups/site.bak", b"data", "backup"),
        ("backups/db.dump", b"data", "backup"),
        ("volumes/pg/_data/file", b"data", "Docker volume"),
    ),
)
def test_persistent_data_inside_a_target_protects_it(tmp_path: Path, relative: str, content: bytes, kind: str) -> None:
    target = _project(tmp_path)
    _put(target, relative, content)
    reason = protected_reason(target)
    assert reason is not None and kind in reason


def test_a_db_file_that_is_not_sqlite_does_not_protect(tmp_path: Path) -> None:
    target = _project(tmp_path)
    _put(target, "pkg/fixtures.db", b"just some bytes")
    assert protected_reason(target) is None


def test_a_linked_database_is_not_followed(tmp_path: Path) -> None:
    target = _project(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "PG_VERSION").write_text("16", encoding="utf-8")
    try:
        (target / "link").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("directory symlinks are unavailable")
    assert protected_reason(target) is None


@pytest.mark.skipif(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0), reason="needs POSIX permissions as non-root")
def test_an_unreadable_subdirectory_protects_the_target(tmp_path: Path) -> None:
    target = _project(tmp_path)
    locked = target / "locked"
    locked.mkdir()
    locked.chmod(0)
    try:
        reason = protected_reason(target)
    finally:
        locked.chmod(0o700)
    assert reason is not None and "could not inspect" in reason


def test_user_protected_paths_cover_inside_and_above(tmp_path: Path) -> None:
    target = _project(tmp_path / "app")
    assert protected_reason(target, protected_paths=(tmp_path / "app",)) == "inside a protected path"
    assert protected_reason(target, protected_paths=(target / "pkg",)) == "contains a protected path"
    assert protected_reason(target, protected_paths=(tmp_path / "other",)) is None


def test_scan_reports_a_target_with_database_data_as_protected(tmp_path: Path) -> None:
    target = _project(tmp_path)
    _put(target, "pgdata/PG_VERSION", b"16\n")
    result = scan(tmp_path, older_than=1)
    assert result.items == []
    assert any(entry.path == target and "PostgreSQL" in entry.reason for entry in result.skipped)


def test_clean_skips_a_target_that_gained_database_data_after_the_scan(tmp_path: Path) -> None:
    target = _project(tmp_path)
    item = scan(tmp_path, older_than=1).items[0]
    _put(target, "state.sqlite3", SQLITE_HEADER)
    result = clean(tmp_path, [item], yes=True)
    assert result.deleted == []
    assert "SQLite" in result.skipped[0].reason
    assert target.exists()


def test_protect_paths_from_config_apply_to_scan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    target = _project(tmp_path / "app")
    monkeypatch.setattr("devsweep.cli.load_config", lambda: {"protect": [os.fspath(tmp_path / "app")]})
    assert main(["scan", os.fspath(tmp_path), "--older-than", "0d", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["items"] == []
    assert any(entry["path"] == "app/node_modules" and "protected" in entry["reason"] for entry in payload["skipped"])
    assert target.exists()


def test_relative_protect_paths_in_config_are_rejected(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    monkeypatch.setattr("devsweep.cli.load_config", lambda: {"protect": ["relative/dir"]})
    assert main(["scan", os.fspath(tmp_path)]) == 2
    assert "absolute" in capsys.readouterr().err


def test_backup_extension_match_ignores_case(tmp_path: Path) -> None:
    target = _project(tmp_path)
    _put(target, "OLD.BAK", b"data")
    assert protected_reason(target) is not None
