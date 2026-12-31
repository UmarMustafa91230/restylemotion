"""
wan_providers.py – WanProviderManager: every configured, authorised Wan 2.2 endpoint behind one API.

Configuration (environment only; tokens are referenced by the *name* of the env var that holds them
and are never logged, returned to the frontend or written to job files):

    WAN_PROVIDERS=primary,backup                 # optional; default = one provider per HF_TOKEN_VIDEO_1..5
                                                 # that is set (account1..account5), all on VIDEO_SPACE
    WAN_PRIMARY_SPACE=ChopperBlu/wan22-i2v
    WAN_PRIMARY_TOKEN_ENV=HF_TOKEN_VIDEO_1       # name of the env var holding the token
    WAN_PRIMARY_API_NAME=/generate_video         # optional
    WAN_PRIMARY_MAX_CONCURRENT=1                 # optional, parallel jobs on this provider
    WAN_PRIMARY_MIN_INTERVAL=0                   # optional, seconds between submissions (rate limit)
    WAN_PRIMARY_MAX_SECONDS=5                    # optional, longest clip it accepts
    WAN_FAILOVER_ON_QUOTA=false                  # see below
    WAN_MAX_ATTEMPTS_PER_CLIP=3
    WAN_TIMEOUT=600                              # seconds per clip call

Rules:
  * Every provider receives the prompt built by the Prompt Enhancement Engine; providers never
    write prompts of their own.
  * Connection problems, timeouts and Space errors move the clip to the next compatible provider.
  * Clip n of an advertisement is assigned to provider n (provider_for_clip), so five accounts
    generate the five clips at the same time, one clip each.
  * A quota error puts that provider in cool-down until its quota refills; only the clips assigned
    to it are affected. They are NOT moved to another account unless WAN_FAILOVER_ON_QUOTA=true –
    only enable that when the other provider is separately authorised for this use (e.g. a paid
    endpoint), never to get around a free quota.
  * Parameters are filtered per provider using the parameter list from its view_api.
"""
from __future__ import annotations

import os
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

import hf_spaces
from hf_spaces import QuotaError, SpaceError, StatusFn

HEALTH_TTL = 60.0
UNHEALTHY_BACKOFF = 60.0       # seconds a provider is tried last after a non-quota failure
DEFAULT_QUOTA_COOLDOWN = 900.0  # when the quota error has no "try again in"
RETRY_DELAY = 5.0               # seconds before retrying a provider after a connection error


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, "").strip() or default


def _refill_seconds(refill: Optional[str]) -> float:
    if not refill:
        return DEFAULT_QUOTA_COOLDOWN
    try:
        h, m, s = (int(x) for x in refill.split(":"))
        return float(h * 3600 + m * 60 + s)
    except ValueError:
        return DEFAULT_QUOTA_COOLDOWN


class ProviderFailure(RuntimeError):
    """All usable providers failed for this clip. `kind`: quota | timeout | connection | error | unavailable."""

    def __init__(self, message: str, kind: str, attempts: list[dict], detail: str = ""):
        super().__init__(message)
        self.message, self.kind, self.attempts, self.detail = message, kind, attempts, detail


