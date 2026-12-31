"""
ad_jobs.py – five-scene advertisement jobs: storage, orchestration, clip-level retries.

Storage: one directory per job, ad_jobs/{user_id}/{job_id}/ (NOT under the public /outputs mount),
with job.json written atomically. Concurrent jobs never share files. Media is served only through
signed, expiring URLs (routes/ads.py).

Pipeline per job:
    analysis + scenes   (done synchronously when the job is created, so bad prompts fail fast)
    reference           try-on (if person + garment were uploaded) and the composed reference frame
    clips 1..5          each clip independently: pending -> processing -> completed | failed
                        (regeneration_requested when the user asks for a new take)
    lip_sync            optional: clips during which the voice-over is heard are sent to the external
                        LatentSync API (latentsync_client.py); the other clips are left untouched
    assembly            normalise + crossfade, only when all five clips are completed
    voiceover           edge-tts voice-over and/or uploaded music mixed under the joined video

One runner thread per job picks up every clip that is pending / regeneration_requested, so
regenerating clip 3 re-runs only clip 3 and then re-assembles. Clip n is sent to Wan provider n
(one Hugging Face account each), so with five accounts the five clips are generated in parallel. Completed clips are kept on disk
(older takes too). On server start, interrupted jobs are marked so the user can resume them
(no GPU quota is spent automatically).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

BASE_DIR = Path(__file__).parent
AD_ROOT = Path(os.environ.get("AD_JOBS_DIR", "").strip() or (BASE_DIR / "ad_jobs"))

NUM_CLIPS = 5
CLIP_STATUSES = ("pending", "processing", "completed", "failed", "regeneration_requested")
ACTIVE_STATUSES = ("queued", "processing")
STAGE_KEYS = ("analysis", "scenes", "reference", "lip_sync", "assembly", "voiceover")
POST_CLIP_STAGES = ("lip_sync", "assembly", "voiceover")
WEIGHTS = {"analysis": 5, "scenes": 5, "reference": 10, "clips": 60, "lip_sync": 5, "assembly": 10, "voiceover": 5}
MIN_SPEECH_SECONDS = 0.4   # a clip counts as "speaking" when at least this much voice-over is heard in it
MEDIA_TTL = 3 * 3600
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def safe_id(value: str) -> str:
    if not value or not _ID_RE.match(value):
        raise ValueError("Invalid identifier.")
    return value


# ── Store ─────────────────────────────────────────────────────────────────────

class AdJobStore:
    def __init__(self, root: Path = AD_ROOT):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._index: dict[str, str] = {}          # job_id -> user_id
        self._locks: dict[str, threading.RLock] = {}
        self._reg = threading.Lock()
        self._scan()

    def _scan(self):
        for jf in self.root.glob("*/*/job.json"):
            self._index[jf.parent.name] = jf.parent.parent.name

    def lock(self, job_id: str) -> threading.RLock:
        with self._reg:
            return self._locks.setdefault(job_id, threading.RLock())

    def job_dir(self, job_id: str, user_id: Optional[str] = None) -> Path:
        user_id = user_id or self._index.get(job_id)
        if not user_id:
            raise KeyError(job_id)
        return self.root / safe_id(user_id) / safe_id(job_id)

    def owner(self, job_id: str) -> Optional[str]:
        return self._index.get(job_id)

    def _write(self, path: Path, rec: dict):
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")
        for i in range(10):  # OneDrive / antivirus can hold the file for a moment on Windows
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                time.sleep(0.1 * (i + 1))
        os.replace(tmp, path)

    def create(self, rec: dict) -> dict:
        d = self.root / safe_id(rec["user_id"]) / safe_id(rec["id"])
        d.mkdir(parents=True, exist_ok=False)
        for sub in ("inputs", "clips", "assembly"):
            (d / sub).mkdir()
        with self._reg:
            self._index[rec["id"]] = rec["user_id"]
        with self.lock(rec["id"]):
            self._write(d / "job.json", rec)
        return rec

    def get(self, job_id: str) -> Optional[dict]:
        if job_id not in self._index:
            return None
        with self.lock(job_id):
            p = self.job_dir(job_id) / "job.json"
            if not p.exists():
                return None
            return json.loads(p.read_text(encoding="utf-8"))

    def update(self, job_id: str, fn: Callable[[dict], None]) -> dict:
        with self.lock(job_id):
            p = self.job_dir(job_id) / "job.json"
            rec = json.loads(p.read_text(encoding="utf-8"))
            fn(rec)
            rec["updated_at"] = now()
            self._write(p, rec)
            return rec

    def list_for_user(self, user_id: str) -> list[dict]:
        out = []
        for job_id, uid in list(self._index.items()):
            if uid == user_id:
                rec = self.get(job_id)
                if rec:
                    out.append(rec)
        return sorted(out, key=lambda r: r.get("created_at", ""), reverse=True)

    def all_jobs(self) -> list[dict]:
        return [r for r in (self.get(j) for j in list(self._index)) if r]


# ── Signed media URLs ─────────────────────────────────────────────────────────

_secret: Optional[bytes] = None


def media_secret() -> bytes:
    """AD_MEDIA_SECRET if set, otherwise a random secret kept in ad_jobs/.media_secret."""
    global _secret
    if _secret is None:
        env = os.environ.get("AD_MEDIA_SECRET", "").strip()
        if env:
            _secret = env.encode()
        else:
            f = AD_ROOT / ".media_secret"
            AD_ROOT.mkdir(parents=True, exist_ok=True)
            if not f.exists():
                f.write_text(secrets.token_hex(32), encoding="utf-8")
            _secret = f.read_text(encoding="utf-8").strip().encode()
    return _secret


def sign(job_id: str, name: str, exp: int) -> str:
    return hmac.new(media_secret(), f"{job_id}:{name}:{exp}".encode(), hashlib.sha256).hexdigest()[:32]


def media_url(job_id: str, name: Optional[str]) -> Optional[str]:
    if not name:
        return None
    exp = int(time.time()) + MEDIA_TTL
    return f"/api/ads/{job_id}/media/{name}?exp={exp}&sig={sign(job_id, name, exp)}"


def verify(job_id: str, name: str, exp: int, sig: str) -> bool:
    return exp >= time.time() and hmac.compare_digest(sign(job_id, name, exp), sig or "")


# ── Record construction / public view ─────────────────────────────────────────

def new_record(*, job_id: str, user_id: str, fingerprint: str, inputs: dict, files: dict,
               enhancement: dict, settings: dict, continuity: dict, notices: list[str]) -> dict:
    stages = {k: {"status": "pending", "detail": "", "error": None, "started_at": None, "completed_at": None}
              for k in STAGE_KEYS}
    for k in ("analysis", "scenes"):
        stages[k].update(status="completed", started_at=now(), completed_at=now())
    if not inputs["voice"]["script"] and not inputs["music"]:
        stages["voiceover"]["status"] = "skipped"
    if not inputs["voice"]["script"]:
        stages["lip_sync"]["status"] = "skipped"   # nothing is spoken, so there is nothing to lip-sync
    clips = []
    for s in enhancement["scenes"]:
        clips.append({
            "number": s["number"], "purpose": s["purpose"], "status": "pending",
            "prompt": s["prompt"], "negative_prompt": s["negative_prompt"], "action": s["action"],
            "plan": s["plan"], "word_count": s["word_count"],
            "attempt": 0, "seed": None, "provider": None, "space": None, "source": None,
            "file": None, "last_frame": None, "input_frame": None, "validation": None, "lip_sync": None,
            "error": None, "detail": "", "provider_attempts": [], "history": [],
            "started_at": None, "completed_at": None,
        })
    return {
        "id": job_id, "user_id": user_id, "created_at": now(), "updated_at": now(), "completed_at": None,
        "status": "queued", "fingerprint": fingerprint, "input": inputs, "files": files,
        "enhancement": enhancement, "continuity": continuity, "settings": settings,
        "stages": stages, "clips": clips,
        "final": {"file": None, "stale": True, "duration": None, "voiceover": False, "music": False,
                  "clips_signature": None, "assembled_at": None},
        "notices": notices, "error": None,
    }


def _stages(rec: dict) -> dict:
    """The job's stages; jobs made before a stage existed get it as "skipped"."""
    st = rec["stages"]
    for k in STAGE_KEYS:
        st.setdefault(k, {"status": "skipped", "detail": "", "error": None, "started_at": None,
                          "completed_at": None})
    return st


