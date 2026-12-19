# ruff: noqa: RUF001 - Russian lines, not lookalike Latin letters.
"""Partner mode's notes: what was settled outlives the session, and nothing else does."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from voice_copilot.commentator import notes as notes_module
from voice_copilot.commentator.casefile import Note
from voice_copilot.commentator.notes import HEADER, ProjectNotes, project_folder
from voice_copilot.commentator.pipeline import Commentator, _SessionContext
from voice_copilot.core.bus import EventBus
from voice_copilot.core.config import CommentatorConfig


@pytest.fixture(autouse=True)
def _vc_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(notes_module, "config_path", lambda: tmp_path / "vc" / "config.yaml")


def test_lines_are_kept_once_and_the_oldest_go_first(tmp_path: Path) -> None:
    notes = ProjectNotes(str(tmp_path / "shop"))
    assert notes.read() is None
    assert notes.add("remember", "В проде нет Redis, не предлагать его.")
    assert not notes.add("remember", "В проде нет Redis — не предлагать его")
    for i in range(45):
        notes.add("remember", hashlib.sha256(str(i).encode()).hexdigest())  # unlike each other
    text = notes.read()
    assert text is not None and text.startswith(HEADER)
    assert "Redis" not in text  # pushed out by forty newer lines
    assert text.count("\n- ") == 40


def test_two_projects_with_one_name_keep_their_own_notes(tmp_path: Path) -> None:
    a, b = tmp_path / "x" / "app", tmp_path / "y" / "app"
    assert project_folder(str(a)) != project_folder(str(b))
    assert project_folder(str(a)).parent == tmp_path / "vc" / "projects"


class _Talker:
    def __init__(self, *replies: str) -> None:
        self.replies = list(replies)
        self.prompts: list[str] = []

    async def __call__(self, _key: str, content: str, _project: str | None = None) -> str:
        self.prompts.append(content)
        return self.replies.pop(0)


def _commentator(
    root: Path, talker: _Talker, monkeypatch: pytest.MonkeyPatch, *, on: bool = True
) -> Commentator:
    cfg = CommentatorConfig()
    cfg.talk.enabled = on
    commentator = Commentator(EventBus(), cfg, "ru", llm=object())  # type: ignore[arg-type]
    commentator._contexts["s"] = _SessionContext(cwd=str(root))
    monkeypatch.setattr(commentator, "_talker_reply", talker)
    return commentator


async def test_a_new_session_starts_from_the_notes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "shop"
    root.mkdir()
    first = _commentator(
        root,
        _Talker("Понял.\nREMEMBER: в проде нет Redis, его не предлагать\nACTION: none"),
        monkeypatch,
    )
    reply = await first.talk("кстати, у нас в проде нет Redis", "s")
    # What later sessions will hold to is shown when it is kept.
    assert reply.endswith("Запомнил на будущее: «в проде нет Redis, его не предлагать».")

    talker = _Talker("Хорошо. ACTION: none")
    later = _commentator(root, talker, monkeypatch)  # another session, or VC restarted
    await later.talk("как ускорить выгрузку курсов?", "s")
    assert HEADER in talker.prompts[0] and "в проде нет Redis" in talker.prompts[0]
    logged = (project_folder(str(root)) / "talk.jsonl").read_text(encoding="utf-8")
    assert [json.loads(line)["user"] for line in logged.splitlines()] == [
        "кстати, у нас в проде нет Redis",
        "как ускорить выгрузку курсов?",
    ]


async def test_what_went_to_the_agent_and_what_was_declined_are_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "shop"
    root.mkdir()
    talker = _Talker(
        "Сказать ему? ACTION: offer p1",
        "Передаю. ACTION: send p1",
        "Понял. ACTION: decline p2 тестовый ключ",
    )
    commentator = _commentator(root, talker, monkeypatch)
    ctx = commentator._contexts["s"]
    ctx.case.notes.append(Note(id="a", text="Ошибка записи глотается.", send="Не глотай ошибку."))
    ctx.case.notes.append(Note(id="b", text="Ключ в config.py.", send="Вынеси ключ в env."))
    await commentator.talk("что с ошибками?", "s")
    await commentator.talk("да, давай", "s")
    await commentator.talk("ключ тестовый, не надо", "s")
    text = ProjectNotes(str(root)).read() or ""
    assert "sent to the agent: Не глотай ошибку." in text
    assert "declined: Ключ в config.py. (because: тестовый ключ)" in text


async def test_off_keeps_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "shop"
    root.mkdir()
    talker = _Talker("Понял.\nREMEMBER: что-то\nACTION: none")
    await _commentator(root, talker, monkeypatch, on=False).talk("запомни что-то", "s")
    assert not project_folder(str(root)).exists()
    assert HEADER not in talker.prompts[0]
