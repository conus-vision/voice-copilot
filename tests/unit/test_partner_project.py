"""Partner mode's project overview: built by code, and used only when the mode is on."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from voice_copilot.commentator.pipeline import Commentator, _Batch, _SessionContext
from voice_copilot.commentator.project import HEADER, project_overview
from voice_copilot.companion.commands import Command, parse
from voice_copilot.core.bus import EventBus
from voice_copilot.core.config import CommentatorConfig


def _project(root: Path) -> Path:
    (root / "app" / "billing").mkdir(parents=True)
    (root / "app" / "billing" / "retry.py").write_text("", encoding="utf-8")
    (root / "app" / "billing" / "client.py").write_text("", encoding="utf-8")
    (root / "tests").mkdir()
    (root / "tests" / "test_client.py").write_text("", encoding="utf-8")
    (root / "node_modules" / "left-pad").mkdir(parents=True)
    (root / "node_modules" / "left-pad" / "index.js").write_text("", encoding="utf-8")
    (root / "pyproject.toml").write_text(
        '[project]\nname = "billing"\ndependencies = ["httpx>=0.27", "tenacity"]\n'
        '[project.optional-dependencies]\ndev = ["pytest"]\n',
        encoding="utf-8",
    )
    (root / "package.json").write_text(
        json.dumps({"dependencies": {"react": "^18"}, "devDependencies": {"vite": "^5"}}),
        encoding="utf-8",
    )
    return root


def test_the_overview_shows_layout_and_dependencies_not_contents(tmp_path: Path) -> None:
    text = project_overview(str(_project(tmp_path)))
    assert text is not None and text.startswith(HEADER)
    assert "app/billing/ (2 files: py 2): client.py, retry.py" in text or "retry.py" in text
    assert "Dependencies: httpx, tenacity, pytest, react, vite" in text
    assert "node_modules" not in text and "left-pad" not in text


def test_no_folder_no_overview(tmp_path: Path) -> None:
    assert project_overview(None) is None
    assert project_overview(str(tmp_path / "missing")) is None
    assert project_overview(str(tmp_path)) is None  # an empty folder says nothing


# ---------------------------------------------------------------- the switch


@pytest.mark.parametrize(
    ("text", "command"),
    [
        ("vc talk on", Command("talk", ("switch", "on"))),
        ("vc напарник выкл", Command("talk", ("switch", "off"))),
        # A settings word first is never words for the talker: say it another way.
        ("vc talk on the tests, what's up?", None),
    ],
)
def test_vc_talk_on_and_off_switch_the_mode(text: str, command: Command | None) -> None:
    assert parse(text) == command


async def _advisor_prompt(enabled: bool, root: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    cfg = CommentatorConfig()
    cfg.talk.enabled = enabled
    commentator = Commentator(EventBus(), cfg, "en", llm=object())  # type: ignore[arg-type]
    seen: list[str] = []

    async def strong(_where: str, user_content: str, *_a: Any, **_k: Any) -> str:
        seen.append(user_content)
        return "WATCH: x\nOK"

    monkeypatch.setattr(commentator, "_ask_strong", strong)
    ctx = _SessionContext(user_query="Add retries", cwd=str(root))
    await commentator._advise(_Batch(session_key="s"), "plan", ctx)
    return seen[0]


async def test_the_advisor_sees_the_project_only_in_partner_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _project(tmp_path)
    assert HEADER not in await _advisor_prompt(False, root, monkeypatch)
    assert "tenacity" in await _advisor_prompt(True, root, monkeypatch)


async def test_the_talker_gets_the_project_after_its_instructions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = CommentatorConfig()
    cfg.talk.enabled = True
    commentator = Commentator(EventBus(), cfg, "en", llm=object())  # type: ignore[arg-type]
    commentator._contexts["s"] = _SessionContext(cwd=str(_project(tmp_path)))
    got: list[str | None] = []

    async def talker(_key: str, _content: str, project: str | None = None) -> str:
        got.append(project)
        return "Fine. ACTION: none"

    monkeypatch.setattr(commentator, "_talker_reply", talker)
    await commentator.talk("what do we have?", "s")
    assert got[0] is not None and "tenacity" in got[0]
    commentator._cfg.talk.enabled = False
    await commentator.talk("and now?", "s")
    assert got[1] is None
