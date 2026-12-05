"""A CLI the proxy can't see (Antigravity) in the launcher, in `vc`, and in per-CLI settings.

Its traffic goes to its vendor under its own sign-in, and a launch through the proxy would
silence its plugin: the one thing that narrates it. So it is listed, never launched or
shimmed, and `vc antigravity` just starts it once its plugin is there.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from voice_copilot import cli as vc_cli
from voice_copilot.commentator.provider_select import (
    resolve_commentator_provider,
    resolve_supervisor,
)
from voice_copilot.core.config import CommentatorCliOverride, CommentatorConfig, Config
from voice_copilot.proxy import cli_shims
from voice_copilot.proxy.cli_catalog import CLI_CATALOG


def test_antigravity_is_listed_as_narrated_by_its_plugin() -> None:
    meta = CLI_CATALOG["antigravity"]
    assert meta.kind == "plugin"
    assert meta.command == "agy"
    assert "plugin" in meta.proxy_note


def test_its_row_has_no_proxy_route_or_shim_and_says_if_the_plugin_is_in(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(cli_shims, "proxy_shim_dir", lambda: tmp_path / "shims")
    monkeypatch.setattr(
        cli_shims, "_plugin_installed", lambda profile_id: profile_id == "antigravity"
    )
    described = {p["id"]: p for p in cli_shims.describe_cli_shims(Config())["profiles"]}
    row = described["antigravity"]
    assert row["kind"] == "plugin"
    assert row["proxy_url"] is None
    assert row["shim_path"] is None and row["installed"] is False
    assert row["plugin_installed"] is True
    assert described["claude"]["plugin_installed"] is None  # only asked of plugin rows


@pytest.mark.parametrize("action", ["launch", "install", "restore"])
def test_it_is_never_launched_or_shimmed_through_the_proxy(
    action: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(cli_shims, "proxy_shim_dir", lambda: tmp_path / "shims")
    monkeypatch.setattr(cli_shims, "_require_supported", lambda: None)
    call = {
        "launch": cli_shims.launch_cli_profile,
        "install": cli_shims.install_cli_shim,
        "restore": cli_shims.restore_cli_shim,
    }[action]
    with pytest.raises(RuntimeError, match="narrated by its Voice Copilot plugin"):
        call("antigravity", Config())


@pytest.mark.parametrize("typed", ["antigravity", "agy"])
def test_vc_finds_it_by_name_or_by_command(typed: str) -> None:
    found = vc_cli._plugin_narrated_cli(typed)
    assert found is not None and found[0] == "antigravity"
    assert vc_cli._plugin_narrated_cli("claude") is None


class _Integration:
    def __init__(self, installed: bool) -> None:
        self._installed = installed

    def installed(self) -> bool:
        return self._installed


def _vc(monkeypatch: pytest.MonkeyPatch, *, on_path: bool, connected: bool, off: bool) -> list[Any]:
    started: list[Any] = []
    import subprocess

    monkeypatch.setattr(vc_cli.shutil, "which", lambda name: "/bin/agy" if on_path else None)
    monkeypatch.setattr(vc_cli.integrations, "get", lambda profile_id: _Integration(connected))
    monkeypatch.setattr(vc_cli, "is_switched_off", lambda session_id=None: off)
    monkeypatch.setattr(subprocess, "call", lambda argv: started.append(argv) or 7)
    return started


def test_vc_antigravity_starts_agy_as_is_with_the_users_arguments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started = _vc(monkeypatch, on_path=True, connected=True, off=False)
    meta = CLI_CATALOG["antigravity"]
    assert vc_cli._run_plugin_narrated_cli("antigravity", meta, ["-c"]) == 7  # agy's own exit code
    assert started == [["/bin/agy", "-c"]]


def test_vc_antigravity_without_its_plugin_starts_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    started = _vc(monkeypatch, on_path=True, connected=False, off=False)
    assert vc_cli._run_plugin_narrated_cli("antigravity", CLI_CATALOG["antigravity"], []) == 1
    assert started == []
    assert "voice-copilot integrate antigravity" in capsys.readouterr().out


def test_vc_antigravity_while_off_says_how_to_turn_it_on(
    monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    started = _vc(monkeypatch, on_path=True, connected=True, off=True)
    vc_cli._run_plugin_narrated_cli("antigravity", CLI_CATALOG["antigravity"], [])
    assert started  # it still starts: the switch can be flipped from its chat
    assert "vc on" in capsys.readouterr().out


def test_vc_antigravity_without_agy_says_where_to_get_it(
    monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    started = _vc(monkeypatch, on_path=False, connected=True, off=False)
    assert vc_cli._run_plugin_narrated_cli("antigravity", CLI_CATALOG["antigravity"], []) == 1
    assert started == []
    assert "antigravity.google" in capsys.readouterr().out


def test_a_per_cli_row_can_hand_antigravity_sessions_to_another_cli(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # What "via claude" in the antigravity row of Per-CLI override saves.
    monkeypatch.setattr(
        "voice_copilot.commentator.provider_select.shutil.which", lambda name: f"/bin/{name}"
    )
    cmt = CommentatorConfig(
        per_cli={
            "antigravity": CommentatorCliOverride(narrator_cli="claude", supervisor_cli="codex")
        }
    )
    narrator = resolve_commentator_provider(cmt, cli="antigravity", binary=None)
    assert narrator.name == "auto"
    assert narrator.options["cli"] == "claude"
    assert resolve_supervisor(cmt, cli="antigravity").cli == "codex"
    # A Claude Code session is left as it was.
    assert (
        resolve_commentator_provider(cmt, cli="claude", binary="/bin/claude").options["cli"]
        == "claude"
    )


def test_via_agy_in_the_antigravity_row_counts_as_choosing_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "voice_copilot.commentator.provider_select.shutil.which", lambda name: f"/bin/{name}"
    )
    cmt = CommentatorConfig(per_cli={"antigravity": CommentatorCliOverride(narrator_cli="agy")})
    narrator = resolve_commentator_provider(cmt, cli="antigravity", binary=None)
    assert narrator.options["cli"] == "agy"
    assert narrator.options["chosen"] is True
