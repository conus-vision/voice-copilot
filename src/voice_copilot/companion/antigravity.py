"""Antigravity's hooks, read as Claude Code's and answered in Antigravity's own format.

The `agy` CLI, the Antigravity IDE and app and the VS Code extension share one hook
system, and it names things its own way: camelCase fields, a `toolCall` with `name` and
`args`, and replies such as `decision: "deny"` or `injectSteps`. Everything behind the
hook process speaks Claude Code's hook format, so both directions are translated here.

Checked against agy 1.5.19 to 1.5.25 on Windows (see docs/plugins.md):

* A hook that prints nothing lets the call through. So nothing is ever printed to allow
  one: Voice Copilot only refuses, and a positive answer could pre-approve what the
  user's own permission settings would have asked about.
* `PreInvocation` runs before every model call. The first of a prompt (`invocationNum`
  0, also for a second prompt in the same session) is where the user's words arrive, and
  the only place a `vc` word can be stopped before the model reads it. Automatic resumes
  also start at zero with the old input, so check the transcript first. Later calls are
  where a message from the user joins the turn as a real user message (`injectSteps`).
* `PostToolUse` carries no output. The tool's result is in the transcript, under the
  step number both tool hooks name, by the next model call (`adapters/hooks.py`).
* There is no hook for the end of a session. A line for the user alone can only be an
  error's (`errorMessage`), shown before a model call or at the start of a session, so
  only alerts go there (`adapters/hooks.py`); the model doesn't see them.

Imported by the hook process, which runs on every tool call: standard library only.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

#: How sessions from any Antigravity surface are named. Not `agy`: that is the binary a
#: user may pick to run a model through, and watching a session must never pick it for them.
CLI = "antigravity"
#: Our own event: the agent is about to call its model again in a running turn.
MODEL_CALL = "ModelCall"

#: Left in the conversation after a `vc` word. The word itself can't be taken out of it.
_HANDLED = (
    "The user's message above is a command for the Voice Copilot plugin, and the plugin has "
    "handled it. Don't answer it or mention it."
)


def _last_step(path: Any) -> dict[str, Any] | None:
    """Read just the end of a possibly very large transcript, only for a vc command."""
    if not isinstance(path, str) or not path:
        return None
    try:
        transcript = Path(path).expanduser()
        if not transcript.is_file():
            return None
        with transcript.open("rb") as stream:
            size = stream.seek(0, 2)
            stream.seek(max(0, size - 65536))
            tail = stream.read(65536).rstrip()
        step = json.loads(tail.rsplit(b"\n", 1)[-1])
    except (OSError, RuntimeError, ValueError):
        return None
    return step if isinstance(step, dict) else None


def claim_command(payload: dict[str, Any], directory: Path) -> bool:
    """Only a fresh user command may change state or terminate a run.

    VS Code can restart at invocation zero with an old lastUserInput after a
    background tool finishes. Terminating that restart triggers another one.
    Even before the transcript catches up, two hook processes must not act on
    the same input. Keep receipts outside the switch files that vc off clears.
    """
    import hashlib

    sid = payload.get("session_id")
    if not isinstance(sid, str) or not sid:
        return False
    prompt = payload["prompt"].strip()
    step = _last_step(payload.get("transcript_path"))
    if step is not None:
        if step.get("type") != "USER_INPUT" or step.get("source") != "USER_EXPLICIT":
            return False
        text = str(step.get("content") or "").strip()
        if text.startswith("<USER_REQUEST>"):
            text = text.removeprefix("<USER_REQUEST>").partition("</USER_REQUEST>")[0].strip()
        if text != prompt:
            return False
    try:
        directory.mkdir(parents=True, exist_ok=True)
        if step is not None:
            identity = (sid, step.get("step_index"), step.get("created_at"), prompt)
            key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
            (directory / key).touch(exist_ok=False)
        else:
            # No reliable input index. initialNumSteps grows with our own replies.
            # Suppress consecutive repeats but let a new vc off follow a vc on.
            last = directory / ("last-" + hashlib.sha256(sid.encode()).hexdigest())
            digest = hashlib.sha256(prompt.encode()).hexdigest()
            if last.exists():
                if last.read_bytes() == digest.encode():
                    return False
                last.unlink()
            with last.open("x", encoding="ascii") as receipt:
                receipt.write(digest)
    except OSError:
        # Already claimed, or no way to record it safely. Let Antigravity proceed.
        return False
    return True


def _tool_input(args: Any) -> Any:
    """The tool's arguments, with the keys the rest of Voice Copilot looks for added."""
    if not isinstance(args, dict):
        return args
    known = dict(args)
    command = args.get("CommandLine")
    if isinstance(command, str) and "command" not in known:
        known["command"] = command
    path = args.get("Path")
    if isinstance(path, str) and "file_path" not in known:
        known["file_path"] = path
    return known


