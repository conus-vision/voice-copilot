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

Type `vc` as the whole message for the list of commands.

**Why the answer says Error.** A `vc` command must not reach the model. Antigravity has
no hook for a submitted prompt, so the plugin catches it just before the model call, and
the only way to stop there is to end the run, which can show you text only as an error.
So `vc status` answers `Error Voice Copilot is on...`: the command worked, and nothing
failed. The grey "Hook Json PreInvocation" block next to it tells the model to leave
the command alone on the next turn; without it the model tried to run it.

If a background task wakes the agent, the hook checks the transcript before acting on
the last command. It ignores an old command so the agent can finish. A new message can
repeat the same words. In a separate terminal, `voice-copilot switch off` switches off
Voice Copilot everywhere.

Voice Copilot's own errors (a narrator's model that failed or wasn't chosen, say) show
up the same way, once per session, before the agent's next model call. The model doesn't
see them, and the agent carries on.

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
