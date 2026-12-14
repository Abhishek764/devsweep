from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest
from conftest import try_create_symlink

from devsweep.platform_utils import remove_tree_beneath


def _tree(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "root"
    target = root / "app" / "node_modules"
    (target / "pkg" / "deep").mkdir(parents=True)
    (target / "pkg" / "deep" / "a.js").write_text("x", encoding="utf-8")
    (target / "b.js").write_text("y", encoding="utf-8")
    return root, target


def _identity(path: Path) -> tuple[int, int]:
    info = os.lstat(path)
    return info.st_dev, info.st_ino


def _outside(tmp_path: Path) -> Path:
    outside = tmp_path / "outside" / "node_modules"
    outside.mkdir(parents=True)
    (outside / "keep.txt").write_text("keep", encoding="utf-8")
    return outside


def test_removes_the_target_tree_and_nothing_above_it(tmp_path: Path) -> None:
    root, target = _tree(tmp_path)
    remove_tree_beneath(root, target, _identity(target))
    assert not target.exists()
    assert (root / "app").is_dir()


def test_links_inside_the_target_are_removed_not_followed(tmp_path: Path) -> None:
    root, target = _tree(tmp_path)
    outside = _outside(tmp_path)
    if not try_create_symlink(target / "link", outside, target_is_directory=True):
        pytest.skip("directory links are unavailable")
    remove_tree_beneath(root, target, _identity(target))
    assert not os.path.lexists(target)
    assert (outside / "keep.txt").read_text(encoding="utf-8") == "keep"


def test_target_replaced_by_a_link_is_refused(tmp_path: Path) -> None:
    root, target = _tree(tmp_path)
    outside = _outside(tmp_path)
    shutil.rmtree(target)
    if not try_create_symlink(target, outside, target_is_directory=True):
        pytest.skip("directory links are unavailable")
    # Even an identity that matches the link's destination must not help.
    with pytest.raises(OSError):
        remove_tree_beneath(root, target, _identity(outside))
    assert (outside / "keep.txt").exists()


def test_parent_replaced_by_a_link_is_refused(tmp_path: Path) -> None:
    root, target = _tree(tmp_path)
    outside = _outside(tmp_path)
    shutil.rmtree(root / "app")
    if not try_create_symlink(root / "app", outside.parent, target_is_directory=True):
        pytest.skip("directory links are unavailable")
    with pytest.raises(OSError):
        remove_tree_beneath(root, target, _identity(outside))
    assert (outside / "keep.txt").exists()


def test_a_different_directory_at_the_path_is_refused(tmp_path: Path) -> None:
    root, target = _tree(tmp_path)
    other = root / "app" / "other"
    other.mkdir()
    with pytest.raises(OSError):
        remove_tree_beneath(root, target, _identity(other))
    assert target.is_dir()


@pytest.mark.parametrize("relative", ("", "..", "../outside"))
def test_target_must_be_strictly_below_the_root(tmp_path: Path, relative: str) -> None:
    root, _ = _tree(tmp_path)
    _outside(tmp_path)
    target = root / relative if relative else root
    with pytest.raises(OSError):
        remove_tree_beneath(root, target, _identity(target))
    assert root.is_dir()
    assert (tmp_path / "outside" / "node_modules" / "keep.txt").exists()
