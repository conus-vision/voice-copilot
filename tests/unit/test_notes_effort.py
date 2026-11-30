"""The advisor and the review think less on the Claude CLI; the verdicts keep the default."""

from __future__ import annotations

from voice_copilot.commentator.cli_profiles import build_narration_command
from voice_copilot.commentator.pipeline import Commentator
from voice_copilot.core.bus import EventBus
from voice_copilot.core.config import CommentatorConfig, ProviderConfig


def test_the_claude_cli_is_asked_to_think_less_and_other_clis_are_left_alone() -> None:
    argv, _ = build_narration_command("claude", "claude", "sys", "hi", effort="low")
    assert argv[argv.index("--effort") + 1] == "low"
    assert argv.index("--effort") < argv.index("-p")
    codex, _ = build_narration_command("codex", "codex", "sys", "hi", effort="low")
    assert "--effort" not in codex
    plain, _ = build_narration_command("claude", "claude", "sys", "hi")
    assert "--effort" not in plain


def test_the_verdicts_and_the_notes_get_separate_providers() -> None:
    cfg = CommentatorConfig(
        mode="auto", provider=ProviderConfig(name="auto", options={"cli": "claude"})
    )
    commentator = Commentator(EventBus(), cfg, "en", llm=object())  # type: ignore[arg-type]
    verdicts = commentator._supervisor()
    notes = commentator._supervisor("low")
    assert notes is not verdicts
    assert getattr(notes, "_effort", None) == "low"
    assert getattr(verdicts, "_effort", None) is None
    assert commentator._supervisor("low") is notes  # built once
    assert cfg.supervisor.notes_effort == "low"  # the default
