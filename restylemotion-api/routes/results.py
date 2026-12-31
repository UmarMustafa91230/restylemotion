"""
routes/results.py
Persistent generation results — one JSON file per user, files under outputs/{user_id}/{result_id}/
"""
import os, json, shutil, uuid
from pathlib import Path
from typing import Optional
from fastapi import APIRouter, HTTPException, Header
from PIL import Image

router = APIRouter()

BASE_DIR   = Path(__file__).parent.parent          # restylemotion-api/
OUTPUTS    = BASE_DIR / "outputs"
RESULTS_DB = BASE_DIR / "results.json"             # flat-file store
MAX_RESULTS_PER_USER = 50
THUMB_W = 400


# ── JSON store helpers ────────────────────────────────────────────────────────

def _read() -> list[dict]:
    if not RESULTS_DB.exists():
        return []
    try:
        return json.loads(RESULTS_DB.read_text(encoding="utf-8"))
    except Exception:
        return []

def _write(records: list[dict]):
    RESULTS_DB.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")

def _get_user_id(x_user_id: Optional[str]) -> str:
    if not x_user_id or not x_user_id.strip():
        raise HTTPException(401, "Not authenticated. Send X-User-Id header.")
    return x_user_id.strip()


# ── File helpers ──────────────────────────────────────────────────────────────

def result_dir(user_id: str, result_id: str) -> Path:
    d = OUTPUTS / user_id / result_id
    d.mkdir(parents=True, exist_ok=True)
    return d

def make_thumbnail(src_path: str, user_id: str, result_id: str) -> Optional[str]:
    """Resize image to max THUMB_W wide, save as thumb.jpg, return /outputs/... URL."""
    try:
        img = Image.open(src_path).convert("RGB")
        w, h = img.size
        if w > THUMB_W:
            img = img.resize((THUMB_W, int(h * THUMB_W / w)), Image.LANCZOS)
        d = result_dir(user_id, result_id)
        thumb_path = d / "thumb.jpg"
        img.save(str(thumb_path), quality=85)
        return f"/outputs/{user_id}/{result_id}/thumb.jpg"
    except Exception as e:
        print(f"[results] thumbnail failed: {e}")
        return None

def copy_to_result_dir(src: Optional[str], user_id: str, result_id: str, name: str) -> Optional[str]:
    """Copy a file from outputs/ root into outputs/{user_id}/{result_id}/. Returns new /outputs/... URL."""
    if not src:
        return None
    # src is like /outputs/tryon_abc123.png
    filename = src.lstrip("/").replace("outputs/", "", 1)
    full_src = OUTPUTS / filename
    if not full_src.exists():
        return src  # already a URL or missing — keep as-is
    d = result_dir(user_id, result_id)
    dst = d / name
    shutil.copy2(str(full_src), str(dst))
    return f"/outputs/{user_id}/{result_id}/{name}"

def delete_result_files(user_id: str, result_id: str):
    d = OUTPUTS / user_id / result_id
    if d.exists():
        shutil.rmtree(str(d))

def enforce_retention(user_id: str):
    """Delete oldest results if user exceeds MAX_RESULTS_PER_USER."""
    records = _read()
    user_records = sorted(
        [r for r in records if r["user_id"] == user_id],
        key=lambda r: r["created_at"]
    )
    to_delete = user_records[:max(0, len(user_records) - MAX_RESULTS_PER_USER + 1)]
    if not to_delete:
        return
    ids_to_delete = {r["id"] for r in to_delete}
    for r in to_delete:
        delete_result_files(user_id, r["id"])
    _write([r for r in records if r["id"] not in ids_to_delete])
    print(f"[results] retention: deleted {len(to_delete)} old result(s) for {user_id}")


# ── Public save function (called from generate.py) ────────────────────────────

