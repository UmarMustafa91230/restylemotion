"""
latentsync_client.py – client for the remote LatentSync 1.5 lip-sync API (FastAPI on a Colab / Kaggle GPU,
reached through a temporary ngrok address).

    is_enabled()        LATENTSYNC_ENABLED is true
    validate_config()   URL + key present and well formed (raises LatentSyncError)
    health()            GET /health once, cached: API reachable, CUDA available, GPU name, GPU busy
    wait_until_free()   health(), waiting while the GPU is busy with another request
    lip_sync()          POST video + audio (multipart, X-API-Key) -> validated MP4 in the caller's directory

Nothing here knows about advertisement jobs; ad_jobs.py decides which clips are sent.
The API key is read from the environment on every call, is only ever sent in the X-API-Key header,
and is removed from every error message and log line. Inference requests are never retried.

Environment:
    LATENTSYNC_API_URL        base URL of the API, e.g. https://xxxx.ngrok-free.app
    LATENTSYNC_API_KEY        sent as X-API-Key
    LATENTSYNC_TIMEOUT        seconds to wait for one lip-sync request (default 1800)
    LATENTSYNC_ENABLED        true / false (default false)
    LATENTSYNC_FALLBACK       true = keep the original clip when lip-sync fails (default), false = stop the job
    LATENTSYNC_BUSY_WAIT      seconds to wait for a busy GPU before giving up on a clip (default 600)
    LATENTSYNC_ENDPOINT, LATENTSYNC_VIDEO_FIELD, LATENTSYNC_AUDIO_FIELD
                              optional overrides; by default they are read from the API's /openapi.json
                              and fall back to /lipsync, video, audio.
"""
from __future__ import annotations

import os
import threading
import time
import uuid
from typing import Optional
from urllib.parse import urljoin, urlparse

import httpx

from media import probe_duration

HEALTH_TTL = 60          # seconds a /health answer is reused
HEALTH_TIMEOUT = 20
DEFAULT_TIMEOUT = 1800
DEFAULT_ENDPOINT, DEFAULT_VIDEO_FIELD, DEFAULT_AUDIO_FIELD = "/lipsync", "video", "audio"
MIN_VIDEO_BYTES = 1024
DEFAULT_BUSY_WAIT = 600
BUSY_POLL = 15           # seconds between health checks while the GPU is busy
_TRUE = ("true", "1", "yes", "on")
_BASE_HEADERS = {"ngrok-skip-browser-warning": "true"}   # harmless elsewhere; ngrok tunnels need it

_lock = threading.Lock()
_health_cache: dict = {}     # {"url", "at", "result"}
_route_cache: dict = {}      # base url -> (endpoint, video field, audio field)


class LatentSyncError(RuntimeError):
    """kind: config | unavailable | rejected | timeout | busy | failed | invalid_output"""

    def __init__(self, message: str, kind: str = "failed"):
        super().__init__(message)
        self.kind = kind

    @property
    def service_down(self) -> bool:
        """True when trying another clip would fail the same way (do not keep sending clips)."""
        return self.kind in ("config", "unavailable", "rejected", "timeout")


# ── configuration ─────────────────────────────────────────────────────────────

def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def is_enabled() -> bool:
    return _env("LATENTSYNC_ENABLED").lower() in _TRUE


def fallback_enabled() -> bool:
    return (_env("LATENTSYNC_FALLBACK") or "true").lower() in _TRUE


def timeout_seconds() -> float:
    try:
        return max(30.0, float(_env("LATENTSYNC_TIMEOUT") or DEFAULT_TIMEOUT))
    except ValueError:
        return float(DEFAULT_TIMEOUT)


def busy_wait_seconds() -> float:
    try:
        return max(0.0, float(_env("LATENTSYNC_BUSY_WAIT") or DEFAULT_BUSY_WAIT))
    except ValueError:
        return float(DEFAULT_BUSY_WAIT)


def base_url() -> str:
    return _env("LATENTSYNC_API_URL").rstrip("/")


def validate_config() -> None:
    url, key = base_url(), _env("LATENTSYNC_API_KEY")
    if not url:
        raise LatentSyncError("LATENTSYNC_API_URL is not set.", "config")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise LatentSyncError("LATENTSYNC_API_URL must start with http:// or https://.", "config")
    if not key:
        raise LatentSyncError("LATENTSYNC_API_KEY is not set.", "config")


