# Project: OpenCode Dual-Model Example Game

Shared context for every OpenCode session and subagent in this project.

## Overview

<!-- One paragraph: what the game is, genre, target platform, engine/language. -->

## Architecture

- `src/` — all game code (ESM modules, no dependencies yet)
- `src/gameplay/` — gameplay entities and systems (e.g. `player.js`)
- `src/docs/` — design and balancing docs (e.g. `balancing.md`)
- `dt` is in **seconds** everywhere; positions are arena pixels (800×600 default arena)

## Conventions

- Keep the game runnable at every step; prefer small, focused commits.
- <!-- Add your language/style/test conventions here. -->

## Parallel work rules

- Each concurrent task must touch a distinct module or file set.
- `sidekick` subagent workers stay inside their assigned files; they do not explore the whole codebase.
- Use a git branch per task; merge back through `coder` or a human.
- The big-context model (18080) handles architecture and cross-cutting changes;
  the small-context model (18081) handles short, scoped tasks only.

## Task routing

| Work type | Agent / model |
| --- | --- |
| Architecture, gameplay systems, refactors | `coder` (strata-18080) |
| Small scoped tasks: docs, UI polish, balancing | `sidekick` (strata-18081) |
| Reviewing diffs | `reviewer` (strata-18080, read-only) |