"""Known, explicit global developer cache locations."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from .platform_utils import (
    TargetChangedError,
    is_dangerous_root,
    is_strict_descendant,
    is_symlink_or_reparse,
    path_key,
    remove_tree_beneath,
    to_extended_path,
)
from .sizes import path_size


@dataclass(frozen=True)
class CacheSpec:
    """One known global cache directory.

    ``base`` is the directory the path was built from (an environment value or
    the home directory) and ``tail`` the fixed components appended to it.
    ``env_base`` marks bases taken from environment variables such as
    ``XDG_CACHE_HOME``; those must be dedicated directories, never the home
    directory itself.
    """

    tool: str
    path: Path
    clear_command: str
    optional: bool = False
    base: Path | None = None
    tail: tuple[str, ...] = ()
    home: Path | None = None
    env_base: bool = False


@dataclass(frozen=True)
class CacheEntry:
    spec: CacheSpec
    size: int


@dataclass(frozen=True)
class CacheFailure:
    path: Path
    reason: str


@dataclass(frozen=True)
class RejectedCache:
    spec: CacheSpec
    reason: str


@dataclass
class CacheDiscovery:
    entries: tuple[CacheEntry, ...]
    rejected: tuple[RejectedCache, ...]


@dataclass
class CacheCleanResult:
    deleted: list[CacheEntry]
    failures: list[CacheFailure]

    @property
    def freed_bytes(self) -> int:
        return sum(entry.size for entry in self.deleted)


def _home(env: dict[str, str]) -> Path:
    return Path(env.get("USERPROFILE") or env.get("HOME") or str(Path.home()))


def _env_dir(values: dict[str, str], name: str, fallback: Path) -> tuple[Path, bool]:
    """Return an absolute directory from *name*, else *fallback*.

    Relative values are ignored, as the XDG base directory specification
    requires, so a cache path never depends on the current directory.
    """

    raw = values.get(name)
    if raw and Path(raw).is_absolute():
        return Path(raw), True
    return fallback, False


def _spec(
    tool: str,
    base: Path,
    tail: tuple[str, ...],
    clear_command: str,
    *,
    home: Path,
    env_base: bool,
    optional: bool = False,
) -> CacheSpec:
    return CacheSpec(
        tool,
        base.joinpath(*tail),
        clear_command,
        optional=optional,
        base=base,
        tail=tail,
        home=home,
        env_base=env_base,
    )


def cache_specs(
    *,
    env: dict[str, str] | None = None,
    platform: str | None = None,
    include_maven: bool = False,
    include_nuget: bool = False,
) -> tuple[CacheSpec, ...]:
    values = dict(os.environ if env is None else env)
    system = os.name if platform is None else ("nt" if platform in ("nt", "win32") else "posix")
    home = _home(values)
    specs: list[CacheSpec] = []

    def at_home(tool: str, tail: tuple[str, ...], command: str, *, optional: bool = False) -> CacheSpec:
        return _spec(tool, home, tail, command, home=home, env_base=False, optional=optional)

    if system == "nt":
        local, local_env = _env_dir(values, "LOCALAPPDATA", home / "AppData" / "Local")
        roaming, roaming_env = _env_dir(values, "APPDATA", home / "AppData" / "Roaming")
        temp_raw = values.get("TEMP") or values.get("TMP") or ""
        if temp_raw and Path(temp_raw).is_absolute():
            temp, temp_env = Path(temp_raw), True
        else:
            temp, temp_env = Path(tempfile.gettempdir()), False

        def at_local(tool: str, tail: tuple[str, ...], command: str) -> CacheSpec:
            return _spec(tool, local, tail, command, home=home, env_base=local_env)

        def at_roaming(tool: str, tail: tuple[str, ...], command: str) -> CacheSpec:
            return _spec(tool, roaming, tail, command, home=home, env_base=roaming_env)

        specs.extend(
            (
                at_local("npm", ("npm-cache",), "npm cache clean --force"),
                at_local("yarn", ("Yarn", "Cache"), "yarn cache clean"),
                at_local("pnpm", ("pnpm", "store"), "pnpm store prune"),
                at_local("pip", ("pip", "Cache"), "pip cache purge"),
                at_local("uv", ("uv", "cache"), "uv cache clean"),
                at_home("cargo registry", (".cargo", "registry", "cache"), "cargo cache --autoclean"),
                at_home("cargo git", (".cargo", "git"), "cargo cache --autoclean"),
                at_home("Gradle", (".gradle", "caches"), "gradle --stop"),
                at_local("Go", ("go-build",), "go clean -cache"),
                at_roaming("VS Code", ("Code", "Cache"), "code --clear-cache"),
                at_roaming("VS Code", ("Code", "CachedData"), "code --clear-cache"),
                at_local("NuGet HTTP", ("NuGet", "v3-cache"), "dotnet nuget locals http-cache --clear"),
                _spec(
                    "NuGet temp",
                    temp,
                    ("NuGetScratch",),
                    "dotnet nuget locals temp --clear",
                    home=home,
                    env_base=temp_env,
                ),
            )
        )
        if include_nuget:
            custom = values.get("NUGET_PACKAGES")
            command = "dotnet nuget locals global-packages --clear"
            if custom:
                # A user-chosen location has no fixed tail; it is validated as a whole.
                specs.append(
                    _spec("NuGet global packages", Path(custom), (), command, home=home, env_base=True, optional=True)
                )
            else:
                specs.append(at_home("NuGet global packages", (".nuget", "packages"), command, optional=True))
        if include_maven:
            specs.append(at_home("Maven", (".m2", "repository"), "# remove selected Maven repository", optional=True))
    else:
        cache_home, cache_env = _env_dir(values, "XDG_CACHE_HOME", home / ".cache")
        data_home, data_env = _env_dir(values, "XDG_DATA_HOME", home / ".local" / "share")

        def at_cache(tool: str, tail: tuple[str, ...], command: str) -> CacheSpec:
            return _spec(tool, cache_home, tail, command, home=home, env_base=cache_env)

        specs.extend(
            (
                at_home("npm", (".npm", "_cacache"), "npm cache clean --force"),
                at_cache("yarn", ("yarn",), "yarn cache clean"),
                _spec("pnpm", data_home, ("pnpm", "store"), "pnpm store prune", home=home, env_base=data_env),
                at_cache("pip", ("pip",), "pip cache purge"),
                at_cache("uv", ("uv",), "uv cache clean"),
                at_home("cargo registry", (".cargo", "registry", "cache"), "cargo cache --autoclean"),
                at_home("cargo git", (".cargo", "git"), "cargo cache --autoclean"),
                at_home("Gradle", (".gradle", "caches"), "gradle --stop"),
                at_cache("Go", ("go-build",), "go clean -cache"),
                at_home("VS Code", (".config", "Code", "Cache"), "# remove selected VS Code cache"),
                at_cache("JetBrains", ("JetBrains",), "# remove selected JetBrains cache"),
            )
        )
        if include_maven:
            specs.append(at_home("Maven", (".m2", "repository"), "# remove selected Maven repository", optional=True))
    return tuple(specs)


def _parts_equal(left: tuple[str, ...], right: tuple[str, ...]) -> bool:
    if os.name == "nt":
        return tuple(part.casefold() for part in left) == tuple(part.casefold() for part in right)
    return left == right


def validate_cache_path(spec: CacheSpec) -> str | None:
    """Return why *spec* must not be deleted, or ``None`` when it may be.

    These checks do not trust how the path was built, so they also guard
    against unusual environment values and symlinked parent directories.
    """

    path = spec.path
    home = spec.home or Path.home()
    try:
        if not path.is_absolute():
            return "cache path is not absolute"
        if is_dangerous_root(path):
            return "cache path is a system, drive-root, or home directory"
        if path_key(path) == path_key(home) or is_strict_descendant(path, home):
            return "cache path is or contains the home directory"
        if spec.base is not None:
            if not spec.tail and not spec.env_base:
                return "cache path has no fixed location below its base"
            if spec.env_base and spec.tail and (
                path_key(spec.base) == path_key(home) or is_dangerous_root(spec.base)
            ):
                return "cache base from environment is the home directory or a system directory"
            if spec.tail and not _parts_equal(path.parts[-len(spec.tail):], spec.tail):
                return "cache path does not end with its expected location"
        # The path, each fixed component and the base itself must be real
        # directories: a symlinked parent could redirect deletion elsewhere.
        current = path
        for _ in range(max(1, len(spec.tail) + (1 if spec.base is not None else 0))):
            if is_symlink_or_reparse(current):
                return "cache path or one of its parents is a symlink or junction"
            current = current.parent
        resolved = Path(os.path.realpath(os.fspath(path)))
        if spec.tail and not _parts_equal(resolved.parts[-len(spec.tail):], spec.tail):
            return "cache path resolves to a different location"
        if is_dangerous_root(resolved):
            return "cache path resolves to a system, drive-root, or home directory"
        if not path.is_dir():
            return "cache path is not a directory"
    except (OSError, ValueError) as exc:
        return str(exc) or exc.__class__.__name__
    return None


def discover_caches(*, tools: Iterable[str] = (), **kwargs) -> CacheDiscovery:
    """Return existing caches that passed validation, and those that did not.

    When *tools* is given (case-insensitive), other caches are skipped before
    they are validated or sized, since sizing a large cache is slow.
    """

    wanted = {tool.casefold() for tool in tools}
    entries: list[CacheEntry] = []
    rejected: list[RejectedCache] = []
    for spec in cache_specs(**kwargs):
        if wanted and spec.tool.casefold() not in wanted:
            continue
        try:
            if not os.path.lexists(spec.path):
                continue
        except OSError:
            continue
        reason = validate_cache_path(spec)
        if reason:
            rejected.append(RejectedCache(spec, reason))
            continue
        entries.append(CacheEntry(spec, path_size(spec.path)))
    return CacheDiscovery(tuple(entries), tuple(rejected))


def existing_caches(**kwargs) -> tuple[CacheEntry, ...]:
    return discover_caches(**kwargs).entries


def clean_caches(entries: Iterable[CacheEntry], *, yes: bool = False) -> CacheCleanResult:
    deleted: list[CacheEntry] = []
    failures: list[CacheFailure] = []
    if not yes:
        return CacheCleanResult([], [])
    for entry in entries:
        path = entry.spec.path
        try:
            if not path.exists():
                continue
            # Validate again right before deletion; the listing may be stale.
            reason = validate_cache_path(entry.spec)
            if reason:
                failures.append(CacheFailure(path, reason))
                continue
            info = os.stat(to_extended_path(path), follow_symlinks=False)
            before = path_size(path)
            # Walk down from the validated base so its fixed components are
            # covered too; a user-chosen location has no tail below a base.
            root = entry.spec.base if entry.spec.base is not None and entry.spec.tail else path.parent
            remove_tree_beneath(root, path, (info.st_dev, info.st_ino))
            after = path_size(path) if path.exists() else 0
            deleted.append(CacheEntry(entry.spec, max(0, before - after)))
        except TargetChangedError:
            failures.append(CacheFailure(path, "cache changed after validation"))
        except OSError as exc:
            failures.append(CacheFailure(path, str(exc) or exc.__class__.__name__))
    return CacheCleanResult(deleted, failures)
