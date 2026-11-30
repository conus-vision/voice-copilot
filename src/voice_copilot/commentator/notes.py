"""Partner mode's notes on a project: what was settled in conversation, kept between sessions.

The talker sees the last three exchanges word for word and no more. Without notes, a new
session, a new task or a restart of VC would start the conversation from nothing: the
suggestion the user turned down comes back, the constraint they mentioned is forgotten.
So the code keeps a short file per project of what lasts: what went to the agent, what
the user declined and why, and what the talker was asked to remember (a `REMEMBER:`
line). Each turn of the talker reads it; it costs a few hundred tokens, and no extra call
writes it.

The file is plain Markdown in VC's own folder, next to its config, never in the user's
repository; the user can open it, fix it, or delete lines. Next to it is the full log of
the conversation, one JSON object per exchange: for looking something up, never sent to
a model whole.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from difflib import SequenceMatcher
from pathlib import Path

from voice_copilot.core.config import config_path

log = logging.getLogger(__name__)

HEADER = (
    "NOTES ON THIS PROJECT (what you and the user settled in earlier conversations, kept by "
    "VC; the user may have edited them)"
)
#: Lines kept: the oldest go first. About 1,500 tokens at most.
_MAX_LINES = 40
_MAX_LINE_CHARS = 240
#: A line this close to one already there is the same thing said again.
_SAME = 0.8


def project_folder(root: str) -> Path:
    """VC's folder for one project: its name, and a hash of the full path to tell apart
    two projects with the same name."""
    resolved = str(Path(root).resolve()).lower()
    digest = hashlib.sha1(resolved.encode("utf-8")).hexdigest()[:8]
    name = re.sub(r"[^\w.-]+", "_", Path(root).name or "project")[:40]
    return config_path().parent / "projects" / f"{name}-{digest}"


class ProjectNotes:
    def __init__(self, root: str) -> None:
        folder = project_folder(root)
        self.path = folder / "notes.md"
        self.log_path = folder / "talk.jsonl"

    def read(self) -> str | None:
        """The notes as the talker reads them, or None when there are none yet."""
        lines = self._lines()
        return HEADER + "\n" + "\n".join(lines) if lines else None

    def add(self, kind: str, text: str) -> bool:
        """Keep one line; False when it says what a kept line already says."""
        text = " ".join(text.split())[:_MAX_LINE_CHARS]
        if not text:
            return False
        lines = self._lines()
        if any(SequenceMatcher(None, _body(line), text).ratio() >= _SAME for line in lines):
            return False
        lines.append(f"- {time.strftime('%Y-%m-%d')} {kind}: {text}")
        self._write(lines[-_MAX_LINES:])
        return True

    def log(self, session: str, user: str, reply: str) -> None:
        """Append one exchange to the full log."""
        entry = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "session": session}
        entry |= {"user": user, "vc": reply}
        try:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            log.warning("talk: couldn't append to %s", self.log_path, exc_info=True)

    def _lines(self) -> list[str]:
        try:
            text = self.path.read_text(encoding="utf-8")
        except OSError:
            return []
        return [line.rstrip() for line in text.splitlines() if line.startswith("- ")]

    def _write(self, lines: list[str]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        body = "# Partner mode's notes\n\nEdit or delete lines freely: VC reads what is here.\n\n"
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(body + "\n".join(lines) + "\n", encoding="utf-8")
        tmp.replace(self.path)


def _body(line: str) -> str:
    """A kept line without its date and kind, for comparing what it says."""
    return line.split(": ", 1)[1] if ": " in line else line