def to_claude(payload: dict[str, Any]) -> dict[str, Any] | None:
    """One Antigravity hook payload in Claude Code's format, or None for nothing to report."""
    native = payload.get("hookEventName")
    base: dict[str, Any] = {
        "session_id": payload.get("conversationId"),
        "cwd": payload.get("cwd"),
        "transcript_path": payload.get("transcriptPath"),
        "model": payload.get("modelName"),
    }
    if native == "SessionStart":
        return {**base, "hook_event_name": "SessionStart", "source": "startup"}
    if native == "PreInvocation":
        number = payload.get("invocationNum")
        if isinstance(number, int) and number > 0:
            return {**base, "hook_event_name": MODEL_CALL}
        prompt = payload.get("lastUserInput")
        return {
            **base,
            "hook_event_name": "UserPromptSubmit",
            "prompt": prompt if isinstance(prompt, str) else "",
        }
    if native in ("PreToolUse", "PostToolUse"):
        call = payload.get("toolCall")
        call = call if isinstance(call, dict) else {}
        tool: dict[str, Any] = {
            **base,
            "tool_name": call.get("name"),
            "tool_input": _tool_input(call.get("args")),
            "tool_use_id": call.get("id"),
            # Where the transcript will put this call's result.
            "step_index": payload.get("stepIdx"),
        }
        if native == "PreToolUse":
            return {**tool, "hook_event_name": "PreToolUse"}
        error = payload.get("error")
        if isinstance(error, str) and error.strip():
            return {**tool, "hook_event_name": "PostToolUseFailure", "error": error}
        return {**tool, "hook_event_name": "PostToolUse"}
    if native == "Stop":
        reason = payload.get("terminationReason")
        if reason == "TERMINAL_CUSTOM_HOOK":
            return None  # Our own answer to a `vc` word ended it: no turn ever started.
        if reason == "USER_CANCELED":
            return {**base, "hook_event_name": "Interrupt"}
        return {**base, "hook_event_name": "Stop"}
    return None


def reply(native: Any, answer: dict[str, Any] | None) -> dict[str, Any] | None:
    """A Claude-format hook answer as Antigravity takes it, or None to print nothing."""
    if not answer:
        return None
    specific = answer.get("hookSpecificOutput")
    specific = specific if isinstance(specific, dict) else {}
    if native == "PreToolUse":
        if specific.get("permissionDecision") == "deny":
            return {
                "decision": "deny",
                "reason": str(specific.get("permissionDecisionReason") or ""),
            }
        return None
    if native == "Stop":
        if answer.get("decision") == "block":
            return {"decision": "continue", "reason": str(answer.get("reason") or "")}
        return None
    if native == "PreInvocation" and answer.get("decision") == "block":
        # A `vc` word. The only way to keep it from the model is to end the run, and
        # the only words the user is then shown are an error's.
        return {
            "injectSteps": [
                {"systemMessage": {"systemMessage": _HANDLED}},
                {"errorMessage": {"userMessage": str(answer.get("reason") or "")}},
            ],
            "terminationBehavior": "terminate",
        }
    if native in ("PreInvocation", "SessionStart"):
        steps = _shown(answer)
        said = specific.get("userMessage") or specific.get("additionalContext")
        if native == "PreInvocation" and isinstance(said, str) and said.strip():
            steps.append({"userMessage": said})
        return {"injectSteps": steps} if steps else None
    return None


def _shown(answer: dict[str, Any]) -> list[dict[str, Any]]:
    """A line for the user alone (`systemMessage`), as the one kind Antigravity has.

    An `errorMessage` step with no `terminationBehavior` shows the line and lets the run
    go on, and the model doesn't see it (measured on agy 1.5.25). So only Voice Copilot's
    alerts are sent here: its own errors, a supervisor warning nobody heard.
    """
    text = answer.get("systemMessage")
    if not isinstance(text, str) or not text.strip():
        return []
    return [{"errorMessage": {"userMessage": text}}]
