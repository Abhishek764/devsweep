from __future__ import annotations

import dataclasses
import json
import os
import shutil
import time
from pathlib import Path

import pytest

from devsweep.cli import JSON_SCHEMA_VERSION, main
from devsweep.plan import (
    PLAN_MAX_AGE_SECONDS,
    PlanError,
    PlanPolicy,
    build_plan,
    plan_from_dict,
    plan_to_dict,
    read_plan,
    stale_reason,
)
from devsweep.scanner import scan

OLD = time.time() - 86400 * 60


def _project(root: Path) -> Path:
    (root / "package.json").write_text("{}", encoding="utf-8")
    target = root / "node_modules"
    target.mkdir()
    (target / "a.js").write_text("x", encoding="utf-8")
    for path in (root / "package.json", target / "a.js"):
        os.utime(path, (OLD, OLD))
    return target


@pytest.fixture(autouse=True)
def _no_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("devsweep.cli.load_config", lambda: {})


def _plan_file(tmp_path: Path, workspace: Path) -> Path:
    out = tmp_path / "plan.json"
    assert main(["plan", os.fspath(workspace), "--out", os.fspath(out)]) == 0
    return out


def test_plan_round_trips_through_json(tmp_path: Path) -> None:
    _project(tmp_path)
    plan = build_plan(tmp_path, scan(tmp_path).items, PlanPolicy(older_than=30 * 86400))
    again = plan_from_dict(json.loads(json.dumps(plan_to_dict(plan))))
    assert again.items == plan.items
    assert again.root == plan.root
    assert again.policy == plan.policy


@pytest.mark.parametrize(
    "mutate",
    (
        lambda d: d.update(kind="other"),
        lambda d: d.update(schema_version=99),
        lambda d: d.update(root="relative"),
        lambda d: d["items"][0].update(path="relative/node_modules"),
        lambda d: d["items"][0].update(size=True),
        lambda d: d["items"][0].update(evidence="not a list"),
        lambda d: d.pop("policy"),
    ),
)
def test_invalid_plan_documents_are_rejected(tmp_path: Path, mutate) -> None:
    _project(tmp_path)
    data = plan_to_dict(build_plan(tmp_path, scan(tmp_path).items, PlanPolicy(older_than=0)))
    mutate(data)
    with pytest.raises(PlanError):
        plan_from_dict(data)


def test_plan_command_deletes_nothing_and_writes_file(tmp_path: Path) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    target = _project(workspace)
    out = _plan_file(tmp_path, workspace)
    assert target.exists()
    plan = read_plan(out)
    assert [item.path for item in plan.items] == [target]


def test_clean_plan_is_dry_run_without_yes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    target = _project(workspace)
    out = _plan_file(tmp_path, workspace)
    capsys.readouterr()
    assert main(["clean", "--plan", os.fspath(out)]) == 0
    assert target.exists()
    assert "Nothing was deleted" in capsys.readouterr().out


def test_clean_plan_with_yes_deletes_reviewed_target(tmp_path: Path) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    target = _project(workspace)
    out = _plan_file(tmp_path, workspace)
    assert main(["clean", "--plan", os.fspath(out), "--yes"]) == 0
    assert not target.exists()


def test_replaced_target_is_stale(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    target = _project(workspace)
    out = _plan_file(tmp_path, workspace)
    shutil.rmtree(target)
    target.mkdir()
    (target / "new.js").write_text("y", encoding="utf-8")
    os.utime(target / "new.js", (OLD, OLD))
    capsys.readouterr()
    assert main(["clean", "--plan", os.fspath(out), "--yes", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["deleted"] == []
    assert "replaced" in payload["skipped"][0]["reason"]
    assert (target / "new.js").exists()


def test_reused_inode_with_a_new_change_time_is_stale(tmp_path: Path) -> None:
    # Linux often gives a replacement directory the inode number of the one it
    # replaced, so device and inode alone cannot prove the target is unchanged.
    _project(tmp_path)
    plan = build_plan(tmp_path, scan(tmp_path).items, PlanPolicy(older_than=30 * 86400))
    item = dataclasses.replace(plan.items[0], ctime_ns=plan.items[0].ctime_ns - 1)
    assert stale_reason(item, plan.policy) == "target was replaced since the plan was made"


def test_project_activity_after_plan_makes_item_stale(tmp_path: Path) -> None:
    target = _project(tmp_path)
    plan = build_plan(tmp_path, scan(tmp_path).items, PlanPolicy(older_than=30 * 86400))
    (tmp_path / "index.js").write_text("new work", encoding="utf-8")
    assert stale_reason(plan.items[0], plan.policy) == "project became active since the plan was made"
    assert target.exists()


def test_old_plan_is_refused(tmp_path: Path) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    target = _project(workspace)
    out = _plan_file(tmp_path, workspace)
    data = json.loads(out.read_text(encoding="utf-8"))
    data["created"] -= PLAN_MAX_AGE_SECONDS + 60
    out.write_text(json.dumps(data), encoding="utf-8")
    assert main(["clean", "--plan", os.fspath(out), "--yes"]) == 2
    assert target.exists()


def test_plan_for_other_root_is_refused(tmp_path: Path) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    target = _project(workspace)
    out = _plan_file(tmp_path, workspace)
    other = tmp_path / "other"
    other.mkdir()
    assert main(["clean", os.fspath(other), "--plan", os.fspath(out), "--yes"]) == 2
    assert target.exists()


def test_edited_plan_cannot_escape_its_root(tmp_path: Path) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    _project(workspace)
    outside = tmp_path / "outside"
    outside.mkdir()
    victim = _project(outside)
    out = _plan_file(tmp_path, workspace)
    data = json.loads(out.read_text(encoding="utf-8"))
    info = os.stat(victim, follow_symlinks=False)
    data["items"][0].update(path=os.fspath(victim), project=os.fspath(outside), device=info.st_dev, inode=info.st_ino)
    out.write_text(json.dumps(data), encoding="utf-8")
    assert main(["clean", "--plan", os.fspath(out), "--yes"]) == 0
    assert victim.exists()


def test_plan_select_limits_items(tmp_path: Path) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    for name in ("a", "b"):
        (workspace / name).mkdir()
        _project(workspace / name)
    out = tmp_path / "plan.json"
    assert main(["plan", os.fspath(workspace), "--select", "1", "--out", os.fspath(out)]) == 0
    assert len(read_plan(out).items) == 1


def test_every_json_document_has_schema_version(tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    from devsweep.caches import CacheDiscovery
    from devsweep.docker import DockerResult

    _project(tmp_path)
    monkeypatch.setattr("devsweep.cli.discover_caches", lambda **_: CacheDiscovery((), ()))
    monkeypatch.setattr("devsweep.cli.docker_cleanup", lambda **_: DockerResult("missing", "none"))
    for argv in (["scan"], ["clean"], ["plan"], ["caches"], ["docker"]):
        extra = [os.fspath(tmp_path)] if argv[0] in ("scan", "clean", "plan") else []
        assert main([*argv, *extra, "--json"]) == 0
        assert json.loads(capsys.readouterr().out)["schema_version"] == JSON_SCHEMA_VERSION


def test_docker_dry_run_lists_commands_and_effects(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from devsweep.docker import DockerResult, planned_commands

    monkeypatch.setattr("devsweep.cli.docker_cleanup", lambda **_: DockerResult("ok", "TYPE SIZE", planned=planned_commands()))
    assert main(["docker"]) == 0
    out = capsys.readouterr().out
    assert "docker image prune -f" in out
    assert "dangling" in out
    assert "never pruned" in out
