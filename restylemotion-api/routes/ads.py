"""
routes/ads.py – five-scene advertisement API.

POST /api/ads/plan                               preview the five scene prompts (no generation)
POST /api/ads/generate                           create a job, returns {job_id}
GET  /api/ads/history                            the user's advertisement jobs
GET  /api/ads/providers                          Wan 2.2 provider status (no secrets)
GET  /api/ads/lipsync/health                     external LatentSync API status (no secrets)
GET  /api/ads/{job_id}                           full details incl. scene prompts
GET  /api/ads/{job_id}/status                    status, stages, clip statuses, real progress
POST /api/ads/{job_id}/clips/{n}/regenerate      regenerate one clip only
POST /api/ads/{job_id}/resume                    continue failed / interrupted work
POST /api/ads/{job_id}/assemble                  retry the final assembly
GET  /api/ads/{job_id}/download                  final MP4 for its owner
GET  /api/ads/{job_id}/media/{name}?exp&sig      signed, expiring media URL (for <video>/<img>)

Auth follows the existing project convention: the X-User-Id header (see routes/results.py).
"""
from __future__ import annotations

import hashlib
import io
import os
import secrets
import threading
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response, StreamingResponse

router = APIRouter(prefix="/ads")

MAX_IMAGE_BYTES = 15 * 1024 * 1024
MAX_AUDIO_BYTES = 25 * 1024 * 1024
MAX_SCRIPT_CHARS = 1000
IMAGE_FORMATS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".ogg"}
CLIP_SECONDS = {"draft": 3.0, "final": 5.0}
NUM_BACKGROUNDS = 5   # "multi" background mode: one uploaded background per clip
MAX_ACTIVE_PER_USER = int(os.environ.get("AD_MAX_ACTIVE_PER_USER", "2") or 2)

_create_lock = threading.Lock()


# ── helpers ───────────────────────────────────────────────────────────────────

def _user(x_user_id: Optional[str]) -> str:
    from ad_jobs import safe_id
    if not x_user_id or not x_user_id.strip():
        raise HTTPException(401, "Please log in to create advertisements.")
    try:
        return safe_id(x_user_id.strip())
    except ValueError:
        raise HTTPException(401, "Invalid user.")


def _owned(job_id: str, user_id: str) -> dict:
    from ad_jobs import get_pipeline
    store = get_pipeline().store
    if store.owner(job_id) != user_id:
        raise HTTPException(404, "Advertisement not found.")
    rec = store.get(job_id)
    if rec is None:
        raise HTTPException(404, "Advertisement not found.")
    return rec


async def _read(f: Optional[UploadFile], limit: int, label: str) -> Optional[bytes]:
    if f is None or not f.filename:
        return None
    data = await f.read()
    if not data:
        raise HTTPException(400, f"The {label} file is empty.")
    if len(data) > limit:
        raise HTTPException(413, f"The {label} file is too large (max {limit // (1024 * 1024)} MB).")
    return data


def _check_image(data: bytes, label: str, min_w: int, min_h: int) -> str:
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(data))
        fmt = im.format
        im.verify()
        w, h = Image.open(io.BytesIO(data)).size
    except Exception:
        raise HTTPException(400, f"The {label} is not a valid image.")
    if fmt not in IMAGE_FORMATS:
        raise HTTPException(400, f"The {label} must be a JPG, PNG or WEBP image.")
    if w < min_w or h < min_h:
        raise HTTPException(400, f"The {label} is too small ({w}×{h}); use at least {min_w}×{min_h}.")
    return IMAGE_FORMATS[fmt]


def _sha(data: Optional[bytes]) -> str:
    return hashlib.sha256(data).hexdigest()[:16] if data else ""


