# ruff: noqa: RUF001 - Russian questions, not lookalike Latin letters.
"""Measure a partner-mode talker: time to first words, whole reply, and soft cancel.

Spawns `claude -p` the way VC's narrator and `LiveClaude` do (the narrator profile's
flags, a system prompt file, stream-json in and out) plus `--include-partial-messages`,
in the environment VC's children get, with VC's own hooks off. Ollama models go through
the OpenAI-compatible API with `reasoning_effort: none`, as VC calls them.

    uv run python scripts/probe_talker.py fresh warm cancel --model haiku
    uv run python scripts/probe_talker.py ollama --ollama gemma4:12b,qwen3.5:9b --runs 6

The record the questions are about is synthetic: 59 identical agent steps, tests pass on
every third. Read the answers against it; the script times, it doesn't grade.
Results go to stdout and, one JSON object per line, to `--out`.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import statistics
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any

from voice_copilot.commentator.cli_profiles import NARRATION_PROFILES
from voice_copilot.core.child_env import child_env

SUMMARY = "\n".join(
    f"- step {i}: the agent read src/billing/invoice_{i}.py, searched for 'round_half_up', "
    f"edited tax rounding in calc_{i}(), ran pytest -k tax_{i}: {'2 failed' if i % 3 else 'passed'}"
    for i in range(1, 60)
)
SYSTEM = (
    "You are Voice Copilot in partner mode: a senior engineer watching an AI coding agent's "
    "screen with the user, talking by voice. Answer in Russian, one to three short sentences "
    "that sound right read aloud, no lists, no markdown. Say only what the record shows.\n\n"
    "PROJECT AND SESSION SUMMARY\n" + SUMMARY + "\n\nCONVERSATION SUMMARY\n"
    "- open proposals: [redis] check whether the existing Redis is simpler than the in-memory cache\n"
    "- declined: none\n- agreements: remind about indexes after tests\n"
)
QUESTIONS = [
    "Что он сейчас делает?",
    "Тесты проходят?",
    "Какие файлы он трогал последними?",
    "Он не зациклился?",
    "Коротко: всё нормально идёт?",
    "А что с округлением?",
]
_INTERRUPT_AFTER_CHARS = 20


class Probe:
    def __init__(self, args: argparse.Namespace, binary: str, system_path: str) -> None:
        self.args = args
        self.binary = binary
        self.system_path = system_path

    def record(self, kind: str, **data: Any) -> None:
        with Path(self.args.out).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"kind": kind, **data}, ensure_ascii=False) + "\n")
        shown = {k: v for k, v in data.items() if k != "usage"}
        print(kind, json.dumps(shown, ensure_ascii=False), flush=True)

    def argv(self) -> list[str]:
        own = [a for a in NARRATION_PROFILES["claude"].args if a != "-p"]
        effort = ["--effort", self.args.effort] if self.args.effort else []
        return [
            self.binary,
            "--model",
            self.args.model,
            "--system-prompt-file",
            self.system_path,
            *own,
            *effort,
            "-p",
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--verbose",
            "--include-partial-messages",
        ]

    async def spawn(self) -> Session:
        env = child_env({"VOICE_COPILOT_HOOKS": "off"})
        # Run from inside a Claude Code session, the probe would hand its children that
        # session's variables; VC's own children never see them.
        env = {k: v for k, v in env.items() if not k.startswith("CLAUDE")}
        proc = await asyncio.create_subprocess_exec(
            *self.argv(),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=env,
            cwd=tempfile.gettempdir(),
            limit=16 * 1024 * 1024,
        )
        return Session(proc)


def _user_line(text: str) -> bytes:
    msg = {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": text}]}}
    return (json.dumps(msg, ensure_ascii=False) + "\n").encode()


def _text_delta(ev: dict[str, Any]) -> str | None:
    if ev.get("type") != "stream_event":
        return None
    inner = ev.get("event") or {}
    delta = inner.get("delta") or {}
    if inner.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
        return str(delta.get("text") or "")
    return None


class Session:
    def __init__(self, proc: asyncio.subprocess.Process) -> None:
        self.proc = proc
        self.model: str | None = None

    async def write(self, data: bytes) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(data)
        await self.proc.stdin.drain()

    async def next_event(self, timeout: float = 120) -> dict[str, Any]:
        assert self.proc.stdout is not None
        while True:
            line = await asyncio.wait_for(self.proc.stdout.readline(), timeout)
            if not line:
                raise EOFError("the CLI closed its output")
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if ev.get("type") == "system" and ev.get("subtype") == "init":
                self.model = ev.get("model")
            return dict(ev)

    async def turn(self, text: str, t0: float | None = None) -> dict[str, Any]:
        t0 = t0 or time.perf_counter()
        await self.write(_user_line(text))
        first: float | None = None
        parts: list[str] = []
        while True:
            ev = await self.next_event()
            delta = _text_delta(ev)
            if delta is not None:
                if first is None and delta.strip():
                    first = time.perf_counter() - t0
                parts.append(delta)
            if ev.get("type") == "result":
                return {
                    "first_words_s": first,
                    "whole_s": time.perf_counter() - t0,
                    "text": "".join(parts) or ev.get("result"),
                    "usage": ev.get("usage"),
                    "subtype": ev.get("subtype"),
                }

    async def close(self) -> None:
        if self.proc.returncode is not None:
            return
        try:
            if self.proc.stdin is not None:
                self.proc.stdin.close()
            await asyncio.wait_for(self.proc.wait(), 10)
        except Exception:
            _kill_tree(self.proc)


def _kill_tree(proc: asyncio.subprocess.Process) -> None:
    if sys.platform == "win32":
        os.system(f"taskkill /PID {proc.pid} /T /F >NUL 2>&1")
    else:
        proc.kill()


async def probe_fresh(p: Probe) -> None:
    for i in range(p.args.runs):
        t0 = time.perf_counter()
        session = await p.spawn()
        try:
            r = await session.turn(QUESTIONS[i % len(QUESTIONS)], t0)
            p.record("fresh", run=i, model=session.model, **r)
        finally:
            await session.close()


async def probe_warm(p: Probe) -> None:
    session = await p.spawn()
    try:
        for i in range(p.args.runs + 1):
            r = await session.turn(QUESTIONS[i % len(QUESTIONS)])
            p.record("warm", turn=i, model=session.model, **r)
    finally:
        await session.close()


async def probe_cancel(p: Probe, attempt: int) -> None:
    session = await p.spawn()
    try:
        await session.turn("Скажи одно слово: готов.")
        await session.write(
            _user_line(
                "Расскажи очень подробно, минимум 40 предложений, всё, что видно в записи "
                "о каждом шаге агента."
            )
        )
        cut = ""
        while len(cut) <= _INTERRUPT_AFTER_CHARS:
            delta = _text_delta(await session.next_event())
            if delta:
                cut += delta
        request = {
            "type": "control_request",
            "request_id": f"probe-interrupt-{attempt}",
            "request": {"subtype": "interrupt"},
        }
        t_cut = time.perf_counter()
        await session.write((json.dumps(request) + "\n").encode())
        seen: list[str] = []
        control = None
        while True:
            ev = await session.next_event(timeout=30)
            delta = _text_delta(ev)
            if delta:
                cut += delta
            kind = ev.get("type")
            if kind == "control_response":
                control = (ev.get("response") or {}).get("subtype")
            if kind != "stream_event":
                seen.append(f"{kind}/{ev.get('subtype', '')}")
            if kind == "result":
                result = ev.get("subtype")
                break
        to_result = time.perf_counter() - t_cut
        alive = session.proc.returncode is None
        after = (
            await session.turn("Сколько будет два плюс два? Ответь одним словом.") if alive else {}
        )
        kept = (
            await session.turn(
                "Процитируй дословно первые пять слов своего предыдущего длинного ответа, "
                "или скажи, что его нет."
            )
            if alive
            else {}
        )
        p.record(
            "cancel",
            attempt=attempt,
            model=session.model,
            control_response=control,
            result_subtype=result,
            interrupt_to_result_s=round(to_result, 2),
            events_after_interrupt=seen[:12],
            alive_after=alive,
            next_turn=after.get("text"),
            next_turn_first_words_s=after.get("first_words_s"),
            what_history_kept=kept.get("text"),
            text_before_cut=cut[:120],
        )
    finally:
        await session.close()


def probe_ollama(p: Probe, model: str) -> None:
    url = f"{p.args.ollama_url.rstrip('/')}/v1/chat/completions"

    def ask(question: str) -> tuple[float | None, float, str]:
        body = json.dumps(
            {
                "model": model,
                "stream": True,
                "reasoning_effort": "none",
                "max_tokens": 200,
                "messages": [
                    {"role": "system", "content": SYSTEM},
                    {"role": "user", "content": question},
                ],
            }
        ).encode()
        request = urllib.request.Request(url, body, {"Content-Type": "application/json"})
        t0 = time.perf_counter()
        first = None
        out: list[str] = []
        with urllib.request.urlopen(request, timeout=300) as resp:
            for raw in resp:
                line = raw.decode("utf-8", "ignore").strip()
                if not line.startswith("data:") or line.endswith("[DONE]"):
                    continue
                choices = json.loads(line[5:]).get("choices") or [{}]
                piece = (choices[0].get("delta") or {}).get("content")
                if piece:
                    if first is None and piece.strip():
                        first = time.perf_counter() - t0
                    out.append(piece)
        return first, time.perf_counter() - t0, "".join(out)

    first, whole, text = ask("Скажи одно слово: готов.")
    p.record("ollama_load", model=model, first_words_s=first, whole_s=whole, text=text)
    for i in range(p.args.runs):
        first, whole, text = ask(QUESTIONS[i % len(QUESTIONS)])
        p.record("ollama_warm", run=i, model=model, first_words_s=first, whole_s=whole, text=text)


def summarise(path: Path) -> None:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        if row["kind"] in ("fresh", "warm", "ollama_warm") and row.get("turn") != 0:
            groups.setdefault((row["kind"], str(row.get("model"))), []).append(row)
    for (kind, model), items in groups.items():
        for key in ("first_words_s", "whole_s"):
            values = [r[key] for r in items if r.get(key) is not None]
            if values:
                print(
                    f"{kind} {model} {key}: median {statistics.median(values):.2f} "
                    f"({min(values):.2f}-{max(values):.2f}), n={len(values)}"
                )


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("what", nargs="*", default=["fresh", "warm", "cancel"])
    parser.add_argument("--model", default="haiku", help="the Claude CLI model or alias")
    parser.add_argument("--effort", help="passed as --effort to the Claude CLI")
    parser.add_argument("--runs", type=int, default=4)
    parser.add_argument("--ollama", default="qwen3.5:4b", help="comma-separated Ollama models")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--out", default="probe_talker.jsonl")
    args = parser.parse_args()

    binary = shutil.which("claude")
    if binary is None and set(args.what) & {"fresh", "warm", "cancel"}:
        raise SystemExit("the claude CLI is not on PATH")
    fd, system_path = tempfile.mkstemp(suffix=".txt", prefix="vc-probe-sys-")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(SYSTEM)
    probe = Probe(args, binary or "claude", system_path)
    probe.record("setup", binary=binary, model=args.model, effort=args.effort, runs=args.runs)
    try:
        if "fresh" in args.what:
            await probe_fresh(probe)
        if "warm" in args.what:
            await probe_warm(probe)
        if "cancel" in args.what:
            for attempt in range(2):
                await probe_cancel(probe, attempt)
        if "ollama" in args.what:
            for model in args.ollama.split(","):
                probe_ollama(probe, model.strip())
    finally:
        os.unlink(system_path)
    summarise(Path(args.out))


if __name__ == "__main__":
    asyncio.run(main())
