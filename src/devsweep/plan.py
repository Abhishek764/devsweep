"""Reviewable cleanup plans that can be saved, inspected and executed later.

A plan records what the user reviewed: each target's path, type, size and
filesystem identity, plus the policy that selected it.  A plan file is
untrusted input when it is read back.  Executing it never skips the cleaner's
own checks; this module adds staleness checks on top of them.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import __version__
from .git import repository_status
from .scanner import Target, project_activity

PLAN_KIND = "devsweep-plan"
PLAN_SCHEMA_VERSION = 1
# A plan describes the filesystem at one moment.  Old plans are refused
# rather than trusted; making a new plan is cheap.
PLAN_MAX_AGE_SECONDS = 7 * 86400


class PlanError(ValueError):
    """Raised when a plan file cannot be read or is not a valid plan."""


@dataclass(frozen=True)
class PlanItem:
    type: str
    path: Path
    project: Path
    size: int
    device: int
    inode: int
    ctime_ns: int
    ecosystem: str = ""
    risk: str = ""
    evidence: tuple[str, ...] = ()


@dataclass(frozen=True)
class PlanPolicy:
    older_than: float
    force: bool = False
    cross_filesystems: bool = False


@dataclass
class CleanPlan:
    root: Path
    created: float
    policy: PlanPolicy
    items: list[PlanItem] = field(default_factory=list)
    devsweep_version: str = __version__

    @property
    def total_bytes(self) -> int:
        return sum(item.size for item in self.items)


def build_plan(root: Path, targets: list[Target], policy: PlanPolicy, *, now: float | None = None) -> CleanPlan:
    """Record *targets* with their current filesystem identity."""

    items: list[PlanItem] = []
    for target in targets:
        try:
            info = os.stat(target.path, follow_symlinks=False)
        except OSError:
            continue
        items.append(
            PlanItem(
                type=target.type,
                path=target.path,
                project=target.project,
                size=target.size,
                device=info.st_dev,
                inode=info.st_ino,
                ctime_ns=info.st_ctime_ns,
                ecosystem=target.ecosystem,
                risk=target.risk,
                evidence=target.evidence,
            )
        )
    return CleanPlan(Path(os.path.abspath(os.fspath(root))), time.time() if now is None else now, policy, items)


def plan_to_dict(plan: CleanPlan) -> dict[str, Any]:
    return {
        "kind": PLAN_KIND,
        "schema_version": PLAN_SCHEMA_VERSION,
        "devsweep_version": plan.devsweep_version,
        "created": plan.created,
        "root": os.fspath(plan.root),
        "policy": {
            "older_than": plan.policy.older_than,
            "force": plan.policy.force,
            "cross_filesystems": plan.policy.cross_filesystems,
        },
        "total_bytes": plan.total_bytes,
        "items": [
            {
                "type": item.type,
                "path": os.fspath(item.path),
                "project": os.fspath(item.project),
                "size": item.size,
                "device": item.device,
                "inode": item.inode,
                "ctime_ns": item.ctime_ns,
                "ecosystem": item.ecosystem,
                "risk": item.risk,
                "evidence": list(item.evidence),
            }
            for item in plan.items
        ],
    }


def _require(mapping: dict[str, Any], key: str, kind: type | tuple[type, ...]) -> Any:
    value = mapping.get(key)
    # bool is an int subclass; never accept it where a number is expected.
    if isinstance(value, bool) and kind in (int, float, (int, float)):
        raise PlanError(f"plan field {key!r} has the wrong type")
    if not isinstance(value, kind):
        raise PlanError(f"plan field {key!r} is missing or has the wrong type")
    return value


def plan_from_dict(data: Any) -> CleanPlan:
    if not isinstance(data, dict):
        raise PlanError("plan file must contain a JSON object")
    if data.get("kind") != PLAN_KIND:
        raise PlanError("not a DevSweep plan file")
    if data.get("schema_version") != PLAN_SCHEMA_VERSION:
        raise PlanError(f"unsupported plan schema version: {data.get('schema_version')!r}")
    root = Path(_require(data, "root", str))
    if not root.is_absolute():
        raise PlanError("plan root must be an absolute path")
    policy_data = _require(data, "policy", dict)
    policy = PlanPolicy(
        older_than=float(_require(policy_data, "older_than", (int, float))),
        force=bool(_require(policy_data, "force", bool)),
        cross_filesystems=bool(_require(policy_data, "cross_filesystems", bool)),
    )
    items: list[PlanItem] = []
    for raw in _require(data, "items", list):
        if not isinstance(raw, dict):
            raise PlanError("plan items must be objects")
        evidence = raw.get("evidence", [])
        if not isinstance(evidence, list) or not all(isinstance(value, str) for value in evidence):
            raise PlanError("plan item evidence must be a list of strings")
        path = Path(_require(raw, "path", str))
        project = Path(_require(raw, "project", str))
        if not path.is_absolute() or not project.is_absolute():
            raise PlanError("plan item paths must be absolute")
        items.append(
            PlanItem(
                type=_require(raw, "type", str),
                path=path,
                project=project,
                size=_require(raw, "size", int),
                device=_require(raw, "device", int),
                inode=_require(raw, "inode", int),
                ctime_ns=_require(raw, "ctime_ns", int),
                ecosystem=str(raw.get("ecosystem", "")),
                risk=str(raw.get("risk", "")),
                evidence=tuple(evidence),
            )
        )
    return CleanPlan(
        root=root,
        created=float(_require(data, "created", (int, float))),
        policy=policy,
        items=items,
        devsweep_version=str(data.get("devsweep_version", "")),
    )


def write_plan(plan: CleanPlan, path: Path) -> None:
    text = json.dumps(plan_to_dict(plan), indent=2, sort_keys=True) + "\n"
    # Write to a sibling file first so a failed write never leaves half a plan.
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def read_plan(path: Path) -> CleanPlan:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise PlanError(f"cannot read plan file: {exc}") from exc
    except ValueError as exc:
        raise PlanError(f"plan file is not valid JSON: {exc}") from exc
    return plan_from_dict(data)


def plan_age_problem(plan: CleanPlan, *, now: float | None = None) -> str | None:
    age = (time.time() if now is None else now) - plan.created
    if age < -300:
        return "plan was created in the future; refusing it"
    if age > PLAN_MAX_AGE_SECONDS:
        return "plan is older than 7 days; run devsweep plan again"
    return None


def stale_reason(item: PlanItem, policy: PlanPolicy, *, now: float | None = None) -> str | None:
    """Return why *item* no longer matches what was reviewed, or ``None``."""

    try:
        info = os.stat(item.path, follow_symlinks=False)
    except FileNotFoundError:
        return "already gone"
    except OSError as exc:
        return str(exc) or exc.__class__.__name__
    # Linux reuses inode numbers, so a directory replaced after the plan can
    # match device and inode; its change time still differs.
    if (info.st_dev, info.st_ino, info.st_ctime_ns) != (item.device, item.inode, item.ctime_ns):
        return "target was replaced since the plan was made"
    status = repository_status(item.project)
    if status == "dirty" and not policy.force:
        return "git project has uncommitted changes since the plan was made"
    if status == "unknown" or (status == "unavailable" and not policy.force):
        return "git status could not be verified"
    activity = project_activity(item.project)
    current = time.time() if now is None else now
    if activity and current - activity < policy.older_than:
        return "project became active since the plan was made"
    return None


def to_target(item: PlanItem) -> Target:
    return Target(
        type=item.type,
        path=item.path,
        project=item.project,
        project_name=item.project.name or os.fspath(item.project),
        size=item.size,
        activity=0.0,
        ecosystem=item.ecosystem,
        risk=item.risk,
        evidence=item.evidence,
    )