@dataclass
class WanProvider:
    name: str
    space: str
    token_env: str
    api_name: str = "/generate_video"
    max_concurrent: int = 1
    min_interval: float = 0.0
    max_seconds: float = 5.0
    # runtime state
    capabilities: Optional[set] = None
    healthy: Optional[bool] = None
    last_check: float = 0.0
    last_error: str = ""
    cooldown_until: float = 0.0
    unhealthy_until: float = 0.0
    last_submit: float = 0.0
    active: int = 0
    _slots: threading.Semaphore = field(default=None, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def __post_init__(self):
        self._slots = threading.BoundedSemaphore(max(1, self.max_concurrent))

    def in_cooldown(self) -> bool:
        return time.time() < self.cooldown_until

    def public(self) -> dict:
        return {
            "name": self.name, "space": self.space, "api_name": self.api_name,
            "token_set": bool(hf_spaces.token_for(self.token_env)),
            "healthy": self.healthy, "last_error": self.last_error[:200],
            "cooldown_seconds": max(0, int(self.cooldown_until - time.time())),
            "active_jobs": self.active, "max_concurrent": self.max_concurrent,
            "supports_negative_prompt": None if self.capabilities is None else "negative_prompt" in self.capabilities,
            "supports_seed": None if self.capabilities is None else "seed" in self.capabilities,
            "max_seconds": self.max_seconds,
        }


@dataclass
class GenerationOutcome:
    path: str
    provider: str
    space: str
    attempts: list[dict]
    params: dict


class WanProviderManager:
    def __init__(self, providers: list[WanProvider], *, failover_on_quota: bool = False,
                 max_attempts: int = 3, timeout: float = hf_spaces.VIDEO_LIMIT):
        if not providers:
            raise ValueError("At least one Wan provider must be configured.")
        self.providers = providers
        self.failover_on_quota = failover_on_quota
        self.max_attempts = max(1, max_attempts)
        self.timeout = timeout
        # call_fn(provider, image, prompt, negative_prompt, seconds, seed, steps, on_status) -> path
        self.call_fn: Callable[..., str] = self._call_space
        self.check_fn: Callable[[WanProvider], Optional[set]] = self._check_space

    # ── construction ──────────────────────────────────────────────────────────
    @classmethod
    def from_env(cls) -> "WanProviderManager":
        names = [n.strip() for n in _env("WAN_PROVIDERS").split(",") if n.strip()]
        providers = []
        for n in names:
            key = re.sub(r"\W", "_", n).upper()
            space = _env(f"WAN_{key}_SPACE")
            if not space:
                print(f"[wan_providers] provider '{n}' has no WAN_{key}_SPACE; skipped")
                continue
            providers.append(WanProvider(
                name=n, space=space, token_env=_env(f"WAN_{key}_TOKEN_ENV", "HF_TOKEN_VIDEO"),
                api_name=_env(f"WAN_{key}_API_NAME", "/generate_video"),
                max_concurrent=int(_env(f"WAN_{key}_MAX_CONCURRENT", "1")),
                min_interval=float(_env(f"WAN_{key}_MIN_INTERVAL", "0")),
                max_seconds=float(_env(f"WAN_{key}_MAX_SECONDS", "5")),
            ))
        if not providers:
            # One provider per configured account token, all on the same Space (= the same model).
            for i, env in enumerate(hf_spaces.VIDEO_TOKEN_ENVS, start=1):
                if hf_spaces.token_for(env):
                    providers.append(WanProvider(name=f"account{i}", space=hf_spaces.space_name("video"),
                                                 token_env=env))
        if not providers:
            providers.append(WanProvider(name="default", space=hf_spaces.space_name("video"),
                                         token_env="HF_TOKEN_VIDEO_1"))
        return cls(providers,
                   failover_on_quota=_env("WAN_FAILOVER_ON_QUOTA", "false").lower() == "true",
                   max_attempts=int(_env("WAN_MAX_ATTEMPTS_PER_CLIP", "3")),
                   timeout=float(_env("WAN_TIMEOUT", str(hf_spaces.VIDEO_LIMIT))))

    @property
    def capacity(self) -> int:
        return sum(max(1, p.max_concurrent) for p in self.providers)

    def get(self, name: Optional[str]) -> Optional[WanProvider]:
        return next((p for p in self.providers if p.name == name), None)

    def provider_for_clip(self, clip_number: int) -> WanProvider:
        """Fixed assignment: clip 1 -> provider 1, clip 2 -> provider 2, … (wraps around)."""
        return self.providers[(max(1, clip_number) - 1) % len(self.providers)]

    # ── health ────────────────────────────────────────────────────────────────
    def _check_space(self, p: WanProvider) -> Optional[set]:
        return hf_spaces.endpoint_params(p.space, p.token_env, p.api_name)

    def check(self, p: WanProvider, force: bool = False) -> bool:
        if not force and p.healthy is not None and time.monotonic() - p.last_check < HEALTH_TTL:
            return bool(p.healthy)
        try:
            params = self.check_fn(p)
            if params is None:
                p.healthy, p.last_error = False, f"{p.api_name} not found on the Space"
            else:
                p.capabilities, p.healthy, p.last_error = set(params), True, ""
        except Exception as e:
            hf_spaces.reset_client(p.space)
            p.healthy, p.last_error = False, hf_spaces.short(e)
        p.last_check = time.monotonic()
        return bool(p.healthy)

    def status(self, force: bool = False) -> list[dict]:
        for p in self.providers:
            self.check(p, force)
        return [p.public() for p in self.providers]

    # ── selection ─────────────────────────────────────────────────────────────
    def candidates(self, seconds: float, preferred: Optional[str] = None,
                   exclude: Optional[set] = None) -> list[WanProvider]:
        """Usable providers, best first: not recently failed, preferred (same model for the whole
        job, even if it means waiting for its slot), healthy, least busy."""
        exclude = exclude or set()
        now = time.time()
        out = [p for p in self.providers if p.name not in exclude and not p.in_cooldown()
               and seconds <= p.max_seconds + 1e-6]
        for p in out:
            self.check(p)

        def rank(p: WanProvider):
            return (1 if p.unhealthy_until > now else 0,
                    0 if p.name == preferred else 1,
                    0 if p.healthy else (1 if p.healthy is None else 2),
                    p.active / max(1, p.max_concurrent))
        return sorted(out, key=rank)

    # ── generation ────────────────────────────────────────────────────────────
    def _call_space(self, p: WanProvider, image: str, prompt: str, negative_prompt: Optional[str],
                    seconds: float, seed: int, steps: int, on_status: StatusFn) -> str:
        return hf_spaces.generate_wan_clip(
            p.space, p.token_env, image, prompt, negative_prompt=negative_prompt, seconds=seconds,
            seed=seed, steps=steps, api_name=p.api_name, supported_params=p.capabilities,
            limit=self.timeout, label=f"Wan 2.2 ({p.name})", on_status=on_status)

    def generate(self, image: str, prompt: str, *, negative_prompt: Optional[str] = None,
                 seconds: float = 5, seed: int = 42, steps: int = 4, preferred: Optional[str] = None,
                 on_status: StatusFn = None) -> GenerationOutcome:
        attempts: list[dict] = []
        tried: set[str] = set()
        last_kind, last_msg, last_detail = "unavailable", "No Wan 2.2 provider is available right now.", ""

        # A used-up quota must not be worked around by moving this clip to another account. Only the
        # clip's own provider counts: other accounts keep generating their own clips.
        if not self.failover_on_quota:
            own = self.get(preferred)
            cooled = [own] if own else list(self.providers)
            cooled = [p for p in cooled if p.in_cooldown()]
            if cooled:
                wait = int(min(p.cooldown_until for p in cooled) - time.time())
                refill = f"{wait // 3600}:{wait % 3600 // 60:02d}:{wait % 60:02d}"
                raise ProviderFailure(hf_spaces.quota_message(refill), "quota",
                                      [{"provider": p.name, "ok": False, "kind": "quota", "error": "in cool-down"}
                                       for p in cooled])

        while len(attempts) < self.max_attempts:
            cands = self.candidates(seconds, preferred, tried)
            if not cands:
                break
            p = cands[0]
            tried.add(p.name)
            if on_status:
                on_status(f"Waiting for provider '{p.name}'…")
            with p._slots:
                with p._lock:
                    wait = p.last_submit + p.min_interval - time.time()
                    p.active += 1
                try:
                    if wait > 0:
                        time.sleep(wait)
                    p.last_submit = time.time()
                    t0 = time.monotonic()
                    path = self.call_fn(p, image, prompt, negative_prompt, seconds, seed, steps, on_status)
                    attempts.append({"provider": p.name, "ok": True, "seconds": round(time.monotonic() - t0, 1)})
                    params = {"seconds": seconds, "seed": seed, "steps": steps,
                              "negative_prompt_sent": bool(negative_prompt) and
                              (p.capabilities is None or "negative_prompt" in p.capabilities)}
                    return GenerationOutcome(path=path, provider=p.name, space=p.space, attempts=attempts,
                                             params=params)
                except QuotaError as e:
                    p.cooldown_until = time.time() + _refill_seconds(e.refill)
                    last_kind, last_msg, last_detail = "quota", e.message, e.detail
                    attempts.append({"provider": p.name, "ok": False, "kind": "quota", "error": e.message})
                    if not self.failover_on_quota:
                        break
                except SpaceError as e:
                    low = (e.message + " " + e.detail).lower()
                    if "expired zerogpu proxy token" in low:
                        # The clip waited in the Space queue longer than its GPU ticket lasts. Nothing is
                        # wrong with the account: submit again on the same one with a fresh ticket.
                        last_kind, last_msg, last_detail = "error", e.message, e.detail
                        attempts.append({"provider": p.name, "ok": False, "kind": "expired_ticket",
                                         "error": "Waited too long in the queue; submitted again."})
                        tried.discard(p.name)
                        continue
                    p.unhealthy_until = time.time() + UNHEALTHY_BACKOFF
                    p.last_error = e.detail or e.message
                    last_kind = ("timeout" if "longer than" in low else
                                 "connection" if "could not reach" in low else "error")
                    last_msg, last_detail = e.message, e.detail
                    attempts.append({"provider": p.name, "ok": False, "kind": last_kind, "error": e.message})
                    if last_kind == "connection":  # temporary: this provider may be tried again
                        tried.discard(p.name)
                        time.sleep(RETRY_DELAY)
                except Exception as e:
                    p.unhealthy_until = time.time() + UNHEALTHY_BACKOFF
                    last_kind, last_msg, last_detail = "error", "The video provider failed.", hf_spaces.short(e)
                    attempts.append({"provider": p.name, "ok": False, "kind": "error", "error": last_detail})
                finally:
                    with p._lock:
                        p.active -= 1

        raise ProviderFailure(last_msg, last_kind, attempts, last_detail)


_manager: Optional[WanProviderManager] = None
_manager_lock = threading.Lock()


def get_manager() -> WanProviderManager:
    global _manager
    with _manager_lock:
        if _manager is None:
            _manager = WanProviderManager.from_env()
        return _manager


def set_manager(m: Optional[WanProviderManager]):
    """Tests swap in a manager with fake call/check functions."""
    global _manager
    with _manager_lock:
        _manager = m
