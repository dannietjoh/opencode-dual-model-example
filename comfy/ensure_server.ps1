<#
.SYNOPSIS
  Process recovery for the ComfyUI backend (port 8188 by default).

.DESCRIPTION
  Idempotent server guard: probes the ComfyUI API, and if the server is not up,
  starts it and polls until healthy (capped). Start path:
    - comfy-cli (preferred): a headless background instance of the Comfy
      Desktop-managed install, when `comfy` is on PATH.
    - Comfy Desktop app (fallback): always serves port 8188.
  Before a comfy-cli start it ensures the install's root extra_model_paths.yaml
  exists (written from the shared-models mapping if missing). ComfyUI
  auto-loads that file from its repo root, so the shared model folders are
  visible to any launcher - comfy-cli, Desktop, or manual python - with no
  launch-flag plumbing.

  Note: comfy-cli's background mode re-invokes `comfy` through cmd.exe, which
  cannot resolve executables behind a trailing-backslash PATH entry; this
  script prepends %USERPROFILE%\.local\bin to PATH to keep it resolvable.

  Stopping is out of scope: comfy-cli background instances stop with
  `comfy stop`; a Desktop-started server stops with the app.

  -Repo and -SharedRoot default to Comfy Desktop's layout under
  %LOCALAPPDATA% (no hardcoded user path).

.EXAMPLE
  powershell -File comfy/ensure_server.ps1
  powershell -File comfy/ensure_server.ps1 -Port 8189 -TimeoutSec 120
#>
param(
    [int]$Port = 8188,
    [int]$TimeoutSec = 180,
    # Comfy Desktop's layout under the current user's AppData\Local - no
    # hardcoded user path; override with -Repo / -SharedRoot if needed.
    [string]$Repo = (Join-Path $env:LOCALAPPDATA 'Comfy-Desktop\ComfyUI-Installs\ComfyUI\ComfyUI'),
    [string]$SharedRoot = (Join-Path $env:LOCALAPPDATA 'Comfy-Desktop\ComfyUI-Shared')
)

$ErrorActionPreference = 'Stop'

function Test-ComfyServer {
    param([int]$Port)
    try {
        $r = Invoke-RestMethod "http://127.0.0.1:$Port/api/system_stats" -TimeoutSec 5
        return [bool]$r.system.comfyui_version
    } catch {
        return $false
    }
}

function Write-ModelPathsYaml {
    # ComfyUI always auto-loads extra_model_paths.yaml from its repo root
    # (main.py), in addition to any --extra-model-paths-config flag. Writing
    # it once makes the shared model folders visible to every launcher.
    $path = Join-Path $Repo 'extra_model_paths.yaml'
    if (Test-Path $path) { return }
    $models = Join-Path $SharedRoot 'models'
    $yaml = @"
# Shared model folders for the Comfy Desktop install. Written by
# comfy/ensure_server.ps1 if missing; ComfyUI auto-loads this file from its
# repo root, so shared models are visible to any launcher.
comfy.shared:
  base_path: '$models'
  is_default: true
  'checkpoints': 'checkpoints/'
  'classifiers': 'classifiers/'
  'clip_vision': 'clip_vision/'
  'configs': 'configs/'
  controlnet: |-
    controlnet/
    t2i_adapter/
  'diffusers': 'diffusers/'
  'diffusion_models': 'diffusion_models/'
  'embeddings': 'embeddings/'
  'gligen': 'gligen/'
  'hypernetworks': 'hypernetworks/'
  'latent_upscale_models': 'latent_upscale_models/'
  'loras': 'loras/'
  'model_patches': 'model_patches/'
  'audio_encoders': 'audio_encoders/'
  'photomaker': 'photomaker/'
  'style_models': 'style_models/'
  'text_encoders': 'text_encoders/'
  'upscale_models': 'upscale_models/'
  'background_removal': 'background_removal/'
  'frame_interpolation': 'frame_interpolation/'
  'geometry_estimation': 'geometry_estimation/'
  'optical_flow': 'optical_flow/'
  'detection': 'detection/'
  'vae': 'vae/'
  'vae_approx': 'vae_approx/'
  'ipadapter': 'ipadapter/'
  'clip': 'clip/'
  'unet': 'unet/'
"@
    [IO.File]::WriteAllText($path, $yaml, (New-Object System.Text.UTF8Encoding($false)))
    Write-Output "comfyui: wrote shared model paths to $path"
}

