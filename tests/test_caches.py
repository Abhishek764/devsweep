from __future__ import annotations

import os
from pathlib import Path

import pytest
from conftest import try_create_symlink

from devsweep.caches import (
    CacheDiscovery,
    CacheEntry,
    CacheSpec,
    cache_specs,
    clean_caches,
    discover_caches,
    existing_caches,
    validate_cache_path,
)
from devsweep.cli import main


def test_linux_cache_locations_respect_xdg_and_only_include_optional_when_requested(tmp_path: Path) -> None:
    env = {"HOME": str(tmp_path), "XDG_CACHE_HOME": str(tmp_path / "cache"), "XDG_DATA_HOME": str(tmp_path / "data")}
    normal = cache_specs(env=env, platform="linux")
    assert any(item.path == tmp_path / ".npm" / "_cacache" for item in normal)
    assert any(item.path == tmp_path / "cache" / "pip" for item in normal)
    assert not any(item.tool == "Maven" for item in normal)
    optional = cache_specs(env=env, platform="linux", include_maven=True)
    assert any(item.tool == "Maven" and item.optional for item in optional)


def test_windows_cache_locations_use_environment_variables(tmp_path: Path) -> None:
    env = {
        "USERPROFILE": str(tmp_path / "profile"),
        "LOCALAPPDATA": str(tmp_path / "local"),
        "APPDATA": str(tmp_path / "roaming"),
        "TEMP": str(tmp_path / "temp"),
    }
    specs = cache_specs(env=env, platform="win32", include_nuget=True)
    assert any(item.path == tmp_path / "local" / "npm-cache" for item in specs)
    assert any(item.path == tmp_path / "roaming" / "Code" / "Cache" for item in specs)
    assert not any(item.tool == "JetBrains" for item in specs)
    assert any(item.tool == "NuGet global packages" for item in specs)


def test_existing_and_clean_caches_only_touch_existing_known_path(tmp_path: Path) -> None:
    cache = tmp_path / "cache" / "pip"
    cache.mkdir(parents=True)
    (cache / "junk").write_bytes(b"cache")
    entries = existing_caches(env={"HOME": str(tmp_path), "XDG_CACHE_HOME": str(tmp_path / "cache")}, platform="linux")
    pip_entries = tuple(item for item in entries if item.spec.tool == "pip")
    assert pip_entries and pip_entries[0].size == 5
    dry = clean_caches(pip_entries)
    assert dry.deleted == []
    assert cache.exists()
    result = clean_caches(pip_entries, yes=True)
    assert result.failures == []
    assert result.freed_bytes == 5
    assert not cache.exists()


