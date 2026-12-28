"""Render an image through a local ComfyUI server using a workflow template.

Loads comfy/workflows/<name>.json, applies CLI overrides to the template's
node inputs, submits it via POST /api/prompt, polls /api/history for the
result, fetches the image via /api/view, saves it, and verifies the PNG magic
bytes. This is what the `image` subagent invokes for the ComfyUI backend.

All routes use the /api prefix: ComfyUI 0.50 deprecates the unprefixed routes
(/prompt, /history, /view) and will remove them.

Process recovery: if the server is not answering yet (it may still be
starting), the script waits up to --wait-seconds before giving up. For a full
restart see comfy/ensure_server.ps1 and the AGENTS.md recipes.

Examples:
  python comfy/render.py --workflow txt2img --prompt "a stylized knight" --seed 42
  python comfy/render.py --workflow img2img --image ref.png --prompt "..." --denoise 0.6
  python comfy/render.py --workflow ipadapter --image ref.png --prompt "..." --weight 0.8 --seed 42
  python comfy/render.py --workflow txt2img_alpha --prompt "a stylized potion bottle, isolated" --seed 42

Environment:
  COMFY_URL    ComfyUI base URL (default http://127.0.0.1:8188)
  COMFY_INPUT  ComfyUI input dir that --image files are staged into
               (default: Comfy Desktop's shared input dir)
"""
import argparse
import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parent / "workflows"
DEFAULT_API = os.environ.get("COMFY_URL", "http://127.0.0.1:8188")
# Derive the user's home from the environment rather than hardcoding it:
# Windows sets HOMEDRIVE ("C:") + HOMEPATH ("\Users\danie"); USERPROFILE and
# Path.home() are fallbacks (and the only options off-Windows).
_drive = os.environ.get("HOMEDRIVE", "")
_home = os.environ.get("HOMEPATH", "")
if _drive and _home:
    # HOMEDRIVE has no trailing separator and HOMEPATH starts with one, so
    # plain concatenation is correct; os.path.join would drop the "\".
    _user_home = _drive + _home
else:
    _user_home = os.environ.get("USERPROFILE") or str(Path.home())
DEFAULT_INPUT_DIR = os.environ.get(
    "COMFY_INPUT",
    str(Path(_user_home) / "AppData" / "Local" / "Comfy-Desktop" / "ComfyUI-Shared" / "input"),
)

# CLI arg -> (node id, input key). Node ids are the canonical ones used by the
# templates in comfy/workflows: 4 checkpoint, 6/7 clip (pos/neg), 5 latent,
# 3 ksampler, 8 vae decode, 9 save, 13 ip-adapter, 14 layer-diffuse apply.
# An override only applies when the template actually has that node, so one
# map serves the txt2img, img2img, ipadapter, and txt2img_alpha graphs
# (--image is handled separately: it stages a file into ComfyUI's input dir
# and points the LoadImage node at it).
OVERRIDES = {
    "prompt": ("6", "text"),
    "negative": ("7", "text"),
    "seed": ("3", "seed"),
    "steps": ("3", "steps"),
    "cfg": ("3", "cfg"),
    "denoise": ("3", "denoise"),
    "width": ("5", "width"),
    "height": ("5", "height"),
    "checkpoint": ("4", "ckpt_name"),
    "sampler": ("3", "sampler_name"),
    "scheduler": ("3", "scheduler"),
    "prefix": ("9", "filename_prefix"),
    "weight": ("13", "weight"),
    "ld_weight": ("14", "weight"),
}


