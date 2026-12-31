"""
hf_spaces.py – direct gradio_client calls to the three Hugging Face Spaces.

A. Upper-body try-on   IDM_SPACE   (yisol/IDM-VTON)        /tryon           token HF_TOKEN_TRYON
B. Lower/dress try-on  OOTD_SPACE  (levihsu/OOTDiffusion)  /process_dc      token HF_TOKEN_TRYON
C. Walking video       VIDEO_SPACE (ChopperBlu/wan22-i2v)  /generate_video  token HF_TOKEN_VIDEO

- One cached Client per (space, token env var); rebuilt after any exception.
- submit() + polling job.status() (reported to the caller) + job.result(timeout).
- ZeroGPU quota errors are never retried; connection errors are retried once after 5 s.
- Results are cached on disk by a hash of (inputs + parameters) so a request never hits a Space twice.
- Every real Space call is appended to usage_log.jsonl.
Tokens are read from env and never printed.
"""
import os, re, ssl, json, time, socket, shutil, hashlib, threading
from datetime import datetime, date
from pathlib import Path
from typing import Any, Callable, Optional

import httpx
from gradio_client import Client, handle_file

BASE_DIR = Path(__file__).parent
CACHE_DIR = BASE_DIR / "space_cache"
USAGE_LOG = BASE_DIR / "usage_log.jsonl"

HTTPX_TIMEOUT = httpx.Timeout(connect=60, read=900, write=120, pool=60)
RETRY_DELAY = 5        # seconds before the single connection retry
POLL_INTERVAL = 2      # seconds between job.status() polls
TRYON_LIMIT = 300      # seconds for a whole try-on call
VIDEO_LIMIT = 600      # seconds for a whole video call
HEALTH_TTL = 60        # seconds the /api/health/spaces answer is cached

# key -> (space env var, default space, token env var, api_name, display name)
# HF_TOKEN_VIDEO_1 is the primary video token. Use HF_TOKEN_VIDEO_2..5 for additional
# authorised accounts only. Tokens are never logged or returned to the frontend.
SPACES = {
    "idm":   ("IDM_SPACE",   "yisol/IDM-VTON",       "HF_TOKEN_TRYON",   "/tryon",          "IDM-VTON"),
    "ootd":  ("OOTD_SPACE",  "levihsu/OOTDiffusion", "HF_TOKEN_TRYON",   "/process_dc",     "OOTDiffusion"),
    "video": ("VIDEO_SPACE", "ChopperBlu/wan22-i2v", "HF_TOKEN_VIDEO_1", "/generate_video", "Wan 2.2 video"),
}

# Names of all five video token env vars, in order.
VIDEO_TOKEN_ENVS = [f"HF_TOKEN_VIDEO_{i}" for i in range(1, 6)]

# Draft saves GPU quota; Final uses the full settings.
QUALITY = {
    "draft": {"idm_steps": 20, "ootd_steps": 15, "video_seconds": 3},
    "final": {"idm_steps": 30, "ootd_steps": 20, "video_seconds": None},  # None = user's choice
}

_CONNECTION_HINTS = (
    "timed out", "timeout", "handshake", "ssl", "connection reset", "connection aborted",
    "connection refused", "could not fetch config", "cannot connect", "failed to connect",
    "connecterror", "connection error", "server disconnected", "remoteprotocolerror",
    "temporary failure in name resolution", "getaddrinfo failed",
)

StatusFn = Optional[Callable[[str], None]]


# ── Errors ────────────────────────────────────────────────────────────────────

class SpaceError(RuntimeError):
    """A Space call failed. `message` is user-friendly, `detail` is the first 200 chars of the cause."""
    def __init__(self, message: str, detail: str = "", space: str = ""):
        super().__init__(message)
        self.message = message
        self.detail = detail
        self.space = space


class QuotaError(SpaceError):
    def __init__(self, message: str, detail: str = "", space: str = "", refill: Optional[str] = None):
        super().__init__(message, detail, space)
        self.refill = refill


class JobTimeout(TimeoutError):
    """The remote job did not finish within the overall limit."""


def is_quota_error(msg: str) -> bool:
    return "exceeded your zerogpu quota" in msg.lower()