if (Test-ComfyServer $Port) {
    Write-Output "comfyui: already up on port $Port - nothing to do"
    exit 0
}

# Launchers may live outside this shell's PATH (installed by another shell).
# Prepend the uv tool dir FIRST, deliberately: a trailing-backslash entry in
# the registry PATH (e.g. ...\Python312\Scripts\) makes cmd.exe skip every
# entry after it, and comfy-cli's background mode re-invokes `comfy` through
# cmd.exe - so comfy must resolve before that entry or the launch fails with
# "'comfy' is not recognized". PowerShell's own resolver is unaffected.
$env:Path = "$env:USERPROFILE\.local\bin;" +
           [Environment]::GetEnvironmentVariable('Path','Machine') + ';' +
           [Environment]::GetEnvironmentVariable('Path','User')

$sw = [System.Diagnostics.Stopwatch]::StartNew()
$comfy = $null
try { $comfy = (Get-Command comfy -ErrorAction Stop).Source } catch { }

if ($comfy) {
    if (-not (Test-Path (Join-Path $Repo 'main.py'))) {
        Write-Output "comfyui: ComfyUI repo not found at $Repo - cannot start via comfy-cli"
        exit 1
    }
    Write-ModelPathsYaml
    Write-Output "comfyui: starting background instance via comfy-cli on port $Port ..."
    $launchArgs = @(
        "--workspace=$Repo", 'launch', '--background', '--',
        '--port', "$Port",
        '--input-directory', (Join-Path $SharedRoot 'input'),
        '--output-directory', (Join-Path $SharedRoot 'output')
    )
    # comfy-cli writes progress to stderr; keep going and inspect the envelope.
    $ErrorActionPreference = 'Continue'
    $out = & $comfy @launchArgs 2>&1 | Out-String
    $ErrorActionPreference = 'Stop'
    if ($out -notmatch '"ok":\s*true') {
        # The envelope is a proxy for health; the poll below is the ground
        # truth. Warn and keep going - the server may still come up, or the
        # envelope format may have drifted between comfy-cli versions.
        Write-Output "comfyui: warning - comfy-cli launch envelope was not ok; polling anyway:"
        Write-Output $out
    }
} else {
    # Fallback: the Comfy Desktop app. It always serves port 8188 and passes
    # its own model-path config, so the requested port is ignored there.
    if ($Port -ne 8188) {
        Write-Output "comfyui: comfy-cli not on PATH; Comfy Desktop always serves port 8188 (requested $Port)"
        $Port = 8188
    }
    try {
        Start-Process 'Comfy Desktop.exe' -ErrorAction Stop
    } catch {
        Write-Output "comfyui: neither comfy-cli nor 'Comfy Desktop.exe' found on PATH - start the server manually (see AGENTS.md)"
        exit 1
    }
    Write-Output "comfyui: started via Comfy Desktop (port $Port)"
}

$deadline = (Get-Date).AddSeconds($TimeoutSec)
while ((Get-Date) -lt $deadline) {
    Start-Sleep -Seconds 3
    if (Test-ComfyServer $Port) {
        Write-Output ("comfyui: up on port {0} after {1}s" -f $Port, [int]$sw.Elapsed.TotalSeconds)
        exit 0
    }
}
Write-Output "comfyui: not up on port $Port after ${TimeoutSec}s - check the server logs"
exit 1
