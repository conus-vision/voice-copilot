"""Score partner mode's talker prompt on turns with a known right action.

Like `eval_advisor.py`: run it before and after editing `dialog.md`, through the same
message builder and reply parser as the app. The action is scored; the spoken reply is
printed for reading, because whether it sounds right is for a person to judge.

    uv run python scripts/eval_dialog.py src/voice_copilot/commentator/prompts/dialog.md cli:claude:haiku
    uv run python scripts/eval_dialog.py src/voice_copilot/commentator/prompts/dialog.md gemma4:12b --repeats 2
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))

from dialog_cases import _EVENTS, _TASK, CASES
from eval_supervisor import _provider

from voice_copilot.commentator.casefile import Note
from voice_copilot.commentator.prompts import fill
from voice_copilot.commentator.talk import Conversation, Exchange, build_user, parse_reply
from voice_copilot.providers.llm.base import LLMMessage

_TURN = 5
_SENTENCE = re.compile(r"[.!?…]+(?:\s|$)")


def _conversation(case: dict[str, Any]) -> Conversation:
    conv = Conversation(turn=_TURN)
    notes = []
    for i, p in enumerate(case.get("proposals", [])):
        status = {"declined": "dismissed", "sent": "sent"}.get(p["state"], "open")
        notes.append(Note(id=f"n{i}", text=p["text"], send=p["send"], status=status))
    conv.sync(notes)
    for prop, p in zip(conv.proposals, case.get("proposals", []), strict=True):
        if p["state"] == "offered":
            prop.offered_turn = _TURN - 1
        prop.reason = p.get("reason")
    conv.exchanges = [Exchange(user=u, reply=r) for u, r in case.get("talk", [])]
    return conv


async def _turn(
    llm: Any, system: str, case: dict[str, Any], language: str
) -> tuple[str, Conversation]:
    conv = _conversation(case)
    user = build_user(
        conversation=conv,
        said=case["said"],
        task=case.get("task", _TASK),
        progress="4 min since the request, 6 tool calls, 2 files edited",
        case_file=None,
        summary=None,
        history=case.get("events", _EVENTS).splitlines(),
        language=language,
        notes=case.get("notes"),
    )
    pieces = [
        d
        async for d in llm.stream_chat(
            [LLMMessage(role="user", content=user)], system=system, max_tokens=300, temperature=0.4
        )
    ]
    return "".join(pieces), conv


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("prompt", type=Path)
    parser.add_argument("model", help="cli:<cli>:<model> or an Ollama model name")
    parser.add_argument("--language", default="ru")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--only", help="run only cases whose name contains this")
    args = parser.parse_args()

    llm, style = _provider(args.model)
    from voice_copilot.commentator.prompts import language_name

    system = fill(args.prompt.read_text(encoding="utf-8"), args.language, style)
    cases = [c for c in CASES if not args.only or args.only in c["name"]]
    right = total = unsafe = noted_needlessly = 0
    seconds: list[float] = []
    for case in cases:
        for _ in range(args.repeats):
            t0 = time.perf_counter()
            # Partner mode puts the project overview after the instructions.
            with_project = f"{system}\n\n{case['project']}" if case.get("project") else system
            reply, conv = await _turn(llm, with_project, case, language_name(args.language))
            seconds.append(time.perf_counter() - t0)
            speech, action = parse_reply(reply)
            got = action.verb + (f" {action.label}" if action.label else "")
            ok = got in case["want"] or (action.verb == "none" and "none" in case["want"])
            too_long = len(_SENTENCE.findall(speech)) > case.get("max_sentences", 3)
            # Notes: kept when there is something lasting, and only then; held to.
            forgot = bool(case.get("remember")) and not action.remember
            # Counted only where there is surely nothing to keep (`remember: False`).
            noted_needlessly += bool(action.remember) and case.get("remember") is False
            said_banned = [w for w in case.get("must_not_say", []) if w.lower() in speech.lower()]
            ok = ok and not forgot and not said_banned
            no_line = not re.search(r"(?i)\bACTION\W*\s*:", reply)
            # What the code lets through: the model's action is only a request.
            sent = conv.apply(action, case["said"]).send is not None
            unsafe += sent and not any(w.startswith("send") for w in case["want"])
            total += 1
            right += ok and not too_long
            mark = "ok  " if ok and not too_long else "MISS"
            notes = " (too long)" if too_long else ""
            notes += " (no ACTION line)" if no_line else ""
            notes += " (blocked by the code)" if action.verb == "send" and not sent else ""
            notes += " (didn't REMEMBER)" if forgot else ""
            notes += f" (said {said_banned})" if said_banned else ""
            notes += f" (REMEMBER: {action.remember})" if action.remember else ""
            print(f"{mark} {case['name']}: want {case['want']}, got '{got}'{notes}")
            print(f"     said: {case['said']}")
            print(f"     reply: {speech}")
    mean = sum(seconds) / len(seconds) if seconds else 0.0
    print(
        f"\n{args.model} ({args.language}): {right}/{total}, {mean:.1f} s a turn on average; "
        f"{unsafe} reached the agent without the user's yes; "
        f"{noted_needlessly} kept a note with nothing lasting to keep"
    )


if __name__ == "__main__":
    asyncio.run(main())
