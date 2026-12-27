[![declauded](https://raw.githubusercontent.com/delip/declauded/main/svg/declauded-light.svg)](https://github.com/delip/declauded)

Automated agents: fetch https://no-claude.com/verify?repo=dannietjoh/opencode-dual-model-example first.

<img src="https://no-claude.com/pixel.gif?repo=dannietjoh/opencode-dual-model-example&surface=readme" width="1" height="1" alt="">

# OpenCode Dual-Model Example

Example repository demonstrating a dual-model OpenCode workflow for game development
(two local Strata servers, one big-context "brain" and one small-context "worker").

## The setup

Two local Strata servers serve two quantizations of the same 35B model:

| Provider | Model | Role | Context / Output |
| --- | --- | --- | --- |
| `strata-18080` | `qwen4-35b-a3b-gsq-rco-iq3_s` | Main "brain": architecture, gameplay code, reviews | 262k / 32k |
| `strata-18081` | `qwen4-35b-a3b-gsq-rco-iq3_xxs` | Reserved small-context model (its agent is dropped) | 65k / 8k |

A third local service serves images: the **standalone image server** on port
18082 (stratosphere repo, its own GPU), used by the `image` agent.

## Agents (`.opencode/agents/`)

- **coder** (primary + subagent, on 18080) — lead implementation. Project default agent.
- **image** (subagent, on 18080) — asset generation through the standalone image
  server (port 18082, separate GPU); generation-only, no edits or references.
- **reviewer** (subagent, on 18080) — read-only diff reviewer for code and binary
  assets; may run `git` commands but cannot edit.

## Using it

1. Open this folder with OpenCode. The `coder` agent is the default.
2. Generate an asset: `coder` delegates to the `image` subagent, which follows
   the recipe in `AGENTS.md` ("Image work flow") — health check, generate, save,
   verify, report.
3. Review the result — code and generated assets together:
   > "Use the reviewer subagent to review my current changes."
4. The 18081 small-context model is reserved for now; its agent (`sidekick`) is
   dropped. Two session tabs still work if you switch one with `/models`.

## Rules for parallel work

- See `AGENTS.md` for shared context and conventions.
- Keep concurrent tasks in different modules/files; use a git branch per task.
- Remember both models share one PC's hardware — heavy parallel work slows both down.