def load_workflow(name: str) -> dict:
    path = WORKFLOWS / f"{name}.json"
    if not path.exists():
        sys.exit(f"workflow template not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def apply_overrides(graph: dict, args) -> list:
    """Apply CLI overrides to the nodes the template has; report skipped args."""
    skipped = []
    for arg, (node, key) in OVERRIDES.items():
        value = getattr(args, arg, None)
        if value is None:
            continue
        if node not in graph:
            skipped.append(f"--{arg} (template has no node {node!r})")
            continue
        graph[node]["inputs"][key] = value
    return skipped


def stage_image(graph: dict, args) -> None:
    """Copy the reference image into ComfyUI's input dir and point node 12 at it."""
    if "12" not in graph:
        sys.exit(f"template {args.workflow!r} has no LoadImage node (id 12); "
                 "--image needs the img2img or ipadapter workflow")
    src = Path(args.image)
    if not src.is_file():
        sys.exit(f"reference image not found: {src}")
    in_dir = Path(args.input_dir)
    in_dir.mkdir(parents=True, exist_ok=True)
    name = f"render-{uuid.uuid4().hex[:8]}-{src.name}"
    shutil.copyfile(src, in_dir / name)
    graph["12"]["inputs"]["image"] = name
    print(f"reference staged: {name} -> {in_dir}")


def http_json(url: str, data: bytes | None = None, timeout: int = 30):
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def wait_for_server(api: str, timeout: float) -> None:
    """Block until the server answers /api/system_stats.

    Process recovery at the client level: after a restart the server may take
    a while to accept connections, so a refused connection is retried rather
    than reported immediately. An HTTP error counts as "up" - the real request
    will surface the problem with its body. The probe always runs at least
    once, even when timeout is 0."""
    deadline = time.time() + timeout
    last = None
    while True:
        try:
            http_json(f"{api}/api/system_stats", timeout=5)
            return
        except urllib.error.HTTPError:
            return
        except OSError as e:  # URLError and friends; HTTPError is caught above
            last = e
        if time.time() >= deadline:
            break
        time.sleep(2)
    sys.exit(f"ComfyUI not reachable at {api} after {timeout:.0f}s ({last}). "
             "Start it per AGENTS.md, or run comfy/ensure_server.ps1.")


def main() -> None:
    ap = argparse.ArgumentParser(description="Render via a local ComfyUI workflow template")
    ap.add_argument("--workflow", default="txt2img", help="template name under comfy/workflows")
    ap.add_argument("--api", default=DEFAULT_API, help="ComfyUI base URL")
    ap.add_argument("--prompt", help="positive prompt")
    ap.add_argument("--negative", help="negative prompt")
    ap.add_argument("--seed", type=int, help="fixed seed (same seed+template+prompt = same image)")
    ap.add_argument("--steps", type=int)
    ap.add_argument("--cfg", type=float)
    ap.add_argument("--denoise", type=float, help="img2img denoise strength (0-1)")
    ap.add_argument("--width", type=int)
    ap.add_argument("--height", type=int)
    ap.add_argument("--checkpoint", help="checkpoint filename in models/checkpoints")
    ap.add_argument("--sampler", help="KSampler sampler_name")
    ap.add_argument("--scheduler", help="KSampler scheduler")
    ap.add_argument("--prefix", help="SaveImage filename_prefix")
    ap.add_argument("--image", help="reference image (img2img/ipadapter); staged into ComfyUI's input dir")
    ap.add_argument("--input-dir", default=DEFAULT_INPUT_DIR, help="ComfyUI input dir (default: COMFY_INPUT or Comfy Desktop shared input)")
    ap.add_argument("--weight", type=float, help="IPAdapter weight (ipadapter workflow)")
    ap.add_argument("--ld-weight", type=float,
                    help="LayerDiffuse patch weight (txt2img_alpha workflow); 1.0 is the default")
    ap.add_argument("--out", default="comfy-out.png", help="output PNG path")
    ap.add_argument("--timeout", type=int, default=300, help="max seconds to wait for the job")
    ap.add_argument("--wait-seconds", type=float, default=30,
                    help="max seconds to wait for a server that is still starting")
    args = ap.parse_args()

    graph = load_workflow(args.workflow)
    skipped = apply_overrides(graph, args)
    for warning in skipped:
        print(f"warning: ignored {warning}")
    if args.image:
        stage_image(graph, args)

    # The LayerDiffuse transparent decoder asserts 64-aligned dimensions;
    # catch a bad --width/--height here instead of burning a GPU job on it.
    if args.workflow == "txt2img_alpha":
        latent = graph.get("5", {}).get("inputs", {})
        w, h = latent.get("width"), latent.get("height")
        if w is None or h is None:
            sys.exit(f"txt2img_alpha template has no width/height in node 5 "
                     f"(EmptyLatentImage) - check the workflow template")
        if w % 64 or h % 64:
            sys.exit(f"txt2img_alpha requires width/height to be multiples of 64 "
                     f"(got {w}x{h}) - the transparent VAE decoder asserts this")

    wait_for_server(args.api, args.wait_seconds)

    t0 = time.time()
    try:
        resp = http_json(f"{args.api}/api/prompt",
                         json.dumps({"prompt": graph, "client_id": str(uuid.uuid4())}).encode())
    except urllib.error.HTTPError as e:
        # HTTPError subclasses URLError, so it must be caught first - otherwise
        # a server answer masquerades as "not reachable". 400 is a validation
        # rejection (bad ckpt_name, invalid inputs) and carries the detail;
        # 404/5xx point at the server, not the graph.
        body = e.read().decode("utf-8", "replace")
        if e.code == 400:
            sys.exit(f"prompt rejected by ComfyUI (HTTP 400): {body}")
        if e.code == 404:
            sys.exit(f"server answered HTTP 404 on /api/prompt - it may be too "
                     f"old for the /api routes: {body}")
        sys.exit(f"ComfyUI answered HTTP {e.code} on /api/prompt - a server-side "
                 f"error, not a graph problem: {body}")
    except urllib.error.URLError as e:
        sys.exit(f"ComfyUI not reachable at {args.api} - is it running? "
                 f"Start it per AGENTS.md / comfy/ensure_server.ps1 ({e})")
    if resp.get("error") or resp.get("node_errors"):
        sys.exit(f"prompt rejected: {json.dumps(resp, indent=2)}")
    prompt_id = resp["prompt_id"]
    print(f"queued prompt_id={prompt_id} queue_position={resp.get('number')}")

    deadline = time.time() + args.timeout
    entry = None
    failed_checks = 0
    while time.time() < deadline:
        try:
            history = http_json(f"{args.api}/api/history/{prompt_id}")
        except OSError:  # HTTPError/URLError/OSError: unknown id or server trouble
            # The server restarted mid-job, or the id is unknown: keep polling
            # until the deadline, then the timeout path below reports it.
            failed_checks += 1
            history = {}
        entry = history.get(prompt_id)
        if entry:
            if entry.get("outputs"):
                break
            if entry.get("status", {}).get("status_str") == "error":
                sys.exit(f"job failed: {json.dumps(entry.get('status', {}), indent=2)}")
        time.sleep(2)
    if not entry or not entry.get("outputs"):
        note = ""
        if failed_checks:
            note = (f" ({failed_checks} failed history checks - the server may "
                    "have died or restarted, and the job is lost)")
        sys.exit(f"timed out after {args.timeout}s waiting for prompt {prompt_id}{note}")

    images = [img for out in entry["outputs"].values() for img in out.get("images", [])]
    if not images:
        sys.exit("job finished but produced no images")
    img = images[0]
    q = urllib.parse.urlencode({"filename": img["filename"], "subfolder": img["subfolder"],
                                "type": img["type"]})
    try:
        with urllib.request.urlopen(f"{args.api}/api/view?{q}", timeout=120) as r:
            data = r.read()
    except urllib.error.HTTPError as e:
        sys.exit(f"job finished but the image fetch failed (HTTP {e.code})")
    except urllib.error.URLError as e:
        sys.exit(f"job finished but the image fetch failed: {e}")

    # Verify before writing so a non-PNG answer never leaves a corrupt file.
    if data[:4] != b"\x89PNG":
        sys.exit("ComfyUI returned a non-PNG response - nothing saved")
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(data)

    ks = graph.get("3", {}).get("inputs", {})
    latent = graph.get("5", {}).get("inputs", {})
    elapsed = time.time() - t0
    print(f"saved: {out_path.resolve()}")
    print(f"png ok: True  size: {len(data) / 1024:.0f} KB  comfy_file: {img['filename']}")
    size = f"  {latent.get('width')}x{latent.get('height')}" if latent else ""
    print(f"elapsed: {elapsed:.1f}s  workflow={args.workflow}  seed={ks.get('seed')}  "
          f"steps={ks.get('steps')}  cfg={ks.get('cfg')}  denoise={ks.get('denoise')}{size}")


if __name__ == "__main__":
    main()
