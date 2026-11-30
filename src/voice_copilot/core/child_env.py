"""The environment child processes get.

voice-copilot reads a `.env` for its own keys and settings (see
.env.example), searching upward from where it runs. Under `vc` that is the
project the agent works on, and the project's `.env` was never meant for the
agent: an ANTHROPIC_API_KEY there moved Claude Code off the user's
subscription onto API billing, and every command the agent ran saw the app's
DATABASE_URL. So `.env` values stay in this process, and children get the
user's own environment.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Mapping
from pathlib import Path

from dotenv import dotenv_values, find_dotenv

#: What `.env` added to os.environ, so children can be given everything else.
_from_dotenv: dict[str, str] = {}


def load_dotenv_for_self() -> None:
    """Load `.env` into this process; shell exports win over the file."""
    path = find_dotenv(usecwd=True)
    if not path:
        return
    for key, value in dotenv_values(path).items():
        if value is None or key in os.environ:
            continue
        os.environ[key] = value
        _from_dotenv[key] = value


def child_env(overrides: Mapping[str, str] | None = None) -> dict[str, str]:
    """os.environ without what `.env` put there, plus `overrides`."""
    env = {key: value for key, value in os.environ.items() if _from_dotenv.get(key) != value}
    if overrides:
        env.update(overrides)
    return env


def model_cwd() -> str:
    """The folder VC runs a CLI in when the CLI is a model: narrator, supervisor, talker.

    An empty folder of VC's own. A coding CLI reads the folder it starts in: Claude Code
    put the CLAUDE.md of a folder the user trusts into every call (measured 2026-11-30:
    run from the project, the narrator's model quoted it), and Codex reads AGENTS.md the
    same way. Under `vc` that folder is the user's project, so each narration carried text
    VC never chose to send, and paid for it. What the models should know of the project
    VC gives them itself (`commentator/project.py`).
    """
    path = Path(tempfile.gettempdir()) / "voice-copilot-models"
    path.mkdir(exist_ok=True)
    return str(path)
