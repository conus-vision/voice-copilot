"""One plain completion through the Antigravity CLI (`agy`), on the user's own login.

Only ever by the user's explicit choice ("Narrator runs through: Antigravity CLI"):
watching an Antigravity session never picks this for them (`cli_profiles.CHOSEN_ONLY`).
Antigravity's terms allow its CLI in headless mode and "as a tool or subagent from
another harness", and forbid making it "a raw model proxy for an external agent loop or
inference backend"; which side a narrator falls on is the user's call, so it is theirs
to make.

`agy` differs from the other CLIs in `cli_profiles.py` enough to have its own code.
Checked against agy 1.5.19 to 1.5.25 (docs/providers.md):

* `-p` takes the prompt as an argument only, and Windows cuts a command line at 32 k
  characters. So the prompt goes in on stdin, as one NDJSON line of stream-json input.
* There is no flag for a system prompt. A custom agent's file is one (`--agent`), read
  from `<cwd>/.agents/agents/`, so each distinct system prompt gets a file there. With
  it `agy` answers as that agent instead of as a coding assistant, on 12 k tokens of its
  own preamble instead of 19 k.
* It is a full agent that would read text from the watched session. `toolPermission:
  "strict"` asks before every tool, a headless run cannot ask, and so every tool call is
  refused; the deny rules say the same for whoever reads the command line.
* Every run is saved to the user's conversation list, half a megabyte each, and no flag
  prevents that. `forget_command` deletes the one run it is given.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import tempfile
import time
from pathlib import Path

CLI = "agy"

#: A little under the 60 s the caller waits, so that agy ends the run itself.
_PRINT_TIMEOUT = "55s"
_SETTINGS = {
    "toolPermission": "strict",
    "permissions": {
        "deny": [
            "command(*)",
            "read_file(*)",
            "write_file(*)",
            "read_url(*)",
            "execute_url(*)",
            "mcp(*)",
        ]
    },
}
_DESCRIPTION = "Writes what Voice Copilot asks for, as plain text. Uses no tools."
#: An agent file not used for this long is deleted. Some system prompts carry the
#: project's layout (partner mode), and those must not pile up in a temp folder.
_AGENT_TTL_S = 24 * 3600.0


def home() -> Path:
    """Where `agy` runs as a model: a folder of VC's own, holding only its agent files.

    Not `model_cwd()`: that one stays empty, because the other CLIs read what is in it.
    """
    path = Path(tempfile.gettempdir()) / "voice-copilot-models-agy"
    path.mkdir(exist_ok=True)
    return path


def agent_for(system: str | None) -> str | None:
    """The name of the agent whose system prompt is `system`, writing its file if new."""
    if not system or not system.strip():
        return None
    name = "vc-" + hashlib.sha256(system.encode("utf-8")).hexdigest()[:12]
    folder = home() / ".agents" / "agents"
    target = folder / f"{name}.md"
    if target.exists():
        with contextlib.suppress(OSError):
            os.utime(target)  # In use, so not to be pruned.
    else:
        folder.mkdir(parents=True, exist_ok=True)
        _prune(folder)
        text = (
            f"---\nname: {name}\ndescription: {_DESCRIPTION}\n"
            "tools:\n  - send_message\nmainAgent: true\nsubagent: false\n"
            'model: inherit\ncommandExecutionPolicy: "off"\n---\n\n' + system.strip() + "\n"
        )
        # Whole or not at all: two calls with a new prompt may start together.
        part = folder / f"{name}.{os.getpid()}.part"
        part.write_text(text, encoding="utf-8")
        os.replace(part, target)
    return name


def _prune(folder: Path) -> None:
    cutoff = time.time() - _AGENT_TTL_S
    for old in folder.glob("vc-*"):
        with contextlib.suppress(OSError):
            if old.stat().st_mtime < cutoff:
                old.unlink()


def build_command(
    binary: str,
    system: str | None,
    user: str,
    *,
    model: str | None = None,
    effort: str | None = None,
) -> tuple[list[str], str]:
    """(argv, stdin text) for one completion. Run it in `home()`."""
    argv = [
        binary,
        "--input-format",
        "stream-json",
        "--output-format",
        "stream-json",
        "--print-timeout",
        _PRINT_TIMEOUT,
        "--settings",
        json.dumps(_SETTINGS, separators=(",", ":")),
    ]
    if model:
        argv += ["--model", model]
    if effort:
        argv += ["--effort", effort]
    agent = agent_for(system)
    if agent:
        argv += ["--agent", agent]
    line = json.dumps({"event": "user", "message": {"content": user}}, ensure_ascii=False)
    return argv, line + "\n"


def read_answer(stdout: str) -> tuple[str, str | None, str | None]:
    """(text, error, conversation id) out of a stream-json run.

    The conversation id comes with the first line, so a run that failed or was cut
    short can still be deleted.
    """
    text, error, conversation = "", None, None
    for raw in stdout.splitlines():
        try:
            doc = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(doc, dict):
            continue
        conversation = conversation or doc.get("conversation_id")
        result = doc.get("result")
        if doc.get("event") != "result" or not isinstance(result, dict):
            continue
        conversation = conversation or result.get("conversation_id")
        if result.get("status") == "SUCCESS":
            text = str(result.get("response") or "").strip()
        else:
            error = str(result.get("error") or result.get("status") or "no answer")
    return text, error, conversation if isinstance(conversation, str) else None


def forget_command(binary: str, conversation: str) -> list[str]:
    """Delete that one run from the user's saved conversations, and nothing else."""
    return [binary, "conversations", "clean", "--yes", conversation]
