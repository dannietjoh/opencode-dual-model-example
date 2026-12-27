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

## Image generation (local server)

Image work goes through the standalone image server (stratosphere repo,
`image-server/`) — a separate OpenAI-compatible service on port **18082**,
pinned to the RX 7600M XT (Vulkan device 0), one job at a time. It is apart
from the chat server (18080) and the small model (18081).

- Auth: `Authorization: Bearer $env:IMAGE_SERVER_API_KEY` — the key lives in
  the environment (user-level); never write it to files or print it.
- `POST http://127.0.0.1:18082/v1/images/generations` with `prompt`, `size`
  (`WIDTHxHEIGHT`, sides multiples of 32, 256–2048), `n` (≤ 4), `seed`,
  `steps` (default 8). `GET /health` (no auth) reports busy/queued/totals.
- Verified PS 5.1 recipe (512×512 at 8 steps ≈ 30 s — use a generous timeout):

  ```powershell
  $body = @{ prompt = '...'; size = '512x512'; n = 1; seed = 42 } | ConvertTo-Json -Compress
  $r = Invoke-RestMethod -Uri http://127.0.0.1:18082/v1/images/generations -Method Post `
    -Headers @{ Authorization = "Bearer $env:IMAGE_SERVER_API_KEY" } `
    -ContentType 'application/json' -Body $body -TimeoutSec 300
  [IO.File]::WriteAllBytes('<workspace path>.png', [Convert]::FromBase64String(@($r.data)[0].b64_json))
  ```

- Save generated images into the workspace (e.g. `src/assets/`), not the
  server's temp store; verify the PNG magic bytes (`89 50 4E 47`) before
  reporting.
- If the server is down, tell the user to start it (`image-server\image-server.ps1`
  in the stratosphere repo); don't retry endlessly.
- Queue handling is the caller's job — the API is synchronous and the server
  queues behind its one-job lock. Before sending, check `GET /health`: if
  `busy`, wait a few seconds and re-check (capped) instead of stacking another
  request. Size the client timeout to queue-wait + generation; a too-short
  timeout turns a queue into a failure.
- On a client timeout, don't blind-resend: the server finishes the job even
  when the response write fails. Poll `/health` until idle, then take the
  newest file from the server config's `out_dir` rather than burning the GPU
  twice.
- The local model generates only — no edits or reference images. Those go to a
  cloud image model via the built-in `generate_image` tool.

## Image work flow

1. `coder` delegates an asset task to the `image` subagent: subject, intended
   use, target path (default `src/assets/`).
2. `image` generates via the recipe above (health check, queue handling, save,
   verify) and reports path, seed, size, and job timing.
3. `reviewer` reviews the resulting diff — code and assets together — before
   merge.

## Parallel work rules

- Each concurrent task must touch a distinct module or file set.
- Use a git branch per task; merge back through `coder` or a human.
- All agents run on the big-context model (18080) for now; the small-context
  model (18081) is reserved (the `sidekick` agent is dropped for now).

## Task routing

| Work type | Agent / model |
| --- | --- |
| Architecture, gameplay systems, refactors | `coder` (strata-18080) |
| Image/asset generation | `image` (delegated by `coder`; server on 18082) |
| Reviewing diffs (code and assets) | `reviewer` (strata-18080, read-only) |