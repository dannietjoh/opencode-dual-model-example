# OpenCode Dual-Model Example

Example repository demonstrating a dual-model OpenCode workflow for game development
(two local Strata servers, one big-context "brain" and one small-context "worker").

## The setup

Two local Strata servers serve two quantizations of the same 35B model:

| Provider | Model | Role | Context / Output |
| --- | --- | --- | --- |
| `strata-18080` | `qwen4-35b-a3b-gsq-rco-iq3_s` | Main "brain": architecture, gameplay code, reviews | 262k / 32k |
| `strata-18081` | `qwen4-35b-a3b-gsq-rco-iq3_xxs` | Fast "worker": small parallel tasks | 65k / 8k |

## Agents (`.opencode/agents/`)

- **coder** (primary + subagent, on 18080) — lead implementation. Project default agent.
- **sidekick** (subagent, on 18081) — small, well-scoped parallel work (UI polish, docs, balancing).
- **reviewer** (subagent, on 18080) — read-only diff reviewer; may run `git` commands but cannot edit.

## Using it

1. Open this folder with OpenCode. The `coder` agent is the default.
2. Run parallel work in one session:
   > "Use the sidekick subagent to draft the inventory UI while you implement the combat loop."
3. Or run two session tabs: switch one with `/models` to the 18081 model for independent tasks.
4. Review changes:
   > "Use the reviewer subagent to review my current changes."

## Rules for parallel work

- See `AGENTS.md` for shared context and conventions.
- Keep concurrent tasks in different modules/files; use a git branch per task.
- Remember both models share one PC's hardware — heavy parallel work slows both down.