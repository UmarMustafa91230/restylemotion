import os, uuid, shutil, tempfile, threading
from typing import Optional
from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Request, Header
from fastapi.concurrency import run_in_threadpool

router = APIRouter()

DEMO_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "demo_results")
OUT_DIR  = os.path.join(os.path.dirname(os.path.dirname(__file__)), "outputs")


def default_prompt() -> str:
    from scenes import build_prompt
    return build_prompt(None, "toward_camera", "person")


# ── In-memory job store ───────────────────────────────────────────────────────
_jobs: dict[str, dict] = {}
_jobs_lock = threading.Lock()


def _set(job_id: str, **kwargs):
    with _jobs_lock:
        _jobs[job_id].update(kwargs)


def _new_job(mode: str) -> dict:
    return {
        "status": "queued", "stage": "", "stage_detail": "", "error": None, "mode": mode,
        "tryon_url": None, "composed_url": None,
        "ai_video_url": None, "ai_video_error": None,
        "notices": [], "prompt": "", "result_id": None,
    }


def _url(path: str) -> str:
    return f"/outputs/{os.path.basename(path)}"


# ── Background job ────────────────────────────────────────────────────────────
def _run_job(job_id: str, p: dict):
    """
    p: person_path, garment_path, category, desc, quality, mode ("classic" | "ad"), prompt, duration,
       user_id, background_label, bg_path (classic) /
       scene_bg_path (ad, None = neutral gradient), direction, aspect, subject, ad_script, voice_lang
    Classic stages: tryon -> background -> ai_video [-> voiceover] -> done
    Ad stages:      tryon -> scene -> ad_video [-> voiceover] -> done
    """
    from generation import run_tryon, run_video, StepFailed, demo_mode
    status_cb = lambda text: _set(job_id, stage_detail=text)
    notices: list[str] = []
    details: list[str] = []
    try:
        # Stage 1: try-on (+ full-body validation when not demo)
        _set(job_id, status="running", stage="tryon", stage_detail="")
        if not demo_mode():
            try:
                from pipeline import validate_person_image
                validate_person_image(p["person_path"])
            except ValueError as e:
                _set(job_id, status="error", error=str(e))
                return
        try:
            tryon_path = run_tryon(p["person_path"], p["garment_path"], p["category"], p["desc"],
                                   p["quality"], status_cb)
        except StepFailed as e:
            msg = e.message + (f" (Details: {e.detail})" if e.detail else "")
            _set(job_id, status="error", error=msg)
            return
        _set(job_id, tryon_url=_url(tryon_path))

        # Stage 2: background (classic) or scene first frame (ad)
        if p["mode"] == "ad":
            _set(job_id, stage="scene", stage_detail="Composing the first frame…")
            from scenes import compose_first_frame
            composed_path = compose_first_frame(tryon_path, p.get("scene_bg_path"),
                                                p["direction"], p["aspect"])
        else:
            _set(job_id, stage="background", stage_detail="")
            from pipeline import apply_background
            composed_path = apply_background(tryon_path, p["bg_path"])
        _set(job_id, composed_url=_url(composed_path))

        # Stage 3: video
        _set(job_id, stage="ad_video" if p["mode"] == "ad" else "ai_video", stage_detail="")
        video_path = None
        try:
            video_path = run_video(composed_path, p["prompt"], p["duration"], p["quality"], status_cb)
        except StepFailed as e:
            notices.append(e.message)
            if e.detail:
                details.append(e.detail)
        except Exception as e:
            notices.append("The video step failed.")
            details.append(f"{type(e).__name__}: {e}"[:200])

        # Stage 4 (optional): voice-over
        if video_path and p.get("ad_script"):
            _set(job_id, stage="voiceover", stage_detail="Recording the voice-over…")
            from tts import add_voiceover
            voiced, notice = add_voiceover(video_path, p["ad_script"], p.get("voice_lang", "en"),
                                           p.get("subject", "person"))
            if voiced:
                video_path = voiced
            if notice:
                notices.append(notice)

        _set(job_id,
             ai_video_url=_url(video_path) if video_path else None,
             ai_video_error=" ".join(notices) or None,
             notices=notices,
             error=" | ".join(details) or None,
             status="done", stage="done", stage_detail="")

        # ── Persist result ────────────────────────────────────────────────────
        if p["user_id"]:
            try:
                from routes.results import save_result
                with _jobs_lock:
                    j = dict(_jobs[job_id])
                result_id = save_result(
                    p["user_id"],
                    category=p["category"],
                    garment_desc=p["desc"],
                    background_label=p["background_label"],
                    motion_prompt=p["prompt"],
                    status="done",
                    ai_video_error=j.get("ai_video_error"),
                    is_demo=demo_mode(),
                    tryon_url=j.get("tryon_url"),
                    composed_url=j.get("composed_url"),
                    ai_video_url=j.get("ai_video_url"),
                    person_path=p["person_path"],
                    extra={"mode": p["mode"], "quality": p["quality"], "notices": notices},
                )
                _set(job_id, result_id=result_id)
            except Exception as e:
                print(f"[generate] save_result failed: {e}")

    except Exception as e:
        _set(job_id, status="error", error=f"Something went wrong. (Details: {type(e).__name__}: {e})"[:300])
        # Save errored result if we at least got a tryon
        if p["user_id"]:
            try:
                from routes.results import save_result
                with _jobs_lock:
                    j = dict(_jobs[job_id])
                if j.get("tryon_url"):
                    save_result(
                        p["user_id"],
                        category=p["category"], garment_desc=p["desc"],
                        background_label=p["background_label"],
                        motion_prompt=p["prompt"], status="error",
                        error_message=j.get("error"), is_demo=demo_mode(),
                        tryon_url=j.get("tryon_url"),
                        composed_url=j.get("composed_url"),
                        person_path=p["person_path"],
                        extra={"mode": p["mode"], "quality": p["quality"]},
                    )
            except Exception as se:
                print(f"[generate] save_result (error path) failed: {se}")
    finally:
        for key in ("person_path", "garment_path", "bg_path", "scene_bg_path"):
            path = p.get(key)
            try:
                if path and "tmp_upload" in path:
                    os.remove(path)
            except OSError:
                pass