def _tryon_from_results(result_id: str, user_id: str) -> tuple[Path, dict]:
    from routes.results import _read as read_results, OUTPUTS
    rec = next((r for r in read_results() if r.get("id") == result_id), None)
    if not rec or rec.get("user_id") != user_id:
        raise HTTPException(404, "That try-on result was not found in your results.")
    url = rec.get("tryon_url") or ""
    path = (OUTPUTS / url.lstrip("/").replace("outputs/", "", 1)).resolve()
    if not url or not str(path).startswith(str(OUTPUTS.resolve())) or not path.exists():
        raise HTTPException(400, "That result has no try-on image. Choose another result.")
    return path, rec


def _engine():
    from prompt_engine import PromptEnhancementEngine
    return PromptEnhancementEngine()


def _scene_words(analysis, scene_text: str) -> str:
    """What the background should show when nothing is uploaded: the user's own description if
    they typed one, otherwise the place named in the action prompt ("" = none)."""
    return " ".join((scene_text or "").split())[:200] or (analysis.scene or "")


def _generate_background_image(scene: str, aspect: str) -> tuple[Optional[str], Optional[str]]:
    """(image path, None) or (None, notice). Runs the text-to-image Space; never raises."""
    import hf_spaces
    from generation import demo_mode
    from prompt_engine.background import background_image_prompt
    if demo_mode():
        return None, None
    try:
        return hf_spaces.generate_background(background_image_prompt(scene), aspect), None
    except hf_spaces.SpaceError as e:
        print(f"[ads] background generation failed: {e.detail or e.message}")
        return None, (f"A background for \"{scene}\" could not be generated ({e.message}) "
                      f"A preset background is used instead.")
    except Exception as e:
        print(f"[ads] background generation failed: {type(e).__name__}: {e}")
        return None, f"A background for \"{scene}\" could not be generated. A preset background is used instead."


def _background(engine_analysis, mode: str, preset_id: Optional[str], scene_text: str,
                bg_path: Optional[str], generated_path: Optional[str] = None, preview: bool = False,
                bg_paths: Optional[list] = None):
    """`generated_path`: image already generated from the prompt (Automatic mode).
    `preview`: plan only – describe the background that would be generated, without making it."""
    from prompt_engine.background import (uploaded_background, preset_background, choose_preset_id,
                                          generated_background, multi_background)
    from scenes import load_presets, get_preset, preset_image_path
    if mode == "multi":   # a different uploaded background for every clip
        return multi_background(bg_paths or [None] * NUM_BACKGROUNDS, engine_analysis.location), None
    if mode == "upload":
        if not bg_path:
            raise HTTPException(400, "Please upload a background image, or choose a preset background.")
        return uploaded_background(bg_path, scene_text, engine_analysis.location), None
    if mode == "auto":
        scene = _scene_words(engine_analysis, scene_text)
        if scene and (generated_path or preview):
            ctx = generated_background(generated_path, scene)
            ctx.notices.append(f"The background is generated from your prompt: \"{scene}\".")
            return ctx, None
    presets = load_presets()
    if mode == "preset" and preset_id:
        try:
            preset = get_preset(preset_id)
        except ValueError:
            raise HTTPException(400, f"Unknown background preset '{preset_id}'.")
        return preset_background(preset, auto_selected=False, prompt_location=engine_analysis.location,
                                 image_path=preset_image_path(preset)), None
    pid, reason = choose_preset_id(engine_analysis.location, engine_analysis.primary_kind, [p["id"] for p in presets])
    preset = get_preset(pid)
    ctx = preset_background(preset, auto_selected=True, prompt_location=engine_analysis.location,
                            image_path=preset_image_path(preset))
    ctx.notices.append(f"Background '{preset['label']}' was selected automatically ({reason}).")
    return ctx, reason


def _validate_common(subject: str, aspect: str, quality: str, direction: str, continuity: str,
                     background_mode: str, voice_lang: str):
    from scenes import DIRECTIONS
    if subject not in ("man", "woman", "person"):
        raise HTTPException(400, "subject must be man, woman or person.")
    if aspect not in ("16:9", "9:16"):
        raise HTTPException(400, "aspect must be 16:9 or 9:16.")
    if quality not in CLIP_SECONDS:
        raise HTTPException(400, "quality must be draft or final.")
    if direction not in DIRECTIONS:
        raise HTTPException(400, "Invalid direction.")
    if continuity not in ("anchor", "chain"):
        raise HTTPException(400, "continuity must be anchor or chain.")
    if background_mode not in ("auto", "preset", "upload", "multi"):
        raise HTTPException(400, "background_mode must be auto, preset, upload or multi.")
    if voice_lang not in ("en", "ur"):
        raise HTTPException(400, "voice_lang must be en or ur.")