def save_result(
    user_id: str,
    *,
    category: str,
    garment_desc: str,
    background_label: str,
    motion_prompt: str,
    status: str,
    error_message: Optional[str] = None,
    ai_video_error: Optional[str] = None,
    is_demo: bool = False,
    tryon_url: Optional[str] = None,
    composed_url: Optional[str] = None,
    ai_video_url: Optional[str] = None,
    person_path: Optional[str] = None,
    extra: Optional[dict] = None,
) -> str:
    """Persist a finished (or errored) job. Returns the new result_id."""
    result_id = uuid.uuid4().hex[:16]

    # Copy files into per-result directory with stable names
    tryon_stored    = copy_to_result_dir(tryon_url,    user_id, result_id, "tryon.jpg")
    composed_stored = copy_to_result_dir(composed_url, user_id, result_id, "composed.jpg")
    ai_video_stored = copy_to_result_dir(ai_video_url, user_id, result_id, "ai_video.mp4")

    # Person thumbnail — from person_path (temp file) or tryon as fallback
    thumb_url = None
    thumb_src = person_path or (OUTPUTS / (tryon_url or "").lstrip("/").replace("outputs/", "", 1) if tryon_url else None)
    if thumb_src and Path(str(thumb_src)).exists():
        thumb_url = make_thumbnail(str(thumb_src), user_id, result_id)
    elif tryon_stored:
        full = OUTPUTS / user_id / result_id / "tryon.jpg"
        if full.exists():
            thumb_url = make_thumbnail(str(full), user_id, result_id)

    from datetime import datetime
    record = {
        "id":               result_id,
        "user_id":          user_id,
        "created_at":       datetime.utcnow().isoformat(),
        "category":         category,
        "garment_desc":     garment_desc,
        "background_label": background_label,
        "motion_prompt":    motion_prompt,
        "status":           status,
        "error_message":    error_message,
        "ai_video_error":   ai_video_error,
        "is_demo":          is_demo,
        "thumb_url":        thumb_url,
        "tryon_url":        tryon_stored,
        "composed_url":     composed_stored,
        "ai_video_url":     ai_video_stored,
        **(extra or {}),
    }

    enforce_retention(user_id)
    records = _read()
    records.append(record)
    _write(records)
    print(f"[results] saved result {result_id} for user {user_id} (status={status})")
    return result_id


# ── API endpoints ─────────────────────────────────────────────────────────────

@router.get("/results")
async def list_results(
    page: int = 1,
    page_size: int = 12,
    x_user_id: Optional[str] = Header(None),
):
    user_id = _get_user_id(x_user_id)
    records = _read()
    user_records = sorted(
        [r for r in records if r["user_id"] == user_id],
        key=lambda r: r["created_at"],
        reverse=True,
    )
    total = len(user_records)
    start = (page - 1) * page_size
    page_records = user_records[start: start + page_size]

    # Return only list-safe fields
    items = [
        {
            "id":               r["id"],
            "created_at":       r["created_at"],
            "category":         r["category"],
            "garment_desc":     r["garment_desc"],
            "background_label": r["background_label"],
            "status":           r["status"],
            "is_demo":          r["is_demo"],
            "thumb_url":        r.get("thumb_url"),
            "tryon_url":        r.get("tryon_url"),
            "ai_video_error":   r.get("ai_video_error"),
            "mode":             r.get("mode", "classic"),
        }
        for r in page_records
    ]
    return {"total": total, "page": page, "page_size": page_size, "items": items}


@router.get("/results/{result_id}")
async def get_result(
    result_id: str,
    x_user_id: Optional[str] = Header(None),
):
    user_id = _get_user_id(x_user_id)
    records = _read()
    record = next((r for r in records if r["id"] == result_id), None)
    if not record or record["user_id"] != user_id:
        raise HTTPException(404, "Result not found.")
    return record


@router.delete("/results/{result_id}")
async def delete_result(
    result_id: str,
    x_user_id: Optional[str] = Header(None),
):
    user_id = _get_user_id(x_user_id)
    records = _read()
    record = next((r for r in records if r["id"] == result_id), None)
    if not record or record["user_id"] != user_id:
        raise HTTPException(404, "Result not found.")
    delete_result_files(user_id, result_id)
    _write([r for r in records if r["id"] != result_id])
    return {"success": True}
