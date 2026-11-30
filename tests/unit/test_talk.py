# ruff: noqa: RUF001 - Russian lines, not lookalike Latin letters.
"""Partner mode's conversation: what reaches the agent, and only with the user's yes."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from voice_copilot.commentator.casefile import CaseFile, Note
from voice_copilot.commentator.pipeline import Commentator
from voice_copilot.commentator.talk import (
    Action,
    Conversation,
    build_user,
    parse_reply,
    sounds_like_yes,
)
from voice_copilot.companion.commands import Command, parse
from voice_copilot.core.bus import EventBus
from voice_copilot.core.config import CommentatorConfig
from voice_copilot.core.events import Event, EventKind

# ---------------------------------------------------------------- the reply


@pytest.mark.parametrize(
    ("reply", "speech", "action"),
    [
        ("Три теста прошли.\nACTION: none", "Три теста прошли.", Action("none")),
        ("Ключ в коде. ACTION: offer p1", "Ключ в коде.", Action("offer", "p1")),
        (
            "Скажу ему.\nACTION: offer new Вынеси ключ в .env.",
            "Скажу ему.",
            Action("offer", "new", "Вынеси ключ в .env."),
        ),
        (
            "Понял.\n**ACTION:** decline P1 тестовый ключ",
            "Понял.",
            Action("decline", "p1", "тестовый ключ"),
        ),
        ("Передаю. ACTION: send p1\nACTION: send p1", "Передаю.", Action("send", "p1")),
        ("Без строки действия.", "Без строки действия.", Action("none")),
    ],
)
def test_the_action_comes_out_of_the_words_wherever_it_was_written(
    reply: str, speech: str, action: Action
) -> None:
    assert parse_reply(reply) == (speech, action)


@pytest.mark.parametrize(
    ("reply", "kept"),
    [
        (
            "Понял.\nREMEMBER: в проде нет Redis, не предлагать\nACTION: none",
            "в проде нет Redis, не предлагать",
        ),
        ("Ок.\nREMEMBER: none\nACTION: none", None),
        ("Добре.\nREMEMBER: ні, нічого нового.\nACTION: none", None),
        ("Ок.\nREMEMBER: —\nACTION: none", None),
        ("Ок. ACTION: none", None),
    ],
)
def test_a_remember_line_with_nothing_in_it_keeps_nothing(reply: str, kept: str | None) -> None:
    speech, action = parse_reply(reply)
    assert action.remember == kept
    assert "REMEMBER" not in speech


# ---------------------------------------------------------------- the rules


def _conv(*notes: Note) -> Conversation:
    conv = Conversation()
    conv.sync(list(notes))
    return conv


def _note(send: str | None = "Вынеси ключ в переменную окружения.") -> Note:
    return Note(id="n1", text="Ключ в config.py — так задумано?", send=send)


def test_a_yes_sends_only_what_vc_asked_about_in_an_earlier_reply() -> None:
    note = _note()
    conv = _conv(note)
    conv.turn = 1
    asked = conv.apply(Action("offer", "p1"))
    assert asked.offered is not None and asked.send is None
    conv.turn = 2
    outcome = conv.apply(Action("send", "p1"))
    assert outcome.send is note and note.status == "sent"


def test_sending_what_the_user_was_never_asked_about_asks_instead() -> None:
    note = _note()
    conv = _conv(note)
    conv.turn = 1
    outcome = conv.apply(Action("send", "p1"))
    assert outcome.send is None and outcome.asked_instead is not None
    assert note.status == "open"
    conv.turn = 2
    assert conv.apply(Action("send", "p1")).send is note


def test_a_yes_answers_the_last_question_not_an_older_one() -> None:
    note = _note()
    conv = _conv(note)
    conv.begin_turn()
    conv.apply(Action("offer", "p1"))
    conv.begin_turn()  # the user talked about something else
    conv.apply(Action("none"))
    conv.begin_turn()
    assert conv.proposals[0].status == "open"  # no longer shown as waiting for an answer
    outcome = conv.apply(Action("send", "p1"))
    assert outcome.send is None and outcome.asked_instead is not None
    assert note.status == "open"


def test_a_send_needs_the_users_words_to_read_as_a_yes() -> None:
    note = _note()
    conv = _conv(note)
    conv.begin_turn()
    conv.apply(Action("offer", "p1"))
    conv.begin_turn()
    # A model took a change of subject for consent: the words say otherwise.
    outcome = conv.apply(Action("send", "p1"), "Подожди, а зачем он вообще читал config.py?")
    assert outcome.send is None and outcome.asked_instead is not None and outcome.unclear
    conv.begin_turn()
    assert conv.apply(Action("send", "p1"), "Да, давай.").send is note


@pytest.mark.parametrize(
    ("said", "yes"),
    [
        ("Да, давай.", True),
        ("Отправляй.", True),
        ("Конечно, скажи ему", True),
        ("Yes, send it", True),
        ("Нет, не надо, потом сам поправлю.", False),
        ("Да, но потом", False),
        ("давай позже", False),
        ("Так зачем он это сделал", False),
        ("А это точно нужно?", False),
        ("", False),
        # Whatever VC speaks: the user talks in their own language.
        ("Так.", True),
        ("Так, надсилай", True),
        ("Так зачем он это сделал", False),
        ("Ні, не треба", False),
        ("Sure, go ahead", True),
    ],
)
def test_what_counts_as_a_yes(said: str, yes: bool) -> None:
    assert sounds_like_yes(said) is yes


def test_asking_and_sending_in_the_same_reply_sends_nothing() -> None:
    conv = _conv(_note())
    conv.turn = 3
    conv.apply(Action("offer", "p1"))
    assert conv.apply(Action("send", "p1")).send is None


def test_one_question_at_a_time() -> None:
    a, b = _note(), Note(id="n2", text="Ошибка записи глотается.", send="Не глотай ошибку.")
    conv = _conv(a, b)
    conv.turn = 1
    conv.apply(Action("offer", "p1"))
    conv.apply(Action("offer", "p2"))
    conv.turn = 2
    assert conv.apply(Action("send", "p1")).send is None  # asked again instead
    assert conv.proposals[0].status == "offered" and conv.proposals[1].status == "open"


def test_a_decline_keeps_the_users_reason() -> None:
    note = _note()
    conv = _conv(note)
    outcome = conv.apply(Action("decline", "p1", "тестовый ключ"))
    assert outcome.declined is note and note.status == "dismissed"
    assert conv.proposals[0].reason == "тестовый ключ"
    assert "declined it: тестовый ключ" in _prompt(conv)


def test_vc_can_raise_its_own_proposal_and_it_still_waits_for_a_yes() -> None:
    conv = _conv()
    conv.turn = 1
    outcome = conv.apply(Action("offer", "new", "Добавь тест на пустой список."))
    assert outcome.created is not None and outcome.created.send == "Добавь тест на пустой список."
    assert outcome.offered is not None and outcome.offered.label == "p1"
    conv.turn = 2
    assert conv.apply(Action("send", "p1")).send is outcome.created


def test_proposals_of_an_earlier_task_go_stale_and_cannot_be_sent() -> None:
    note = _note()
    conv = _conv(note)
    conv.turn = 1
    conv.apply(Action("offer", "p1"))
    conv.sync([])  # a new task: a fresh case file
    conv.turn = 2
    assert conv.apply(Action("send", "p1")).send is None
    assert "p1" not in _prompt(conv)


def test_a_note_without_an_instruction_is_never_offered() -> None:
    conv = _conv(_note(send=None))
    assert conv.apply(Action("offer", "p1")).offered is None


def test_only_the_last_exchanges_are_kept_word_for_word() -> None:
    conv = Conversation()
    for i in range(5):
        conv.record(f"вопрос {i}", f"ответ {i}")
    prompt = _prompt(conv)
    assert "2 earlier exchanges not shown" in prompt
    assert "вопрос 1" not in prompt and "вопрос 4" in prompt


def _prompt(conv: Conversation) -> str:
    return build_user(
        conversation=conv,
        said="да",
        task="задача",
        progress=None,
        case_file=None,
        summary=None,
        history=[],
        language="Russian",
    )


# ---------------------------------------------------------------- through the commentator


class _Talker:
    """Stands in for the talker's model: one scripted reply a turn."""

    def __init__(self, *replies: str) -> None:
        self.replies = list(replies)
        self.prompts: list[str] = []

    async def __call__(self, _key: str, user_content: str, _project: str | None = None) -> str:
        self.prompts.append(user_content)
        return self.replies.pop(0)