# ── plan (no generation) ──────────────────────────────────────────────────────

@router.post("/plan")
async def plan(
    prompt: str = Form(...),
    subject: str = Form("person"),
    garment_desc: str = Form(""),
    background_mode: str = Form("auto"),
    background_preset: Optional[str] = Form(None),
    scene_text: str = Form(""),
    background_file: Optional[UploadFile] = File(None),
    quality: str = Form("final"),
):
    from prompt_engine import EnhancementRequest, InvalidPrompt
    _validate_common(subject, "16:9", quality, "toward_camera", "anchor", background_mode, "en")
    engine = _engine()
    try:
        analysis = engine.analyze(prompt, subject)
    except InvalidPrompt as e:
        raise HTTPException(400, str(e))
    tmp = None
    try:
        data = await _read(background_file, MAX_IMAGE_BYTES, "background")
        if data:
            ext = _check_image(data, "background", 320, 180)
            import tempfile
            fd, tmp = tempfile.mkstemp(suffix=ext, prefix="tmp_upload_adplan_")
            with os.fdopen(fd, "wb") as f:
                f.write(data)
        mode = "upload" if (background_mode == "upload" or data) else background_mode
        bg, _ = _background(analysis, mode, background_preset, scene_text, tmp, preview=True)
        result = engine.enhance(EnhancementRequest(prompt, subject, garment_desc, bg, CLIP_SECONDS[quality]), analysis)
        return result.to_dict()
    finally:
        if tmp:
            try:
                os.remove(tmp)
            except OSError:
                pass


# ── generate ──────────────────────────────────────────────────────────────────

