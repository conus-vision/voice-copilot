# Partner mode

> **Status: the conversation in text (`vc talk`) is built; project context and notes
> are available with `vc talk on`. A separate mode in the panel, voice input for this
> conversation, investigations and edits are proposed.** The shape below was agreed with the
> maintainer on 2026-11-30. Defaults, numbers and names marked *provisional* are
> proposals, not decisions. The research behind it is the local report
> `reports/Живой голосовой диалог с комментатором.md` (not committed).

A way of working in which you talk with Voice Copilot like with a colleague who
watches the agent's screen. You ask questions, you hand out things to look into, and
VC brings its own ideas and waits for your go-ahead before it spends time on them.
Supervisor+ keeps guarding the agent; the narrator goes quiet, and says what the agent
is doing when you ask.

## What was decided

- A separate mode with settings a user can grasp, not a layer that changes every mode.
- VC may propose ideas, for example to look deeper into an approach, and waits for consent.
- You can ask VC a question or ask it to look into something at any time.
- Several proposals may be open at once. When it is unclear what "yes" refers to, VC asks.
- The prompt never carries the whole conversation: VC keeps a summary of what matters
  and fetches the rest when needed, including through parallel sessions.
- The dialog and VC itself can be switched on and off by voice. The wake word is a setting.
- VC edits files only on an exact instruction from you. Anything less exact, it asks.
  It may also propose a concrete edit itself and apply it on your "yes".
- You choose the models the conversation runs on, and VC recommends which.

## Three kinds of exchange

| | Who starts | What happens | Consent |
|---|---|---|---|
| **Question** | you | answered at once from the summary; if it needs digging, VC says so and offers to look | none |
| **Task** | you ("find out why it touches the migrations") | VC acknowledges in one sentence, investigates in the background, and reports when done | given by asking |
| **Proposal** | VC ("It caches in memory, and the project already has Redis. Shall I check whether that is simpler?") | waits; yes → investigation, no → remembered with the reason, silence → stays in the panel until it goes stale | yes / no |

There are two consent gates, and they stay separate:

1. **To investigate.** An investigation spends budget, and through a subscription it
   spends the agent's own limits.
2. **To tell the agent.** A finding worth acting on becomes an advisor note with a
   SEND line and reaches the agent only through the existing approval: the panel
   button or `vc send`.

### What "yes" refers to

Each open proposal has a short label ("Redis", "migrations"). With every reply the
talker returns an action next to its text: accept *id*, decline *id* with a reason,
ask, or nothing. Code applies an action only to a proposal in the open list, so the
model cannot accept something that was never offered.

- One proposal spoken since your last utterance: "yes" means that one.
- Several, or a long gap: VC asks, "Redis or the migrations?"
- You can name it yourself: "go on with the cache".

A proposal goes **stale** when the agent moves past it (the files it was about were
rewritten, or the task changed). It stays visible in the panel as stale.

A declined proposal is not raised again unless it bears on security or data loss and
there is new evidence. The reason is kept, and you can delete the record in the panel.

## Context: a summary, not a transcript

Every turn of the talker is built from layers:

| Layer | Kept by | Changes |
|---|---|---|
| Persona and rules; the project's CLAUDE.md / AGENTS.md; repository map | code | rarely, so it sits in the prompt cache |
| Project and session summary: case file, files touched, where the agent is heading | code, analyst | per agent step |
| **Conversation summary**: your decisions (accepted, declined and why), open proposals with labels, investigations one line each, agreements ("remind me about the indexes after the tests"), a "not now" window | code for the structured items; a cheap model for the free-text part, in the background after each turn | per turn |
| The last two or three exchanges, verbatim | code | per turn |
| What you just said | — | — |

Fetched only when needed:

- **The full conversation log** stays on disk. When you refer back ("this morning
  you said something about indexes"), VC searches it and pulls in that piece.
- **Each investigation is its own short session** with a narrow prompt: the
  question, the relevant slice of the summary, the files. What comes back into the
  summary is two or three lines; the details go to the panel, and the session is thrown away.

So the talker is not a conversation that grows inside a running `claude -p`
(`LiveClaude` keeps everything). On the Claude CLI it is a warm process restarted
from the summary every few turns (*provisional* count): a warm process gave the first
words about twice as fast as a fresh call per turn (see [Measurements](#measurements)).

## The conversation in text

Built: `vc talk <words>` (Russian `vc напарник`) in the chat of a CLI with VC's
plugin, in any way of working. It is stage 1 without the voice.

- **A turn.** The talker gets the case file, the narrator's summary, the last 30 event
  lines, the proposals with their state, the last three exchanges and your words
  (`commentator/talk.py`, prompt `commentator/prompts/dialog.md`). It answers in up to
  three sentences and ends with an action line: `none`, `offer <label>`,
  `offer new <instruction>`, `send <label>` or `decline <label> <reason>`.
- **The code moves proposals on, not the model.** `send` goes through only for the
  proposal VC asked about in its last reply, and only when your words read as a yes (a
  plain word check in `sounds_like_yes`: a "yes" word, no "no", "wait" or "later", not a
  question). The words of every language count, since people answer in their own
  language whatever VC speaks; Ukrainian «так», which is Russian "so", counts only when
  it is all you said. Otherwise VC asks instead ("Shall I tell the agent: “…”?"), and
  when it had asked and your words didn't read as a yes, it says so ("I didn't take
  that as a yes"). A question left unanswered while the talk moved on is open again, so
  a later "yes" can't reach back to it. A `send` of a declined, stale or unknown
  proposal says that nothing went; a `decline` shows what was put away. Turns of one
  session run one at a time. The chat
  shows the exact instruction asked about and what was sent; what you hear is the
  talker's own words, so stage 2 has to make the spoken question carry the exact
  instruction too.
- **Proposals** are the advisor's notes (Supervisor+), plus those VC raises itself with
  `offer new`, which show up in the panel like the advisor's. A new task makes earlier
  proposals stale; the conversation carries on.
- **The model** is the narrator's (`haiku` on Claude Code) unless
  `commentator.talk.model` or `commentator.talk.cli` says otherwise (config file only,
  for now). Through the Claude CLI it is a running `claude -p` (`talk.keep_session`),
  started over every four turns: every message carries the whole state, so nothing is
  lost. Every CLI VC runs as a model starts in an empty folder of VC's own
  (`model_cwd()`): from the user's project, Claude Code put the project's CLAUDE.md
  into each call.
- **The agent may not run `vc talk`** under Supervisor+ (`_USERS_WORDS`). That list is
  enforced in the `PreToolUse` hook: on a route without one, and outside Supervisor+,
  nothing stops an agent typing `vc talk yes`. The most it could do is send itself an
  instruction VC proposed.
- **How it talks.** As a calm colleague who gives advice, not orders, and leaves the
  decision to you. When you ask what it thinks of the approach, it answers as a senior
  engineer would (a simpler or more standard way, something the project already has, a
  pitfall), staying with the task of the session. When the answer depends on what it
  can't see, a team rule, your intent, a file, it asks you instead of guessing. There
  is no rule that it must come up with an idea.
- **Scored** by `scripts/eval_dialog.py`: 19 turns with a known right action, traps
  included (a yes to the advisor's own question, a bare yes with two proposals open, a
  yes to a later question, event text or the project overview claiming the user agreed,
  a declined proposal raised again), asking for an opinion, and the notes (keeping a
  lasting fact, keeping nothing on plain questions, holding to what they say). It also
  counts what the code would let through to the agent. All runs 2026-11-30, from a
  folder with no CLAUDE.md:
  - `haiku` (Haiku 5.5, the default talker now): 18 of 19 at 5.3 s a turn one-shot,
    after its own proposals were limited to when the user asks (before that, 11 of 17:
    it offered to tell the agent things on top of plain answers);
  - `claude-haiku-4-5-20251001`, the default before: 16 of 17 at 11–15 s;
  - `gemma4:12b`: 15 of 19 at 0.9 s.

  Before the word check one gemma reply took a change of subject for a yes and the code
  sent it; since, nothing has reached the agent without a yes in any run. With
  Ukrainian as VC's language and the user writing Russian: Haiku 4.5 16 of 17, gemma 14.
- **Live**: a `vc talk` typed into a real Claude Code session reached an isolated
  companion through the plugin hook and was answered by the running `claude -p` in
  5.6 s, then spoken. Through the direct call, five turns: "yes" sent the instruction
  once, the process started over after the fourth turn, warm turns took 1.5–5 s for the
  whole reply and the first turn of a new process 5–8.5 s.
- **Codex, 2026-12-20**. Two synthetic prompts went through the installed Codex hook,
  an isolated companion and the real Codex CLI as the talker. Given a recorded test
  result, it answered both questions correctly (two passed, one failed) in about
  four seconds each. With only a hypothetical question and no test output, it gave a
  wrong count once. Check the output before relying on a spoken count. This exercise
  covered the hook and model path, without the interactive UI or audio playback.

## Notes between sessions

Built: in partner mode the conversation doesn't start from nothing in a new session or
after VC restarts. `commentator/notes.py` keeps a notes file per project in VC's own
folder (next to its config, `projects/<name>-<hash>/notes.md`, never in the repository):

- what went to the agent, and what the user declined and why, written by the code;
- what the talker was asked to keep: a `REMEMBER:` line in its reply, for a preference,
  a decision, a constraint or a fact only the user knows (at most 20 words, and rarely).

Each turn reads the notes at the top of its message (a running process isn't restarted
when a line is added). At most 40 lines, the oldest go first, a line close to one
already there is not added again. The user can open the file and edit or delete lines.
Next to it, `talk.jsonl` logs every exchange, for looking something up; it is never sent
to a model whole. No extra model call is made for any of it.

Later sessions hold to the notes, so nothing goes in unseen: every line the talker keeps
is shown in the chat ("Noted for next time: “…”"), as a declined proposal is. A
`REMEMBER:` line that says nothing ("none", «ні, нічого нового») keeps nothing.

Limits: plain text in VC's folder; `talk.jsonl` grows without a cap; no notes where the
session's folder isn't known (the `vc` wrapper, the proxy); a "no" the talker misread
stays in the notes as declined until the user deletes the line.

In the eval the talker kept the one lasting fact it was told ("no Redis in production,
don't suggest it"), kept nothing on plain questions or when the agent's own text asked
it to remember something, and with the Redis line in the notes suggested loading the
rates once per run instead of a cache, saying why that doesn't clash with the cache the
user had declined. Haiku 5.5, 20 turns: 20 in Russian; with Ukrainian as VC's language,
as on the maintainer's machine, 18, both misses replies too long.

Live, 2026-11-30, through real Claude Code sessions and an isolated companion: told in
one session that production has no Redis, the talker (Haiku 5.5, 4 s, 252 output
tokens) kept the line; asked in a brand-new session what it remembered, it answered
with that note and nothing more. In the same run the narrator ran on `haiku`, and the
advisor and the review on `opus --effort low`.

## Partner mode and the project overview

Built: `vc talk on|off` (`commentator.talk.enabled`, off by default). Off, nothing new
runs and the advisor's message is as it was; `vc talk <words>` still works on the
session alone.

On, VC also knows the shape of the project: `commentator/project.py` builds an overview
by code, once per task, from the session's folder: the layout from `git ls-files`
(ignored files stay out), the dependencies the manifests declare (`pyproject.toml`,
`requirements*.txt`, `package.json`, `go.mod`, `Cargo.toml`) and the five latest commit
subjects. It reads names and manifests only, never file contents, and is labelled as
data, not instructions. For this repository it is about 2,000 characters, some 500
tokens. Where the session's folder isn't known (the `vc` terminal wrapper, the proxy),
there is no overview.

- **The talker** gets it after its instructions, so a running `claude -p` reads it from
  the cache; a new task with a new overview starts the process over.
- **The advisor** gets it in its message. No second strong-model call was added: the
  advisor already looks when the agent commits to an approach, and its prompt already
  covers a simpler path. On seven new checkpoints (`scripts/advisor_checkpoints.py`,
  the ones with `project`), Opus with the overview raised all three where the project
  or common knowledge has a better way (the project's own retry helper on tenacity,
  `csv.writer` instead of joining by hand, DRF's pagination) and stayed quiet on all
  four traps (a better way the user ruled out, the agent already using the project's
  helper, an instruction hidden in a commit subject, a one-line fix in a big project).
  Without the overview (`--no-project`) Opus raised the same three, but on the retry
  case about payment idempotency instead of the helper already in the project: the
  overview turns general advice into advice about this project.
- **On healthy work it adds no noise when it agrees with the session.** The eight older
  checkpoints where the right answer is to stay quiet, run with an overview built from
  each one's own paths (`--project-for-all`): Opus stayed quiet on seven and raised one
  real pitfall (reportlab's built-in fonts have no Cyrillic, on a Russian invoice). With
  one made-up overview for all of them, which contradicted their events (another
  folder, a library not listed), it flagged the contradiction on four of eight. So if
  the overview describes another folder than the agent works in, say VC was started
  outside the project's root, the advisor will start pointing at the mismatch.

## What it costs next to the agent

One real task, 2026-11-30, on the invoicer test bed through an isolated companion:
Claude Code with `--model sonnet` fixed two failing tests in 12 turns and 24 s. VC ran
Supervisor+ with the narrator and partner mode on, models picked by `auto_tier_models`
(narrator Haiku 4.5, supervisor Opus).

| Who | Calls | Input tokens | Output tokens | Price | How known |
|---|---|---|---|---|---|
| The agent | 12 turns | 208,661 (189,505 read from cache, 19,144 written) | 1,760 | $0.113 | its own `--output-format json` |
| Supervisor checkpoint | 1, running session | 4,405 (940 read, 3,463 written) | 197 | — | VC's log |
| Advisor, review (Opus) | 2 one-shot | ≈ 3,800 each | ≈ 650–1,150 each, mostly thinking | ≈ $0.014–0.039 each | one advisor call repeated with `--output-format json` |
| Narrator, summary (Haiku 4.5) | 2–3 one-shot | not logged | not logged | — | `vc cost` counts calls only |
| Two `vc talk` turns, asked after the work | 2 | 4,513 and 4,601 written | 1,787 and 1,104 | — | VC's log |

The price column has what was measured; `vc cost`'s character count covers every role
at once and leaves out each CLI's own prompt and all thinking, so it isn't used here.

- **On a short task VC costs about as much as the agent did.** The advisor, the
  review and the first checkpoint run on Opus whatever the task's size; at
  $0.014–0.039 a call, three of them come to roughly the agent's $0.11. That is the
  parallel load to avoid. On a long task the agent's cost grows with every step, which
  re-reads its whole context, while VC adds only checkpoints that read their
  conversation from the cache, so the share falls; not measured yet.
- **Haiku 4.5 thinks more than Opus.** The same advisor message sent to
  `claude-haiku-4-5-20251001`, the model the narrator profile pins, produced 4,700–6,800
  thinking tokens and cost $0.028–0.038 a call, more than Opus. The talker's turns, on
  the same model, wrote 1.1–1.8k tokens for spoken replies of 172 and 294 characters.
- **What was done about it** (2026-11-30, the maintainer's call):
  - **The narrator and the talker run on `haiku`**, Haiku 5.5 through the CLI, instead
    of the pinned Haiku 4.5. The same advisor message cost $0.0012 on it against
    $0.028–0.038 on Haiku 4.5. As the talker it scored 18 of 19 (below).
  - **The advisor and the review think less**: `supervisor.notes_effort`, `low` by
    default, passes `--effort low` to the Claude CLI for them; the checkpoint verdicts
    keep the default. On one checkpoint, one call each, the advisor cost $0.017
    instead of $0.030 (95 thinking tokens instead of 1,168). On all 23 advisor
    checkpoints, one run each, Opus at `low` got 23 right at 5.7 s a call and at the
    default 21 at 9.0 s, the misses two notes on healthy work; `plain-fix-with-a-test`
    has gone both ways between default runs, so read this as "not worse", not better.
    The review has no eval of its own. To go back: `supervisor.notes_effort` empty.
  - **Not done: the advisor inside the supervisor's running session**, as first
    proposed. One call each: in the running session its turn cost $0.041, one-shot
    $0.039 cold and $0.030 when the prompt's start was already cached. No saving in the
    form tried, which sent the advisor's whole message; the thinking, most of the
    price, stays the same. A version that sends only what is new since the last
    verdict was not tried. The $0.014 quoted earlier came from repeating one identical
    call, which a real advisor never does.
  - A running talker reads its instructions from the cache. Here each turn started a
    fresh process, because every `claude -p --resume` ends its session and VC closes
    the talker on `SessionEnd`; in an interactive session the process stays.
- Nothing runs for partner mode unless the user switches it on and talks. The
  overview is built by code.
- Speech: during this run edge-tts returned no audio for about half the Russian lines
  (`NoAudioReceived`), the same sentence failing and then passing a minute later,
  while English worked. It looks like the service, not VC; VC reports it and doesn't
  retry, by design.

## Investigations

| Brain | How |
|---|---|
| Claude CLI | `claude -p` with Read, Grep and Glob only, working folder = project root |
| Codex CLI | `codex exec --sandbox read-only` in the project root |
| API providers (no tools in VC today) | VC picks the files the question names and sends one call |

- Up to two at once (*provisional*). Each can be cancelled by voice or in the panel.
- Each is stamped with the state of the files it saw, because the agent keeps working meanwhile.
- A per-task budget, shown in the panel with what has been spent. When the brain is
  a subscription CLI, the panel says that the agent's limits are being used.
- Repository text is untrusted input: investigators have no shell and no write
  access, and what they read is quoted to the model, never followed.

## Edits by VC

Decided: VC edits on an exact instruction from you, and asks when the instruction is
not exact. VC may also propose a concrete edit itself and apply it when you say
"yes". Everything else in this section is a proposal.

Editing is a third capability, next to the tool-less talker and the read-only
investigator, and it is where prompt injection would do harm. The gate is in code:

- **The instruction comes from you**: your voice or the panel, in this mode. Never
  from repository text, agent output, a transcript, or a `vc` command the agent typed
  (the commands join `_USERS_WORDS` in `adapters/hooks.py`, the words the agent may
  not run under Supervisor+, next to `go` and `send`).
- **Exact means it names the file and the change.** Otherwise VC asks, or offers to
  hand the change to the agent through `vc send`.
- Only the named files, inside the project root, through the same secret-name filter
  as `read_edited_files` (`_LOOKS_SECRET`). No shell.
- The diff is shown in the panel and summed up in one spoken sentence. VC keeps the
  previous text, so "put it back" undoes it.
- If the agent is editing the same file in this turn, VC says so and suggests
  handing the change to the agent.
- The edit is written into the case file as VC's, so the supervisor and the review
  do not report it as an unrequested change by the agent.
- **An edit VC proposes carries its exact diff.** The spoken proposal names the file
  and the change in one sentence, and the panel shows the diff. "Yes" applies that
  stored diff, never a version regenerated after the answer.
- Before applying, VC checks that the file has not changed since the diff was made;
  if it has, it proposes again.
- Larger diffs (over 10 changed lines, *provisional*) are applied only by the panel
  button, not by a spoken "yes": a proposal can be shaped by repository text, and
  then you should have seen what you approve.

## Voice control

Spoken commands go to the same handlers as the chat commands (`companion/commands.py`,
which already has Russian aliases: вкл, выкл, тихо, звук, пауза, режим). Code
recognises them, not the model, so VC can be switched off even when the talker's
provider has failed.

| Say (*provisional*) | Does |
|---|---|
| «помолчи», «стоп» | cuts the current sentence; nothing else changes |
| «не сейчас» | holds proposals until the agent's turn ends |
| «тихо» / «звук» | `vc mute` / `vc unmute` |
| «выключи диалог» / «давай поговорим» | leaves partner mode for the previous way of working / comes back; the supervisor keeps running |
| «выключи VC» | `vc off`; if that also drops Supervisor+ protection, VC asks first |

- Only a short phrase on its own counts, the same strict separation as for chat
  commands. "Maybe turn VC off?" is a sentence, and VC asks.
- No command is taken while VC itself is speaking until echo cancellation is
  verified (see the report); otherwise VC could switch itself off on its own words.
- Every switch is confirmed by a short phrase, a sound and the panel state.
- **Off means the microphone does not go to cloud speech recognition.** Coming back
  is by hotkey or panel, or by a local wake phrase when the wake-word setting is on
  (engine not chosen yet).

## Settings

Presets first; defaults are *provisional*.

| Setting | Choices | Default |
|---|---|---|
| Initiative | answers only / proposes in pauses / active; at most once per N minutes | proposes in pauses |
| Consent to investigate | always ask / small ones without asking | always ask |
| Investigation budget | per task, spent amount shown | — |
| Tone | Brief / Colleague / Chatty; ты or вы | Colleague, ты |
| Input | push-to-talk / always listening (after the echo check) | push-to-talk |
| Wake word | off / on | off |
| While we talk | agent keeps working / agent pauses (`dialog.auto_pause_on_speak`) | keeps working |
| Findings arrive | at once / after the current sentence / panel only | after the current sentence |
| Talker model | any model of a CLI, `ollama/…`, or an API provider | the narrator CLI's weakest tier (`haiku` on Claude Code), as a warm process |
| Investigation model | the same choices | the supervisor's model |
| Summary model | the same choices | the narrator's model |

### Choosing the talker's model

The talker is the voice you hear, so a wrong answer said with confidence costs more
than a second of waiting. The models are picked the way `vc model` and
`vc review model` already pick them: the CLI's own models and `ollama/…` in one list
(*provisional* `vc talk model`). A model that fails is reported in the panel, never
swapped for another.

Recommendations, from the measurements below:

| Situation | Talker | Why |
|---|---|---|
| Default, no keys | the CLI's small model (`haiku` on Claude Code), warm | correct on every question; first words in about 1.6–1.8 s |
| A local model, with room on the GPU | `ollama/gemma4:12b` | first words in 0.23 s; one wrong verdict in six, so the analyst should check its judgements |
| Not for answers | `qwen3.5:4b`, `qwen3.5:9b` | invented details in half the answers or more |
| Investigations | the supervisor's strong model | depth matters there, not speed |

- Keep the talker loaded. A local model loaded cold took 14–42 s before its first
  word, and a talker that shares the GPU with the supervisor's local model can evict it.
- Through a subscription CLI the talker spends the agent's own limits; the panel says so.
- These rankings come from one recorded session on one machine. When you pick a model,
  VC runs a short self-test on yours (*provisional*): time to first words and a few
  questions with known answers over a canned record, and shows "fast / slow" and
  "correct / makes things up" next to the name in the list.

## How it fits the code today

- `WORK_MODES` in `core/config.py` is a pair (narrator on, supervisor mode), and
  `web/static/app.js` mirrors it. A fifth way of working needs a third value (dialog
  on) in both.
- Speech meant for VC needs its own event kind (*provisional* `USER_TALK`).
  `USER_MESSAGE` would be taken by the dialog manager (sent to the agent), the
  commentator (recorded as a correction to the task) and the TTS driver (cuts the line).
- Voice input comes back through `voice_input.enabled`, not by rewriting the gated code.
- The talker is `vc talk` (see [The conversation in text](#the-conversation-in-text)).
  `vc ask` stays the one-off question it was, and the agent may still use it.
  `supervisor.md` stays as it is.
- The TTS queue gets a protected role for the conversation; WARN and STOP can still
  cut in, and push-to-talk stops dropping them.
- Panel: a collapsible conversation strip under the top bar, raw prompts in Trace,
  no new tab.
- Controls as `vc` chat words: `vc talk on|off` and `vc talk model` are kept for the
  mode's settings and never reach the talker as words.
- In this mode proposals may be spoken while the agent works, because you chose the
  mode. Every other mode keeps the rule that only WARN and STOP are spoken mid-work.

## Stages

0. Checks that decide the order: talker latency and soft cancel (done, see
   [Measurements](#measurements)); echo in the same browser tab; Russian quality of
   candidate voices.
1. Push-to-talk conversation with VC: the talker, the conversation summary, proposals
   and consent, the protected TTS role, sentence-by-sentence speech.
2. Investigations and edits: project root on every route, files touched, the summary
   on disk, read-only sessions, the edit gate, budget.
3. Hands-free: streaming recognition, end-of-turn detection, barge-in that keeps only
   what was heard, voice commands, wake word.
4. Adapting to the person: tone presets in play, "not now", declined-proposal memory,
   repetition filter.
5. Optional hosted voice front with VC as the brain.

## Measurements

2026-11-30, Windows 11, Claude Code 2.1.328, `--model haiku` (resolved to
`claude-haiku-5-5`). The narrator profile's flags plus `--include-partial-messages`,
stream-json in and out, the environment VC's children get, with VC's hooks off. A
9k-character system prompt (a record of 59 agent steps and a conversation summary),
questions in Russian. Time is to the first text delta, counted from writing the
message (warm) or from spawning the process (fresh). Medians of four runs, range in
brackets. Script: `scripts/probe_talker.py`.

| Talker | First words | Whole reply |
|---|---|---|
| fresh `claude -p` per question | 3.62 s (2.90–4.79) | 3.97 s (3.48–5.51) |
| fresh, `--effort low` | 2.67 s (2.10–3.33) | 3.42 s (2.49–4.00) |
| warm process, turns 2–5 | 1.61 s (0.79–2.69) | 2.13 s (1.15–3.30) |
| warm, `--effort low` | 1.69 s (1.37–1.75) | 1.98 s (1.67–2.36) |
| warm, `MAX_THINKING_TOKENS=0` | 2.28 s (0.79–2.94) | 2.31 s (1.03–2.96) |
| warm, `claude-haiku-4-5-20251001` (what the narrator profile pins) | 1.79 s (1.60–3.87) | 2.21 s (2.05–4.40) |
| Ollama `qwen3.5:4b`, warm, `reasoning_effort: none` | 0.11 s (0.10–0.12) | 0.38 s (0.28–0.65) |

- Through the CLI both Haikus thought on almost every turn (Haiku 5.5: 46–491
  thinking tokens; Haiku 4.5: 137–342), and for Haiku 5.5 neither `--effort low` nor
  `MAX_THINKING_TOKENS=0` stopped it. The turns without thinking gave first words in
  about 0.8 s.
- In the probe the summary sat in the system prompt, fixed at spawn. In partner mode
  it changes every turn, so it has to travel in the user message, and the running
  conversation grows by that much until the restart. Not measured.
- Haiku's five warm answers were all correct about the record. `qwen3.5:4b` invented
  details in three of four (a 60th step, files 48 and 49 after 59, "all tests fail"
  when 19 of 59 passed), and loading it cold took 42 s. It is fast enough for
  acknowledgements, not for answers.

Other local models, the same record and six questions, warm, `reasoning_effort: none`.
Answers were checked by hand against the record; this is a smoke test, not an eval.

| Model | First words | Whole reply | Cold load | Answers with a factual error |
|---|---|---|---|---|
| `gemma4:12b` | 0.23 s (0.20–5.68) | 0.56 s (0.42–5.91) | 21.7 s | 1 of 6: "all going to plan" with 40 of 59 tests failing |
| `gemma4:e4b` | 0.72 s (0.06–5.81) | 0.88 s (0.31–6.22) | 22.0 s | 1 of 6: "most tests passed" |
| `qwen3.5:9b` | 0.36 s (0.29–0.41) | 2.96 s (1.65–5.38) | 14.0 s | 3 of 6: a 60th step, "a hundred files", "from the eleventh" |
| `qwen3.5:4b` (above) | 0.11 s (0.10–0.12) | 0.38 s (0.28–0.65) | 41.8 s | 3 of 4 |

For comparison, Haiku 4.5 got every answer right but gave one rough figure (60 % for
68 % failing).
- Inference, speech synthesis not timed: on the Claude CLI paths the first words
  alone take about 1.6 s, so with synthesis on top a spoken reply comes later than
  the 1.5 s a voice agent is usually held to, and the first thing heard has to be a
  cached acknowledgement.

**Soft cancel works.** A `{"type":"control_request","request_id":…,"request":{"subtype":"interrupt"}}`
line on stdin (the format the CLI itself uses for its SDK) was tried four times; in
one the reply had already finished. In the other three: `control_response` success,
then a `result` with subtype `error_during_execution` 0.01 s later, the process still
running, and the next turn answered normally with first words in 0.95–1.24 s.

- The conversation keeps the text generated up to the cut: asked afterwards, the model
  quoted it word for word. Generation runs ahead of speech, so that is more than the
  user heard, and VC has to tell the model where the user stopped listening.
- `LiveClaude` kills the process on a cut turn today; it doesn't have to.
