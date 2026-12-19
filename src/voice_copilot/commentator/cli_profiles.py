"""How to invoke each supported CLI for a plain, cheap, tool-free narration
completion. Starting points; verified against the real binaries in manual
testing. A CLI that can't narrate cleanly is removed here so `auto` falls
back to the panel notice for it.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class NarrationProfile:
    args: list[str]
    input_mode: str  # "stdin" | "arg" — where the USER content goes
    # None: the CLI's own default. Pi has no cheap tier of its own to name, as its
    # models are whatever the user set up.
    model: str | None
    # What the supervisor uses when the user hasn't picked a model: the
    # capable tier of the same CLI, so "reuse the CLI I launched" still holds.
    strong_model: str | None = None
    # If set, the narrator system prompt is passed inline via this flag.
    system_flag: str | None = None
    # If set, the system prompt is written to a temp file and passed via this
    # flag (path only). This dodges the Windows `.cmd` batch layer mangling a
    # big multi-line arg — the reason claude lost its prompt otherwise.
    system_file_flag: str | None = None
    # If set, how to ask the CLI to think less (`--effort low`). None: it can't be asked.
    effort_flag: str | None = None


NARRATION_PROFILES: dict[str, NarrationProfile] = {
    # copilot reads the prompt from stdin (interactive); -p triggers agent mode.
    # Shell and file writes are denied: see copilot_cli.NARRATOR_TOOL_FLAGS.
    "copilot": NarrationProfile(
        args=[
            "--allow-all-tools",
            "--deny-tool",
            "shell",
            "--deny-tool",
            "write",
            "--no-auto-update",
            "-s",
        ],
        input_mode="stdin",
        model="gpt-5-mini",
    ),
    # claude -p is the full agent. Pass the narrator instructions via a temp
    # file (--system-prompt-file replaces the default system prompt, so the
    # multi-line prompt survives the .cmd layer), drop the injected env/git/CLAUDE.md
    # context, and feed the events via stdin, so it narrates instead of answering the
    # embedded question. No tools and no MCP servers: it only has to write a sentence,
    # loading them took a call from 2.6k to 28k input tokens and from 2 s to 11 s, and
    # it leaves nothing for injected text to invoke. `--no-session-persistence` keeps
    # hundreds of narration runs out of `claude --resume`.
    "claude": NarrationProfile(
        args=[
            "--disallowedTools",
            "*",
            "--tools",
            "",
            "--strict-mcp-config",
            "--no-session-persistence",
            "--exclude-dynamic-system-prompt-sections",
            "-p",
        ],
        input_mode="stdin",
        # The alias, Haiku 5.5 as of 2026-11-30. Haiku 4.5, pinned before, thought 4.7-6.8k
        # tokens on an advisor-sized message through the CLI and cost more than Opus;
        # Haiku 5.5 thought 46-491 a turn (docs/partner-mode.md).
        model="haiku",
        strong_model="sonnet",
        system_file_flag="--system-prompt-file",
        effort_flag="--effort",
    ),
    # `exec` alone inherits the user's whole codex setup — their heavyweight
    # model, `reasoning_effort = ultra`, MCP servers, plugins — which makes a
    # two-sentence narration slow and noisy. The flags strip all of that: no
    # user config, no session file written, no ANSI, and the banner goes to
    # stderr so stdout is just the sentence. The model must be one a ChatGPT
    # plan accepts (an API-only slug is rejected outright); override it per-CLI
    # in the Commentator tab if this one isn't on your plan.
    "codex": NarrationProfile(
        args=[
            "exec",
            "--ignore-user-config",
            "--ephemeral",
            "--skip-git-repo-check",
            "--color",
            "never",
        ],
        # stdin, not a positional arg: `codex` on Windows is a .cmd wrapper, and
        # the batch layer mangles a long multi-line Cyrillic prompt so badly
        # that codex answers something unrelated — the narration came back as
        # invented prose about a quiet evening while the summary call reported
        # "no input data was provided". `codex exec` reads the prompt from
        # stdin when no positional one is given.
        input_mode="stdin",
        model="gpt-5.4-mini",
        strong_model="gpt-5.5",
    ),
    # Stripped to a bare model call: nothing saved, no tools, no extensions (ours
    # included), no project context. Without a model flag it uses the user's default.
    "pi": NarrationProfile(
        args=[
            "-p",
            "--no-session",
            "--no-tools",
            "--no-extensions",
            "--no-skills",
            "--no-prompt-templates",
            "--no-context-files",
            "--no-mcp",
            "--thinking",
            "off",
        ],
        input_mode="stdin",
        model=None,
        system_file_flag="--system-prompt",
    ),
    "omp": NarrationProfile(
        args=[
            "-p",
            "--no-session",
            "--no-tools",
            "--no-extensions",
            "--no-skills",
            "--no-rules",
            "--no-context-files",
            "--no-lsp",
            "--no-title",
            "--thinking",
            "off",
        ],
        input_mode="stdin",
        model=None,
        system_file_flag="--system-prompt",
    ),
    "opencode": NarrationProfile(
        args=["run"],
        input_mode="arg",
        model="github-copilot/gpt-5-mini",
    ),
    "gemini": NarrationProfile(
        args=["-p"],
        input_mode="arg",
        model="gemini-2.0-flash",
        strong_model="gemini-2.5-pro",
    ),
    # The Antigravity CLI. Listed here so that it can be chosen by name; its command is
    # built in `agy_call.py`, as nothing in this table fits it (prompt as NDJSON on stdin,
    # the system prompt as an agent file, a JSON stream to read the answer from). No
    # model named: the ids differ by plan, so it is the user's default or their pick.
    "agy": NarrationProfile(args=[], input_mode="stdin", model=None, effort_flag="--effort"),
}

#: Sessions VC watches without ever running a model through them unless the user names
#: the CLI on the right: any Antigravity surface, and the `agy` binary. With `auto` a
#: watched CLI narrates itself, and for Antigravity that is the user's decision to make
#: (its terms, see `agy_call.py`), so the watched id has no profile of its own.
CHOSEN_ONLY: dict[str, str] = {"antigravity": "agy"}


def profile_needs_system_file(cli: str) -> bool:
    """True if `cli`'s profile delivers the system prompt via a temp file.

    Raises KeyError if `cli` has no profile.
    """
    return NARRATION_PROFILES[cli].system_file_flag is not None


def _flatten(system: str | None, user: str) -> str:
    return "\n\n".join(p for p in (system, user) if p)


def build_narration_command(
    cli: str,
    binary: str,
    system: str | None,
    user: str,
    *,
    model: str | None = None,
    system_file_path: str | None = None,
    effort: str | None = None,
) -> tuple[list[str], str | None]:
    """Return (argv, stdin_text) for a one-shot narration completion.

    System delivery, in priority order: `system_file_flag` (path passed in via
    `system_file_path`), else `system_flag` (inline), else flattened into the
    user prompt. `stdin_text` carries the user prompt for stdin-mode CLIs, else
    it is the final positional arg. Raises KeyError if `cli` has no profile.
    """
    if cli == "agy":
        from voice_copilot.commentator import agy_call

        return agy_call.build_command(binary, system, user, model=model, effort=effort)
    profile = NARRATION_PROFILES[cli]
    chosen_model = model or profile.model
    argv = [binary, *(["--model", chosen_model] if chosen_model else [])]
    prompt = user
    if profile.system_file_flag:
        argv += [profile.system_file_flag, system_file_path or ""]
    elif profile.system_flag:
        argv += [profile.system_flag, system or ""]
    else:
        prompt = _flatten(system, user)
    if effort and profile.effort_flag:
        argv += [profile.effort_flag, effort]
    argv += profile.args
    if profile.input_mode == "stdin":
        return argv, prompt
    argv.append(prompt)
    return argv, None


def strong_model_for(cli: str | None) -> str | None:
    """The supervisor's default model for `cli`, or None if it has no profile."""
    profile = NARRATION_PROFILES.get(cli or "")
    return profile.strong_model if profile is not None else None