@router.post("/generate")
async def generate(
    prompt: str = Form(...),
    subject: str = Form("person"),
    garment_desc: str = Form(""),
    category: str = Form("upper"),
    tryon_result_id: Optional[str] = Form(None),
    tryon_file: Optional[UploadFile] = File(None),
    person: Optional[UploadFile] = File(None),
    garment: Optional[UploadFile] = File(None),
    background_mode: str = Form("auto"),
    background_preset: Optional[str] = Form(None),
    background_file: Optional[UploadFile] = File(None),
    background_files: List[UploadFile] = File(default=[]),
    scene_text: str = Form(""),
    aspect: str = Form("16:9"),
    quality: str = Form("final"),
    direction: str = Form("toward_camera"),
    continuity: str = Form("anchor"),
    background_motion: str = Form("still"),
    allow_fallback: str = Form("true"),
    voice_script: str = Form(""),
    voice_lang: str = Form("en"),
    music_file: Optional[UploadFile] = File(None),
    x_user_id: Optional[str] = Header(None),
):
    import ad_jobs
    from prompt_engine import EnhancementRequest, InvalidPrompt
    from prompt_engine.continuity import ContinuityContext

    user_id = _user(x_user_id)
    _validate_common(subject, aspect, quality, direction, continuity, background_mode, voice_lang)
    if background_motion not in ("still", "moving"):
        raise HTTPException(400, "background_motion must be still or moving.")
    if background_motion == "moving":
        continuity = "anchor"   # every clip starts from its own picture of the person
    if category not in ("upper", "lower", "dress"):
        raise HTTPException(400, "category must be upper, lower or dress.")
    voice_script = " ".join((voice_script or "").split())
    if len(voice_script) > MAX_SCRIPT_CHARS:
        raise HTTPException(400, f"The voice-over script must be under {MAX_SCRIPT_CHARS} characters.")
    garment_desc = " ".join((garment_desc or "").split())[:120]

    engine = _engine()
    try:
        analysis = engine.analyze(prompt, subject)
    except InvalidPrompt as e:
        raise HTTPException(400, str(e))

    # ── character reference ──
    files_in: dict[str, tuple[bytes, str]] = {}   # job-relative name -> (bytes, label)
    tryon_src: Optional[Path] = None
    if tryon_result_id:
        tryon_src, res = _tryon_from_results(tryon_result_id.strip(), user_id)
        garment_desc = garment_desc or ("" if res.get("garment_desc") == "a garment" else res.get("garment_desc", ""))
        category = res.get("category", category)
        source = "result"
    else:
        t = await _read(tryon_file, MAX_IMAGE_BYTES, "try-on image")
        if t:
            files_in["inputs/tryon" + _check_image(t, "try-on image", 256, 256)] = (t, "tryon")
            source = "tryon_upload"
        else:
            p = await _read(person, MAX_IMAGE_BYTES, "person photo")
            g = await _read(garment, MAX_IMAGE_BYTES, "garment photo")
            if not (p and g):
                raise HTTPException(400, "Choose a try-on result, upload a try-on image, or upload both a "
                                         "person photo and a garment photo.")
            files_in["inputs/person" + _check_image(p, "person photo", 300, 400)] = (p, "person")
            files_in["inputs/garment" + _check_image(g, "garment photo", 100, 100)] = (g, "garment")
            source = "tryon_run"

    if background_mode == "multi":
        uploads = [f for f in (background_files or []) if f is not None and f.filename]
        if len(uploads) != NUM_BACKGROUNDS:
            raise HTTPException(400, f"Upload exactly {NUM_BACKGROUNDS} background images, one for each clip "
                                     f"(you uploaded {len(uploads)}).")
        for i, f in enumerate(uploads, start=1):
            data = await _read(f, MAX_IMAGE_BYTES, f"background {i}")
            files_in[f"inputs/background_{i}" + _check_image(data, f"background {i}", 320, 180)] = (
                data, f"background_{i}")
        background_file = None
        continuity = "anchor"   # every clip starts from its own background, so clips cannot be chained
    bg_bytes = await _read(background_file, MAX_IMAGE_BYTES, "background")
    if background_mode == "upload" and not bg_bytes:
        raise HTTPException(400, "Please upload a background image, or choose a preset / automatic background.")
    if bg_bytes and background_mode != "multi":
        background_mode = "upload"
        files_in["inputs/background" + _check_image(bg_bytes, "background", 320, 180)] = (bg_bytes, "background")

    music = await _read(music_file, MAX_AUDIO_BYTES, "music")
    if music:
        ext = os.path.splitext(music_file.filename or "")[1].lower()
        if ext not in AUDIO_EXTS:
            raise HTTPException(400, "Background music must be MP3, WAV, M4A, AAC or OGG.")
        files_in["inputs/music" + ext] = (music, "music")

    fingerprint = hashlib.sha256("|".join([
        user_id, analysis.original_prompt.lower(), subject, garment_desc.lower(), category,
        tryon_result_id or "", *(f"{k}:{_sha(v[0])}" for k, v in sorted(files_in.items())),
        background_mode, background_preset or "", scene_text.strip().lower(), aspect, quality, direction,
        continuity, background_motion, allow_fallback, voice_script, voice_lang,
    ]).encode()).hexdigest()

    pipeline = ad_jobs.get_pipeline()
    store = pipeline.store

    def _active():
        return [r for r in store.list_for_user(user_id) if r["status"] in ad_jobs.ACTIVE_STATUSES]

    # No uploaded background and no preset chosen: make one from the place the prompt describes.
    # Done before the job is created (the scene prompts depend on the image) and outside the lock.
    generated_bg, bg_notice = None, None
    if background_mode == "auto" and _scene_words(analysis, scene_text):
        active = _active()
        if not any(r.get("fingerprint") == fingerprint for r in active) and len(active) < MAX_ACTIVE_PER_USER:
            generated_bg, bg_notice = await run_in_threadpool(
                _generate_background_image, _scene_words(analysis, scene_text), aspect)

    with _create_lock:
        active = _active()
        dup = next((r for r in active if r.get("fingerprint") == fingerprint), None)
        if dup:
            return {"job_id": dup["id"], "duplicate": True}
        if len(active) >= MAX_ACTIVE_PER_USER:
            raise HTTPException(429, f"You already have {len(active)} advertisements in progress. "
                                     f"Please wait for one to finish.")

        job_id = ad_jobs.new_job_id()
        names = {v[1]: k for k, v in files_in.items()}
        files = {"person": names.get("person"), "garment": names.get("garment"),
                 "tryon": names.get("tryon"), "background": names.get("background"),
                 "music": names.get("music"), "reference_frame": None, "joined": None, "final": None,
                 "backgrounds": [names[f"background_{i}"] for i in range(1, NUM_BACKGROUNDS + 1)
                                 if f"background_{i}" in names]}
        if tryon_src is not None:
            files["tryon"] = "inputs/tryon" + (tryon_src.suffix or ".jpg")

        # Create the job directory first so the uploaded background can be analysed in place.
        job_dir = store.root / user_id / job_id
        try:
            job_dir.mkdir(parents=True, exist_ok=False)
            for sub in ("inputs", "clips", "assembly"):
                (job_dir / sub).mkdir()
            for name, (data, _) in files_in.items():
                (job_dir / name).write_bytes(data)
            if tryon_src is not None:
                (job_dir / files["tryon"]).write_bytes(tryon_src.read_bytes())

            if generated_bg:
                from PIL import Image
                files["background"] = "inputs/background.jpg"
                Image.open(generated_bg).convert("RGB").save(job_dir / files["background"], quality=93)
                generated_bg = str(job_dir / files["background"])
            bg_path = str(job_dir / files["background"]) if files["background"] else None
            bg, _ = _background(analysis, background_mode, background_preset, scene_text, bg_path,
                                generated_path=generated_bg,
                                bg_paths=[str(job_dir / n) for n in files["backgrounds"]])
            if bg_notice:
                bg.notices.append(bg_notice)
            if bg.mode == "preset":
                files["background"] = f"preset:{os.path.basename(bg.image_path)}"
            clip_seconds = CLIP_SECONDS[quality]
            result = await run_in_threadpool(
                engine.enhance, EnhancementRequest(prompt, subject, garment_desc, bg, clip_seconds), analysis)
            enh = result.to_dict()
            seed_base = secrets.randbelow(2_000_000_000)
            settings = {"model": "Wan 2.2 image-to-video", "steps": 4, "guidance_scale": 1.0,
                        "clip_seconds": clip_seconds, "num_clips": ad_jobs.NUM_CLIPS, "seed_base": seed_base,
                        "output_fps": 24, "transition_seconds": 0.5,
                        "size": "1280x720" if aspect == "16:9" else "720x1280"}
            ctx = ContinuityContext(
                job_dir=str(job_dir), reference_frame="reference_frame.jpg",
                character_reference=files["tryon"] or "", character_description=enh["character_description"],
                shared_instructions=enh["shared_instructions"], negative_prompt=enh["negative_prompt"],
                person_reference=files["person"], outfit_reference=files["garment"],
                background_reference=files["background"], mode=continuity, seed_base=seed_base,
                reference_frames=[f"reference_frame_{i}.jpg" for i in range(1, len(files["backgrounds"]) + 1)],
                settings={k: settings[k] for k in ("model", "steps", "clip_seconds", "guidance_scale")})
            inputs = {
                "prompt": analysis.original_prompt, "subject": analysis.subject, "garment_desc": garment_desc,
                "category": category, "character_source": source, "tryon_result_id": tryon_result_id,
                "background": {"mode": bg.mode, "preset_id": bg.preset_id, "label": bg.label,
                               "auto_selected": bg.auto_selected, "generated": bg.generated,
                               "per_clip": bg.independent,
                               "description": bg.description,
                               "ambient": bg.ambient},
                "aspect": aspect, "quality": quality, "direction": direction, "continuity": continuity,
                "background_motion": background_motion,
                "allow_fallback": allow_fallback.lower() in ("true", "1", "yes", "on"),
                "voice": {"script": voice_script, "lang": voice_lang}, "music": bool(music),
            }
            rec = ad_jobs.new_record(job_id=job_id, user_id=user_id, fingerprint=fingerprint, inputs=inputs,
                                     files=files, enhancement=enh, settings=settings,
                                     continuity=ctx.to_dict(), notices=list(enh["notices"]))
            # The directory already exists, so write job.json through the store's locked writer.
            with store.lock(job_id):
                store._write(job_dir / "job.json", rec)
            with store._reg:
                store._index[job_id] = user_id
        except HTTPException:
            import shutil
            shutil.rmtree(job_dir, ignore_errors=True)
            raise
        except Exception as e:
            import shutil
            shutil.rmtree(job_dir, ignore_errors=True)
            print(f"[ads] create failed: {type(e).__name__}: {e}")
            raise HTTPException(500, "The advertisement could not be created. Please try again.")

    pipeline.start(job_id)
    return {"job_id": job_id, "duplicate": False}