def progress(rec: dict) -> dict:
    st = _stages(rec)
    done = sum(WEIGHTS[k] for k in STAGE_KEYS if st[k]["status"] in ("completed", "skipped"))
    clips_done = sum(1 for c in rec["clips"] if c["status"] == "completed")
    done += WEIGHTS["clips"] * clips_done / NUM_CLIPS  # only finished work counts; nothing is estimated
    current = next((k for k in ("reference", *POST_CLIP_STAGES) if st[k]["status"] == "processing"), None)
    if current is None and any(c["status"] == "processing" for c in rec["clips"]):
        current = "clips"
    return {"percent": int(round(done)), "clips_completed": clips_done, "clips_total": NUM_CLIPS,
            "current_stage": current}


def public_view(rec: dict, include_prompts: bool = True) -> dict:
    jid = rec["id"]
    files = rec["files"]
    clips = []
    for c in rec["clips"]:
        item = {k: c[k] for k in ("number", "purpose", "status", "attempt", "provider", "source", "error",
                                  "detail", "validation", "started_at", "completed_at", "input_frame", "seed")}
        item["is_ai"] = c["source"] == "ai"
        item["lip_sync"] = c.get("lip_sync")
        item["source_label"] = {"ai": "AI (Wan 2.2)", "fallback": "Static zoom fallback – not AI",
                                "demo": "Demo video – not generated"}.get(c["source"] or "", None)
        item["video_url"] = media_url(jid, c["file"])
        refs = files.get("reference_frames") or []
        item["reference_url"] = media_url(jid, refs[c["number"] - 1]) if c["number"] <= len(refs) else None
        item["history"] = [{"attempt": h["attempt"], "source": h["source"], "provider": h["provider"],
                            "video_url": media_url(jid, h["file"])} for h in c["history"]]
        if include_prompts:
            item.update(prompt=c["prompt"], negative_prompt=c["negative_prompt"], action=c["action"],
                        plan=c["plan"], word_count=c["word_count"])
        clips.append(item)
    out = {
        "id": jid, "status": rec["status"], "created_at": rec["created_at"], "updated_at": rec["updated_at"],
        "completed_at": rec["completed_at"], "progress": progress(rec),
        "stages": _stages(rec), "clips": clips, "notices": rec["notices"], "error": rec["error"],
        "input": {k: v for k, v in rec["input"].items()},
        "reference_frame_url": media_url(jid, files.get("reference_frame")),
        "tryon_url": media_url(jid, files.get("tryon")),
        "final": {**{k: v for k, v in rec["final"].items() if k != "file"},
                  "video_url": None if rec["final"]["stale"] else media_url(jid, rec["final"]["file"])},
        "settings": rec["settings"],
    }
    if include_prompts:
        e = rec["enhancement"]
        out["enhancement"] = {k: e.get(k) for k in ("engine_version", "analysis", "background",
                                                    "character_description", "shared_instructions",
                                                    "negative_prompt", "issues", "notices")}
        out["continuity"] = {k: v for k, v in rec["continuity"].items()
                             if k in ("mode", "seed_base", "character_description", "settings", "scene_order")}
    return out


def history_item(rec: dict) -> dict:
    return {
        "id": rec["id"], "created_at": rec["created_at"], "status": rec["status"],
        "prompt": rec["input"]["prompt"], "background": rec["input"]["background"].get("label"),
        "clips_completed": sum(1 for c in rec["clips"] if c["status"] == "completed"),
        "fallback_clips": sum(1 for c in rec["clips"] if c["source"] == "fallback"),
        "thumb_url": media_url(rec["id"], rec["files"].get("reference_frame")),
        "final_url": None if rec["final"]["stale"] else media_url(rec["id"], rec["final"]["file"]),
    }