async def _save_upload(f: UploadFile, kind: str) -> str:
    path = os.path.join(tempfile.gettempdir(), f"tmp_upload_{kind}_{uuid.uuid4().hex[:8]}.jpg")
    with open(path, "wb") as out:
        out.write(await f.read())
    return path


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.post("/generate")
async def generate(
    person: UploadFile = File(...),
    garment: UploadFile = File(...),
    category: str = Form("upper"),
    desc: str = Form("a garment"),
    mode: str = Form("classic"),
    quality: str = Form("final"),
    # classic
    background_preset: Optional[str] = Form(None),
    background_file: Optional[UploadFile] = File(None),
    motion_prompt: str = Form(""),
    ai_duration: float = Form(3.0),
    # advertisement
    scene_preset: Optional[str] = Form(None),
    scene_file: Optional[UploadFile] = File(None),
    scene_text: str = Form(""),
    direction: str = Form("toward_camera"),
    subject: str = Form("person"),
    aspect: str = Form("16:9"),
    ad_script: str = Form(""),
    voice_lang: str = Form("en"),
    x_user_id: Optional[str] = Header(None),
):
    from scenes import DIRECTIONS, SUBJECTS, ASPECTS, build_prompt, scene_description, get_preset, preset_image_path

    if category not in ("upper", "lower", "dress"):
        raise HTTPException(400, "category must be upper, lower, or dress.")
    if mode not in ("classic", "ad"):
        raise HTTPException(400, "mode must be classic or ad.")
    quality = quality.lower() if quality.lower() in ("draft", "final") else "final"
    duration = float(max(2.0, min(5.0, ai_duration)))

    p = dict(category=category, desc=desc or "a garment", quality=quality, mode=mode,
             duration=duration, user_id=x_user_id or "")
    p["person_path"] = await _save_upload(person, "person")
    p["garment_path"] = await _save_upload(garment, "garment")
    # Optional voice-over (both modes): the script is spoken by edge-tts and put under the video.
    p.update(ad_script=" ".join(ad_script.split())[:1000],
             voice_lang=voice_lang if voice_lang in ("en", "ur") else "en",
             subject=subject if subject in SUBJECTS else "person")

    if mode == "ad":
        if direction not in DIRECTIONS or subject not in SUBJECTS or aspect not in ASPECTS:
            raise HTTPException(400, "Invalid direction, subject or aspect ratio.")
        p.update(direction=direction, aspect=aspect)
        preset_id = None
        if scene_file and scene_file.filename:
            p["scene_bg_path"] = await _save_upload(scene_file, "scene")
            p["background_label"] = "custom scene"
        elif scene_text.strip():
            p["scene_bg_path"] = None  # typed scene: neutral gradient, text goes in the prompt
            p["background_label"] = scene_text.strip()[:60]
        else:
            preset_id = scene_preset or "studio"
            try:
                preset = get_preset(preset_id)
            except ValueError as e:
                raise HTTPException(400, str(e))
            p["scene_bg_path"] = preset_image_path(preset)
            p["background_label"] = preset["label"]
        p["prompt"] = motion_prompt.strip() or build_prompt(
            scene_description(preset_id, scene_text), direction, subject)
    else:
        if background_file and background_file.filename:
            p["bg_path"] = await _save_upload(background_file, "bg")
            p["background_label"] = "custom"
        else:
            from presets import get_preset_path
            p["background_label"] = background_preset or "studio"
            try:
                p["bg_path"] = get_preset_path(p["background_label"])
            except ValueError as e:
                raise HTTPException(400, str(e))
        p["prompt"] = motion_prompt.strip() or default_prompt()

    job_id = uuid.uuid4().hex[:12]
    with _jobs_lock:
        _jobs[job_id] = {**_new_job(mode), "prompt": p["prompt"]}

    threading.Thread(target=_run_job, args=(job_id, p), daemon=True).start()
    return {"job_id": job_id}


