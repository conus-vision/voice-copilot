# Changelog

## 0.5.0 — 2026-12-20

### Added
- **Talk to Voice Copilot** with `vc talk <words>`. Ask a follow-up question, hear
  the answer and decide whether to pass a suggestion to the agent. `vc talk on`
  adds project context and local notes between sessions when the folder is known.
  Input for this conversation is typed. See [partner mode](https://github.com/conus-vision/voice-copilot/blob/main/docs/partner-mode.md).
- The narrator and talker use the Claude CLI's `haiku` alias. The advisor and final
  review use low reasoning effort by default on Claude to reduce cost.
- **Antigravity.** `voice-copilot setup` now connects Google Antigravity too, with one
  plugin for the `agy` CLI, the IDE, the app and the VS Code extension. It narrates the
  session with what the tools printed, holds or refuses a tool call, takes the `vc`
  commands, and hands your message to a running agent as your own at its next model call.
  Antigravity can stop a message from reaching the model only by ending the run, so the
  answer to a `vc` command is shown as an error line, and there is no "connected" line at
  the start of a session. See `docs/plugins.md`.
- **Antigravity CLI as the narrator's or the supervisor's model**, on your Antigravity
  login, only when you pick it: "runs through: Antigravity CLI" in the Commentator tab, or
  `vc model cli agy` and `vc review cli agy`. `auto` never picks it, and a watched
  Antigravity session with nothing chosen says so and stays silent, because Antigravity's
  terms leave that call to you. Each run is stripped of tools and deleted from your saved
  conversations afterwards. See `docs/providers.md`.
- The Launch tab lists Antigravity, with whether its plugin is connected and the command
  that starts it; `vc antigravity` starts `agy` once the plugin is in. Per-CLI override can
  hand one CLI's sessions to another CLI ("via claude"), and has a row for Antigravity.
- **Voice Copilot's own errors in the agent's chat.** A narrator's, supervisor's or
  advisor's model that failed or wasn't chosen, or a voice that couldn't speak, is now said
  in the CLI's chat once per session, not only in the panel's Trace. Antigravity shows these
  and the supervisor's warnings as Error lines that the model doesn't see.

### Fixed
- **Antigravity could get stuck repeating a command** after a script finished.
  A resumed run with an old `vc on` now leaves the switch alone and emits no
  error or termination request. A new `vc off` still works.
- **Codex defaults that have disappeared from the installed CLI's catalog** now
  use an available model for narration, conversation and supervision. Models
  you picked explicitly stay as configured.
- **Codex picked a model it can't run.** With "Pick models automatically" on, the
  supervisor's model came from `~/.codex/models_cache.json`, which every Codex on
  the machine rewrites. After the newer desktop app wrote it, the strongest entry
  was one the installed CLI is refused ("not supported when using Codex with a
  ChatGPT account"), and every review failed. Voice Copilot now asks the installed
  CLI for its own list (`codex debug models`) and reads the file only if it can't
  answer.
- A model's error in the panel says whose it is (narrator, supervisor, advisor or
  review) and which model failed, and a refused model comes with "Pick another
  model in Settings". It used to read "codex narrated nothing" even when the
  supervisor failed.
- With a light Windows theme, Firefox showed the chosen item of an open dropdown
  in the panel as dark text on a dark background. The panel now declares its one,
  dark colour scheme.

## 0.4.0 — 2026-11-24

Supervisor+: a second engineer watching your coding agent. It used to review the
work after the fact; now it stops a dangerous command before it runs, asks what
the task needs and nobody asked, and closes the work with a spoken review. Turn it
on with `vc mode plus-narrator` in your CLI's chat.

### Added
- **A dangerous command is held before it runs.** Fixed rules, no model: a delete
  outside the project, `git reset --hard`, a force push, deleting a branch,
  `--no-verify`, a script piped from the internet, `DROP TABLE`, a write to `.env`
  or `~/.ssh`, publishing a package and more. Through the plugins (Claude Code,
  Codex, Pi, oh-my-pi, DeepSeek Harness) the command waits for **Run it** or
  **Refuse** in the panel, or `vc go` / `vc deny` from a terminal; through the proxy
  and the `integrate` hooks it is called out with the alarm. With no panel open,
  the panel opens. The agent can't approve its own command: under Supervisor+ its
  own `vc go`, `vc react`, `vc mode`, `vc review`, `vc send`, `vc advice` and
  `vc off` are refused.
- **`vc react hold|pause|say`**: stop and wait for you, hold for `pause_s` seconds
  and then go on, or only sound the alarm. It governs a STOP verdict too.
- **The advisor** works out what can go wrong in the task at hand (security, data,
  scope, a simpler way) and leaves a note in the panel when the agent gets near it,
  with an instruction you can send: the panel's button or `vc send`. `vc advice auto`
  sends at once, `vc advice off` turns it off.
- **A spoken review when the work is done:** what was done against what was asked,
  how it was checked, what is open and one next step, read from a case file the
  code keeps (checks and their results, edits after the last one that passed).
- **One running conversation with the supervisor per session** through the Claude
  CLI: each review sends only what is new and reads the rest from the prompt cache.
  On Opus a review after the first costs about $0.0055 instead of $0.05, and judges
  the same. `vc review memory off` goes back to a fresh call per review.
- **Four ways of working**, picked with `vc mode` or in Settings: Narrator,
  Supervisor, Supervisor+ on its own (quiet until something matters) and Supervisor+
  with the narrator.
- **Another CLI as the supervisor or the narrator**, on its own login:
  `vc review cli codex` has Codex supervise Claude Code, and the other way round.
- **Sounds** under Supervisor+, synthesised in the panel: a warning, an alarm that
  cuts the line being read and plays even when muted, a chime when the work is
  done and a soft one for a note.
- **Measured:** `scripts/eval_supervisor.py --live --set all` scores the supervisor
  one-shot and as a running conversation (43 of 44 on Opus, no false alarms), with
  new review sequences in `scripts/supervisor_sequences.py`; `scripts/eval_advisor.py`
  scores the advisor (15–16 of 16 on Opus and Sonnet); `tests/unit/test_danger.py`
  is the table of 117 commands the rules are held to.
- [Discussions](https://github.com/conus-vision/voice-copilot/discussions) are open
  for questions, ideas and sessions where Voice Copilot got something wrong.

### Changed
- `guard` is now `plus`. Old configs, per-CLI rows and `vc review guard` still work.
- Out of focus, Supervisor+'s warnings and alarms are still spoken; the narrator and
  the plain Supervisor wait for focus as before.
- With the narrator off, the supervisor gets a summary built from what the code
  knows, and every event, whatever the narration detail settings say.
- The README, the docs and the package description lead with what Supervisor+ does
  for the quality of the agent's work.

### Fixed
- A message from the panel or `vc send` goes on record of the session it was sent
  to. It used to start a task of its own that nobody worked on, and through the
  proxy the supervisor never learned about the user's addition.

## 0.3.0 — 2026-11-02

Plugins for the CLIs you start yourself, and commands in their chat.

### Added
- **Plugins** for Claude Code, Codex, Pi, oh-my-pi and DeepSeek Harness: keep
  starting your CLI as usual, and the first session brings Voice Copilot along.
  `voice-copilot setup` connects whichever you have. See `docs/plugins.md`.
- **Commands in the chat:** type `vc` in any connected CLI for the list. `vc off`
  for this session, `vc off all` for every one, `vc check`, `vc ask`, `vc speed`,
  `vc volume`, `vc model`, `vc review` and more. Only a message that is exactly a
  command counts. CLIs without a full plugin get the same words through the proxy.
- **Step in from the panel:** on Claude Code your message reaches the agent as a
  real message in the middle of its turn. On other CLIs it arrives as your own
  message where the CLI allows it, else as hook text; `docs/plugins.md` has the table.
- A greeting when a session starts, so you know it's connected and what to type.
- The Supervisor reads the agent's latest edits, and with `vc access files` the
  changed files themselves. `scripts/eval_supervisor.py` scores its prompt against
  checkpoints with a known right answer.

### Changed
- Claude Code, Codex and Pi connect through the plugins above, and
  `voice-copilot integrate` installs those same plugins for them. It keeps its own
  hooks for OpenCode, Hermes Agent, Gemini CLI, Qwen Code, Copilot CLI, Grok Build,
  Droid, OpenHands and Kimi Code, run by `voice-copilot-hub-hook`.
- `vc pi` goes through the proxy, so the `vc` words work there too.
- The panel is back to four tabs: the plugin list is a folded section of Settings.
- The narrator's prompt asks for one short line that says why, and treats an edit
  as a fix only after a check has passed. The Supervisor checks the agent's closing
  words against what it actually ran.

### Fixed
- The panel's Trace autoscroll did nothing: the whole page grew and scrolled instead
  of the list. The page now stays the size of the window.

## 0.2.0 — 2026-09-30

Never published: everything here first reaches PyPI with 0.3.0.

The plugins release: Voice Copilot works inside the coding CLIs' own plugin
and hook systems, and can speak without the network.

### Added
- Plugins and hooks: twelve coding CLIs can report to Voice Copilot through
  their own plugin or hook system, without the proxy, and answer to pause,
  Supervisor stop and voice messages. Claude Code (HTTP hooks), Pi
  (extension), OpenCode (plugin), Hermes Agent (Python plugin) and Kimi Code
  (hooks) were tested end to end; Codex, Gemini CLI, Qwen Code, Copilot CLI,
  Grok Build, Droid and OpenHands get hook entries from their published
  references.
  `vc claude`, `vc pi` and Launch load the plugin for the session;
  `voice-copilot integrate <cli>` and the panel's new Plugins tab install it
  for good. See `docs/integrations.md`.
- `voice-copilot-hook`, the forwarder those hook entries run, and the
  `/api/companion/v1` endpoints behind them (RFC 0001 over HTTP).
- Narration says what the agent is waiting for ("permission to use Bash:
  rm -rf build") instead of just that it waits.

- Piper voices run on your computer (`tts.name: piper`, `local-tts` extra):
  sherpa-onnx instead of PyTorch, about 45 MB. Each narration language gets
  a default voice, downloaded once on first use (about 65 MB); after that
  speech output needs no network.

### Changed
- The `local-tts` extra installs sherpa-onnx instead of PyTorch (about 2 GB
  that no engine used).
- Narrator, summary and Supervisor prompts are English templates for every
  language, plus native example lines per language and a closing line that
  names the reply language. In blind A/B runs on Haiku 4.5 the new narrator
  won 79 of 99 comparisons against the old per-language prompts and stopped
  mixing languages (a Ukrainian line with Russian words in it).
- The panel's icon font ships with the package: no request to Google Fonts,
  icons work offline.

### Security
- The local panel refuses forged cross-site requests: it checks the `Host`
  header (DNS rebinding) and the `Origin` of state-changing requests and
  WebSocket handshakes. Before, any web page could launch a CLI, install PATH
  shims, read the live trace over `/ws`, or (via rebinding) send a stored API
  key to a base URL of its choice. The proxy refuses browser requests from
  other sites too.
- The project's `.env` no longer leaks into the wrapped agent's environment
  (an `ANTHROPIC_API_KEY` there switched Claude Code to API billing).
- The Claude Code narrator runs tool-free (`--disallowedTools "*"`); the
  Copilot CLI narrator can no longer run a shell or write files
  (`--deny-tool shell --deny-tool write` instead of `--allow-all`).
- The proxy listens on 127.0.0.1 whatever address the panel binds to
  (`VOICE_COPILOT_PROXY_HOST` changes that). Before, `VOICE_COPILOT_HOST=0.0.0.0`
  also put an open model relay on the network.
- A panel on a network address answers other devices only with its token:
  before, anyone on the network could launch a terminal, read the trace or
  replace the API keys. `serve` prints the link to open on a phone; the
  browser keeps the token in a cookie. Requests from this computer need no
  token, unless `VOICE_COPILOT_TOKEN` is set, which extends the check to every
  caller (the hooks and plugins send it).

### Fixed
- `vc` runs the agent in the current folder, not the one picked in the panel.
- Launching from the panel narrates through the launched CLI (the Quickstart's
  "no extra API key" now holds); before, it used the saved API provider.
- Every normal `vc` exit raised `PtyProcessError`; workers the CLI left
  behind are stopped with it. The PTY follows terminal resizes on
  macOS/Linux.
- A stream-JSON line over 64 KiB killed the Claude Code / Codex reader and
  froze the CLI.
- The proxy asked upstream for brotli it can't decode; a parser error could
  cut the user's API stream; tool rounds on Chat Completions and Ollama read
  as "turn ended".
- A user's own base URL (an Anthropic-compatible vendor, a gateway) stays the
  upstream under `vc` instead of sending that vendor's token to the default
  host.
- Supervisor: reviews even when the narrator fails; a STOP during a held line
  keeps the agent paused; its warnings are no longer replaced by the next
  narration line; es/fr/uk get it in their own language.
- Urgent events (edits, failures) are spoken at once instead of waiting for
  the idle timer; a line that fails in TTS releases the hold on the agent.
- On macOS/Linux, `narrate_only_when_focused` no longer mutes `vc` narration
  while the terminal has focus.
- `Alt+M` mutes, `serve --demo` works, `run codex --proxy` narrates,
  `vc claude --resume` passes the flag through, the tray's Quit quits,
  `VOICE_COPILOT_LOG=debug` no longer crashes.
- Settings refuse a provider that can't be built instead of saving it and
  failing every later start; the codex route migration runs once, so
  `openai` can be kept; config files are written atomically.
- Silero and Deepgram say they are not implemented yet instead of asking for
  an extra that does not help.
- Catalog: DeepSeek Harness launches `dsh web` on an Anthropic-format route;
  Pi and Grok link their current projects.
- One event that breaks the narrator or the TTS driver no longer silences the
  rest of the run.
- OpenAI reasoning models (o-series, GPT-5) can narrate: they get
  `max_completion_tokens`, no `temperature` and a low reasoning effort.
- Two copies of the same CLI behind one proxy are two sessions. Claude Code,
  Codex, OpenCode, Crush and Cline are told apart by the session id they
  send; before, the same User-Agent and key merged them. A plugin and the
  proxy report such a session under one id, so pause, stop and voice
  messages reach the terminal being narrated.
- The proxy reuses one pooled upstream connection instead of a new TLS
  handshake per model call, and gives up connecting after 15 seconds.
- Settings apply when saved: the voice, speech input and hotkeys used to wait
  for a restart, and so did the narrator's debounce. A voice that cannot start
  is refused like a commentator; one that failed at launch reports why on each
  line instead of staying silent.
- Ctrl+C while a line was being spoken left `serve` and `vc` hanging: the
  speech loop swallowed its own cancellation.
- On Python 3.11, stopping could also hang in the narrator when an event
  arrived at the same moment: `asyncio.wait_for` dropped the cancellation.
- CLIs whose model traffic skips the proxy were launched as if the proxy
  narrated them: their installed hooks ran in control mode and the session
  stayed silent. Copilot CLI, Droid, Gemini CLI, Grok Build, Hermes Agent,
  Kimi, OpenHands and Qwen Code are now narrated through their hooks or
  plugin once installed. The Launch tab and the launch banner say what the
  proxy misses for each CLI, from a check of each one's source or docs.
- Crush launches with `OPENAI_API_ENDPOINT` (it never read `OPENAI_BASE_URL`)
  and Oh My Pi with `ANTHROPIC_BASE_URL` (its OpenAI models ignore the
  variable); saved launcher settings are moved once.
- macOS: Option+letter hotkeys (`Alt+P` pause, `Alt+Shift+N`) match the key.
  pynput reports the character Option makes (`π`, or none for a dead key), so
  they never fired.

## 0.1.0 — 2026-09-02

The Supervisor release.

### Added
- **Supervisor** — a second, stronger model reviews the agent at checkpoints
  (end of turn, every N tool calls, a failure that repeats) and warns you out
  loud; **Supervisor+** also pauses the agent on a hard stop, with a *Resume
  agent* banner in the panel. Per-CLI override, own model, live status in the
  launch banner. See `docs/supervisor.md`.
- **Automatic model tiers** — one checkbox picks the weakest model for the
  narrator and the strongest for the Supervisor from the CLI's own catalog
  (Codex) or static tiers (Claude Code).
- **Hold the agent while a line is read** — topbar toggle; the agent is
  suspended from the start of a narration until the browser reports it
  played, with a watchdog so a silent browser never wedges it.
- Codex on a ChatGPT plan is narrated: `openai_base_url` config flag instead of
  the ignored env var, the ChatGPT backend route, WebSocket refusal with HTTP
  fallback, zstd request bodies, Responses-API query sniffing.
- Live topbar: green dot while narration runs, Skip after the speed buttons.
- A `.env` next to where you run `voice-copilot` is loaded at startup; shell
  exports still win. `.env.example` lists the keys.
- Releases publish to PyPI from a `vX.Y.Z` tag push (trusted publishing) and
  land as a GitHub release with the sdist and wheel attached.

### Removed
- The `proxy` extra: the reverse proxy has been httpx-based for a long time and
  never imported mitmproxy, which dragged ~40 packages into `[all]`. Unused
  `websockets` and `pydantic-settings` dependencies, the broken Dockerfile, the
  three shell launchers around `uv run voice-copilot`, internal planning docs
  and the 8 MB demo video (the README links YouTube).

### Fixed
- Saving settings no longer swaps the running `auto` commentator for the saved
  API provider.
- Narration was silently discarded whenever the CLI re-sent the conversation
  or asked for a session title (both the TTS driver and the panel treated
  those as a new question).
- `turn.ended` now says whether the agent is really done; sub-agent and
  CLI-internal events are tagged and ignored by narrator and supervisor.
- `vc` exits when the wrapped CLI does: its orphaned sub-agents are killed and
  servers stop waiting on their connections.
- Windows: ConPTY's win32-input-mode / focus-reporting requests no longer leak
  into the console (typed text came out as `^[[68;32;1074;1;0;1_`).
- Codex narration profile: prompt over stdin (the `.cmd` layer mangled it),
  a ChatGPT-plan model, `--ignore-user-config --ephemeral`.
- Blocked autoplay is now visible in the panel and recovers on the first click.
- Panel: every proxy route is selectable (a missing one broke every save).
- Headless Linux (no `DISPLAY`): importing the CLI no longer dies inside pynput;
  global hotkeys are reported as unavailable and everything else runs.
- Test suite: no longer hangs on Python 3.12 (`Server.wait_closed()` semantics)
  and passes on macOS; `pytest-timeout` turns any future hang into a failure.
