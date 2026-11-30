"""A CLI that VC runs as a model starts in an empty folder of VC's own, never in the
user's project, where it would read the project's CLAUDE.md or AGENTS.md."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from voice_copilot.core.child_env import model_cwd
from voice_copilot.providers.llm import _cli_runner
from voice_copilot.providers.llm.live_claude import LiveClaude


class _Proc:
    returncode = 0
    pid = 1
    stdin = stdout = stderr = None

    async def communicate(self, _input: bytes | None = None) -> tuple[bytes, bytes]:
        return b"ok", b""

    async def wait(self) -> int:
        return 0


def _spy(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    async def fake_exec(*_argv: str, **kwargs: Any) -> _Proc:
        calls.append(kwargs)
        return _Proc()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    return calls


def test_the_folder_is_empty_and_outside_any_project() -> None:
    folder = Path(model_cwd())
    assert folder.is_dir()
    assert not (folder / "CLAUDE.md").exists() and not (folder / "AGENTS.md").exists()


async def test_one_shot_calls_run_in_it(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _spy(monkeypatch)
    await _cli_runner.run_cli(["claude", "-p"], stdin_text="hi")
    assert calls[0]["cwd"] == model_cwd()


async def test_the_running_conversation_runs_in_it(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _spy(monkeypatch)
    live = LiveClaude("claude", system="be brief", model="haiku", args=["-p"])
    monkeypatch.setattr(live, "_drain_stderr", lambda _proc: asyncio.sleep(0))
    await live._start()
    assert calls[0]["cwd"] == model_cwd()
    await live.close()
