from __future__ import annotations

import os
from pathlib import Path

import pytest
from conftest import try_create_symlink

from devsweep.platform_utils import (
    is_reparse_point,
    is_symlink_or_reparse,
    path_key,
    to_public_path,
)
from devsweep.scanner import scan


def test_path_key_is_normalized_and_case_insensitive_on_windows() -> None:
    value = path_key(Path("/tmp/a/../b"))
    assert value.endswith(os.path.normcase(os.path.join("tmp", "b")))


def test_extended_windows_paths_are_normalized_for_public_paths() -> None:
    assert str(to_public_path(r"\\?\C:\work\target")) == r"C:\work\target"
    assert str(to_public_path(r"\\?\UNC\server\share\target")) == r"\\server\share\target"
    assert path_key(r"\\?\C:\work\target") == path_key(r"C:\work\target")


@pytest.mark.parametrize(
    ("attributes", "expected"),
    ((0x10, False), (0x0400, True), (0xFFFFFFFF, False)),
)
def test_windows_attributes_classify_reparse_points_correctly(
    monkeypatch: pytest.MonkeyPatch, attributes: int, expected: bool
) -> None:
    import devsweep.platform_utils as platform_utils

    class FakeFunction:
        argtypes = None
        restype = None

        def __call__(self, _path: str) -> int:
            return attributes

    fake_function = FakeFunction()

    class FakeKernel:
        GetFileAttributesW = fake_function

    class FakeWindll:
        kernel32 = FakeKernel()

    monkeypatch.setattr(platform_utils.ctypes, "windll", FakeWindll(), raising=False)
    monkeypatch.setattr(platform_utils, "to_extended_path", lambda path: str(path))
    monkeypatch.setattr(platform_utils.os.path, "lexists", lambda _path: False)

    assert platform_utils._windows_is_reparse_point(Path("C:/candidate")) is expected
    assert fake_function.argtypes
    assert fake_function.restype is not None


def test_symlink_outside_root_is_skipped(tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside-project"
    outside.mkdir()
    (outside / "package.json").write_text("{}", encoding="utf-8")
    if not try_create_symlink(tmp_path / "node_modules", outside, target_is_directory=True):
        pytest.skip("symlink creation is unavailable for this user or filesystem")
    result = scan(tmp_path, older_than=0)
    assert not result.items
    assert result.skipped


@pytest.mark.skipif(os.name != "nt", reason="Windows reparse-point behavior")
def test_windows_reparse_point_helpers_exist() -> None:
    path = Path("C:/Windows")
    assert isinstance(is_reparse_point(path), bool)
    assert isinstance(is_symlink_or_reparse(path), bool)


# --- protected targets (Stage 3) ------------------------------------------


def _old_node_project(root: Path) -> Path:
    import time

    (root / "package.json").write_text("{}", encoding="utf-8")
    target = root / "node_modules"
    target.mkdir()
    (target / "pkg.js").write_text("x", encoding="utf-8")
    stamp = time.time() - 86400 * 60
    for path in (root / "package.json", target / "pkg.js"):
        os.utime(path, (stamp, stamp))
    return target


def _target_for(path: Path, root: Path):
    from devsweep.scanner import Target

    return Target(type="node_modules", path=path, project=root, project_name=root.name, size=1, activity=1.0)


def test_target_with_nested_git_repository_is_protected(tmp_path: Path) -> None:
    from devsweep.cleaner import clean

    target = _old_node_project(tmp_path)
    (target / ".git").mkdir()

    scanned = scan(tmp_path)
    assert not scanned.items
    assert any("contains a Git repository" in item.reason for item in scanned.skipped)

    result = clean(tmp_path, [_target_for(target, tmp_path)], yes=True)
    assert not result.deleted
    assert target.exists()


def test_active_python_environment_is_protected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from devsweep.cleaner import clean

    target = _old_node_project(tmp_path)
    monkeypatch.setattr("devsweep.protect._active_environments", lambda: (target,))

    assert not scan(tmp_path).items
    result = clean(tmp_path, [_target_for(target, tmp_path)], yes=True)
    assert result.skipped and "active Python environment" in result.skipped[0].reason
    assert target.exists()


def test_virtual_env_variable_inside_target_is_protected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from devsweep.protect import protected_reason

    target = _old_node_project(tmp_path)
    monkeypatch.setenv("VIRTUAL_ENV", os.fspath(target / "inner"))
    assert protected_reason(target) == "active Python environment"


def test_target_containing_cwd_is_protected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from devsweep.cleaner import clean

    target = _old_node_project(tmp_path)
    (target / "sub").mkdir()
    monkeypatch.chdir(target / "sub")

    result = clean(tmp_path, [_target_for(target, tmp_path)], yes=True)
    assert result.skipped and "current working directory" in result.skipped[0].reason
    assert target.exists()


def test_unprotected_target_is_still_cleaned(tmp_path: Path) -> None:
    from devsweep.cleaner import clean

    target = _old_node_project(tmp_path)
    items = scan(tmp_path).items
    assert items
    assert clean(tmp_path, items, yes=True).deleted
    assert not target.exists()


# --- filesystem boundary (ADR 0004) ---------------------------------------


def _fake_devices(mounted: Path):
    from devsweep.platform_utils import path_key

    mounted_key = path_key(mounted)

    def device(path) -> int:
        key = path_key(path)
        return 2 if key == mounted_key or key.startswith(mounted_key + os.sep) else 1

    return device


def test_scan_does_not_descend_into_another_filesystem(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mounted = tmp_path / "mnt"
    mounted.mkdir()
    _old_node_project(mounted)
    monkeypatch.setattr("devsweep.scanner.device_id", _fake_devices(mounted))

    result = scan(tmp_path)
    assert not result.items
    assert any("different filesystem" in item.reason for item in result.skipped)

    crossed = scan(tmp_path, cross_filesystems=True)
    assert [item.path for item in crossed.items] == [mounted / "node_modules"]


def test_clean_refuses_target_on_another_filesystem(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from devsweep.cleaner import clean

    target = _old_node_project(tmp_path)
    monkeypatch.setattr("devsweep.cleaner.device_id", _fake_devices(target))

    result = clean(tmp_path, [_target_for(target, tmp_path)], yes=True)
    assert result.skipped and "different filesystem" in result.skipped[0].reason
    assert target.exists()

    allowed = clean(tmp_path, [_target_for(target, tmp_path)], yes=True, cross_filesystems=True)
    assert allowed.deleted