def _commentator(monkeypatch: pytest.MonkeyPatch, talker: _Talker) -> tuple[Commentator, EventBus]:
    bus = EventBus()
    commentator = Commentator(bus, CommentatorConfig(), "ru", llm=object())  # type: ignore[arg-type]
    monkeypatch.setattr(commentator, "_talker_reply", talker)
    return commentator, bus


def _drain(q: asyncio.Queue[Event], kind: EventKind) -> list[dict[str, Any]]:
    seen = []
    while not q.empty():
        event = q.get_nowait()
        if event.kind is kind:
            seen.append(event.payload)
    return seen


async def test_the_agent_hears_an_instruction_after_the_users_yes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    talker = _Talker(
        "Ключ прямо в config.py. Сказать ему вынести? ACTION: offer p1",
        "Передаю.\nACTION: send p1",
    )
    commentator, bus = _commentator(monkeypatch, talker)
    note = _note()
    _ctx_of(commentator).case.notes.append(note)
    async with bus.subscribe() as q:
        first = await commentator.talk("что с ключом?", "s")
        assert "Сказать агенту: «Вынеси ключ в переменную окружения»?" in first
        assert _drain(q, EventKind.USER_MESSAGE) == []
        # The talker's process may start over between turns: the proposal is in the code's record.
        commentator._end_talker("s")
        second = await commentator.talk("да", "s")
        sent = _drain(q, EventKind.USER_MESSAGE)
    assert [m["text"] for m in sent] == ["Вынеси ключ в переменную окружения."]
    assert "Отправил агенту" in second and note.status == "sent"
    assert "что с ключом?" in talker.prompts[1]  # the last exchanges travel with each turn


