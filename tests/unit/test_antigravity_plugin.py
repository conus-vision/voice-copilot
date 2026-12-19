"""The Antigravity plugin: its hooks read as Claude Code's, answered in Antigravity's format.

The payloads are what agy 1.5.21 sent on Windows, trimmed. What matters most here is what
is NOT printed: Antigravity lets a call through on an empty answer, and up to agy 1.5.24
failed a tool call whose hook failed, so the plugin may only ever refuse, and may never break.
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from voice_copilot.adapters.hooks import HookAdapter
from voice_copilot.companion import antigravity, hook_forward, integrations
from voice_copilot.companion import setup as setup_flow
from voice_copilot.companion.runtime import NO_HOOKS_ENV, RUNTIME_DIR_ENV
from voice_copilot.companion.transcript import TranscriptTail
from voice_copilot.core.bus import EventBus
from voice_copilot.core.events import Event, EventKind
from voice_copilot.proxy.session import SessionRegistry

_ROOT = Path(__file__).resolve().parents[2]
_TRANSCRIPT = "C:\\Users\\u\\.gemini\\antigravity-cli\\brain\\c1\\.system_generated\\logs\\t.jsonl"


def _native(event: str, **fields: Any) -> dict[str, Any]:
    return {
        "hookEventName": event,
        "conversationId": "c1",
        "cwd": "C:\\work",
        "workspacePaths": ["C:\\work"],
        "transcriptPath": _TRANSCRIPT,
        "modelName": "gemini-4-hydrogen-low",
        "lastUserInput": "fix the tests",
        **fields,
    }


def _tool(name: str, args: dict[str, Any], step: int = 2) -> dict[str, Any]:
    return {"toolCall": {"id": "call_1", "name": name, "args": args}, "stepIdx": step}


# ------------------------------------------------------------------ reading


def test_the_first_model_call_of_a_prompt_is_the_users_prompt() -> None:
    seen = antigravity.to_claude(_native("PreInvocation", invocationNum=0, initialNumSteps=1))
    assert seen is not None
    assert seen["hook_event_name"] == "UserPromptSubmit"
    assert seen["prompt"] == "fix the tests"
    assert seen["session_id"] == "c1"
    assert seen["transcript_path"] == _TRANSCRIPT


def test_a_later_model_call_is_not_a_new_prompt() -> None:
    # `lastUserInput` is still the prompt then, and must not be reported a second time.
    seen = antigravity.to_claude(_native("PreInvocation", invocationNum=2, initialNumSteps=5))
    assert seen is not None
    assert seen["hook_event_name"] == antigravity.MODEL_CALL
    assert "prompt" not in seen


def test_a_shell_command_is_found_where_the_rest_looks_for_it() -> None:
    args = {"CommandLine": "pytest -q", "WaitMsBeforeAsync": 5000, "toolSummary": "Run tests"}
    seen = antigravity.to_claude(_native("PreToolUse", **_tool("run_command", args)))
    assert seen is not None
    assert seen["hook_event_name"] == "PreToolUse"
    assert seen["tool_name"] == "run_command"
    assert seen["tool_input"]["command"] == "pytest -q"
    assert seen["tool_input"]["toolSummary"] == "Run tests"
    assert seen["tool_use_id"] == "call_1"
    assert seen["step_index"] == 2


def test_a_failed_tool_is_reported_as_failed() -> None:
    args = {"Path": "C:\\work\\a.txt", "Content": "x", "Overwrite": True}
    fine = antigravity.to_claude(_native("PostToolUse", error="", **_tool("write_file", args)))
    broken = antigravity.to_claude(
        _native("PostToolUse", error="permission denied", **_tool("write_file", args))
    )
    assert fine is not None and broken is not None
    assert fine["hook_event_name"] == "PostToolUse"
    assert fine["tool_input"]["file_path"] == "C:\\work\\a.txt"
    assert broken["hook_event_name"] == "PostToolUseFailure"
    assert broken["error"] == "permission denied"


@pytest.mark.parametrize(
    ("reason", "event"),
    [("NO_TOOL_CALL", "Stop"), ("ERROR", "Stop"), ("USER_CANCELED", "Interrupt")],
)
def test_the_end_of_a_turn(reason: str, event: str) -> None:
    seen = antigravity.to_claude(_native("Stop", terminationReason=reason, fullyIdle=True))
    assert seen is not None and seen["hook_event_name"] == event


def test_the_stop_after_our_own_vc_answer_is_not_a_turn() -> None:
    ended = _native("Stop", terminationReason="TERMINAL_CUSTOM_HOOK", fullyIdle=True)
    assert antigravity.to_claude(ended) is None


def test_an_event_we_dont_know_reports_nothing() -> None:
    assert antigravity.to_claude(_native("PostInvocation", invocationNum=0)) is None
    assert antigravity.to_claude(_native("SomethingNew")) is None


# ---------------------------------------------------------------- answering


def test_nothing_is_ever_printed_to_allow_a_tool() -> None:
    # A positive decision could approve what the user's own settings would have asked about.
    assert antigravity.reply("PreToolUse", None) is None
    assert antigravity.reply("PreToolUse", {}) is None
    assert antigravity.reply("PreToolUse", {"systemMessage": "Voice Copilot is connected."}) is None
    assert antigravity.reply("PostToolUse", {"systemMessage": "x"}) is None
    assert antigravity.reply("Stop", {"systemMessage": "x"}) is None


def test_an_alert_is_shown_as_an_error_line_where_antigravity_can_show_one() -> None:
    # No `terminationBehavior`: the run goes on, and the model never sees the line.
    alert = {"systemMessage": "Voice Copilot, narrator: the model didn't answer in 60 s."}
    line = {"errorMessage": {"userMessage": alert["systemMessage"]}}
    assert antigravity.reply("SessionStart", alert) == {"injectSteps": [line]}
    assert antigravity.reply("PreInvocation", alert) == {"injectSteps": [line]}
    with_message = {
        **alert,
        "hookSpecificOutput": {"hookEventName": "ModelCall", "userMessage": "skip the README"},
    }
    assert antigravity.reply("PreInvocation", with_message) == {
        "injectSteps": [line, {"userMessage": "skip the README"}]
    }
    assert "terminationBehavior" not in (antigravity.reply("PreInvocation", alert) or {})


def test_a_refusal_is_a_deny_with_its_reason() -> None:
    refusal = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": "The user stopped this tool call.",
        },
        "systemMessage": "a notice that has nowhere to go",
    }
    assert antigravity.reply("PreToolUse", refusal) == {
        "decision": "deny",
        "reason": "The user stopped this tool call.",
    }


def test_a_blocked_stop_keeps_the_agent_going() -> None:
    blocked = {"decision": "block", "reason": "Message from the user: also run the linter"}
    assert antigravity.reply("Stop", blocked) == {
        "decision": "continue",
        "reason": "Message from the user: also run the linter",
    }


def test_a_vc_word_ends_the_run_before_the_model_and_leaves_a_note_for_it() -> None:
    answer = antigravity.reply(
        "PreInvocation", {"decision": "block", "reason": "Voice Copilot is on."}
    )
    assert answer is not None
    assert answer["terminationBehavior"] == "terminate"
    note, shown = answer["injectSteps"]
    assert "handled it" in note["systemMessage"]["systemMessage"]
    assert shown == {"errorMessage": {"userMessage": "Voice Copilot is on."}}


def test_a_message_joins_the_turn_as_the_users_own() -> None:
    mid_turn = {
        "hookSpecificOutput": {"hookEventName": "ModelCall", "userMessage": "skip the README"}
    }
    with_prompt = {
        "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": "also this",
        }
    }
    assert antigravity.reply("PreInvocation", mid_turn) == {
        "injectSteps": [{"userMessage": "skip the README"}]
    }
    assert antigravity.reply("PreInvocation", with_prompt) == {
        "injectSteps": [{"userMessage": "also this"}]
    }


# ------------------------------------------------------- through the hook process


class _Stdin:
    def __init__(self, data: bytes) -> None:
        self.buffer = io.BytesIO(data)


@pytest.fixture
def _hook_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(RUNTIME_DIR_ENV, str(tmp_path))
    monkeypatch.delenv(NO_HOOKS_ENV, raising=False)


def _run(monkeypatch: pytest.MonkeyPatch, capsys: Any, payload: dict[str, Any]) -> str:
    monkeypatch.setattr(sys, "stdin", _Stdin(json.dumps(payload).encode()))
    assert hook_forward.main(["antigravity"]) == 0
    return str(capsys.readouterr().out)


@pytest.mark.usefixtures("_hook_env")
def test_vc_status_is_answered_by_the_hook_and_never_reaches_the_model(
    monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    typed = _native("PreInvocation", invocationNum=0, lastUserInput="vc status")
    out = json.loads(_run(monkeypatch, capsys, typed))
    assert out["terminationBehavior"] == "terminate"
    assert "Voice Copilot" in out["injectSteps"][1]["errorMessage"]["userMessage"]


@pytest.mark.usefixtures("_hook_env")
def test_a_vc_word_in_a_later_model_call_is_left_alone(
    monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    # It was answered at the first call; ending the run now would kill a turn in flight.
    later = _native("PreInvocation", invocationNum=1, lastUserInput="vc status")
    assert _run(monkeypatch, capsys, later) == ""


@pytest.mark.usefixtures("_hook_env")
def test_automatic_resume_after_a_script_cannot_turn_vc_back_on(
    monkeypatch: pytest.MonkeyPatch, capsys: Any, tmp_path: Path
) -> None:
    # In VS Code the user typed "vc on" during a script. After the agent answered,
    # each automatic restart had invocationNum=0 and the same lastUserInput.
    path = tmp_path / "transcript.jsonl"
    payload = _native(
        "PreInvocation", invocationNum=0, lastUserInput="vc on", transcriptPath=str(path)
    )
    user = {"source": "USER_EXPLICIT", "type": "USER_INPUT"}
    _lines(
        path,
        {**user, "step_index": 72, "content": "<USER_REQUEST>\nvc on\n</USER_REQUEST>"},
        {"step_index": 158, "source": "MODEL", "type": "GENERIC", "status": "RUNNING"},
        {"step_index": 159, "source": "MODEL", "type": "PLANNER_RESPONSE"},
    )
    monkeypatch.setattr(hook_forward, "_ensure_companion", lambda: pytest.fail("replayed vc on"))
    monkeypatch.setattr(hook_forward, "_forward", lambda *_: pytest.fail("phantom prompt"))
    hook_forward.set_switched_off(True)
    assert _run(monkeypatch, capsys, {**payload, "initialNumSteps": 160}) == ""
    # Even a conversation already stuck in the old loop must recover on the next call.
    _lines(
        path,
        {"step_index": 160, "source": "SYSTEM_SDK", "type": "SYSTEM_MESSAGE"},
        {"step_index": 161, "source": "SYSTEM_SDK", "type": "ERROR_MESSAGE"},
    )
    assert _run(monkeypatch, capsys, {**payload, "initialNumSteps": 162}) == ""
    assert hook_forward.is_switched_off("c1")

    # A genuinely new command works, even twice in a row with identical text.
    hook_forward.set_switched_off(False)
    for step in (162, 165):
        _lines(
            path,
            {
                **user,
                "step_index": step,
                "content": "<USER_REQUEST>\nvc off\n</USER_REQUEST>\n<ADDITIONAL_METADATA>...",
            },
        )
        fresh = {**payload, "lastUserInput": "vc off", "initialNumSteps": step + 1}
        assert _run(monkeypatch, capsys, payload) == ""  # late delivery of the old text
        assert json.loads(_run(monkeypatch, capsys, fresh))["terminationBehavior"] == "terminate"
        assert hook_forward.is_switched_off("c1")
        assert _run(monkeypatch, capsys, fresh) == ""  # retry before the transcript updates


@pytest.mark.usefixtures("_hook_env")
def test_missing_transcript_cannot_cause_repeated_command_side_effects(
    monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    payload = _native(
        "PreInvocation", invocationNum=0, lastUserInput="vc talk hello", transcriptPath=None
    )
    calls: list[str] = []

    def run(command: Any, *, session_id: str) -> dict[str, str]:
        calls.append(session_id)
        return {"text": "OK"}

    monkeypatch.setattr(hook_forward, "run_command", run)
    assert _run(monkeypatch, capsys, payload)
    for count in (3, 5, 7):
        assert _run(monkeypatch, capsys, {**payload, "initialNumSteps": count}) == ""
    assert _run(monkeypatch, capsys, {**payload, "conversationId": "other"})
    assert _run(monkeypatch, capsys, {**payload, "lastUserInput": "vc off"})
    assert _run(monkeypatch, capsys, {**payload, "lastUserInput": "vc on"})
    assert _run(monkeypatch, capsys, {**payload, "lastUserInput": "vc off"})
    assert calls == ["c1", "other", "c1", "c1", "c1"]


@pytest.mark.usefixtures("_hook_env")
def test_with_no_companion_every_hook_prints_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    for payload in (
        _native("PreInvocation", invocationNum=0),
        _native("PreToolUse", **_tool("run_command", {"CommandLine": "ls"})),
        _native("PostToolUse", error="", **_tool("run_command", {"CommandLine": "ls"})),
        _native("Stop", terminationReason="NO_TOOL_CALL"),
    ):
        assert _run(monkeypatch, capsys, payload) == ""


@pytest.mark.usefixtures("_hook_env")
def test_the_agent_asking_in_words_is_refused_with_the_result(
    monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    asked = _native(
        "PreToolUse", **_tool("run_command", {"CommandLine": "voice-copilot switch status"})
    )
    out = json.loads(_run(monkeypatch, capsys, asked))
    assert out["decision"] == "deny"
    assert "Voice Copilot" in out["reason"]


def test_a_companion_reply_comes_back_in_antigravitys_format(
    monkeypatch: pytest.MonkeyPatch, capsys: Any, tmp_path: Path
) -> None:
    monkeypatch.setenv(RUNTIME_DIR_ENV, str(tmp_path))
    monkeypatch.delenv(NO_HOOKS_ENV, raising=False)
    sent: dict[str, Any] = {}
    refusal = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": "Пользователь остановил вызов.",
        }
    }

    def forward(cli: str, raw: bytes, event: object, timeout: float) -> bytes:
        sent.update(cli=cli, payload=json.loads(raw), event=event, timeout=timeout)
        return json.dumps(refusal).encode()

    monkeypatch.setattr(hook_forward, "_forward", forward)
    printed = _run(
        monkeypatch, capsys, _native("PreToolUse", **_tool("run_command", {"CommandLine": "rm x"}))
    )
    assert sent["cli"] == "antigravity"
    assert sent["payload"]["hook_event_name"] == "PreToolUse"
    assert sent["payload"]["tool_input"]["command"] == "rm x"
    # The gate may hold for a long pause; every other hook has to answer inside 30 s.
    assert sent["timeout"] > 500
    assert printed.isascii()
    assert json.loads(printed) == {"decision": "deny", "reason": "Пользователь остановил вызов."}

    _run(monkeypatch, capsys, _native("PostToolUse", error="", **_tool("run_command", {})))
    assert sent["timeout"] < 30


# ------------------------------------------------------------- in the adapter


class _Tap:
    def __init__(self, bus: EventBus) -> None:
        self.events: list[Event] = []
        publish = bus.publish

        async def record(ev: Event) -> None:
            self.events.append(ev)
            await publish(ev)

        bus.publish = record  # type: ignore[method-assign]

    def of(self, kind: EventKind) -> list[dict[str, Any]]:
        return [e.payload for e in self.events if e.kind is kind]


def _lines(path: Path, *steps: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as fh:
        for step in steps:
            fh.write(json.dumps(step) + "\n")


def _through(path: Path, event: str, **fields: Any) -> dict[str, Any]:
    seen = antigravity.to_claude(_native(event, transcriptPath=str(path), **fields))
    assert seen is not None
    return seen


async def test_a_tools_output_comes_from_the_transcript_by_the_next_model_call(
    tmp_path: Path,
) -> None:
    bus = EventBus()
    tap = _Tap(bus)
    adapter = HookAdapter(bus, SessionRegistry(), hold_timeout_s=0.2)
    path = tmp_path / "transcript_full.jsonl"
    _lines(path, {"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "content": "x"})
    command = _tool("run_command", {"CommandLine": "pytest -q"}, step=2)

    await adapter.handle_hook("antigravity", _through(path, "SessionStart"))
    await adapter.handle_hook("antigravity", _through(path, "PreInvocation", invocationNum=0))
    _lines(
        path,
        {
            "step_index": 1,
            "source": "MODEL",
            "type": "PLANNER_RESPONSE",
            "content": "I'll run the tests first.",
            "tool_calls": [{"name": "run_command", "args": {"CommandLine": "pytest -q"}}],
        },
    )
    await adapter.handle_hook("antigravity", _through(path, "PreToolUse", **command))
    await adapter.handle_hook("antigravity", _through(path, "PostToolUse", error="", **command))
    # The hook itself carries no output, so nothing is said about the result yet.
    assert tap.of(EventKind.TOOL_CALL_FINISHED) == []
    _lines(
        path,
        {
            "step_index": 2,
            "source": "MODEL",
            "type": "GENERIC",
            "status": "DONE",
            "content": "Created At: 2026-12-01T14:28:28+02:00\nCompleted At: 2026-12-01T14:28:29+02:00\n3 failed, 12 passed",
        },
    )
    await adapter.handle_hook("antigravity", _through(path, "PreInvocation", invocationNum=1))

    assert [e["text"] for e in tap.of(EventKind.AGENT_TEXT)] == ["I'll run the tests first."]
    assert tap.of(EventKind.TOOL_CALL_STARTED)[0]["input"]["command"] == "pytest -q"
    (finished,) = tap.of(EventKind.TOOL_CALL_FINISHED)
    assert finished["preview"] == "3 failed, 12 passed"
    assert finished["is_error"] is False
    assert finished["tool"] == "run_command"
    assert len(tap.of(EventKind.USER_MESSAGE)) == 1  # the later model call is no new prompt


async def test_a_result_that_never_reaches_the_transcript_is_still_reported(
    tmp_path: Path,
) -> None:
    bus = EventBus()
    tap = _Tap(bus)
    adapter = HookAdapter(bus, SessionRegistry(), hold_timeout_s=0.2)
    path = tmp_path / "transcript_full.jsonl"
    path.write_text("", encoding="utf-8")
    edit = _tool("edit_file", {"Path": "a.py", "Target": "x", "Replacement": "y"}, step=4)

    await adapter.handle_hook("antigravity", _through(path, "SessionStart"))
    await adapter.handle_hook("antigravity", _through(path, "PreToolUse", **edit))
    await adapter.handle_hook("antigravity", _through(path, "PostToolUse", error="boom", **edit))
    assert tap.of(EventKind.FILE_EDITED)[0]["path"] == "a.py"
    await adapter.handle_hook(
        "antigravity", _through(path, "Stop", terminationReason="NO_TOOL_CALL")
    )

    (finished,) = tap.of(EventKind.TOOL_CALL_FINISHED)
    assert finished["is_error"] is True
    assert finished["preview"] == "boom"
    assert tap.of(EventKind.TURN_ENDED)[-1]["final"] is True


async def test_a_message_is_handed_over_at_the_next_model_call_as_the_users_own(
    tmp_path: Path,
) -> None:
    bus = EventBus()
    tap = _Tap(bus)
    registry = SessionRegistry()
    adapter = HookAdapter(bus, registry, hold_timeout_s=0.2)
    path = tmp_path / "transcript_full.jsonl"
    path.write_text("", encoding="utf-8")
    await adapter.handle_hook("antigravity", _through(path, "PreInvocation", invocationNum=0))
    registry.set_active_id("c1")
    await adapter.send_user_message("skip the README")

    answer = await adapter.handle_hook(
        "antigravity", _through(path, "PreInvocation", invocationNum=1)
    )

    assert antigravity.reply("PreInvocation", answer) == {
        "injectSteps": [{"userMessage": "skip the README"}]
    }
    delivered = [e for e in tap.of(EventKind.USER_MESSAGE) if e.get("delivery") == "delivered"]
    assert delivered and delivered[0]["text"] == "skip the README"
    # Said once: the next tool call has nothing left to be refused with.
    again = await adapter.handle_hook(
        "antigravity", _through(path, "PreToolUse", **_tool("run_command", {"CommandLine": "ls"}))
    )
    assert antigravity.reply("PreToolUse", again) is None


async def test_during_a_pause_the_message_waits_for_the_held_tool_call(tmp_path: Path) -> None:
    bus = EventBus()
    _Tap(bus)
    registry = SessionRegistry()
    adapter = HookAdapter(bus, registry, hold_timeout_s=0.05)
    path = tmp_path / "transcript_full.jsonl"
    path.write_text("", encoding="utf-8")
    await adapter.handle_hook("antigravity", _through(path, "PreInvocation", invocationNum=0))
    registry.set_active_id("c1")
    await adapter.pause()
    await adapter.send_user_message("stop, wrong branch")

    at_model_call = await adapter.handle_hook(
        "antigravity", _through(path, "PreInvocation", invocationNum=1)
    )
    assert antigravity.reply("PreInvocation", at_model_call) is None
    at_tool = await adapter.handle_hook(
        "antigravity",
        _through(path, "PreToolUse", **_tool("run_command", {"CommandLine": "git push"})),
    )
    refused = antigravity.reply("PreToolUse", at_tool)
    assert refused is not None and refused["decision"] == "deny"
    assert "stop, wrong branch" in refused["reason"]


def test_the_transcript_gives_the_agents_words_and_each_tools_result(tmp_path: Path) -> None:
    path = tmp_path / "transcript_full.jsonl"
    _lines(
        path,
        {
            "step_index": 0,
            "source": "USER_EXPLICIT",
            "type": "USER_INPUT",
            "content": "<USER_REQUEST>",
        },
        {
            "step_index": 1,
            "source": "MODEL",
            "type": "PLANNER_RESPONSE",
            "content": "",
            "tool_calls": [{}],
        },
        {
            "step_index": 2,
            "source": "MODEL",
            "type": "GENERIC",
            "status": "ERROR",
            "content": "Created At: a\nCompleted At: b\nEncountered error in step execution: denied",
        },
        {"step_index": 3, "source": "SYSTEM_SDK", "type": "USER_INPUT", "content": "injected"},
        {"step_index": 4, "source": "MODEL", "type": "PLANNER_RESPONSE", "content": "Готово."},
    )
    tail = TranscriptTail(path, from_start=True)
    assert tail.read_new() == [(EventKind.AGENT_TEXT, "Готово.")]
    assert tail.results == {2: (True, "Encountered error in step execution: denied")}


# ------------------------------------------------------------------ packaging


def _commands(hooks: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    found = []
    for event, entries in hooks.items():
        for entry in entries:
            for handler in entry.get("hooks", [entry]):
                found.append((event, handler))
    return found


def test_no_hook_of_the_plugin_can_fail_or_be_killed_while_it_holds() -> None:
    doc = json.loads((_ROOT / "plugins" / "antigravity" / "hooks.json").read_text(encoding="utf-8"))
    (hooks,) = doc.values()
    assert set(hooks) == {"SessionStart", "PreInvocation", "PreToolUse", "PostToolUse", "Stop"}
    for event, handler in _commands(hooks):
        # Up to agy 1.5.24 a hook that exits non-zero, a missing command included, failed the call.
        assert handler["command"] == "voice-copilot-hook antigravity || exit 0", event
        if event == "PreToolUse":
            # Above the longest hold (a pause, a held dangerous command) and the reply timeout.
            assert handler["timeout"] > hook_forward._REPLY_TIMEOUT_S
        else:
            assert handler["timeout"] > hook_forward._QUICK_REPLY_TIMEOUT_S
    start = hooks["SessionStart"][0]["timeout"]
    assert start > hook_forward._START_TIMEOUT_S + hook_forward._QUICK_REPLY_TIMEOUT_S


def test_setup_and_the_integrations_list_know_it() -> None:
    target = next(t for t in setup_flow.TARGETS if t.binary == "agy")
    assert target.label == "Antigravity"
    entry = integrations.get("antigravity")
    assert isinstance(entry, integrations.BundledPlugin)
    assert entry.binary == "agy"
    assert "vc words" in entry.controls


def test_setup_installs_the_bundled_folder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    ran: list[tuple[str, ...]] = []
    monkeypatch.setattr(setup_flow, "_run", lambda *argv: (ran.append(argv), (True, "ok"))[1])
    assert setup_flow.install_antigravity(tmp_path) == (True, "ok")
    assert ran == [("agy", "plugin", "install", str(tmp_path / "plugins" / "antigravity"))]


async def test_supervisor_plus_holds_a_dangerous_antigravity_command(tmp_path: Path) -> None:
    # Its seatbelt reads `command`, which Antigravity calls `CommandLine`.
    bus = EventBus()
    tap = _Tap(bus)
    adapter = HookAdapter(bus, SessionRegistry(), hold_timeout_s=0.05, gate=lambda: ("hold", 5))
    path = tmp_path / "transcript_full.jsonl"
    path.write_text("", encoding="utf-8")
    wipe = _tool("run_command", {"CommandLine": "rm -rf /", "toolSummary": "Clean up"})

    answer = await adapter.handle_hook("antigravity", _through(path, "PreToolUse", **wipe))

    refused = antigravity.reply("PreToolUse", answer)
    assert refused is not None and refused["decision"] == "deny"
    assert "Supervisor+" in refused["reason"]
    assert tap.of(EventKind.SUPERVISOR_DANGER)[0]["before_run"] is True


async def test_a_message_to_a_finished_agent_says_that_it_waits(tmp_path: Path) -> None:
    # No hook ends an Antigravity session and nothing wakes it: the message must not look sent.
    bus = EventBus()
    tap = _Tap(bus)
    registry = SessionRegistry()
    adapter = HookAdapter(bus, registry, hold_timeout_s=0.05)
    path = tmp_path / "transcript_full.jsonl"
    path.write_text("", encoding="utf-8")
    await adapter.handle_hook("antigravity", _through(path, "PreInvocation", invocationNum=0))
    await adapter.handle_hook(
        "antigravity", _through(path, "Stop", terminationReason="NO_TOOL_CALL")
    )
    registry.set_active_id("c1")

    await adapter.send_user_message("one more thing")

    (waiting,) = [e for e in tap.of(EventKind.ERROR) if e.get("where") == "deliver"]
    assert "waits for your next prompt" in waiting["message"]
    # And it does go with that prompt, as the user's own message.
    answer = await adapter.handle_hook(
        "antigravity", _through(path, "PreInvocation", invocationNum=0, lastUserInput="next")
    )
    said = antigravity.reply("PreInvocation", answer)
    assert said is not None and "one more thing" in said["injectSteps"][0]["userMessage"]


async def test_only_alerts_reach_antigravity_and_they_wait_for_a_model_call(tmp_path: Path) -> None:
    # Antigravity shows a line for the user only as an error, and only at the start or before
    # a model call: no greeting there, no answer, and an alert isn't lost at a tool call.
    bus = EventBus()
    _Tap(bus)
    adapter = HookAdapter(bus, SessionRegistry(), hold_timeout_s=0.05, greeting=lambda: "connected")
    path = tmp_path / "transcript_full.jsonl"
    path.write_text("", encoding="utf-8")
    started = await adapter.handle_hook("antigravity", _through(path, "SessionStart"))
    assert antigravity.reply("SessionStart", started) is None  # no greeting as an "error"

    adapter.notify("c1", "It is waiting for the tests.")  # an answer: not for this CLI
    adapter.notify("c1", "Voice Copilot, narrator: no model chosen.", alert=True)
    at_tool = await adapter.handle_hook(
        "antigravity", _through(path, "PreToolUse", **_tool("read_file", {"Path": "a.py"}))
    )
    assert antigravity.reply("PreToolUse", at_tool) is None
    at_model_call = await adapter.handle_hook(
        "antigravity", _through(path, "PreInvocation", invocationNum=1)
    )
    assert antigravity.reply("PreInvocation", at_model_call) == {
        "injectSteps": [
            {"errorMessage": {"userMessage": "Voice Copilot, narrator: no model chosen."}}
        ]
    }
    again = await adapter.handle_hook(
        "antigravity", _through(path, "PreInvocation", invocationNum=2)
    )
    assert antigravity.reply("PreInvocation", again) is None  # shown once


async def test_claude_code_still_gets_its_greeting_and_answers(tmp_path: Path) -> None:
    adapter = HookAdapter(EventBus(), SessionRegistry(), greeting=lambda: "connected")
    start = {"hook_event_name": "SessionStart", "session_id": "s", "source": "startup"}
    assert (await adapter.handle_hook("claude", start) or {}).get("systemMessage") == "connected"
    adapter.notify("s", "It is waiting for the tests.")
    tool = {"hook_event_name": "PostToolUse", "session_id": "s", "tool_name": "Bash"}
    assert (await adapter.handle_hook("claude", tool) or {}).get("systemMessage") == (
        "It is waiting for the tests."
    )


@pytest.mark.usefixtures("_hook_env")
def test_a_companion_that_wont_start_is_said_at_the_start_of_the_session(
    monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    def forward(cli: str, raw: bytes, event: object, timeout: float) -> bytes:
        raise OSError("the companion did not start within 20 s")

    monkeypatch.setattr(hook_forward, "_forward", forward)
    out = json.loads(_run(monkeypatch, capsys, _native("SessionStart")))
    (step,) = out["injectSteps"]
    assert "not narrating this session" in step["errorMessage"]["userMessage"]


def test_setup_says_what_to_do_when_an_open_window_holds_the_plugin(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    denied = "Error: failed to copy plugin: moving the installed plugin aside: rename ...: Access is denied."
    monkeypatch.setattr(setup_flow, "_run", lambda *argv: (False, denied))
    ok, detail = setup_flow.install_antigravity(tmp_path)
    assert not ok
    assert detail.startswith(denied)
    assert "Close every Antigravity window" in detail
