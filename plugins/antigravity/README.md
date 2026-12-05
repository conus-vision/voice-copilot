# Voice Copilot for Antigravity

A second model narrates what the agent does, reviews it, and passes on what you say
mid-turn. One plugin covers the `agy` CLI, the Antigravity IDE and app, and the
Antigravity extension for VS Code: they share one plugin folder and one hook system.

It needs the `voice-copilot` package on this machine, and installs with it:

```
pipx install voice-copilot
voice-copilot setup
```

By hand: `agy plugin install <path to this folder>`.

Type `vc` as the whole message for the list of commands. Antigravity can only stop a
message from reaching the model by ending the run with an error, so the answer to a
`vc` command is shown as an error line. That is the answer, not a failure.

## What it does on your machine

- Five hooks run `voice-copilot-hook antigravity`: at the start of a session, before
  each model call, before and after each tool call, and when a turn ends. Each sends
  that event to the Voice Copilot companion on `127.0.0.1` and prints its reply.
- A hook that cannot reach the companion prints nothing and exits 0, and so does the
  hook command itself when `voice-copilot-hook` is missing (`|| exit 0`). Before agy
  1.5.25 Antigravity refused a tool call whose hook failed, so the plugin never lets one fail.
- It only ever refuses a tool call: when you paused the agent, sent it a message, or
  Supervisor+ held a dangerous command. It never approves one in your place.
- It reads the session's transcript file, which the hook names, for the agent's words
  and for what its tools printed. Antigravity's hooks carry neither.
- Voice Copilot runs no model through your Antigravity login unless you pick
  Antigravity CLI as the narrator or the supervisor yourself.

Turn it off with `vc off` (this session) or `vc off all`; remove it with
`agy plugin uninstall voice-copilot`.
