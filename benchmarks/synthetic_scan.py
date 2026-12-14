"""Benchmark ``devsweep.scanner.scan`` on a generated workspace.

Usage::

    python benchmarks/synthetic_scan.py --repos 20 --pycache 10 --files 200
    python benchmarks/synthetic_scan.py --keep DIR   # reuse/keep a workspace

The workspace is created in a fresh temporary directory (or DIR) and deleted
afterwards unless ``--keep`` is given.  Results are printed as JSON so runs can
be compared.  Nothing outside the workspace is touched.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import devsweep.scanner as scanner  # noqa: E402

OLD = time.time() - 86400 * 90


def _touch_old(path: Path) -> None:
    os.utime(path, (OLD, OLD))


def build_workspace(root: Path, *, repos: int, pycache: int, files: int, git: bool) -> dict[str, int]:
    """Create *repos* repositories with node_modules and Python caches."""

    counts = {"repos": repos, "targets": 0, "files": 0}
    for index in range(repos):
        repo = root / f"repo-{index:03d}"
        (repo / "src").mkdir(parents=True)
        (repo / "package.json").write_text("{}", encoding="utf-8")
        (repo / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")
        modules = repo / "node_modules"
        for number in range(files):
            package = modules / f"pkg-{number % 20}"
            package.mkdir(parents=True, exist_ok=True)
            (package / f"f{number}.js").write_bytes(b"x" * 512)
        counts["targets"] += 1
        counts["files"] += files
        for number in range(pycache):
            package = repo / "src" / f"mod{number}"
            cache = package / "__pycache__"
            cache.mkdir(parents=True)
            (package / "__init__.py").write_text("", encoding="utf-8")
            (cache / "__init__.cpython-311.pyc").write_bytes(b"c" * 256)
            counts["targets"] += 1
            counts["files"] += 2
        for path in repo.rglob("*"):
            if path.is_file():
                _touch_old(path)
        if git:
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            subprocess.run(["git", "-C", str(repo), "add", "package.json", "pyproject.toml", "src"], check=True)
            subprocess.run(
                ["git", "-C", str(repo), "-c", "user.email=b@example.invalid", "-c", "user.name=bench", "commit", "-q", "-m", "init"],
                check=True,
            )
            (repo / ".gitignore").write_text("node_modules/\n__pycache__/\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", ".gitignore"], check=True)
            subprocess.run(
                ["git", "-C", str(repo), "-c", "user.email=b@example.invalid", "-c", "user.name=bench", "commit", "-q", "-m", "ignore"],
                check=True,
            )
            for path in (repo / ".git").rglob("*"):
                if path.is_file():
                    _touch_old(path)
            _touch_old(repo / ".gitignore")
    return counts


def _count_calls(module, name: str, counter: dict[str, int]) -> None:
    original = getattr(module, name)

    def wrapper(*args, **kwargs):
        counter[name] = counter.get(name, 0) + 1
        return original(*args, **kwargs)

    setattr(module, name, wrapper)


def run(root: Path, repeat: int) -> dict[str, object]:
    calls: dict[str, int] = {}
    _count_calls(scanner, "repository_status", calls)
    _count_calls(scanner, "project_activity", calls)
    timings = []
    result = None
    for _ in range(repeat):
        calls.clear()
        start = time.perf_counter()
        result = scanner.scan(root, older_than=30 * 86400)
        timings.append(time.perf_counter() - start)
    assert result is not None
    return {
        "seconds_min": round(min(timings), 4),
        "seconds_all": [round(value, 4) for value in timings],
        "items": len(result.items),
        "skipped": len(result.skipped),
        "calls_per_scan": dict(calls),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repos", type=int, default=20)
    parser.add_argument("--pycache", type=int, default=10, help="__pycache__ directories per repo")
    parser.add_argument("--files", type=int, default=200, help="files in each node_modules")
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--no-git", action="store_true", help="do not initialise Git repositories")
    parser.add_argument("--keep", metavar="DIR", help="build in DIR and keep it")
    args = parser.parse_args()

    if args.keep:
        root = Path(args.keep)
        reuse = root.exists() and any(root.iterdir())
        root.mkdir(parents=True, exist_ok=True)
    else:
        root = Path(tempfile.mkdtemp(prefix="devsweep-bench-"))
        reuse = False
    try:
        counts = None if reuse else build_workspace(root, repos=args.repos, pycache=args.pycache, files=args.files, git=not args.no_git)
        report = {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "workspace": counts or "reused",
            "git": not args.no_git,
            **run(root, args.repeat),
        }
        print(json.dumps(report, indent=2))
    finally:
        if not args.keep:
            shutil.rmtree(root, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
