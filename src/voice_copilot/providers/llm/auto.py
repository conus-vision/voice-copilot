"""`auto` commentator provider — generate narration by shelling out to the
same CLI the user launched via `vc`, using that CLI's own auth (no keys).

Generalises the copilot-cli pattern via a per-CLI narration-profile table.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import tempfile
from collections.abc import AsyncIterator, Sequence

from voice_copilot.commentator import agy_call
from voice_copilot.commentator.cli_profiles import (
    CHOSEN_ONLY,
    NARRATION_PROFILES,
    build_narration_command,
    profile_needs_system_file,
)
from voice_copilot.providers.llm._cli_runner import build_flat_prompt, run_cli
from voice_copilot.providers.llm.base import LLMMessage, LLMProvider
from voice_copilot.providers.registry import register

log = logging.getLogger(__name__)


def _explain_silence(stderr: str) -> str:
    """The most useful line of a failed CLI run, for the popup and the trace.

    Agent CLIs report a rejected model or a bad login on stderr and still exit
    0, so the only signal we get is empty stdout. Surfacing their own words
    beats a bare "no narration" the user cannot act on.
    """
    lines = [line.strip() for line in (stderr or "").splitlines() if line.strip()]
    for line in reversed(lines):
        if line.lower().startswith(("error", "warning: model")):
            if "model_not_found" in line or "model is not supported" in line:
                return f"{line[:400]} Pick another model in Settings."
            return line[:400]
    return lines[-1][:400] if lines else "no output on stdout or stderr"


@register("llm", "auto")
class AutoCommentatorProvider(LLMProvider):
    name = "auto"
    prompt_style = "cli"

    def __init__(
        self,
        cli: str | None = None,
        binary: str | None = None,
        model: str | None = None,
        effort: str | None = None,
        chosen: bool = False,
    ) -> None:
        self._cli = cli
        self._binary = binary
        self._model = model
        #: The user named this CLI, as opposed to it being the one that is watched. Some
        #: (Antigravity) run only then: see `cli_profiles.CHOSEN_ONLY`.
        self._chosen = chosen
        #: How hard the model thinks, where the CLI takes it (`--effort` on Claude Code):
        #: most of a strong call's price is its thinking.
        self._effort = effort
        #: Deleting agy's saved runs, kept so that the tasks aren't collected mid-flight.
        self._chores: set[asyncio.Task[None]] = set()

    async def stream_chat(
        self,
        messages: Sequence[LLMMessage],
        *,
        system: str | None = None,
        max_tokens: int = 512,
        temperature: float = 0.4,
    ) -> AsyncIterator[str]:
        if self._cli in CHOSEN_ONLY or (self._cli == agy_call.CLI and not self._chosen):
            # Said before the PATH check below: a watched session's name is no program at all.
            raise RuntimeError(
                "Voice Copilot runs no model through Antigravity unless you choose it. In "
                "Settings, Commentator, pick who the narrator and the supervisor run through: "
                "Antigravity CLI, another CLI, or an API provider. Per-CLI override, row "
                "antigravity, does it for Antigravity sessions only."
            )
        if self._cli and not self._binary:
            raise RuntimeError(
                f"auto commentator: '{self._cli}' isn't on PATH, so it can't narrate or "
                "supervise — install it and log in, or pick another CLI in Settings."
            )
        if not self._cli or not self._binary:
            raise RuntimeError(
                "auto commentator: no launched CLI to narrate with — run via "
                "`vc <cli>`, or pick a provider in the Commentator tab."
            )
        if self._cli not in NARRATION_PROFILES:
            raise RuntimeError(
                f"auto commentator: no narration profile for '{self._cli}' — "
                f"pick a provider in the Commentator tab."
            )
        user_content = build_flat_prompt(None, messages)
        if not user_content:
            return
        if self._cli == agy_call.CLI:
            yield await self._through_agy(system, user_content)
            return

        # Some CLIs (claude) need the system prompt in a temp file so the big
        # multi-line arg survives the Windows .cmd batch layer.
        system_path: str | None = None
        if profile_needs_system_file(self._cli):
            fd, system_path = tempfile.mkstemp(suffix=".txt", prefix="vc-narr-sys-")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(system or "")
        try:
            argv, stdin_text = build_narration_command(
                self._cli,
                self._binary,
                system,
                user_content,
                model=self._model,
                system_file_path=system_path,
                effort=self._effort,
            )
            log.info(
                "auto(%s): %s",
                self._cli,
                " ".join(argv if stdin_text is not None else argv[:-1]),
            )
            stdout, stderr = await run_cli(argv, stdin_text=stdin_text, timeout=60.0)
        finally:
            if system_path is not None:
                with contextlib.suppress(OSError):
                    os.unlink(system_path)

        if stderr:
            log.debug("auto(%s) stderr: %s", self._cli, stderr[:400])
        text = (stdout or "").strip()
        if not text:
            # Fail loud: silence here used to look exactly like "the commentator
            # never started", with the real cause (a model the account cannot
            # use, an expired login) buried in the log file.
            # Neutral words: the supervisor, the advisor and the review call this too.
            model = f" ({self._model})" if self._model else ""
            raise RuntimeError(f"{self._cli}{model} gave no answer — {_explain_silence(stderr)}")
        yield text

    async def _through_agy(self, system: str | None, user: str) -> str:
        """One completion through the Antigravity CLI: see `commentator/agy_call.py`."""
        assert self._binary is not None
        argv, stdin_text = build_narration_command(
            agy_call.CLI, self._binary, system, user, model=self._model, effort=self._effort
        )
        log.info("auto(agy): %s", " ".join(argv))
        stdout, stderr = await run_cli(
            argv, stdin_text=stdin_text, timeout=60.0, cwd=str(agy_call.home())
        )
        text, error, conversation = agy_call.read_answer(stdout)
        if conversation:
            # agy saves every run among the user's conversations; this one isn't theirs.
            task = asyncio.create_task(self._forget(conversation), name="auto.agy.forget")
            self._chores.add(task)
            task.add_done_callback(self._chores.discard)
        if error or not text:
            model = f" ({self._model})" if self._model else ""
            raise RuntimeError(f"agy{model} gave no answer — {error or _explain_silence(stderr)}")
        return text

    async def _forget(self, conversation: str) -> None:
        assert self._binary is not None
        try:
            await run_cli(
                agy_call.forget_command(self._binary, conversation),
                timeout=30.0,
                cwd=str(agy_call.home()),
            )
        except Exception as e:
            # Not worth failing a narration over, and not to be hidden either.
            log.warning("auto(agy): its saved run %s was not deleted: %s", conversation, e)