def _headers() -> dict:
    return {**_BASE_HEADERS, "X-API-Key": _env("LATENTSYNC_API_KEY")}


def _redact(text: str) -> str:
    key = _env("LATENTSYNC_API_KEY")
    text = str(text)
    return text.replace(key, "***") if key else text


def _log(text: str) -> None:
    print(f"[latentsync] {_redact(text)}")


# ── health ────────────────────────────────────────────────────────────────────

def _flag(data: dict, names: tuple[str, ...]) -> Optional[bool]:
    """True / False for the first of `names` found in the health JSON, None when the API does not say."""
    for name in names:
        if name not in data:
            continue
        v = data[name]
        if isinstance(v, dict):
            for inner in ("available", "ok", "ready", "loaded"):
                if inner in v:
                    return bool(v[inner])
            return bool(v) and all(bool(x) for x in v.values())
        if isinstance(v, str):
            return v.strip().lower() in (*_TRUE, "ok", "ready", "available", "loaded", "healthy", "cuda")
        return bool(v)
    return None


def health(force: bool = False) -> dict:
    """
    {ok, api, gpu, gpu_name, busy, checkpoints, detail, checked_at}. Never raises and never contains
    secrets. gpu (CUDA available) / gpu_name / busy / checkpoints are None when the API's /health answer
    does not report them. A busy GPU is still "ok": the request is made when it is free again.
    The answer is reused for HEALTH_TTL seconds, so it is not requested once per clip.
    """
    url = base_url()
    with _lock:
        c = _health_cache
        if not force and c.get("url") == url and time.time() - c.get("at", 0) < HEALTH_TTL:
            return c["result"]
    out = {"ok": False, "api": False, "gpu": None, "gpu_name": None, "busy": None, "checkpoints": None, "detail": "",
           "checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    try:
        validate_config()
        r = httpx.get(url + "/health", headers=_headers(), timeout=HEALTH_TIMEOUT, follow_redirects=True)
        if r.status_code in (401, 403):
            out["detail"] = "The lip-sync API rejected the API key."
        elif r.status_code == 404:
            out["detail"] = ("The lip-sync server was not found at its address. The ngrok address changes when "
                             "the Colab runtime restarts: update LATENTSYNC_API_URL.")
        elif r.status_code != 200:
            out["detail"] = f"The lip-sync API health check returned HTTP {r.status_code}."
        else:
            try:
                data = r.json()
            except ValueError:
                data = None
            if not isinstance(data, dict):
                out["detail"] = ("The lip-sync API health check did not return JSON. The ngrok address may "
                                 "have expired: check LATENTSYNC_API_URL.")
            else:
                out["api"] = True
                # "gpu" may be a flag or the card's name ("Tesla T4"), so the explicit flags are read first.
                name = next((data[k].strip() for k in ("gpu_name", "gpu", "device_name", "device")
                             if isinstance(data.get(k), str) and data[k].strip()
                             and data[k].strip().lower() not in (*_TRUE, "false", "0", "no", "off", "none",
                                                                 "cuda", "cpu", "available")), None)
                out["gpu_name"] = name[:60] if name else None
                out["gpu"] = _flag(data, ("cuda_available", "gpu_available", "cuda"))
                if out["gpu"] is None:
                    out["gpu"] = True if name else _flag(data, ("gpu",))
                out["busy"] = _flag(data, ("busy", "gpu_busy", "is_busy", "processing"))
                out["checkpoints"] = _flag(data, ("checkpoint_available", "checkpoints_available",
                                                  "checkpoints", "checkpoints_ok",
                                                  "checkpoint", "models_loaded", "model_loaded"))
                if out["gpu"] is False:
                    out["detail"] = "The lip-sync server has no GPU available."
                elif out["checkpoints"] is False:
                    out["detail"] = "The lip-sync server is missing its model checkpoints."
                else:
                    out["ok"] = True
                    if out["busy"]:
                        out["detail"] = "The lip-sync GPU is busy with another request."
    except LatentSyncError as e:
        out["detail"] = str(e)
    except httpx.TimeoutException:
        out["detail"] = "The lip-sync API did not answer the health check in time."
    except httpx.HTTPError as e:
        out["detail"] = f"The lip-sync API could not be reached. ({type(e).__name__})"
    if not out["ok"]:
        _log(f"health check failed: {out['detail']}")
    with _lock:
        _health_cache.update(url=url, at=time.time(), result=out)
    return out


def wait_until_free(max_wait: Optional[float] = None, on_wait=None) -> dict:
    """
    health(), and while the server says its GPU is busy, ask again every BUSY_POLL seconds for up to
    `max_wait` seconds (LATENTSYNC_BUSY_WAIT). Only the cheap health check is repeated, never an
    inference request. Returns the last health answer; its "busy" is still True when the wait ran out.
    on_wait(seconds_waited) is called before each pause.
    """
    limit = busy_wait_seconds() if max_wait is None else max(0.0, max_wait)
    started = time.monotonic()
    h = health()
    while h["ok"] and h.get("busy") and time.monotonic() - started < limit:
        if on_wait:
            on_wait(time.monotonic() - started)
        time.sleep(min(BUSY_POLL, max(0.5, limit - (time.monotonic() - started))))
        h = health(force=True)
    return h


def reset_cache() -> None:
    with _lock:
        _health_cache.clear()
        _route_cache.clear()


# ── endpoint discovery ────────────────────────────────────────────────────────

def _discover(url: str) -> Optional[tuple[str, str, str]]:
    """Find the POST endpoint that takes a video and an audio upload in the API's own OpenAPI schema."""
    try:
        r = httpx.get(url + "/openapi.json", headers=_headers(), timeout=HEALTH_TIMEOUT, follow_redirects=True)
        spec = r.json() if r.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        return None
    if not isinstance(spec, dict):
        return None
    for path, ops in (spec.get("paths") or {}).items():
        body = ((ops or {}).get("post") or {}).get("requestBody") or {}
        schema = ((body.get("content") or {}).get("multipart/form-data") or {}).get("schema") or {}
        ref = schema.get("$ref", "")
        if ref.startswith("#/components/schemas/"):
            schema = ((spec.get("components") or {}).get("schemas") or {}).get(ref.rsplit("/", 1)[1]) or {}
        props = list((schema.get("properties") or {}).keys())
        video = next((p for p in props if "video" in p.lower()), None)
        audio = next((p for p in props if "audio" in p.lower()), None)
        if video and audio:
            return path, video, audio
    return None


def _route(url: str) -> tuple[str, str, str]:
    env = (_env("LATENTSYNC_ENDPOINT"), _env("LATENTSYNC_VIDEO_FIELD"), _env("LATENTSYNC_AUDIO_FIELD"))
    with _lock:
        found = _route_cache.get(url)
    if found is None and not all(env):
        found = _discover(url) or (DEFAULT_ENDPOINT, DEFAULT_VIDEO_FIELD, DEFAULT_AUDIO_FIELD)
        with _lock:
            _route_cache[url] = found
    found = found or (DEFAULT_ENDPOINT, DEFAULT_VIDEO_FIELD, DEFAULT_AUDIO_FIELD)
    endpoint = env[0] or found[0]
    return "/" + endpoint.lstrip("/"), env[1] or found[1], env[2] or found[2]


# ── lip-sync ──────────────────────────────────────────────────────────────────

_AUDIO_TYPES = {".wav": "audio/wav", ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac",
                ".ogg": "audio/ogg"}
_URL_KEYS = ("video_url", "output_url", "download_url", "result_url", "url", "output", "video", "file")


def _error_text(r: httpx.Response) -> str:
    try:
        body = r.json()
        if isinstance(body, dict):
            body = body.get("detail") or body.get("error") or body.get("message") or body
    except ValueError:
        body = r.text
    return " ".join(str(body).split())[:200]


def _download(client: httpx.Client, url: str, part: str, timeout: httpx.Timeout) -> None:
    with client.stream("GET", url, headers=_headers(), timeout=timeout) as r:
        if r.status_code != 200:
            raise LatentSyncError(f"The lip-synced video could not be downloaded (HTTP {r.status_code}).",
                                  "invalid_output")
        with open(part, "wb") as f:
            for chunk in r.iter_bytes(1 << 16):
                f.write(chunk)


def lip_sync(video_path: str, audio_path: str, out_dir: str) -> str:
    """
    Send one video and its audio to the LatentSync API and return the path of the lip-synced MP4,
    saved under a unique name in `out_dir`. Raises LatentSyncError; on failure nothing is left behind.
    The request is made once (no retries: inference is expensive).
    """
    validate_config()
    for label, p in (("video", video_path), ("audio", audio_path)):
        if not p or not os.path.isfile(p) or os.path.getsize(p) == 0:
            raise LatentSyncError(f"The {label} file to lip-sync is missing or empty.", "failed")
    url = base_url()
    endpoint, video_field, audio_field = _route(url)
    os.makedirs(out_dir, exist_ok=True)
    token = uuid.uuid4().hex[:12]
    part = os.path.join(out_dir, f"lipsync_{token}.part")
    out = os.path.join(out_dir, f"lipsync_{token}.mp4")
    limit = timeout_seconds()
    timeout = httpx.Timeout(connect=30, read=limit, write=300, pool=30)
    audio_type = _AUDIO_TYPES.get(os.path.splitext(audio_path)[1].lower(), "application/octet-stream")
    started = time.monotonic()
    try:
        with httpx.Client(follow_redirects=True) as client, \
                open(video_path, "rb") as vf, open(audio_path, "rb") as af:
            files = {video_field: (f"video_{token}.mp4", vf, "video/mp4"),
                     audio_field: (f"audio_{token}{os.path.splitext(audio_path)[1].lower()}", af, audio_type)}
            with client.stream("POST", url + endpoint, headers=_headers(), files=files, timeout=timeout) as r:
                if r.status_code in (401, 403):
                    raise LatentSyncError("The lip-sync API rejected the API key.", "rejected")
                if r.status_code == 404:
                    raise LatentSyncError(f"The lip-sync server has no endpoint {endpoint}. The ngrok address may "
                                          f"have changed (update LATENTSYNC_API_URL).", "config")
                if r.status_code != 200:
                    r.read()
                    if r.status_code in (409, 423, 429) or (r.status_code == 503 and "busy" in _error_text(r).lower()):
                        raise LatentSyncError("The lip-sync GPU is busy with another request.", "busy")
                    kind = "unavailable" if r.status_code in (502, 503, 504) else "failed"
                    raise LatentSyncError(f"The lip-sync API returned HTTP {r.status_code}: {_error_text(r)}", kind)
                if "json" in r.headers.get("content-type", "").lower():
                    r.read()
                    try:
                        data = r.json()
                    except ValueError:
                        data = None
                    link = next((data[k] for k in _URL_KEYS if isinstance(data, dict)
                                 and isinstance(data.get(k), str) and data[k]), None)
                    if not link:
                        raise LatentSyncError("The lip-sync API answered without a video.", "invalid_output")
                else:
                    link = None
                    with open(part, "wb") as f:
                        for chunk in r.iter_bytes(1 << 16):
                            f.write(chunk)
            if link:
                _download(client, urljoin(url + "/", link), part, timeout)

        size = os.path.getsize(part) if os.path.exists(part) else 0
        with open(part, "rb") as f:
            head = f.read(12)
        if size < MIN_VIDEO_BYTES or head[4:8] != b"ftyp":
            raise LatentSyncError("The lip-sync API did not return a valid MP4 file.", "invalid_output")
        os.replace(part, out)
        if not (probe_duration(out) or 0) > 0:
            raise LatentSyncError("The lip-synced video returned by the API cannot be played.", "invalid_output")
        _log(f"lip-synced {os.path.basename(video_path)} in {time.monotonic() - started:.0f}s "
             f"({size // 1024} KB)")
        return out
    except LatentSyncError as e:
        _cleanup(part, out)
        _log(f"request failed ({e.kind}): {e}")
        raise LatentSyncError(_redact(e), e.kind) from None
    except httpx.TimeoutException:
        _cleanup(part, out)
        _log(f"no answer after {time.monotonic() - started:.0f}s (limit {limit:.0f}s)")
        raise LatentSyncError(f"The lip-sync API did not finish within {limit:.0f} seconds.", "timeout") from None
    except httpx.HTTPError as e:
        _cleanup(part, out)
        _log(f"connection problem: {type(e).__name__}: {e}")
        raise LatentSyncError(f"The lip-sync API could not be reached. ({type(e).__name__})", "unavailable") from None
    except OSError as e:
        _cleanup(part, out)
        _log(f"file problem: {type(e).__name__}: {e}")
        raise LatentSyncError("The lip-synced video could not be saved.", "failed") from None


def _cleanup(*paths: str) -> None:
    for p in paths:
        try:
            if p and os.path.exists(p):
                os.remove(p)
        except OSError:
            pass