# ── read ──────────────────────────────────────────────────────────────────────

@router.get("/history")
async def history(limit: int = 30, x_user_id: Optional[str] = Header(None)):
    import ad_jobs
    user_id = _user(x_user_id)
    recs = ad_jobs.get_pipeline().store.list_for_user(user_id)[:max(1, min(limit, 100))]
    return {"items": [ad_jobs.history_item(r) for r in recs]}


@router.get("/providers")
async def providers(force: bool = False):
    from wan_providers import get_manager
    m = get_manager()
    return {"providers": await run_in_threadpool(m.status, force),
            "failover_on_quota": m.failover_on_quota, "max_attempts_per_clip": m.max_attempts}


@router.get("/lipsync/health")
async def lipsync_health(force: bool = False):
    """Status of the remote LatentSync API (never contains the URL or the key):
    enabled, fallback, reachable, cuda_available, gpu_name, busy, error (+ the older ok/api/gpu names)."""
    import latentsync_client as ls
    if not ls.is_enabled():
        return {"enabled": False, "fallback": ls.fallback_enabled(), "ok": False, "reachable": False,
                "cuda_available": None, "gpu_name": None, "busy": None,
                "detail": "Lip-sync is turned off (LATENTSYNC_ENABLED).", "error": None}
    h = await run_in_threadpool(ls.health, force)
    return {"enabled": True, "fallback": ls.fallback_enabled(), **h, "reachable": h["api"],
            "cuda_available": h["gpu"], "error": None if h["ok"] else (h["detail"] or "Not available.")}