def parse_refill(msg: str) -> Optional[str]:
    m = re.search(r"try again in\s+(\d+:\d{2}:\d{2})", msg, re.IGNORECASE)
    return m.group(1) if m else None


def quota_message(refill: Optional[str]) -> str:
    msg = "The free GPU quota of this account is used up."
    if refill:
        msg += f" It refills in {refill}."
    return msg


def is_connection_error(e: BaseException) -> bool:
    if isinstance(e, JobTimeout):
        return False  # the overall limit was hit; retrying would just double the wait
    seen = set()
    while e is not None and id(e) not in seen:
        seen.add(id(e))
        if isinstance(e, (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError,
                          ssl.SSLError, ConnectionError, socket.timeout, TimeoutError)):
            return True
        text = f"{type(e).__name__}: {e}".lower()
        if any(h in text for h in _CONNECTION_HINTS):
            return True
        e = e.__cause__ or e.__context__
    return False


def short(e: BaseException) -> str:
    return f"{type(e).__name__}: {e}"[:200]


# ── Env helpers ───────────────────────────────────────────────────────────────

def space_name(key: str) -> str:
    env, default, *_ = SPACES[key]
    return os.environ.get(env, "").strip() or default


def token_for(token_env: str) -> Optional[str]:
    """Read a single token env var. Never logs or returns the value."""
    return os.environ.get(token_env, "").strip() or None


def video_tokens_set() -> list[str]:
    """Return the names of video token env vars that have a non-empty value."""
    return [env for env in VIDEO_TOKEN_ENVS if os.environ.get(env, "").strip()]


def quality_settings(quality: str) -> dict:
    return QUALITY.get((quality or "final").lower(), QUALITY["final"])


# ── Client construction / cache ───────────────────────────────────────────────

def _build_client(space: str, token: Optional[str]):
    """The token kwarg is `token` or `hf_token` and httpx_kwargs may be missing, depending on version."""
    variants = (
        {"token": token, "httpx_kwargs": {"timeout": HTTPX_TIMEOUT}},
        {"hf_token": token, "httpx_kwargs": {"timeout": HTTPX_TIMEOUT}},
        {"token": token},
        {"hf_token": token},
    )
    last = None
    for kw in variants:
        try:
            return Client(space, verbose=False, **kw)
        except TypeError as e:
            if "unexpected keyword" not in str(e):
                raise
            last = e
    raise last


# Client factory; tests swap this for a fake.
client_factory = _build_client

_clients: dict[tuple[str, str], Any] = {}
_clients_lock = threading.Lock()


def get_client(space: str, token_env: str):
    key = (space, token_env)
    with _clients_lock:
        if key not in _clients:
            _clients[key] = client_factory(space, token_for(token_env))
        return _clients[key]


def reset_client(space: Optional[str] = None):
    with _clients_lock:
        for key in [k for k in _clients if space is None or k[0] == space]:
            del _clients[key]


# ── Usage log ─────────────────────────────────────────────────────────────────

_usage_lock = threading.Lock()


