from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from devsweep.cli import main
from devsweep.report import build_report
from devsweep.scanner import Target


def _target(path: str, *, size: int, ecosystem: str, project: str, type_: str = "node_modules") -> Target:
    return Target(
        type=type_,
        path=Path(path),
        project=Path(project),
        project_name=project,
        size=size,
        activity=0.0,
        ecosystem=ecosystem,
        risk="expensive",
        evidence=("package.json",),
    )


def test_report_groups_by_ecosystem_and_project_sorted_by_size() -> None:
    items = [
        _target("a/node_modules", size=300, ecosystem="javascript", project="a"),
        _target("b/.venv", size=500, ecosystem="python", project="b", type_="venv"),
        _target("a/.next", size=100, ecosystem="javascript", project="a", type_=".next"),
    ]

    report = build_report(items, top=10)

    assert report.total_bytes == 900
    assert report.item_count == 3
    # Biggest ecosystem total first: javascript 400 > python 500? python is 500.
    assert [(g.name, g.size, g.count) for g in report.by_ecosystem] == [
        ("python", 500, 1),
        ("javascript", 400, 2),
    ]
    assert [(g.name, g.size) for g in report.by_project] == [("b", 500), ("a", 400)]
    # Largest list is ordered by individual target size, not group size.
    assert [item.size for item in report.largest] == [500, 300, 100]


def test_report_top_limits_the_largest_list() -> None:
    items = [_target(f"p{n}/node_modules", size=n, ecosystem="javascript", project=f"p{n}") for n in range(1, 6)]

    report = build_report(items, top=2)

    assert [item.size for item in report.largest] == [5, 4]
    # Grouping totals still reflect every item, not just the top two.
    assert report.total_bytes == 15


def test_report_missing_ecosystem_is_labeled_unknown() -> None:
    report = build_report([_target("x/node_modules", size=10, ecosystem="", project="x")])

    assert report.by_ecosystem[0].name == "unknown"


def test_empty_report_is_zeroed() -> None:
    report = build_report([], top=5)

    assert report.total_bytes == 0
    assert report.item_count == 0
    assert report.by_ecosystem == []
    assert report.largest == []


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr("devsweep.cli.load_config", lambda: {})
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "junk").write_bytes(b"x" * 2048)
    stamp = time.time() - 86400 * 60
    os.utime(tmp_path / "package.json", (stamp, stamp))
    return tmp_path


def test_report_json_has_schema_and_groupings(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["report", os.fspath(project), "--json", "--older-than", "30d"]) == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["schema_version"] == 1
    assert payload["item_count"] == 1
    assert payload["by_ecosystem"][0]["name"] == "javascript"
    assert payload["largest"][0]["type"] == "node_modules"
    # The report never deletes anything.
    assert (project / "node_modules").exists()


def test_report_text_names_the_total(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["report", os.fspath(project), "--older-than", "30d", "--no-color"]) == 0
    out = capsys.readouterr().out

    assert "Reclaimable by ecosystem" in out
    assert "Total reclaimable:" in out
