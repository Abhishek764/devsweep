from __future__ import annotations

from types import SimpleNamespace

import devsweep.updater as updater


def test_uv_update_is_deferred_when_the_running_tool_needs_replacement(
    monkeypatch,
) -> None:
    command = ["uv", "tool", "install", "--force", "--upgrade", updater.REPOSITORY]
    monkeypatch.setattr(updater, "_commands", lambda **_: [command])
    monkeypatch.setattr(updater, "_schedule_uv_update", lambda value: value == command)

    called = False

    def run(*_args, **_kwargs):
        nonlocal called
        called = True
        return SimpleNamespace(returncode=1)

    assert updater.update(run=run) == "uv (scheduled after exit)"
    assert called is False


def test_pypi_source_installs_the_released_package(monkeypatch) -> None:
    monkeypatch.setattr(updater, "_in_virtualenv", lambda: True)
    commands = updater._commands(lambda name: "/bin/" + name, source="pypi")
    assert commands[0] == ["pipx", "install", "--force", "devsweep"]
    assert commands[1][-1] == "devsweep"
    assert "--user" not in commands[2]


def test_pip_uses_user_only_outside_a_virtualenv(monkeypatch) -> None:
    monkeypatch.setattr(updater, "_in_virtualenv", lambda: False)
    [pip] = updater._commands(lambda name: None, source="github")
    assert "--user" in pip
    assert pip[-1] == updater.REPOSITORY


def test_unknown_source_is_rejected() -> None:
    import pytest

    with pytest.raises(updater.UpdateError):
        updater._commands(lambda name: None, source="ftp")


def test_update_installs_the_released_pypi_package_by_default(monkeypatch) -> None:
    monkeypatch.setattr(updater, "_in_virtualenv", lambda: True)
    [pip] = updater._commands(lambda name: None)
    assert pip[-1] == "devsweep"