@router.get("/jobs/{job_id}")
async def get_job(job_id: str):
    with _jobs_lock:
        job = _jobs.get(job_id)
    if job is None:
        raise HTTPException(404, "Job not found.")
    return job


@router.get("/health")
async def health():
    import hf_spaces
    # Validate required configuration
    missing = []
    if not os.environ.get("HF_TOKEN_TRYON", "").strip():
        missing.append("HF_TOKEN_TRYON")
    video_tokens_set = hf_spaces.video_tokens_set()
    if not video_tokens_set:
        missing.append("HF_TOKEN_VIDEO_1 (at least one video token is required)")
    for key in ("IDM_SPACE", "OOTD_SPACE", "VIDEO_SPACE"):
        # These have defaults so only warn if explicitly set to blank
        val = os.environ.get(key, "").strip()
        if key in os.environ and not val:
            missing.append(f"{key} is set but empty")
    return {
        "status": "running",
        "spaces": {k: hf_spaces.space_name(k) for k in hf_spaces.SPACES},
        "hf_token_tryon_set": bool(os.environ.get("HF_TOKEN_TRYON", "").strip()),
        "hf_token_video_set": bool(video_tokens_set),
        "hf_token_video_tokens_set": video_tokens_set,
        "demo_mode": os.environ.get("DEMO_MODE", "").lower() == "true",
        "missing_config": missing,
    }


@router.get("/health/spaces")
async def health_spaces(force: bool = False):
    """Loads each Space client and checks its api_name (no GPU used). Cached for 60 s."""
    import hf_spaces
    return await run_in_threadpool(hf_spaces.check_spaces, force)


@router.get("/usage/today")
async def usage_today():
    import hf_spaces
    from datetime import date
    return {"date": date.today().isoformat(), "calls": hf_spaces.usage_today()}


@router.get("/scenes")
async def list_scenes():
    from scenes import load_presets
    return [
        {"id": s["id"], "label": s["label"], "description": s["description"],
         "image_url": f"/scenes/{s['image']}"}
        for s in load_presets()
    ]


@router.get("/ad/prompt")
async def ad_prompt(scene_id: str = "", scene_text: str = "",
                    direction: str = "toward_camera", subject: str = "person"):
    from scenes import build_prompt, scene_description
    return {"prompt": build_prompt(scene_description(scene_id or None, scene_text), direction, subject)}


@router.get("/defaults")
async def defaults():
    return {"classic_prompt": default_prompt()}


@router.post("/admin/save-demo-video")
async def save_demo_video(request: Request, filename: str = Form(...)):
    """Copy an existing output file to demo_results/aivideo_1.mp4. Localhost only."""
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1", "localhost"):
        raise HTTPException(403, "Only accessible from localhost.")
    src = os.path.join(OUT_DIR, filename)
    if not os.path.exists(src):
        raise HTTPException(404, f"File not found in outputs/: {filename}")
    os.makedirs(DEMO_DIR, exist_ok=True)
    dst = os.path.join(DEMO_DIR, "aivideo_1.mp4")
    shutil.copy(src, dst)
    return {"saved": dst}
