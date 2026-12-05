# Providers

All of TTS, STT and commentator LLM are loaded by name from a registry. To add
a new backend, drop a module under `src/voice_copilot/providers/<kind>/`,
decorate the class with `@register("<kind>", "<name>")`, and add a side-effect
import to the package `__init__.py`.

## TTS

| Name          | Install              | Format | Notes                                    |
| ---           | ---                  | ---    | ---                                      |
| `edge-tts`    | default              | mp3    | Free Microsoft Azure voice. Needs Internet. |
| `piper`       | `[local-tts]`        | wav    | Runs on your computer through sherpa-onnx (no PyTorch). The first line in a language downloads its voice once, about 65 MB. See below. |
| `silero`      | none                 | wav    | Not implemented yet (the name is reserved; selecting it reports so). |
| `openai`      | default              | mp3    | `OPENAI_API_KEY`. `gpt-4o-mini-tts`.     |
| `elevenlabs`  | `[elevenlabs]`       | mp3    | `ELEVENLABS_API_KEY`.                    |

### Piper voices

Each narration language has a default voice from the
[sherpa-onnx model release](https://github.com/k2-fsa/sherpa-onnx/releases/tag/tts-models):

| Language | Voice | Sample rate |
| --- | --- | --- |
| English | `en_US-lessac-medium` | 22 kHz |
| Spanish | `es_ES-davefx-medium` | 22 kHz |
| French | `fr_FR-siwis-medium` | 22 kHz |
| Ukrainian | `uk_UA-lada-x_low` | 16 kHz |
| Russian | `ru_RU-irina-medium` | 22 kHz |

Each was checked by transcribing its speech back with Whisper. The
`uk_UA-ukrainian_tts-medium` voice in the same release does not work here: it
reads letters, and sherpa-onnx feeds it phonemes. Options go in `tts.options`:

```yaml
tts:
  name: piper
  options:
    voices: {en: en_US-amy-medium}  # any vits-piper-* name from the release
    voice: /path/to/vits-piper-folder  # or one unpacked folder for every language
    speaker: 0        # voices with several speakers
    speed: 1.0
    threads: 2
    download: true    # false: only use folders already in voices/
```

Voices keep the license of their training data; the model card in each
folder names it.

## STT

| Name                 | Install        | Notes                                             |
| ---                  | ---            | ---                                               |
| `openai-whisper-api` | default        | `OPENAI_API_KEY`. Default — free-tier OK.         |
| `faster-whisper`     | `[local-stt]`  | Local CTranslate2 build. Works fully offline.     |
| `deepgram`           | `[deepgram]`   | Not implemented yet (the name is reserved; selecting it reports so). |

## Commentator LLM

The commentator has two modes (`commentator.mode`):

- `auto` (default) — narrate through the **same CLI you launched with `vc`**,
  using its own login. No extra keys. The `auto` provider shells out to the CLI
  with a per-CLI narration profile (`commentator/cli_profiles.py`); with
  `auto_tier_models: true` it picks the weakest model of that CLI for the
  narrator and the strongest for the Supervisor.
- `api` — call one of the API providers below, configured under
  `commentator.provider`. Also what `voice-copilot serve` / `run` use when no
  CLI is being wrapped.

| Name             | Install   | Notes                                                              |
| ---              | ---       | ---                                                                |
| `auto`           | default   | Reuses the launched CLI (Claude Code, Codex, Copilot CLI, …). No key. |
| `anthropic`      | default   | `ANTHROPIC_API_KEY`. Default: `claude-haiku-5-5`.         |
| `openai`         | default   | `OPENAI_API_KEY`. Default: `gpt-4o-mini`.                          |
| `openai-compat`  | default   | Any OpenAI-shaped server at `OPENAI_COMPAT_BASE_URL` (Ollama, LM Studio; default `http://127.0.0.1:11434/v1`). Optional `OPENAI_COMPAT_API_KEY`. Default model: `llama3.1`. Pick a non-reasoning model — reasoning models put the text in `reasoning` and leave `content` empty. |
| `github-copilot` | default   | Copilot's OpenAI-compatible endpoint. Token from `GITHUB_COPILOT_TOKEN` (keychain or env), `gh auth token`, or the local Copilot `hosts.json`. Default: `gpt-4.1-mini`. |
| `copilot-cli`    | default   | Shells out to the `copilot` binary (GitHub Copilot CLI), which manages its own auth. Default: `gpt-5-mini`. Superseded by `auto` for `vc copilot`. |

Per-CLI overrides live under `commentator.per_cli.<cli>` (mode, provider,
supervisor mode, and `narrator_cli` / `supervisor_cli`: another CLI that runs that CLI's
narrator or supervisor, on its own login; the panel offers it as "via codex" and the like). See [supervisor.md](supervisor.md) for the Supervisor's own
model and modes.

### Antigravity CLI

`agy` can run the narrator or the supervisor on your Antigravity login, but only when you
name it, and for each of them separately: "Narrator runs through" or "Supervisor
runs through" in the Commentator tab, or `vc model cli agy` and `vc review cli agy`. `auto`
never picks it, also while the session being watched is Antigravity's own: Voice Copilot then
says that nothing is chosen and stays silent. Naming it for the narrator does not put the
supervisor, the advisor or `vc talk` on it: those say the same until named too.

To choose for Antigravity sessions only, use Per-CLI override, row `antigravity`: "via
claude", "via agy" and the like for the narrator, and Supervisor via. The other CLIs keep
their settings.

The reason is Antigravity's terms. They allow "using the Antigravity CLI in headless mode" and
calling it "as a tool or subagent from another harness", and forbid "repurposing the
Antigravity harness to act as a raw model proxy for an external agent loop or inference
backend". A narrator sits between the two, and a breach can suspend your Antigravity access,
so the choice is yours to make.

What a call does (`commentator/agy_call.py`, checked on agy 1.5.19 to 1.5.25):

- The prompt goes in on stdin as stream-json, since `-p` takes it only as an argument.
- The system prompt is a custom agent's file in a temp folder of Voice Copilot's own. `agy`
  then answers as a narrator and not as a coding assistant, with about 12 k tokens of its own
  preamble on every call (19 k without the agent file). That is the price of each line.
- `toolPermission: "strict"` and deny rules for commands, files, URLs and MCP: a headless run
  cannot ask, so every tool call is refused. The session text it reads can't make it act.
- `agy` saves every run among your conversations, half a megabyte each. Voice Copilot deletes
  each of its own runs by id once it has the answer. One cut off by a crash stays:
  `agy conversations list`.
- No model is named by default: the ids differ by plan. `vc model` lists what yours offers.
  The list on the test machine also had Claude models; only Gemini ones were called from here.
- `agy` updates itself when run, also from here.

## Secrets

Keys are read in this order:

1. Process environment — shell exports, or a `.env` next to where you run
   `voice-copilot` (loaded at startup, never overriding real exports; see
   `.env.example`).
2. OS keychain via `keyring` under service `voice-copilot`.
3. Unset → provider constructs without a key; will fail on first call.

Known names: `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `DEEPGRAM_API_KEY`,
`ELEVENLABS_API_KEY`, `OPENAI_COMPAT_API_KEY`, `GITHUB_COPILOT_TOKEN`.

Write keys through the settings page — values never leave the server back to
the browser, only `{name: is_set}` flags.

## Testing a provider

`POST /api/providers/test {kind, name, options}` runs a cheap probe:

- **llm** — streams `"ping"` → returns the first delta.
- **tts** — synthesises `"ok"` → returns the byte count.
- **stt** — constructs the provider (no audio probe yet).

The settings page has a **Test** button per provider that uses this endpoint.

## Proxy routes (external CLIs)

When you run `voice-copilot proxy` (or any command with `--proxy`, or `vc`),
the reverse-proxy exposes these paths for external CLIs to point at via
`*_BASE_URL` env vars:

| Proxy path         | Env var                    | Upstream                            | Parser        |
| ---                | ---                        | ---                                 | ---           |
| `/anthropic/*`     | `ANTHROPIC_BASE_URL`       | `api.anthropic.com`                 | Anthropic SSE |
| `/openai/*`        | `OPENAI_BASE_URL`          | `api.openai.com`                    | OpenAI SSE    |
| `/openai-chatgpt/*`| `OPENAI_CHATGPT_BASE_URL`  | `chatgpt.com/backend-api/codex`     | OpenAI SSE (Codex on a ChatGPT plan) |
| `/openrouter/*`    | `OPENROUTER_BASE_URL`      | `openrouter.ai/api`                 | OpenAI SSE    |
| `/groq/*`          | `GROQ_BASE_URL`            | `api.groq.com/openai`               | OpenAI SSE    |
| `/mistral/*`       | `MISTRAL_BASE_URL`         | `api.mistral.ai`                    | OpenAI SSE    |
| `/deepseek/*`      | `DEEPSEEK_BASE_URL`        | `api.deepseek.com`                  | OpenAI SSE    |
| `/ollama/*`        | `OLLAMA_BASE_URL`          | `127.0.0.1:11434`                   | OpenAI SSE on `/v1/*`, native NDJSON on `/api/chat` |
| `/opencode-zen/*`  | `OPENCODE_ZEN_BASE_URL`    | `opencode.ai/zen/v1`                | OpenCode Zen  |
| `/gemini/*`        | `GEMINI_BASE_URL`          | `generativelanguage.googleapis.com` | _pass-through_ |

Only `api.anthropic.com` is intercepted on the Anthropic side: Claude Code via
Bedrock, Vertex or Azure Foundry uses other base-URL env vars and is not
narrated.

Gemini's stream format is not OpenAI/Anthropic-shaped, so today we forward
the bytes without narration — it still works for your CLI, you just won't
hear what it's doing. A Gemini parser can land as a separate change.

### Sessions

A client that sends a session id with each request gets one session per
id: Claude Code (`X-Claude-Code-Session-Id`), Codex (`session-id` and the
`session_id` in its turn metadata, so sub-agents join their parent), OpenCode
and Crush (`x-session-id`), Cline (`X-Task-ID`). Two terminals running the
same CLI with the same key are two sessions. When the CLI's plugin reports
the same session (see `integrations.md`), both use one id: the proxy narrates,
and the plugin carries pause, stop and voice messages to that terminal.

Any other client gets one session per `(user-agent, authorization-prefix)`
pair.

The panel header has a dropdown to pick which session to narrate. Events
from the others still appear in the feed but are not spoken. Sessions live
in memory. One that has been quiet for 30 minutes is dropped when a new one
appears, and gets its old id back if it returns.
