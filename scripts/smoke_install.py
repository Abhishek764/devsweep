"""Install a built wheel into a fresh virtual environment and smoke-test it.

Usage: ``python scripts/smoke_install.py DIST_DIR``

Everything happens inside a new temporary directory, which is removed at the
end. The test uses the installed console script, not the source tree.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import venv
from pathlib import Path


def _run(command: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
    print("+", " ".join(command), flush=True)
    return subprocess.run(command, check=True, text=True, capture_output=True, **kwargs)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    wheels = sorted(Path(argv[1]).glob("devsweep_tool-*.whl"))
    if len(wheels) != 1:
        print(f"expected exactly one devsweep wheel in {argv[1]}, found {len(wheels)}", file=sys.stderr)
        return 2
    wheel = wheels[0].resolve()

    with tempfile.TemporaryDirectory(prefix="devsweep-smoke-") as temp:
        base = Path(temp)
        env_dir = base / "venv"
        venv.EnvBuilder(with_pip=True).create(env_dir)
        bin_dir = env_dir / ("Scripts" if os.name == "nt" else "bin")
        python = bin_dir / ("python.exe" if os.name == "nt" else "python")
        command = bin_dir / ("devsweep.exe" if os.name == "nt" else "devsweep")
        _run([str(python), "-m", "pip", "install", "--quiet", str(wheel)])

        version = _run([str(command), "--version"]).stdout.strip()
        print(version)

        # A minimal stale Node project: the scan must find it and a dry-run
        # clean must leave it in place.
        workspace = base / "workspace"
        target = workspace / "node_modules"
        target.mkdir(parents=True)
        (workspace / "package.json").write_text("{}", encoding="utf-8")
        (target / "a.js").write_text("x", encoding="utf-8")
        old = time.time() - 86400 * 60
        for path in (workspace / "package.json", target / "a.js"):
            os.utime(path, (old, old))

        cwd = {"cwd": str(base)}
        scan = json.loads(_run([str(command), "scan", str(workspace), "--json"], **cwd).stdout)
        assert scan["schema_version"] == 1, scan
        assert len(scan["items"]) == 1, scan
        report = json.loads(_run([str(command), "report", str(workspace), "--json"], **cwd).stdout)
        assert report["item_count"] == 1, report
        assert report["by_ecosystem"][0]["name"] == "javascript", report
        _run([str(command), "clean", str(workspace)], **cwd)
        assert target.exists(), "dry-run clean must not delete"
        _run([str(command), "clean", str(workspace), "--yes"], **cwd)
        assert not target.exists(), "clean --yes should delete the stale target"
    print("smoke test passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