def quality_retries() -> int:
    """Extra takes for a clip whose background did not stay solid (each one uses GPU quota)."""
    try:
        return max(0, min(3, int(os.environ.get("AD_QUALITY_RETRIES", "1"))))
    except ValueError:
        return 1


def _solidity(clip: dict) -> float:
    m = (clip.get("validation") or {}).get("metrics") or {}
    return float(m.get("background_steady", 1.0)) + float(m.get("background_sharp", 1.0))


# ── Pipeline ──────────────────────────────────────────────────────────────────

class AdPipeline:
    def __init__(self, store: AdJobStore):
        self.store = store
        self._runners: dict[str, threading.Thread] = {}
        self._runner_lock = threading.Lock()

    # ---- helpers ----
    def _set_stage(self, job_id: str, key: str, **kw):
        def fn(r):
            st = _stages(r)[key]
            if kw.get("status") == "processing" and not kw.get("keep_start"):
                st["started_at"] = now()
                st["error"] = None
            if kw.get("status") in ("completed", "failed", "skipped"):
                st["completed_at"] = now()
            kw.pop("keep_start", None)
            st.update(kw)
            if kw.get("status") == "processing":
                r["status"] = "processing"
        self.store.update(job_id, fn)

    def _set_clip(self, job_id: str, n: int, **kw):
        def fn(r):
            r["clips"][n - 1].update(kw)
        self.store.update(job_id, fn)

    def _notice(self, job_id: str, text: str):
        def fn(r):
            if text not in r["notices"]:
                r["notices"].append(text)
        self.store.update(job_id, fn)

    # ---- public operations ----
    def start(self, job_id: str):
        self._ensure_runner(job_id)

    def request_regeneration(self, job_id: str, n: int) -> dict:
        with self._runner_lock:
            def fn(r):
                c = r["clips"][n - 1]
                if c["status"] == "processing":
                    raise RuntimeError("This clip is being generated right now.")
                c.update(status="regeneration_requested", error=None, detail="")
                r["final"]["stale"] = True
                r["status"] = "processing"
                r["completed_at"] = None
                r["error"] = None
                st = _stages(r)
                if st["assembly"]["status"] != "processing":
                    st["assembly"].update(status="pending", error=None)
                for k in ("lip_sync", "voiceover"):
                    if st[k]["status"] not in ("skipped", "processing"):
                        st[k].update(status="pending", error=None)
            rec = self.store.update(job_id, fn)
            self._start_locked(job_id)
        return rec

    def resume(self, job_id: str) -> dict:
        with self._runner_lock:
            def fn(r):
                if r["stages"]["reference"]["status"] == "failed":
                    r["stages"]["reference"].update(status="pending", error=None)
                for c in r["clips"]:
                    if c["status"] == "failed":
                        c.update(status="regeneration_requested", error=None, detail="")
                for k in POST_CLIP_STAGES:
                    if _stages(r)[k]["status"] in ("failed", "processing"):
                        r["stages"][k].update(status="pending", error=None)
                r["status"] = "processing"
                r["error"] = None
            rec = self.store.update(job_id, fn)
            self._start_locked(job_id)
        return rec

    def reassemble(self, job_id: str) -> dict:
        with self._runner_lock:
            def fn(r):
                if any(c["status"] != "completed" for c in r["clips"]):
                    raise RuntimeError("All five clips must be completed before the advertisement is assembled.")
                r["final"]["stale"] = True
                st = _stages(r)
                st["assembly"].update(status="pending", error=None)
                for k in ("lip_sync", "voiceover"):
                    if st[k]["status"] != "skipped":
                        st[k].update(status="pending", error=None)
                r["status"] = "processing"
                r["error"] = None
            rec = self.store.update(job_id, fn)
            self._start_locked(job_id)
        return rec

    def is_running(self, job_id: str) -> bool:
        with self._runner_lock:
            t = self._runners.get(job_id)
            return bool(t and t.is_alive())

    def recover_interrupted(self):
        """Server start: jobs that were running when the server stopped are marked for resume."""
        for rec in self.store.all_jobs():
            if rec["status"] not in ACTIVE_STATUSES:
                continue

            def fn(r):
                for k in ("reference", *POST_CLIP_STAGES):
                    if _stages(r)[k]["status"] == "processing":
                        r["stages"][k].update(status="failed" if k == "reference" else "pending",
                                              error="Interrupted by a server restart.")
                for c in r["clips"]:
                    if c["status"] == "processing":
                        c.update(status="failed", error={"message": "Interrupted by a server restart.",
                                                         "kind": "interrupted"}, detail="")
                r["status"] = "needs_attention"
                msg = "The server restarted while this advertisement was being made. Press Resume to continue."
                if msg not in r["notices"]:
                    r["notices"].append(msg)
            self.store.update(rec["id"], fn)

    # ---- runner ----
    def _ensure_runner(self, job_id: str):
        with self._runner_lock:
            self._start_locked(job_id)

    def _start_locked(self, job_id: str):
        t = self._runners.get(job_id)
        if t and t.is_alive():
            return
        t = threading.Thread(target=self._run, args=(job_id,), daemon=True, name=f"ad-{job_id}")
        self._runners[job_id] = t
        t.start()

    def _todo(self, rec: dict) -> list[int]:
        return [c["number"] for c in rec["clips"] if c["status"] in ("pending", "regeneration_requested")]

    def _run(self, job_id: str):
        try:
            while True:
                rec = self.store.get(job_id)
                if rec is None:
                    return
                if rec["stages"]["reference"]["status"] != "completed":
                    if not self._reference_stage(job_id):
                        with self._runner_lock:
                            if self.store.get(job_id)["stages"]["reference"]["status"] == "pending":
                                continue  # resumed meanwhile
                            self._finish(job_id)
                            self._runners.pop(job_id, None)
                            return
                    rec = self.store.get(job_id)
                todo = self._todo(rec)
                if todo:
                    self._run_clips(job_id, todo, rec["continuity"]["mode"])
                    continue
                rec = self.store.get(job_id)
                if all(c["status"] == "completed" for c in rec["clips"]) and rec["final"]["stale"]:
                    self._assemble(job_id)
                with self._runner_lock:
                    rec = self.store.get(job_id)
                    if self._todo(rec):
                        continue
                    self._finish(job_id)
                    self._runners.pop(job_id, None)
                    return
        except Exception as e:
            print(f"[ad_jobs] runner for {job_id} crashed: {type(e).__name__}: {e}")
            try:
                def fn(r):
                    for c in r["clips"]:
                        if c["status"] == "processing":
                            c.update(status="failed", error={"message": "Unexpected error.", "kind": "error"})
                    r["status"] = "needs_attention"
                    r["error"] = {"message": "Something went wrong while making the advertisement. "
                                             "Completed clips were kept; press Resume to continue.",
                                  "detail": f"{type(e).__name__}: {e}"[:200]}
                self.store.update(job_id, fn)
            except Exception:
                pass
        finally:
            with self._runner_lock:
                if self._runners.get(job_id) is threading.current_thread():
                    self._runners.pop(job_id, None)

    def _finish(self, job_id: str):
        def fn(r):
            ref_failed = r["stages"]["reference"]["status"] == "failed"
            all_done = all(c["status"] == "completed" for c in r["clips"])
            if ref_failed:
                r["status"] = "failed"
            elif all_done and not r["final"]["stale"]:
                r["status"] = "completed"
                r["completed_at"] = now()
            else:
                r["status"] = "needs_attention"
        self.store.update(job_id, fn)

    # ---- stage: reference ----
    def _reference_stage(self, job_id: str) -> bool:
        from generation import run_tryon, StepFailed, demo_mode
        rec = self.store.get(job_id)
        d = self.store.job_dir(job_id)
        files, inp = rec["files"], rec["input"]
        self._set_stage(job_id, "reference", status="processing", detail="Preparing the character reference…")
        try:
            if not files.get("tryon"):
                def cb(text):
                    self._set_stage(job_id, "reference", status="processing", detail=text, keep_start=True)
                person, garment = d / files["person"], d / files["garment"]
                if not demo_mode():
                    from pipeline import validate_person_image
                    validate_person_image(str(person))
                path = run_tryon(str(person), str(garment), inp["category"], inp["garment_desc"] or "a garment",
                                 inp["quality"], cb)
                name = "inputs/tryon" + (Path(path).suffix or ".png")
                shutil.copy(path, d / name)
                self.store.update(job_id, lambda r: r["files"].update(tryon=name))
                files["tryon"] = name
            self._set_stage(job_id, "reference", status="processing", keep_start=True,
                            detail="Placing the character in the background…")
            bg = files.get("background")
            bg_path = str(d / bg) if bg and not bg.startswith("preset:") else (
                os.path.join(BASE_DIR, "scene_presets", bg.split(":", 1)[1]) if bg else None)
            backgrounds = files.get("backgrounds") or []
            shots = [(c.get("plan") or {}).get("shot") or "wide" for c in rec["clips"]]
            if backgrounds:
                # A different uploaded background per clip: one scene per clip.
                made = [self._compose_shots(d, f"reference_frame_{i}", str(d / name), True, [shots[i - 1]], rec)
                        for i, name in enumerate(backgrounds, start=1)]
                frames, boxes = [f for m in made for f in m[1]], [b for m in made for b in m[2]]
                first, box = made[0][0], boxes[0]
            else:
                # Built-in scenes are drawn for the fixed spot; an uploaded / generated photo is not.
                first, frames, boxes = self._compose_shots(
                    d, "reference_frame", bg_path, bool(bg) and not bg.startswith("preset:"), shots, rec)
                box = boxes[0]

            key, screens = None, []
            if inp.get("background_motion") == "moving" and (bg_path or backgrounds):
                key, screens = self._screen_frames(
                    d, rec, [str(d / b) for b in backgrounds] or [bg_path], shots,
                    auto_ground=bool(backgrounds) or not bg.startswith("preset:"))

            def save(r):
                r["settings"]["screen"], r["settings"]["screen_frames"] = key, screens
                r["files"]["reference_frame"] = first
                r["files"]["reference_frames"] = frames
                r["continuity"]["reference_frames"] = frames
                r["settings"]["subject_box"] = box  # used by the clip consistency check
                r["settings"]["subject_boxes"] = boxes
            self.store.update(job_id, save)
            self._set_stage(job_id, "reference", status="completed", detail="")
            return True
        except StepFailed as e:
            msg = e.message + (f" (Details: {e.detail})" if e.detail else "")
        except ValueError as e:
            msg = str(e)
        except Exception as e:
            msg = f"Could not prepare the character reference. ({type(e).__name__}: {str(e)[:150]})"
        self._set_stage(job_id, "reference", status="failed", detail="", error=msg)
        self.store.update(job_id, lambda r: r.update(error={"message": msg, "stage": "reference"}))
        return False

    @staticmethod
    def _screen_frames(d: Path, rec: dict, photos: list[str], shots: list[str],
                       auto_ground: bool) -> tuple[str, list[Optional[str]]]:
        """For a moving background: the same person and framing on a plain screen, one picture per clip.
        None for clips that need the place in the picture (sitting, or continuing another clip)."""
        import numpy as np
        from PIL import Image
        from moving_bg import KEYS, choose_key
        from scenes import ASPECTS, _person_cutout, compose_scene, crop_shot
        inp, tryon = rec["input"], str(d / rec["files"]["tryon"])
        size = ASPECTS.get(inp["aspect"], ASPECTS["16:9"])
        key = choose_key(*_person_cutout(tryon))
        made: dict[str, tuple] = {}
        names: list[Optional[str]] = []
        for i, clip in enumerate(rec["clips"]):
            plan = clip.get("plan") or {}
            if plan.get("primary") == "sit" or plan.get("start_from") or "seated" in (plan.get("custom") or ""):
                names.append(None)
                continue
            photo = photos[i % len(photos)]
            if photo not in made:
                path, person = compose_scene(tryon, photo, inp["direction"], inp["aspect"],
                                             auto_ground=auto_ground, scale=2, screen=KEYS[key])
                with Image.open(path) as im:
                    made[photo] = (im.convert("RGB"), person)
                Path(path).unlink(missing_ok=True)
            picture, _ = crop_shot(*made[photo], shots[i])
            name = f"screen_frame_{i + 1}.png"
            picture.resize(size, Image.LANCZOS).save(d / name)
            names.append(name)
        return key, names

    @staticmethod
    def _compose_shots(d: Path, base: str, bg_path: Optional[str], auto_ground: bool, shots: list[str],
                       rec: dict) -> tuple[str, list[str], list[list[float]]]:
        """
        Put the character in one background and cut the framing of every clip out of that one picture
        (made at twice the output size, so a waist-up shot is still sharp).
        Returns (wide frame, frame per shot, person box per shot).
        """
        from PIL import Image
        from scenes import compose_scene, crop_shot, ASPECTS
        inp = rec["input"]
        size = ASPECTS.get(inp["aspect"], ASPECTS["16:9"])
        path, person = compose_scene(str(d / rec["files"]["tryon"]), bg_path, inp["direction"], inp["aspect"],
                                     auto_ground=auto_ground, scale=2)
        try:
            with Image.open(path) as im:
                big = im.convert("RGB")
        finally:
            Path(path).unlink(missing_ok=True)
        wide = f"{base}.jpg"
        big.resize(size, Image.LANCZOS).save(d / wide, quality=95)
        names, boxes, done = [], [], {}
        for shot in shots:
            if shot not in done:
                picture, box = crop_shot(big, person, shot)
                name = wide
                if picture is not big:
                    name = f"{base}_{shot}.jpg"
                    picture.resize(size, Image.LANCZOS).save(d / name, quality=95)
                done[shot] = (name, [round(float(v), 4) for v in box])
            names.append(done[shot][0])
            boxes.append(done[shot][1])
        return wide, names, boxes

    # ---- stage: clips ----
    def _run_clips(self, job_id: str, numbers: list[int], mode: str):
        """Run the clips that can start now. Clips that start from another clip's last frame wait
        for it; the runner loop calls this again for them."""
        from wan_providers import get_manager
        if mode == "chain":
            for n in sorted(numbers):
                self._run_clip(job_id, n)
            return
        rec = self.store.get(job_id)
        waiting = set(numbers)
        ready = [n for n in numbers if self._start_from(rec["clips"][n - 1]) not in waiting]
        ready = ready or sorted(numbers)[:1]
        # One clip per provider (account) at the same time: five accounts -> five clips in parallel.
        workers = max(1, min(len(ready), get_manager().capacity))
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix=f"clip-{job_id}") as ex:
            list(ex.map(lambda n: self._run_clip(job_id, n), ready))

    @staticmethod
    def _start_from(clip: dict) -> Optional[int]:
        """Number of the clip whose last frame this clip continues from (None = reference frame)."""
        dep = (clip.get("plan") or {}).get("start_from")
        return dep if isinstance(dep, int) and 1 <= dep <= NUM_CLIPS and dep != clip["number"] else None

    def _run_clip(self, job_id: str, n: int):
        """Make clip n. When its background did not stay solid, make it again with another seed
        (AD_QUALITY_RETRIES times, default 1) and keep the better take."""
        self._generate_clip(job_id, n)
        for _ in range(quality_retries()):
            first = self.store.get(job_id)["clips"][n - 1]
            if not (first["status"] == "completed" and first["source"] == "ai"
                    and first["validation"]["metrics"].get("ghosting")):
                return
            self._generate_clip(job_id, n, retry=True)
            second = self.store.get(job_id)["clips"][n - 1]
            if second["status"] == "completed" and _solidity(second) >= _solidity(first):
                continue
            keep = ("status", "file", "source", "provider", "space", "last_frame", "validation", "seed",
                    "input_frame", "error", "detail", "provider_attempts", "completed_at")
            self._set_clip(job_id, n, **{k: first[k] for k in keep})
            if second["status"] != "completed":
                return                      # no GPU time left: the first take stays

    def _generate_clip(self, job_id: str, n: int, retry: bool = False):
        from generation import demo_mode, DEMO_DIR
        from media import reencode_h264
        from prompt_engine.continuity import ContinuityContext
        from wan_providers import get_manager, ProviderFailure
        import ad_media

        d = self.store.job_dir(job_id)
        rec = self.store.get(job_id)
        clip = rec["clips"][n - 1]
        attempt = clip["attempt"] + 1
        cont = rec["continuity"]
        ctx = ContinuityContext(job_dir=str(d), **{k: v for k, v in cont.items() if k != "job_dir"})
        dep = self._start_from(clip) if cont["mode"] != "chain" else None
        if dep:
            # The action changed the character's pose in clip `dep` (e.g. sat down), so this clip
            # continues from that clip's last frame instead of the standing reference.
            prev = rec["clips"][dep - 1]
            prev_ok = bool(prev["status"] == "completed" and prev["source"] == "ai" and prev["last_frame"]
                           and (prev["validation"] or {}).get("ok", False))
        else:
            prev = rec["clips"][n - 2] if n > 1 else None
            prev_ok = bool(prev and prev["status"] == "completed" and prev["source"] == "ai"
                           and (prev["validation"] or {}).get("ok", False)
                           and not (prev["validation"] or {}).get("warnings"))
        image, frame_kind = ctx.input_frame(n, prev["last_frame"] if prev else None, prev_ok,
                                            from_clip=bool(dep))
        seed = ctx.seed_for(attempt)
        seconds = rec["settings"]["clip_seconds"]
        self._set_clip(job_id, n, status="processing", attempt=attempt, seed=seed, error=None,
                       detail="The background was not steady; making a better take…" if retry else "Starting…", started_at=now(), completed_at=None, input_frame=frame_kind)

        prompt = clip["prompt"]
        # Moving background: the model animates the person on a plain screen, the photo is added after.
        screens = rec["settings"].get("screen_frames") or []
        screen = screens[n - 1] if frame_kind == "reference_frame" and n <= len(screens) else None
        key, start = rec["settings"].get("screen"), image
        if screen:
            from prompt_engine.prompt_builder import screen_prompt
            start = str(d / screen)
            prompt = screen_prompt(clip["plan"], rec["input"]["subject"], rec["input"]["garment_desc"], key)
        if frame_kind != "reference_frame":     # the picture has the framing of the clip before it
            from prompt_engine.lexicon import CAMERA_SHOTS
            for sentence in CAMERA_SHOTS.values():
                prompt = prompt.replace(sentence, CAMERA_SHOTS["hold"])

        def cb(text):
            self._set_clip(job_id, n, detail=text)

        raw, source, provider, space, attempts, fail_msg = None, None, None, None, [], None
        fail_kind, fail_detail = "unavailable", ""
        if demo_mode():
            demo = os.path.join(DEMO_DIR, "aivideo_1.mp4")
            if os.path.exists(demo):
                raw, source = demo, "demo"
            else:
                fail_msg = "Demo mode is on, so no AI video is generated."
        else:
            try:
                out = get_manager().generate(start, prompt, negative_prompt=clip["negative_prompt"],
                                             seconds=seconds, seed=seed, steps=rec["settings"]["steps"],
                                             preferred=get_manager().provider_for_clip(n).name,
                                             on_status=cb)
                raw, source, provider, space, attempts = out.path, "ai", out.provider, out.space, out.attempts
            except ProviderFailure as e:
                attempts = e.attempts
                fail_msg = e.message
                fail_kind, fail_detail = e.kind, e.detail

        name = f"clips/clip_{n}_a{attempt}.mp4"
        dst = d / name
        if raw and screen and source == "ai":
            import moving_bg
            from scenes import ASPECTS
            from prompt_engine.lexicon import PRIMARY_ACTIONS
            cb("Adding your moving background…")
            photos = rec["files"].get("backgrounds") or [rec["files"]["background"]]
            photo = photos[(n - 1) % len(photos)]
            photo = (os.path.join(BASE_DIR, "scene_presets", photo.split(":", 1)[1])
                     if photo.startswith("preset:") else str(d / photo))
            ok, err = moving_bg.put_behind(
                raw, photo, str(dst), size=ASPECTS[rec["input"]["aspect"]], key=key, number=n,
                shot=clip["plan"].get("shot", "wide"), kind=PRIMARY_ACTIONS[clip["plan"]["primary"]]["kind"],
                direction=rec["input"]["direction"])
            if not ok:
                raw, source, fail_msg, fail_detail = None, None, "The background could not be added.", err
                dst.unlink(missing_ok=True)
        if raw and screen and source == "ai":
            pass
        elif raw:
            if not reencode_h264(raw, str(dst)):
                shutil.copy(raw, dst)
        elif rec["input"]["allow_fallback"] and not retry:
            cb("AI video unavailable – making a static zoom clip instead…")
            ok, err = ad_media.fallback_zoom_clip(image, str(dst), seconds, rec["input"]["aspect"], n - 1)
            if ok:
                source = "fallback"
                self._notice(job_id, f"Clip {n} is a static zoom fallback (not AI): {fail_msg}")
            else:
                fail_msg = f"{fail_msg} The fallback clip could not be made either."
        if source is None:
            err = {"message": fail_msg or "The clip could not be generated.",
                   "kind": fail_kind, "detail": fail_detail}
            self._set_clip(job_id, n, status="failed", error=err, detail="", provider_attempts=attempts,
                           completed_at=now())
            return

        # Compare with the frame the clip really started from; the person box only fits the reference.
        from_ref = frame_kind == "reference_frame"
        boxes = rec["settings"].get("subject_boxes") or []
        box = boxes[n - 1] if n <= len(boxes) else rec["settings"].get("subject_box")
        plan = clip.get("plan") or {}
        sits = plan.get("primary") == "sit" or "seated" in (plan.get("custom") or "")
        on_screen = bool(screen and source == "ai")     # judge what the model made, not the photo we moved
        validation = ad_media.validate_clip(raw if on_screen else str(dst), start if on_screen else image,
                                            ai=source == "ai", expected_seconds=seconds,
                                            box=box if from_ref else None, check_subject=not sits,
                                            shot_box=None if sits else box)
        if on_screen:
            painted = not moving_bg.screen_kept(raw, key)
            melted = not moving_bg.person_solid(raw, key)
            validation["metrics"].update(ghosting=painted or melted,
                                         background_steady=0.0 if painted or melted else 1.0,
                                         background_sharp=1.0, moving_background=True)
            validation["warnings"] = [w for w in validation["warnings"] if "background" not in w]
            if painted:
                validation["warnings"].append("The model painted something behind the character.")
            if melted:
                validation["warnings"].append("The character partly fades into the background.")
        last = ad_media.extract_last_frame(str(dst), str(d / f"clips/clip_{n}_a{attempt}_last.jpg"))
        if not validation["ok"]:
            self._set_clip(job_id, n, status="failed", detail="", provider_attempts=attempts, completed_at=now(),
                           validation=validation,
                           error={"message": "The generated clip is not usable: " + " ".join(validation["errors"]),
                                  "kind": "invalid_output"})
            return

        def fn(r):
            c = r["clips"][n - 1]
            c["history"].append({"attempt": attempt, "file": name, "source": source, "provider": provider,
                                 "seed": seed, "completed_at": now(), "validation_ok": not validation["warnings"]})
            c.update(status="completed", file=name, source=source, provider=provider, space=space,
                     last_frame=(f"clips/clip_{n}_a{attempt}_last.jpg" if last else None),
                     validation=validation, detail="", error=None, provider_attempts=attempts,
                     completed_at=now())
        self.store.update(job_id, fn)

    # ---- stages: assembly + voiceover ----
    def _assemble(self, job_id: str):
        import ad_media
        rec = self.store.get(job_id)
        d = self.store.job_dir(job_id)
        aspect = rec["input"]["aspect"]
        sig = hashlib.sha256("|".join(c["file"] for c in rec["clips"]).encode()).hexdigest()[:10]

        # Lip-sync first (speaking clips only); it returns the voice-over it used and the clips it replaced.
        synced = self._lip_sync_stage(job_id, rec, d, sig)
        if synced is None:
            return
        voice, replaced = synced

        self._set_stage(job_id, "assembly", status="processing", detail="Normalising the clips…")
        norm = self._normalise(job_id, rec, d, sig)
        if norm is None:
            return
        norm = [replaced.get(i + 1, p) for i, p in enumerate(norm)]
        self._set_stage(job_id, "assembly", status="processing", keep_start=True,
                        detail="Joining the clips with transitions…")
        joined = f"assembly/joined_{sig}.mp4"
        ok, err, total = ad_media.join_with_transitions(norm, str(d / joined))
        if not ok:
            return self._stage_failed(job_id, "assembly", "The clips could not be joined.", err)
        self.store.update(job_id, lambda r: r["files"].update(joined=joined))
        self._set_stage(job_id, "assembly", status="completed", detail="")

        inp = rec["input"]
        final_name, voice_used, music_used, info = joined, False, False, {"duration": round(total, 2)}
        if inp["voice"]["script"] or inp["music"]:
            self._set_stage(job_id, "voiceover", status="processing", detail="Recording the voice-over…")
            if inp["voice"]["script"] and not voice:
                voice = self._voice(job_id, rec, d)
            music = str(d / rec["files"]["music"]) if inp["music"] and rec["files"].get("music") else None
            if voice or music:
                self._set_stage(job_id, "voiceover", status="processing", keep_start=True,
                                detail="Mixing the audio…")
                mixed = f"final_{sig}.mp4"
                ok, err, info = ad_media.mix_audio(str(d / joined), str(d / mixed), voice=voice, music=music)
                if ok:
                    final_name, voice_used, music_used = mixed, bool(voice), bool(music)
                    if info.get("voice_cut"):
                        self._notice(job_id, "The voice-over script was longer than the video and was cut.")
                else:
                    self._notice(job_id, "The audio could not be mixed in, so the advertisement is silent.")
                    print(f"[ad_jobs] mix failed for {job_id}: {err}")
            self._set_stage(job_id, "voiceover", status="completed" if (voice_used or music_used) else "failed",
                            detail="", error=None if (voice_used or music_used) else "No audio was added.")

        def fn(r):
            r["files"]["final"] = final_name
            r["final"].update(file=final_name, stale=False, duration=info.get("duration"),
                              voiceover=voice_used, music=music_used, clips_signature=sig,
                              lip_synced=sorted(replaced),
                              assembled_at=now(), fallback_clips=sum(1 for c in r["clips"] if c["source"] == "fallback"))
        self.store.update(job_id, fn)

    def _normalise(self, job_id: str, rec: dict, d: Path, sig: str) -> Optional[list[str]]:
        """Every clip at the same size / fps / codec (kept on disk, so this runs once per set of clips).
        Returns the five paths, or None after reporting the failure on the assembly stage."""
        import ad_media
        norm = []
        for c in rec["clips"]:
            out = d / f"assembly/norm_{c['number']}_{sig}.mp4"
            if not out.exists():
                ok, err = ad_media.normalize_clip(str(d / c["file"]), str(out), rec["input"]["aspect"])
                if not ok:
                    self._stage_failed(job_id, "assembly", f"Clip {c['number']} could not be prepared "
                                                           f"for joining.", err)
                    return None
            norm.append(str(out))
        return norm

    def _voice(self, job_id: str, rec: dict, d: Path) -> Optional[str]:
        """The voice-over audio for this job's script (existing edge-tts, Urdu or English). It is made
        once per script and kept, so the lip-synced clips and the final mix use the same recording."""
        v = rec["input"]["voice"]
        key = hashlib.sha256(f"{v['script']}|{v['lang']}|{rec['input']['subject']}".encode()).hexdigest()[:10]
        path = d / f"assembly/voice_{key}.mp3"
        if path.exists() and path.stat().st_size > 0:
            return str(path)
        try:
            from tts import synthesize
            shutil.move(synthesize(v["script"], v["lang"], rec["input"]["subject"]), path)
            return str(path)
        except Exception as e:
            self._notice(job_id, "The voice-over could not be made, so the advertisement has no voice. "
                                 f"({type(e).__name__}: {str(e)[:120]})")
            return None

    # ---- stage: lip-sync (external LatentSync API) ----
    def _lip_sync_stage(self, job_id: str, rec: dict, d: Path, sig: str):
        """
        Lip-sync the clips during which the voice-over is heard. Returns (voice path or None,
        {clip number: lip-synced normalised clip}), or None when the job must stop here (the failure
        is already reported). Clips without speech are never sent. Finished lip-synced clips are kept
        on disk and reused, so re-assembling or regenerating another clip does not run inference again.
        """
        import ad_media
        import latentsync_client as ls
        from generation import demo_mode
        from media import probe_duration

        def skip(detail: str = ""):
            self._set_stage(job_id, "lip_sync", status="skipped", detail=detail, error=None)

        if not rec["input"]["voice"]["script"]:
            skip()
            return None, {}
        if not ls.is_enabled() or demo_mode():
            skip("Lip-sync is turned off.")
            return None, {}

        self._set_stage(job_id, "lip_sync", status="processing", detail="Recording the voice-over…")
        voice = self._voice(job_id, rec, d)
        if not voice:
            skip("There is no voice-over to lip-sync.")
            return None, {}
        self._set_stage(job_id, "lip_sync", status="processing", keep_start=True, detail="Preparing the clips…")
        norm = self._normalise(job_id, rec, d, sig)
        if norm is None:
            self._set_stage(job_id, "lip_sync", status="pending", detail="")
            return None
        durations = [probe_duration(p) or 0.0 for p in norm]
        voice_seconds = probe_duration(voice) or 0.0
        windows = ad_media.clip_windows(durations)
        speaking = [i + 1 for i, (start, length) in enumerate(windows)
                    if length > 0 and min(voice_seconds, start + length) - start >= MIN_SPEECH_SECONDS]
        marks = {n: ({"status": "pending"} if n in speaking else
                     {"status": "skipped", "detail": "No speech in this clip."}) for n in range(1, len(norm) + 1)}

        def save_marks():
            def fn(r):
                for n, m in marks.items():
                    r["clips"][n - 1]["lip_sync"] = m
            self.store.update(job_id, fn)

        if not speaking:
            save_marks()
            skip("No clip contains speech.")
            return voice, {}

        vkey = Path(voice).stem
        targets = {}
        for n in speaking:
            start, length = windows[n - 1]
            key = hashlib.sha256(f"{rec['clips'][n - 1]['file']}|{vkey}|{start:.2f}|{length:.2f}".encode()
                                 ).hexdigest()[:10]
            targets[n] = d / f"assembly/lipsync_{n}_{key}.mp4"
        replaced = {n: str(p) for n, p in targets.items() if p.exists() and p.stat().st_size > 0}
        for n in replaced:
            marks[n] = {"status": "synced"}
        todo = [n for n in speaking if n not in replaced]

        problem: Optional[str] = None      # why the remaining clips are not sent
        if todo:
            # One health check for the whole job (cached in the client), not one per clip.
            self._set_stage(job_id, "lip_sync", status="processing", keep_start=True,
                            detail="Connecting to the lip-sync GPU…")
            h = ls.health()
            if not h["ok"]:
                problem = h["detail"] or "The lip-sync server is not available."

        def wait_for_gpu(n: int) -> Optional[str]:
            """None when the GPU is free; otherwise why this clip cannot be sent."""
            h = ls.wait_until_free(on_wait=lambda waited: self._set_stage(
                job_id, "lip_sync", status="processing", keep_start=True,
                detail=f"The lip-sync GPU is busy; waiting to send clip {n} ({int(waited)} s)…"))
            if not h["ok"]:
                return h["detail"] or "The lip-sync server is not available."
            if h.get("busy"):
                return "The lip-sync GPU stayed busy with another request."
            return None

        for i, n in enumerate(todo, start=1):
            if problem:
                marks[n] = {"status": "failed", "detail": problem}
                continue
            start, length = windows[n - 1]
            problem = wait_for_gpu(n)
            if problem:
                marks[n] = {"status": "failed", "detail": problem}
                continue
            self._set_stage(job_id, "lip_sync", status="processing", keep_start=True,
                            detail=f"Processing lip-sync on the GPU: clip {n} "
                                   f"({i} of {len(todo)} speaking clips)…")
            segment = d / f"assembly/voiceseg_{n}_{uuid.uuid4().hex[:8]}.wav"
            raw = None
            try:
                ok, err = ad_media.cut_audio(voice, str(segment), start, length)
                if not ok:
                    raise ls.LatentSyncError(f"The voice-over part for clip {n} could not be prepared.", "failed")
                try:
                    raw = ls.lip_sync(norm[n - 1], str(segment), str(d / "assembly"))
                except ls.LatentSyncError as e:
                    # "busy" means the server refused the upload before doing any work, so sending it
                    # once more when the GPU is free does not repeat an inference.
                    if e.kind != "busy" or wait_for_gpu(n):
                        raise
                    raw = ls.lip_sync(norm[n - 1], str(segment), str(d / "assembly"))
                got = probe_duration(raw) or 0.0
                if got < length * 0.5:
                    raise ls.LatentSyncError(f"The lip-synced clip is too short ({got:.1f} s of {length:.1f} s).",
                                             "invalid_output")
                # Same size / fps / length as the clip it replaces; the audio returned by the API is
                # dropped here, so the voice-over is only added once, in the final mix.
                tmp = targets[n].with_suffix(".tmp.mp4")
                ok, err = ad_media.normalize_clip(raw, str(tmp), rec["input"]["aspect"], seconds=length)
                if not ok:
                    tmp.unlink(missing_ok=True)
                    raise ls.LatentSyncError("The lip-synced clip could not be prepared for joining.",
                                             "invalid_output")
                os.replace(tmp, targets[n])
                replaced[n] = str(targets[n])
                marks[n] = {"status": "synced"}
            except ls.LatentSyncError as e:
                marks[n] = {"status": "failed", "detail": str(e)}
                print(f"[ad_jobs] lip-sync failed for {job_id} clip {n} ({e.kind}): {e}")
                if e.service_down or e.kind == "busy":
                    problem = str(e)   # the next clips would fail the same way; do not send them
            finally:
                for p in (segment, Path(raw) if raw else None):
                    if p:
                        p.unlink(missing_ok=True)
        save_marks()

        failed = [n for n in speaking if n not in replaced]
        if not failed:
            self._set_stage(job_id, "lip_sync", status="completed", error=None,
                            detail=f"Lip-synced clip{'s' if len(replaced) > 1 else ''} "
                                   f"{', '.join(map(str, sorted(replaced)))}.")
            return voice, replaced
        reason = marks[failed[0]]["detail"]
        which = f"clip{'s' if len(failed) > 1 else ''} {', '.join(map(str, failed))}"
        if not ls.fallback_enabled():
            self._stage_failed(job_id, "lip_sync", f"Lip-sync failed for {which}: {reason}", reason)
            return None
        self._notice(job_id, f"Lip-sync was not applied to {which}, so the original video is used there "
                             f"with the voice-over on top. ({reason})")
        self._set_stage(job_id, "lip_sync", status="completed" if replaced else "failed", detail="",
                        error=f"Not applied to {which}: {reason}")
        return voice, replaced

    def _stage_failed(self, job_id: str, key: str, message: str, detail: str):
        print(f"[ad_jobs] {key} failed for {job_id}: {detail}")
        self._set_stage(job_id, key, status="failed", detail="", error=message)
        self.store.update(job_id, lambda r: r.update(error={"message": message + " Press Retry assembly to try again.",
                                                            "stage": key}))


# ── Singletons ────────────────────────────────────────────────────────────────

_store: Optional[AdJobStore] = None
_pipeline: Optional[AdPipeline] = None
_singleton_lock = threading.Lock()


def get_pipeline() -> AdPipeline:
    global _store, _pipeline
    with _singleton_lock:
        if _pipeline is None:
            _store = AdJobStore(AD_ROOT)
            _pipeline = AdPipeline(_store)
        return _pipeline


def set_pipeline(p: Optional[AdPipeline]):
    global _pipeline, _store
    with _singleton_lock:
        _pipeline = p
        _store = p.store if p else None


def new_job_id() -> str:
    return uuid.uuid4().hex[:12]
