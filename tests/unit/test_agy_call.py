"""The Antigravity CLI as a model for the narrator or the supervisor: only when chosen.

Watching an Antigravity session must never start `agy` on the user's login by itself, and
a call that is made must not be able to act on the session text it reads, nor leave its
runs among the user's saved conversations.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from voice_copilot.commentator import agy_call
from voice_copilot.commentator.cli_profiles import CHOSEN_ONLY, NARRATION_PROFILES
from voice_copilot.commentator.model_catalog import _parse_listing
from voice_copilot.commentator.provider_select import (
    commentator_status_text,
    resolve_commentator_provider,
)
from voice_copilot.core.config import CommentatorConfig
from voice_copilot.providers import registry
from voice_copilot.providers.llm.auto import AutoCommentatorProvider
from voice_copilot.providers.llm.base import LLMMessage

_SAY = [LLMMessage(role="user", content="the agent read a.py")]


@pytest.fixture(autouse=True)
def _own_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agy_call.tempfile, "gettempdir", lambda: str(tmp_path))


async def _all(provider: AutoCommentatorProvider, system: str | None = None) -> str:
    return "".join([chunk async for chunk in provider.stream_chat(_SAY, system=system)])


# ------------------------------------------------------- never by itself


def test_a_watched_antigravity_session_has_no_profile_of_its_own() -> None:
    assert "antigravity" not in NARRATION_PROFILES
    assert CHOSEN_ONLY["antigravity"] == "agy"
    assert "agy" in NARRATION_PROFILES  # so that it can be named


async def test_watching_antigravity_starts_no_model_and_says_what_to_pick(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started: list[Any] = []

    async def run_cli(cmd: list[str], **_: Any) -> tuple[str, str]:
        started.append(cmd)
        return "", ""

    monkeypatch.setattr("voice_copilot.providers.llm.auto.run_cli", run_cli)
    chosen = resolve_commentator_provider(CommentatorConfig(), cli="antigravity", binary=None)
    assert chosen.name == "auto" and "chosen" not in chosen.options
    provider = registry.build("llm", chosen.name, chosen.options)
    with pytest.raises(RuntimeError, match="unless you choose it"):
        await _all(provider)
    assert started == []
    assert "unless you choose it" in commentator_status_text(chosen, "antigravity")


async def test_agy_that_merely_happens_to_be_the_watched_cli_is_not_chosen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A proxy profile of the user's own named `agy` would otherwise narrate through it.
    async def run_cli(cmd: list[str], **_: Any) -> tuple[str, str]:
        raise AssertionError("agy was started without being chosen")

    monkeypatch.setattr("voice_copilot.providers.llm.auto.run_cli", run_cli)
    implied = resolve_commentator_provider(CommentatorConfig(), cli="agy", binary="/bin/agy")
    assert "chosen" not in implied.options
    with pytest.raises(RuntimeError, match="unless you choose it"):
        await _all(registry.build("llm", implied.name, implied.options))


@pytest.mark.parametrize("watched", ["antigravity", "claude", "agy"])
def test_naming_it_counts_whatever_is_watched(
    watched: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "voice_copilot.commentator.provider_select.shutil.which", lambda _: "/bin/agy"
    )
    cmt = CommentatorConfig(narrator_cli="agy")
    named = resolve_commentator_provider(cmt, cli=watched, binary="/bin/agy")
    assert named.name == "auto"
    assert named.options["cli"] == "agy"
    assert named.options["chosen"] is True


def test_another_cli_named_while_antigravity_is_watched_is_just_that_cli(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "voice_copilot.commentator.provider_select.shutil.which", lambda _: "/bin/codex"
    )
    named = resolve_commentator_provider(
        CommentatorConfig(narrator_cli="codex"), cli="antigravity", binary=None
    )
    assert named.options["cli"] == "codex"


# ------------------------------------------------------------ the call itself


def test_the_prompt_goes_in_on_stdin_and_no_tool_can_run() -> None:
    long_prompt = "Событие: агент изменил «расчёт».\n" * 2000  # far past a Windows command line
    argv, stdin_text = agy_call.build_command(
        "/bin/agy", "You narrate.", long_prompt, model="gemini-4-hydrogen-low", effort="low"
    )
    assert long_prompt not in " ".join(argv)
    assert "-p" not in argv and "--print" not in argv  # it takes the prompt as an argument only
    line = json.loads(stdin_text)
    assert stdin_text.endswith("\n") and stdin_text.count("\n") == 1
    assert line == {"event": "user", "message": {"content": long_prompt}}
    assert argv[argv.index("--input-format") + 1] == "stream-json"
    assert argv[argv.index("--output-format") + 1] == "stream-json"
    assert argv[argv.index("--model") + 1] == "gemini-4-hydrogen-low"
    assert argv[argv.index("--effort") + 1] == "low"
    settings = json.loads(argv[argv.index("--settings") + 1])
    assert settings["toolPermission"] == "strict"
    assert {"command(*)", "write_file(*)", "read_file(*)", "mcp(*)"} <= set(
        settings["permissions"]["deny"]
    )
    assert "--dangerously-skip-permissions" not in argv


def test_the_system_prompt_becomes_an_agent_file_of_vcs_own() -> None:
    argv, _ = agy_call.build_command("/bin/agy", "You narrate.\nOne sentence.", "x")
    name = argv[argv.index("--agent") + 1]
    written = agy_call.home() / ".agents" / "agents" / f"{name}.md"
    text = written.read_text(encoding="utf-8")
    assert text.startswith("---\nname: " + name)
    assert text.rstrip().endswith("You narrate.\nOne sentence.")
    # The same prompt is the same agent; another prompt is another one.
    again, _ = agy_call.build_command("/bin/agy", "You narrate.\nOne sentence.", "y")
    other, _ = agy_call.build_command("/bin/agy", "You review.", "y")
    assert again[again.index("--agent") + 1] == name
    assert other[other.index("--agent") + 1] != name
    assert "--agent" not in agy_call.build_command("/bin/agy", None, "x")[0]
    assert not list(agy_call.home().glob(".agents/agents/*.part"))


def test_the_answer_and_the_run_to_delete_are_read_from_the_stream() -> None:
    ok = "\n".join(
        [
            json.dumps({"event": "init", "conversation_id": "c-1", "init": {"model": "m"}}),
            json.dumps({"event": "step_update", "step_update": {}}),
            json.dumps(
                {
                    "event": "result",
                    "result": {
                        "conversation_id": "c-1",
                        "status": "SUCCESS",
                        "response": "Читает файл.\n",
                    },
                }
            ),
        ]
    )
    failed = "\n".join(
        [
            json.dumps({"event": "init", "conversation_id": "c-2", "init": {}}),
            "not json",
            json.dumps(
                {"event": "result", "result": {"status": "ERROR", "error": "quota exceeded"}}
            ),
        ]
    )
    assert agy_call.read_answer(ok) == ("Читает файл.", None, "c-1")
    assert agy_call.read_answer(failed) == ("", "quota exceeded", "c-2")
    assert agy_call.read_answer("") == ("", None, None)
    assert agy_call.forget_command("/bin/agy", "c-1") == [
        "/bin/agy", "conversations", "clean", "--yes", "c-1"
    ]  # fmt: skip


async def test_a_chosen_agy_answers_and_deletes_only_its_own_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []
    stream = "\n".join(
        [
            json.dumps({"event": "init", "conversation_id": "c-9", "init": {}}),
            json.dumps(
                {"event": "result", "result": {"status": "SUCCESS", "response": "It reads a.py."}}
            ),
        ]
    )

    async def run_cli(cmd: list[str], **kwargs: Any) -> tuple[str, str]:
        calls.append({"cmd": cmd, **kwargs})
        return (stream, "") if "--input-format" in cmd else ("Deleted 1 conversation(s)", "")

    monkeypatch.setattr("voice_copilot.providers.llm.auto.run_cli", run_cli)
    provider = AutoCommentatorProvider(cli="agy", binary="/bin/agy", model="m1", chosen=True)
    assert await _all(provider, system="You narrate.") == "It reads a.py."
    await asyncio.gather(*provider._chores)

    said, forgot = calls
    assert said["cwd"] == str(agy_call.home())  # where its agent file is, and nothing else
    assert json.loads(said["stdin_text"])["message"]["content"] == "the agent read a.py"
    assert forgot["cmd"] == ["/bin/agy", "conversations", "clean", "--yes", "c-9"]


async def test_a_failed_run_says_why_and_is_deleted_too(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []
    stream = "\n".join(
        [
            json.dumps({"event": "init", "conversation_id": "c-7", "init": {}}),
            json.dumps(
                {
                    "event": "result",
                    "result": {"status": "ERROR", "error": "authentication required"},
                }
            ),
        ]
    )

    async def run_cli(cmd: list[str], **_: Any) -> tuple[str, str]:
        calls.append(cmd)
        return stream, ""

    monkeypatch.setattr("voice_copilot.providers.llm.auto.run_cli", run_cli)
    provider = AutoCommentatorProvider(cli="agy", binary="/bin/agy", model="m1", chosen=True)
    with pytest.raises(RuntimeError, match=r"agy \(m1\) gave no answer — authentication required"):
        await _all(provider)
    await asyncio.gather(*provider._chores)
    assert calls[-1][-1] == "c-7"


def test_its_model_list_is_read_from_agy_models() -> None:
    output = (
        "Fetching available models...\n"
        "gemini-4-neon-high\tGemini 4 Neon (High)\n"
        "claude-opus-5-5-low\tClaude Opus 5.5 (Low)\n"
    )
    assert _parse_listing("agy", output) == ["gemini-4-neon-high", "claude-opus-5-5-low"]


async def test_naming_it_for_the_narrator_names_it_for_nobody_else(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Reviews, advice and (with `vc access files`) file contents must not follow the
    # narrator onto Antigravity: the supervisor inherits the CLI, not the say-so.
    from voice_copilot.commentator.pipeline import Commentator
    from voice_copilot.core.bus import EventBus

    monkeypatch.setattr(
        "voice_copilot.commentator.provider_select.shutil.which", lambda _: "/bin/agy"
    )
    cmt = CommentatorConfig(narrator_cli="agy")
    cmt.provider = resolve_commentator_provider(cmt, cli="antigravity", binary=None)
    assert cmt.provider.options["chosen"] is True
    commentator = Commentator(EventBus(), cmt, "en")

    async def run_cli(cmd: list[str], **_: Any) -> tuple[str, str]:
        raise AssertionError("agy was started for a role it was not named for")

    monkeypatch.setattr("voice_copilot.providers.llm.auto.run_cli", run_cli)
    for unnamed in (
        commentator._supervisor(),
        commentator._supervisor("low"),
        commentator._talker()[0],
    ):
        with pytest.raises(RuntimeError, match="unless you choose it"):
            await _all(unnamed)

    monkeypatch.setattr("voice_copilot.commentator.pipeline.shutil.which", lambda _: "/bin/agy")
    cmt.supervisor.cli = "agy"
    named = Commentator(EventBus(), cmt, "en")._supervisor()
    assert named._chosen is True  # type: ignore[attr-defined]


def test_agent_files_are_kept_while_used_and_pruned_when_stale() -> None:
    import os
    import time

    fresh = agy_call.agent_for("You narrate.")
    stale = agy_call.agent_for("The layout of somebody's project.")
    folder = agy_call.home() / ".agents" / "agents"
    long_ago = time.time() - 3 * 24 * 3600
    for name in (fresh, stale):
        os.utime(folder / f"{name}.md", (long_ago, long_ago))
    assert agy_call.agent_for("You narrate.") == fresh  # used again: no longer old
    agy_call.agent_for("A third prompt.")  # writing a new one is when the old ones go
    assert (folder / f"{fresh}.md").exists()
    assert not (folder / f"{stale}.md").exists()
