"""Restricted Docker disk reporting and pruning."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass, field

# Only these prune commands are ever run.  Volumes, containers and networks
# are never touched: they can hold data that is not reproducible.
PRUNE_COMMANDS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("image", "prune", "-f"), "removes dangling images (untagged layers not used by any container)"),
    (("builder", "prune", "-f"), "removes unused BuildKit build cache; the next build may be slower"),
)


@dataclass
class DockerResult:
    status: str
    report: str = ""
    actions: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    planned: list[dict[str, str]] = field(default_factory=list)


def planned_commands() -> list[dict[str, str]]:
    return [{"command": "docker " + " ".join(args), "effect": effect} for args, effect in PRUNE_COMMANDS]


def docker_cleanup(*, yes: bool = False) -> DockerResult:
    docker = shutil.which("docker")
    if not docker:
        return DockerResult("missing", "Docker is not installed; nothing to clean.")
    try:
        report = subprocess.run(
            [docker, "system", "df"],
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return DockerResult("unavailable", "Docker is installed, but the daemon is not running or is unavailable.")
    if report.returncode != 0:
        return DockerResult("unavailable", "Docker is installed, but the daemon is not running or is unavailable.")
    result = DockerResult("ok", report.stdout.strip(), planned=planned_commands())
    if not yes:
        return result
    for args, _ in PRUNE_COMMANDS:
        command = (docker, *args)
        try:
            completed = subprocess.run(command, capture_output=True, text=True, check=False, timeout=120)
        except (OSError, subprocess.SubprocessError) as exc:
            result.failures.append(str(exc) or exc.__class__.__name__)
            continue
        if completed.returncode == 0:
            result.actions.append("docker " + " ".join(args))
        else:
            result.failures.append(completed.stderr.strip() or "Docker prune command failed")
    return result