def test_discover_caches_sizes_only_the_selected_tools(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for tool in ("pip", "uv"):
        (tmp_path / "cache" / tool).mkdir(parents=True)
    sized: list[Path] = []
    monkeypatch.setattr("devsweep.caches.path_size", lambda path: sized.append(path) or 0)
    env = {"HOME": str(tmp_path), "XDG_CACHE_HOME": str(tmp_path / "cache")}
    discovery = discover_caches(env=env, platform="linux", tools=("PIP",))
    assert [entry.spec.tool for entry in discovery.entries] == ["pip"]
    assert sized == [tmp_path / "cache" / "pip"]


# --- path validation (ADR 0003) -------------------------------------------

def _linux_env(tmp_path: Path, **extra: str) -> dict[str, str]:
    env = {"HOME": str(tmp_path / "home")}
    env.update(extra)
    return env


def test_relative_xdg_cache_home_falls_back_to_home_cache(tmp_path: Path) -> None:
    specs = cache_specs(env=_linux_env(tmp_path, XDG_CACHE_HOME="relative/cache"), platform="linux")
    pip = next(item for item in specs if item.tool == "pip")
    assert pip.path == tmp_path / "home" / ".cache" / "pip"
    assert pip.path.is_absolute()


def test_xdg_cache_home_equal_to_home_is_rejected(tmp_path: Path) -> None:
    home = tmp_path / "home"
    (home / "pip").mkdir(parents=True)
    discovery = discover_caches(env=_linux_env(tmp_path, XDG_CACHE_HOME=str(home)), platform="linux")
    assert not any(entry.spec.tool == "pip" for entry in discovery.entries)
    reasons = [item.reason for item in discovery.rejected if item.spec.tool == "pip"]
    assert reasons and "home directory" in reasons[0]


def test_cache_path_that_contains_home_is_rejected(tmp_path: Path) -> None:
    # HOME pointing inside the would-be cache directory must never be wiped.
    cache_home = tmp_path / "cache"
    home = cache_home / "pip" / "user"
    home.mkdir(parents=True)
    env = {"HOME": str(home), "XDG_CACHE_HOME": str(cache_home)}
    discovery = discover_caches(env=env, platform="linux")
    assert not any(entry.spec.tool == "pip" for entry in discovery.entries)
    assert any(item.spec.tool == "pip" for item in discovery.rejected)


def test_windows_drive_root_localappdata_is_rejected(tmp_path: Path) -> None:
    drive = Path(os.path.abspath(os.sep))
    spec = CacheSpec("npm", drive / "npm-cache", "npm cache clean --force", base=drive, tail=("npm-cache",), home=tmp_path, env_base=True)
    assert validate_cache_path(spec) is not None


def test_tail_mismatch_is_rejected(tmp_path: Path) -> None:
    target = tmp_path / "base" / "other"
    target.mkdir(parents=True)
    spec = CacheSpec("pip", target, "pip cache purge", base=tmp_path / "base", tail=("pip",), home=tmp_path / "home", env_base=True)
    assert validate_cache_path(spec) == "cache path does not end with its expected location"


def test_symlinked_cache_parent_is_rejected(tmp_path: Path) -> None:
    real = tmp_path / "elsewhere"
    (real / "pip").mkdir(parents=True)
    (real / "pip" / "keep").write_bytes(b"x")
    home = tmp_path / "home"
    home.mkdir()
    if not try_create_symlink(home / ".cache", real, target_is_directory=True):
        pytest.skip("symlink creation is unavailable for this user or filesystem")
    discovery = discover_caches(env={"HOME": str(home)}, platform="linux")
    assert not any(entry.spec.tool == "pip" for entry in discovery.entries)
    assert any(item.spec.tool == "pip" for item in discovery.rejected)


def test_clean_caches_revalidates_before_delete(tmp_path: Path) -> None:
    target = tmp_path / "base" / "other"
    target.mkdir(parents=True)
    (target / "keep").write_bytes(b"x")
    spec = CacheSpec("pip", target, "pip cache purge", base=tmp_path / "base", tail=("pip",), home=tmp_path / "home", env_base=True)
    result = clean_caches([CacheEntry(spec, 1)], yes=True)
    assert result.deleted == []
    assert result.failures
    assert (target / "keep").exists()


def _two_caches(tmp_path: Path) -> tuple[CacheEntry, CacheEntry]:
    entries = []
    for tool in ("pip", "npm"):
        base = tmp_path / "base"
        path = base / tool
        path.mkdir(parents=True)
        (path / "blob").write_bytes(b"x")
        entries.append(CacheEntry(CacheSpec(tool, path, "", base=base, tail=(tool,), home=tmp_path / "home", env_base=True), 1))
    return entries[0], entries[1]


def _fake_discovery(*entries: CacheEntry):
    def discover(*, tools=(), **_: object) -> CacheDiscovery:
        wanted = {tool.casefold() for tool in tools}
        return CacheDiscovery(tuple(e for e in entries if not wanted or e.spec.tool.casefold() in wanted), ())

    return discover


def test_caches_yes_without_tool_or_all_refuses(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    pip, npm = _two_caches(tmp_path)
    monkeypatch.setattr("devsweep.cli.load_config", lambda: {})
    monkeypatch.setattr("devsweep.cli.discover_caches", _fake_discovery(pip, npm))
    assert main(["caches", "--yes"]) == 2
    assert "--tool" in capsys.readouterr().err
    assert pip.spec.path.exists() and npm.spec.path.exists()


def test_caches_tool_yes_clears_only_selected_tool(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pip, npm = _two_caches(tmp_path)
    monkeypatch.setattr("devsweep.cli.load_config", lambda: {})
    monkeypatch.setattr("devsweep.cli.discover_caches", _fake_discovery(pip, npm))
    assert main(["caches", "--tool", "pip", "--yes"]) == 0
    assert not pip.spec.path.exists()
    assert npm.spec.path.exists()


def test_caches_all_yes_clears_every_listed_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pip, npm = _two_caches(tmp_path)
    monkeypatch.setattr("devsweep.cli.load_config", lambda: {})
    monkeypatch.setattr("devsweep.cli.discover_caches", _fake_discovery(pip, npm))
    assert main(["caches", "--all", "--yes"]) == 0
    assert not pip.spec.path.exists()
    assert not npm.spec.path.exists()


def test_thumbnails_are_not_a_developer_cache(tmp_path: Path) -> None:
    specs = cache_specs(env=_linux_env(tmp_path), platform="linux")
    assert not any(item.tool == "thumbnails" for item in specs)


def test_caches_unknown_tool_is_rejected_before_any_discovery(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    def fail(**_: object) -> CacheDiscovery:
        raise AssertionError("caches must not be discovered for an unknown tool")

    monkeypatch.setattr("devsweep.cli.load_config", lambda: {})
    monkeypatch.setattr("devsweep.cli.discover_caches", fail)
    assert main(["caches", "--tool", "nonsense"]) == 2
    err = capsys.readouterr().err
    assert "nonsense" in err and "pip" in err


def test_cache_parent_swapped_for_a_link_after_validation_deletes_nothing_outside(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import shutil

    from devsweep import caches

    base = tmp_path / "local"
    path = base / "pip" / "Cache"
    path.mkdir(parents=True)
    (path / "blob").write_bytes(b"x")
    outside = tmp_path / "outside"
    (outside / "Cache").mkdir(parents=True)
    (outside / "Cache" / "keep.txt").write_text("keep", encoding="utf-8")
    spec = CacheSpec("pip", path, "", base=base, tail=("pip", "Cache"), home=tmp_path / "home", env_base=True)
    real_remove = caches.remove_tree_beneath

    def swap_then_remove(root: Path, target: Path, expected: tuple[int, int]) -> None:
        shutil.rmtree(base / "pip")
        if not try_create_symlink(base / "pip", outside, target_is_directory=True):
            pytest.skip("directory links are unavailable")
        real_remove(root, target, expected)

    monkeypatch.setattr("devsweep.caches.remove_tree_beneath", swap_then_remove)
    result = clean_caches([CacheEntry(spec, 1)], yes=True)
    assert result.deleted == []
    assert result.failures[0].reason == "cache changed after validation"
    assert (outside / "Cache" / "keep.txt").exists()