async def test_turns_of_one_session_wait_for_each_other(monkeypatch: pytest.MonkeyPatch) -> None:
    order: list[str] = []

    async def talker(_key: str, user_content: str, _project: str | None = None) -> str:
        said = user_content.rsplit("THE USER SAYS NOW: ", 1)[1].split("\n", 1)[0]
        order.append(f"start {said}")
        await asyncio.sleep(0.01)
        order.append(f"end {said}")
        return "Хорошо. ACTION: none"

    commentator, _ = _commentator(monkeypatch, _Talker())
    monkeypatch.setattr(commentator, "_talker_reply", talker)
    await asyncio.gather(commentator.talk("раз", "s"), commentator.talk("два", "s"))
    assert order in (
        ["start раз", "end раз", "start два", "end два"],
        ["start два", "end два", "start раз", "end раз"],
    )


async def test_a_no_heard_as_a_yes_is_asked_again_and_said_so(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    talker = _Talker("Сказать ему? ACTION: offer p1", "Передаю. ACTION: send p1")
    commentator, bus = _commentator(monkeypatch, talker)
    _ctx_of(commentator).case.notes.append(_note())
    await commentator.talk("что с ключом?", "s")
    async with bus.subscribe() as q:
        reply = await commentator.talk("подожди, потом", "s")
        assert _drain(q, EventKind.USER_MESSAGE) == []
    assert reply.startswith("Я не понял это как «да»")


async def test_what_vc_put_away_is_shown(monkeypatch: pytest.MonkeyPatch) -> None:
    commentator, _ = _commentator(monkeypatch, _Talker("Понял. ACTION: decline p1 тестовый ключ"))
    _ctx_of(commentator).case.notes.append(_note())
    reply = await commentator.talk("это тестовый ключ", "s")
    assert reply.endswith("Убрал: «Ключ в config.py — так задумано?».")


async def test_a_send_nobody_agreed_to_becomes_a_question(monkeypatch: pytest.MonkeyPatch) -> None:
    commentator, bus = _commentator(monkeypatch, _Talker("Отправляю ему. ACTION: send p1"))
    _ctx_of(commentator).case.notes.append(_note())
    async with bus.subscribe() as q:
        reply = await commentator.talk("что там?", "s")
        assert _drain(q, EventKind.USER_MESSAGE) == []
    assert reply == "Сказать агенту: «Вынеси ключ в переменную окружения»?"


async def test_a_send_of_a_stale_proposal_says_nothing_went(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    talker = _Talker("Спросить его? ACTION: offer p1", "Передаю. ACTION: send p1")
    commentator, bus = _commentator(monkeypatch, talker)
    ctx = _ctx_of(commentator)
    ctx.case.notes.append(_note())
    await commentator.talk("что с ключом?", "s")
    ctx.case = CaseFile()  # a new task
    async with bus.subscribe() as q:
        reply = await commentator.talk("да", "s")
        assert _drain(q, EventKind.USER_MESSAGE) == []
    assert reply.startswith("Агенту ничего не ушло")


async def test_a_proposal_vc_raises_is_shown_in_the_panel(monkeypatch: pytest.MonkeyPatch) -> None:
    talker = _Talker("Могу попросить его. ACTION: offer new Добавь тест на пустой список.")
    commentator, bus = _commentator(monkeypatch, talker)
    async with bus.subscribe() as q:
        await commentator.talk("скажи ему про пустой список", "s")
        notes = _drain(q, EventKind.SUPERVISOR_NOTE)
    assert [n["send"] for n in notes] == ["Добавь тест на пустой список."]
    assert _ctx_of(commentator).case.notes[0].send == "Добавь тест на пустой список."


def _ctx() -> Any:
    from voice_copilot.commentator.pipeline import _SessionContext

    return _SessionContext()


def _ctx_of(commentator: Commentator) -> Any:
    return commentator._contexts.setdefault("s", _ctx())


# ---------------------------------------------------------------- the command


@pytest.mark.parametrize(
    ("text", "command"),
    [
        ("vc talk что он делает?", Command("talk", ("что он делает?",))),
        ("vc напарник да, давай", Command("talk", ("да, давай",))),
        ("vc talk", None),
        ("vc talk off", Command("talk", ("switch", "off"))),
        ("vc talk model", None),
        ("vc напарник модель", None),
    ],
)
def test_vc_talk_takes_words_and_keeps_its_settings_words(
    text: str, command: Command | None
) -> None:
    assert parse(text) == command