@router.get("/{job_id}")
async def detail(job_id: str, x_user_id: Optional[str] = Header(None)):
    import ad_jobs
    rec = _owned(job_id, _user(x_user_id))
    out = ad_jobs.public_view(rec, include_prompts=True)
    out["running"] = ad_jobs.get_pipeline().is_running(job_id)
    return out


@router.get("/{job_id}/status")
async def status(job_id: str, x_user_id: Optional[str] = Header(None)):
    import ad_jobs
    rec = _owned(job_id, _user(x_user_id))
    out = ad_jobs.public_view(rec, include_prompts=False)
    out["running"] = ad_jobs.get_pipeline().is_running(job_id)
    return out


# ── actions ───────────────────────────────────────────────────────────────────

@router.post("/{job_id}/clips/{clip_number}/regenerate")
async def regenerate(job_id: str, clip_number: int, x_user_id: Optional[str] = Header(None)):
    import ad_jobs
    rec = _owned(job_id, _user(x_user_id))
    if not 1 <= clip_number <= ad_jobs.NUM_CLIPS:
        raise HTTPException(400, f"clip_number must be between 1 and {ad_jobs.NUM_CLIPS}.")
    if rec["stages"]["reference"]["status"] != "completed":
        raise HTTPException(409, "The character reference is not ready yet. Use Resume instead.")
    try:
        rec = ad_jobs.get_pipeline().request_regeneration(job_id, clip_number)
    except RuntimeError as e:
        raise HTTPException(409, str(e))
    return ad_jobs.public_view(rec, include_prompts=False)


