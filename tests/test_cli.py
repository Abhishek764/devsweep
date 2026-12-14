from __future__ import annotations

import io
import json
import os
import time
from pathlib import Path

import pytest

from devsweep.cli import _effective, build_parser, main


def old(path: Path) -> None:
    stamp = time.time() - 86400 * 60
    os.utime(path, (stamp, stamp))


def test_config_values_apply_when_cli_options_are_omitted(tmp_path: Path) -> None:
    args = build_parser().parse_args(["scan", os.fspath(tmp_path)])

    settings = _effective(
        args,
        {
            "older_than": "7d",
            "min_size": "1KB",
            "sort": "path",
            "types": ["node_modules"],
            "exclude": ["vendor/**"],
        },
    )

    assert settings["older_than"] == 7 * 86400
    assert settings["min_size"] == 1024
    assert settings["sort"] == "path"
    assert settings["types"] == ("node_modules",)
    assert settings["excludes"] == ("vendor/**",)


def test_explicit_cli_options_override_config(tmp_path: Path) -> None:
    args = build_parser().parse_args(
        ["scan", os.fspath(tmp_path), "--older-than", "2d", "--sort", "age"]
    )

    settings = _effective(args, {"older_than": "7d", "sort": "path"})

    assert settings["older_than"] == 2 * 86400
    assert settings["sort"] == "age"


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr("devsweep.cli.load_config", lambda: {})
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "junk").write_bytes(b"junk")
    old(tmp_path / "package.json")
    return tmp_path


def test_scan_json_is_valid_and_clean_json_dry_run_is_valid(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["scan", os.fspath(project), "--json", "--older-than", "30d"]) == 0
    scan_payload = json.loads(capsys.readouterr().out)
    assert scan_payload["items"][0]["type"] == "node_modules"
    assert main(["clean", os.fspath(project), "--json", "--older-than", "30d"]) == 0
    clean_payload = json.loads(capsys.readouterr().out)
    assert clean_payload["dry_run"] is True
    assert (project / "node_modules").exists()


def test_clean_json_yes_emits_one_document_and_removes_target(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["clean", os.fspath(project), "--json", "--yes", "--older-than", "30d"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["dry_run"] is False
    assert payload["deleted"]
    assert not (project / "node_modules").exists()


def test_json_progress_diagnostics_stay_on_stderr(project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    import devsweep.cli as cli

    class TTY(io.StringIO):
        encoding = "utf-8"

        def isatty(self) -> bool:
            return True

    diagnostics = TTY()
    monkeypatch.setattr(cli.sys, "stderr", diagnostics)

    assert main(["scan", os.fspath(project), "--json", "--older-than", "30d"]) == 0

    output = capsys.readouterr().out
    assert json.loads(output)["items"]
    assert "Scanning" in diagnostics.getvalue()
    assert "1/1 targets" in diagnostics.getvalue()
    assert "[" in diagnostics.getvalue() and "]" in diagnostics.getvalue()


def test_cli_handles_invalid_size_and_missing_root(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["scan", os.fspath(project), "--min-size", "bad"]) == 2
    assert "Error:" in capsys.readouterr().err
    assert main(["scan", os.fspath(project / "missing")]) == 2
    assert main(["clean", os.fspath(project / "missing")]) == 2


def test_update_command_reports_successful_package_manager(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("devsweep.cli.load_config", lambda: {})
    monkeypatch.setattr("devsweep.cli.update", lambda **_: "uv")

    assert main(["update"]) == 0

    output = capsys.readouterr().out
    assert "Updating DevSweep" in output
    assert "using uv" in output


def test_config_cannot_authorize_deletion_or_force(tmp_path: Path) -> None:
    args = build_parser().parse_args(["clean", os.fspath(tmp_path)])

    settings = _effective(args, {"yes": True, "force": True})

    assert settings["yes"] is False
    assert settings["force"] is False


def test_config_yes_does_not_delete_project_targets(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("devsweep.cli.load_config", lambda: {"yes": True, "force": True})

    assert main(["clean", os.fspath(project), "--older-than", "30d"]) == 0

    captured = capsys.readouterr()
    assert (project / "node_modules").exists()
    assert "ignoring config setting(s) yes, force" in captured.err
    assert "Would delete" in captured.out


def test_config_yes_does_not_clear_caches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from devsweep.caches import CacheDiscovery, CacheEntry, CacheSpec

    cache = tmp_path / "pip"
    cache.mkdir()
    (cache / "blob").write_bytes(b"x")
    entry = CacheEntry(CacheSpec("pip", cache, "pip cache purge"), 1)
    monkeypatch.setattr("devsweep.cli.load_config", lambda: {"yes": True})
    monkeypatch.setattr("devsweep.cli.discover_caches", lambda **_: CacheDiscovery((entry,), ()))

    assert main(["caches"]) == 0

    assert (cache / "blob").exists()


def test_config_yes_does_not_prune_docker(monkeypatch: pytest.MonkeyPatch) -> None:
    from devsweep.docker import DockerResult

    calls: list[bool] = []

    def fake_docker(*, yes: bool = False) -> DockerResult:
        calls.append(yes)
        return DockerResult("ok", "report")

    monkeypatch.setattr("devsweep.cli.load_config", lambda: {"yes": True})
    monkeypatch.setattr("devsweep.cli.docker_cleanup", fake_docker)

    assert main(["docker"]) == 0

    assert calls == [False]


def test_unknown_target_type_is_rejected(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["scan", os.fspath(project), "--type", "nonsense"]) == 2
    err = capsys.readouterr().err
    assert "nonsense" in err and "node_modules" in err