def log_usage(space: str, api_name: str, ok: bool, seconds: float, error: str = ""):
    rec = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "date": date.today().isoformat(),
        "space": space, "api_name": api_name, "ok": ok,
        "seconds": round(seconds, 1), "error": error[:200],
    }
    with _usage_lock:
        with open(USAGE_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")


def usage_today() -> dict[str, int]:
    today = date.today().isoformat()
    counts = {space_name(k): 0 for k in SPACES}
    if not USAGE_LOG.exists():
        return counts
    with _usage_lock:
        lines = USAGE_LOG.read_text(encoding="utf-8").splitlines()
    for line in lines:
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if rec.get("date") == today:
            counts[rec["space"]] = counts.get(rec["space"], 0) + 1
    return counts


# ── Result cache ──────────────────────────────────────────────────────────────

def _file_hash(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def cache_key(space: str, api_name: str, files: dict[str, str], params: dict) -> str:
    payload = {
        "space": space, "api_name": api_name,
        "files": {k: _file_hash(v) for k, v in sorted(files.items())},
        "params": params,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()[:32]


def cache_get(key: str) -> Optional[str]:
    if not CACHE_DIR.exists():
        return None
    for p in CACHE_DIR.glob(f"{key}.*"):
        return str(p)
    return None


def cache_put(key: str, src: str) -> str:
    CACHE_DIR.mkdir(exist_ok=True)
    dst = CACHE_DIR / f"{key}{Path(src).suffix or '.bin'}"
    shutil.copy(src, dst)
    return str(dst)


# ── Core call: submit + poll + result, with retry rules ───────────────────────

def describe_status(st) -> Optional[str]:
    """Turn a gradio StatusUpdate into a short line for the job stage text."""
    code = getattr(getattr(st, "code", None), "name", str(getattr(st, "code", "")))
    rank, size, eta = getattr(st, "rank", None), getattr(st, "queue_size", None), getattr(st, "eta", None)
    if code in ("STARTING", "JOINING_QUEUE"):
        return "Connecting to the Space…"
    if code == "QUEUE_FULL":
        return "The Space queue is full, waiting…"
    if code == "IN_QUEUE":
        text = "Waiting in the Space queue"
        if rank is not None:
            text += f": position {rank + 1}" + (f" of {size}" if size else "")
        if eta:
            text += f", about {int(eta)} s"
        return text
    if code in ("SENDING_DATA",):
        return "Uploading to the Space…"
    if code in ("PROCESSING", "ITERATING", "PROGRESS"):
        return "The Space is processing on GPU…"
    return None


def _wait(job, limit: float, on_status: StatusFn):
    deadline = time.monotonic() + limit
    last = None
    while not job.done():
        if time.monotonic() >= deadline:
            try:
                job.cancel()
            except Exception:
                pass
            raise JobTimeout(f"No result after {int(limit)} seconds.")
        if on_status:
            try:
                text = describe_status(job.status())
            except Exception:
                text = None
            if text and text != last:
                on_status(text)
                last = text
        time.sleep(POLL_INTERVAL)
    return job.result(timeout=max(1.0, deadline - time.monotonic()))


def call_space(space: str, token_env: str, api_name: str, kwargs: dict, *,
               limit: float, label: str, on_status: StatusFn = None):
    """Run one Space endpoint. Raises QuotaError / SpaceError with friendly messages."""
    deadline = time.monotonic() + limit
    for attempt in (1, 2):
        t0 = time.monotonic()
        try:
            job = get_client(space, token_env).submit(**kwargs, api_name=api_name)
            result = _wait(job, max(1.0, deadline - time.monotonic()), on_status)
            log_usage(space, api_name, True, time.monotonic() - t0)
            return result
        except Exception as e:
            log_usage(space, api_name, False, time.monotonic() - t0, short(e))
            reset_client(space)
            msg = str(e)
            if is_quota_error(msg):
                refill = parse_refill(msg)
                raise QuotaError(quota_message(refill), short(e), space, refill) from e
            if isinstance(e, JobTimeout):
                raise SpaceError(f"The {label} Space took longer than {int(limit) // 60} minutes.",
                                 short(e), space) from e
            if is_connection_error(e) and attempt == 1 and deadline - time.monotonic() > RETRY_DELAY:
                print(f"[hf_spaces] {space}: connection error, retrying once in {RETRY_DELAY}s: {short(e)}")
                if on_status:
                    on_status("Connection problem, retrying once…")
                time.sleep(RETRY_DELAY)
                continue
            if is_connection_error(e):
                raise SpaceError(f"Could not reach the {label} Space.", short(e), space) from e
            raise SpaceError(f"The {label} Space returned an error.", short(e), space) from e


# ── Result parsing ────────────────────────────────────────────────────────────

def result_path(value, keys=("video", "image", "path", "name")) -> str:
    """Dig the local file path out of a gradio result (str, dict, or tuple/list of those)."""
    if isinstance(value, (list, tuple)):
        if not value:
            raise ValueError("The Space returned an empty result.")
        return result_path(value[0], keys)
    if isinstance(value, dict):
        for k in keys:
            if value.get(k):
                return result_path(value[k], keys)
        raise ValueError(f"No file in the Space result: {list(value)}")
    if isinstance(value, (str, os.PathLike)) and os.path.exists(value):
        return str(value)
    raise ValueError(f"Unexpected Space result: {str(value)[:100]}")


# ── The three endpoints ───────────────────────────────────────────────────────

def _cached_call(space: str, token_env: str, api_name: str, files: dict, params: dict,
                 build_kwargs: Callable[[], dict], *, limit: float, label: str,
                 on_status: StatusFn, parse: Callable[[Any], str]) -> str:
    ck = cache_key(space, api_name, files, params)
    hit = cache_get(ck)
    if hit:
        if on_status:
            on_status("Using a cached result (no GPU quota used).")
        return hit
    result = call_space(space, token_env, api_name, build_kwargs(), limit=limit, label=label,
                        on_status=on_status)
    try:
        path = parse(result)
    except ValueError as e:
        raise SpaceError(f"The {label} Space returned no file.", short(e), space) from e
    return cache_put(ck, path)


def tryon_upper(person_png: str, garment_png: str, desc: str, quality: str = "final",
                on_status: StatusFn = None) -> str:
    """Space A: IDM-VTON. Returns the try-on image path (in the cache dir)."""
    _, _, token_env, api_name, label = SPACES["idm"]
    space = space_name("idm")
    params = dict(garment_des=desc, is_checked=True, is_checked_crop=False,
                  denoise_steps=quality_settings(quality)["idm_steps"], seed=42)
    return _cached_call(
        space, token_env, api_name, {"person": person_png, "garment": garment_png}, params,
        lambda: dict(dict={"background": handle_file(person_png), "layers": [], "composite": None},
                     garm_img=handle_file(garment_png), **params),
        limit=TRYON_LIMIT, label=label, on_status=on_status, parse=lambda r: result_path(r),
    )


def tryon_ootd(person_png: str, garment_png: str, category: str, quality: str = "final",
               on_status: StatusFn = None) -> str:
    """Space B: OOTDiffusion. category is "Lower-body", "Dress" or "Upper-body"."""
    _, _, token_env, api_name, label = SPACES["ootd"]
    space = space_name("ootd")
    params = dict(category=category, n_samples=1, n_steps=quality_settings(quality)["ootd_steps"],
                  image_scale=2.0, seed=-1)
    return _cached_call(
        space, token_env, api_name, {"person": person_png, "garment": garment_png}, params,
        lambda: dict(vton_img=handle_file(person_png), garm_img=handle_file(garment_png), **params),
        limit=TRYON_LIMIT, label=label, on_status=on_status,
        parse=lambda r: result_path(r, keys=("image", "path", "name")),
    )


def generate_video(image: str, prompt: str, duration: float, quality: str = "final",
                   on_status: StatusFn = None) -> str:
    """Space C: Wan 2.2 image-to-video. Returns the video path (in the cache dir)."""
    _, _, token_env, api_name, label = SPACES["video"]
    space = space_name("video")
    seconds = quality_settings(quality)["video_seconds"] or duration
    seconds = int(round(max(2, min(5, float(seconds)))))
    # negative_prompt is deliberately not sent: the Space's default is good.
    params = dict(prompt=prompt, steps=4, duration_seconds=seconds, guidance_scale=1.0,
                  guidance_scale_2=1.0, seed=42, randomize_seed=True)
    return _cached_call(
        space, token_env, api_name, {"image": image}, params,
        lambda: dict(input_image=handle_file(image), **params),
        limit=VIDEO_LIMIT, label=label,
        on_status=on_status, parse=lambda r: result_path(r, keys=("video", "path", "name")),
    )


def generate_wan_clip(space: str, token_env: str, image: str, prompt: str, *,
                      negative_prompt: Optional[str] = None, seconds: float = 5, seed: int = 42,
                      steps: int = 4, api_name: str = "/generate_video",
                      supported_params: Optional[set] = None, limit: float = VIDEO_LIMIT,
                      label: str = "Wan 2.2 video", on_status: StatusFn = None) -> str:
    """
    One Wan 2.2 image-to-video clip on any compatible Space (used by the five-scene ad pipeline).
    Unlike generate_video(): negative_prompt is sent, the seed is fixed (randomize_seed=False) so a
    regeneration with a new seed is a genuinely new sample, and parameters the Space does not declare
    (supported_params, from view_api) are left out. Cached like every other Space call.
    """
    params = dict(prompt=prompt, steps=steps, duration_seconds=float(seconds), guidance_scale=1.0,
                  guidance_scale_2=1.0, seed=int(seed), randomize_seed=False)
    if negative_prompt:
        params["negative_prompt"] = negative_prompt
    if supported_params:
        params = {k: v for k, v in params.items() if k in supported_params}
    return _cached_call(
        space, token_env, api_name, {"image": image}, params,
        lambda: dict(input_image=handle_file(image), **params),
        limit=limit, label=label, on_status=on_status,
        parse=lambda r: result_path(r, keys=("video", "path", "name")),
    )


# ── Background image from text ────────────────────────────────────────────────

BG_SPACE_DEFAULT = "black-forest-labs/FLUX.1-schnell"
BG_API_NAME = "/infer"
BG_LIMIT = 180
BG_SIZES = {"16:9": (1024, 576), "9:16": (576, 1024)}   # multiples of 32; cover-cropped to the frame later


def background_space() -> str:
    return os.environ.get("BG_SPACE", "").strip() or BG_SPACE_DEFAULT


def background_token_env() -> str:
    """HF_TOKEN_BG if set, otherwise the try-on account (kept apart from the video accounts)."""
    return "HF_TOKEN_BG" if token_for("HF_TOKEN_BG") else "HF_TOKEN_TRYON"


def generate_background(prompt: str, aspect: str = "16:9", seed: int = 42,
                        on_status: StatusFn = None) -> str:
    """Text-to-image background plate (FLUX.1-schnell Space, 4 steps). Returns the image path in
    the cache dir. Cached by prompt + size + seed, so the same scene never uses quota twice."""
    width, height = BG_SIZES.get(aspect, BG_SIZES["16:9"])
    params = dict(prompt=prompt, seed=int(seed), randomize_seed=False, width=width, height=height,
                  num_inference_steps=4)
    return _cached_call(
        background_space(), background_token_env(), BG_API_NAME, {}, params, lambda: dict(params),
        limit=BG_LIMIT, label="background image", on_status=on_status,
        parse=lambda r: result_path(r, keys=("image", "path", "name")),
    )


# ── API checks (no GPU used) ──────────────────────────────────────────────────

def endpoint_names(space: str, token_env: str) -> list[str]:
    info = get_client(space, token_env).view_api(print_info=False, return_format="dict")
    return list((info or {}).get("named_endpoints", {}).keys())


def endpoint_params(space: str, token_env: str, api_name: str) -> Optional[set]:
    """Parameter names of one endpoint (None if the endpoint does not exist)."""
    info = get_client(space, token_env).view_api(print_info=False, return_format="dict")
    ep = (info or {}).get("named_endpoints", {}).get(api_name)
    if ep is None:
        return None
    return {p.get("parameter_name") for p in ep.get("parameters", []) if p.get("parameter_name")}


_health_cache: dict = {"at": 0.0, "data": None}
_health_lock = threading.Lock()


def check_spaces(force: bool = False) -> dict:
    """Load each client and confirm its api_name exists. Cached for HEALTH_TTL seconds."""
    with _health_lock:
        if not force and _health_cache["data"] and time.monotonic() - _health_cache["at"] < HEALTH_TTL:
            return {**_health_cache["data"], "cached": True}
    results = []
    for key, (_, _, token_env, api_name, label) in SPACES.items():
        space = space_name(key)
        entry = {"key": key, "label": label, "space": space, "api_name": api_name,
                 "token_set": bool(token_for(token_env)), "ok": False, "reason": ""}
        try:
            names = endpoint_names(space, token_env)
            if api_name in names:
                entry["ok"] = True
                entry["reason"] = "ok" if entry["token_set"] else f"ok (no {token_env} set, anonymous quota)"
            else:
                entry["reason"] = f"{api_name} not found in the Space API ({', '.join(names[:6]) or 'no endpoints'})"
        except Exception as e:
            reset_client(space)
            entry["reason"] = short(e)
        results.append(entry)
    data = {"spaces": results, "checked_at": datetime.now().isoformat(timespec="seconds")}
    with _health_lock:
        _health_cache.update(at=time.monotonic(), data=data)
    return {**data, "cached": False}