@router.post("/{job_id}/resume")
async def resume(job_id: str, x_user_id: Optional[str] = Header(None)):
    import ad_jobs
    _owned(job_id, _user(x_user_id))
    p = ad_jobs.get_pipeline()
    if p.is_running(job_id):
        raise HTTPException(409, "This advertisement is still being made.")
    return ad_jobs.public_view(p.resume(job_id), include_prompts=False)


@router.post("/{job_id}/assemble")
async def assemble(job_id: str, x_user_id: Optional[str] = Header(None)):
    import ad_jobs
    _owned(job_id, _user(x_user_id))
    p = ad_jobs.get_pipeline()
    if p.is_running(job_id):
        raise HTTPException(409, "This advertisement is still being made.")
    try:
        return ad_jobs.public_view(p.reassemble(job_id), include_prompts=False)
    except RuntimeError as e:
        raise HTTPException(409, str(e))


# ── files ─────────────────────────────────────────────────────────────────────

def _file_in_job(job_id: str, name: str) -> Path:
    import ad_jobs
    store = ad_jobs.get_pipeline().store
    try:
        base = store.job_dir(job_id).resolve()
    except (KeyError, ValueError):
        raise HTTPException(404, "File not found.")
    path = (base / name).resolve()
    if not str(path).startswith(str(base) + os.sep) or path.name == "job.json" or not path.is_file():
        raise HTTPException(404, "File not found.")
    return path


def _ranged(path: Path, request: Request, media_type: str, filename: Optional[str] = None):
    """FileResponse with HTTP Range support (Starlette 0.37 has none), needed for video seeking."""
    size = path.stat().st_size
    rng = request.headers.get("range", "")
    disp = {"Content-Disposition": f'attachment; filename="{filename}"'} if filename else {}
    if not rng.startswith("bytes="):
        return FileResponse(str(path), media_type=media_type, headers={"Accept-Ranges": "bytes", **disp})
    try:
        start_s, end_s = rng[6:].split(",")[0].split("-")
        start = int(start_s) if start_s else max(0, size - int(end_s))
        end = int(end_s) if (end_s and start_s) else size - 1
        end = min(end, size - 1)
        if start > end or start >= size:
            raise ValueError
    except ValueError:
        return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})

    def body():
        with open(path, "rb") as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = f.read(min(1 << 16, left))
                if not chunk:
                    break
                left -= len(chunk)
                yield chunk
    return StreamingResponse(body(), status_code=206, media_type=media_type, headers={
        "Content-Range": f"bytes {start}-{end}/{size}", "Accept-Ranges": "bytes",
        "Content-Length": str(end - start + 1), **disp})


def _media_type(path: Path) -> str:
    return {".mp4": "video/mp4", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
            ".webp": "image/webp", ".mp3": "audio/mpeg"}.get(path.suffix.lower(), "application/octet-stream")


@router.get("/{job_id}/media/{name:path}")
async def media(job_id: str, name: str, request: Request, exp: int = 0, sig: str = ""):
    import ad_jobs
    if not ad_jobs.verify(job_id, name, exp, sig):
        raise HTTPException(403, "This link has expired. Reload the page.")
    path = _file_in_job(job_id, name)
    return _ranged(path, request, _media_type(path))


@router.get("/{job_id}/download")
async def download(job_id: str, request: Request, x_user_id: Optional[str] = Header(None)):
    rec = _owned(job_id, _user(x_user_id))
    if rec["final"]["stale"] or not rec["final"]["file"]:
        raise HTTPException(409, "The final advertisement is not ready yet.")
    path = _file_in_job(job_id, rec["final"]["file"])
    return _ranged(path, request, "video/mp4", filename=f"restylemotion_ad_{job_id}.mp4")
