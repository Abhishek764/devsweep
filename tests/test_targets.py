from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from devsweep.scanner import scan
from devsweep.targets import MARKER_EVIDENCE, RISK_TIERS, TARGET_REGISTRY, _spec, evidence_for


def test_every_registry_entry_has_metadata() -> None:
    for spec in TARGET_REGISTRY:
        assert spec.ecosystem, spec
        assert spec.risk in RISK_TIERS, spec
        assert spec.regenerate, spec
        assert evidence_for(spec), spec


def test_spec_rejects_unknown_risk_and_marker() -> None:
    with pytest.raises(ValueError):
        _spec("x", "x", "package_json_parent", "x", "x", "nope", "x")
    with pytest.raises(ValueError):
        _spec("x", "x", "no_such_marker", "x", "x", "safe", "x")


def test_marker_evidence_covers_only_used_markers() -> None:
    used = {spec.marker for spec in TARGET_REGISTRY}
    assert used <= set(MARKER_EVIDENCE)


def test_scan_items_carry_ecosystem_risk_and_evidence(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "a.js").write_text("x", encoding="utf-8")
    stamp = time.time() - 86400 * 60
    for path in (tmp_path / "package.json", tmp_path / "node_modules" / "a.js"):
        os.utime(path, (stamp, stamp))

    [item] = scan(tmp_path).items

    assert item.ecosystem == "javascript"
    assert item.risk == "expensive"
    assert item.evidence == ("package.json next to the directory",)
