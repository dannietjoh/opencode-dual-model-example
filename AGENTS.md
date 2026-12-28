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

## Image generation — ComfyUI default (sd-cli opt-in)

**ComfyUI (port 8188) is the default backend for every image task**: reusable
workflow graphs give cross-image consistency (pinned seed + style + IPAdapter
reference), and it covers fresh images, refinement, and reference-driven work
alike.

- **Home-baked sd-cli server (port 18082)** is opt-in: use it only when a task
  explicitly asks for it (fast, synchronous, OpenAI-shaped, generation only).
  Do not fall back to it on your own.

Both run on the RX 7600M XT (8 GB) — keep **one backend active at a time** so
they don't fight for VRAM.

### Home-baked server (opt-in) — port 18082

Image work goes through the standalone image server (stratosphere repo,
`image-server/`) — a separate OpenAI-compatible service on port **18082**,
pinned to the RX 7600M XT (Vulkan device 0), one job at a time. It is apart
from the chat server (18080).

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
- If the server is down, the agent may start it: `image-server.ps1` is on
  `$PATH` (if the shell predates the PATH edit, refresh it first:
  `$env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' +
  [Environment]::GetEnvironmentVariable('Path','User')`):

  ```powershell
  Start-Process powershell -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass',
    '-File',(Get-Command 'image-server.ps1').Source -WindowStyle Hidden
  ```

  then poll `GET /health` (model load takes a while; cap the wait). Stop with
  `image-server.ps1 -Stop`. If it won't start, tell the user; don't retry
  endlessly.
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

### ComfyUI (default) — port 8188

ComfyUI runs locally (Comfy Desktop) and exposes a workflow-graph API.
Consistency comes from **versioned workflow templates** — a pinned graph
(checkpoint, sampler, style) plus a fixed seed and reference inputs. Templates
live in `comfy/workflows/`; `comfy/render.py` fills a template's slots and runs
the whole flow.

- Health: `GET http://127.0.0.1:8188/api/system_stats` (no auth).
- If unreachable, run `comfy/ensure_server.ps1` — the idempotent recovery
  guard: it probes the API, starts the server if it is down, and polls until
  healthy (capped, default 180 s). It prefers a comfy-cli background instance
  (`comfy` on `$PATH`) and falls back to the Comfy Desktop app
  (`Start-Process 'Comfy Desktop.exe'`; refresh `$env:Path` from the registry
  as above). Stop a comfy-cli instance with `comfy stop`; a Desktop-started
  server stops with the app. If it stays down, tell the user; don't retry
  endlessly.
- Render: `python comfy/render.py --workflow <txt2img|img2img|ipadapter|txt2img_alpha>
  --prompt "..." --seed 42` (optionally `--steps 6 --cfg 2.0 --width 1024
  --height 1024 --out <path>`). The helper POSTs the graph (`/api/prompt`),
  polls `/api/history`, fetches via `/api/view`, saves, and verifies the PNG
  magic bytes. ComfyUI 0.50 deprecates the unprefixed routes, so everything
  goes through `/api`. If the server is still starting, the helper waits
  (`--wait-seconds`, default 30) before reporting it down.
- Reference-driven workflows take `--image <path>` (staged into ComfyUI's
  input dir; override with `COMFY_INPUT`): `img2img` refines an existing image
  (`--denoise` 0–1); `ipadapter` locks style/subject to the reference
  (`--weight`, PLUS preset) — the strongest cross-image consistency tool.
- Transparent assets: `--workflow txt2img_alpha` returns a native RGBA PNG in
  one request — LayerDiffuse patches the SDXL checkpoint (attention injection)
  and decodes real alpha from the latent, so there is no background-removal
  step. Needs the `ComfyUI-layerdiffuse` custom node (installed) plus its
  weights in `ComfyUI-Shared\models\layer_model` (pre-fetched; the node
  auto-downloads them if missing). Width/height must be multiples of 64 —
  `render.py` validates this before submitting the job.
  The vendored node carries three local patches (`layered_diffusion.py`):
  1. `LayeredDiffusionDecodeRGBA` concatenates the decoder mask directly as
     alpha with no inversion: upstream's `join_image_with_alpha` method no
     longer exists on 0.50's v3 `JoinImageWithAlpha` node, and the current
     decoder weights already emit white=opaque, so any inversion (upstream's
     `1.0 - mask`, or the v3 node's own) flips the cutout.
  2. `apply_layered_diffusion` merges the state dict's LoRA A/B pairs into
     single `"diff"` patches — 0.50's `calculate_weight` logs `patch type not
     recognized` and drops the unrecognized `"lora"` type, leaving the model
     unpatched; entries that are not `::lora::0/1` pairs raise instead of
     being silently misapplied.
  3. (settings, not code) alpha only forms at normal SDXL sampling — the
     template defaults to steps 25 / cfg 7.0; Lightning distillation settings
     (cfg 2, 4-6 steps) collapse the alpha channel to noise.
  Reapply the code patches if the node is reinstalled.
- The first render loads the checkpoint (slower); warm renders are quicker —
  size the timeout to the job, not just generation.
- Same seed + template + prompt = the same image: that is the consistency
  mechanism. For a matched set keep the template/seed and vary the prompt; for
  style/character lock use the `ipadapter` workflow with a reference image.
- Base checkpoint: `DreamShaperXL_Lightning-SFW.safetensors` (stylized/
  illustrated; ~6 steps, cfg ~2). Swap `--checkpoint` for other models.
- IPAdapter stack installed: `ComfyUI_IPAdapter_plus` custom node +
  `ip-adapter-plus_sdxl_vit-h.safetensors` (`models/ipadapter/`) +
  `CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors` (`models/clip_vision/`).
  Custom nodes live in the ComfyUI **install** dir
  (`ComfyUI-Installs\ComfyUI\ComfyUI\custom_nodes`), not `ComfyUI-Shared`;
  model folders map to `ComfyUI-Shared\models` via `extra_model_paths.yaml` —
  ComfyUI auto-loads it from the repo root (`ensure_server.ps1` writes it if
  missing), so shared models are visible to any launcher; the Desktop app
  additionally passes its own generated copy. Restart the server to register
  new custom nodes.

## Image work flow

1. `coder` delegates an asset task to the `image` subagent: subject, intended
   use, and target path (default `src/assets/`).
2. `image` renders with ComfyUI (the default for all tasks), generates (health
   check, render, save, verify), and reports workflow, path, seed, size, and
   timing.
3. `reviewer` reviews the resulting diff — code and assets together — before
   merge.

## Parallel work rules

- Each concurrent task must touch a distinct module or file set.
- Use a git branch per task; merge back through `coder` or a human.
- All agents run on the big-context model (18080).

## Task routing

| Work type | Agent / model |
| --- | --- |
| Architecture, gameplay systems, refactors | `coder` (strata-18080) |
| Image/asset generation | `image` (delegated by `coder`; ComfyUI 8188 by default, sd-cli 18082 opt-in) |
| Reviewing diffs (code and assets) | `reviewer` (strata-18080, read-only) |