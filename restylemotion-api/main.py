import os
import json
import uuid
import hashlib
from pathlib import Path
from datetime import datetime

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import Optional

from emails import INVALID_EMAIL, is_valid_email, normalize_email

# Load .env file so COLAB_URL and other vars are available via os.environ
load_dotenv()

app = FastAPI(title="ReStyleMotion API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Include routers ──────────────────────────────────────────────────────────
from routes.preprocess import router as preprocess_router
from routes.generate import router as generate_router
from routes.results import router as results_router
from routes.ads import router as ads_router
app.include_router(preprocess_router, prefix="/api")
app.include_router(generate_router, prefix="/api")
app.include_router(results_router, prefix="/api")
app.include_router(ads_router, prefix="/api")   # five-scene advertisements


@app.on_event("startup")
def _recover_ad_jobs():
    """Mark five-scene ad jobs interrupted by a restart so users can resume them (no auto GPU use)."""
    try:
        from ad_jobs import get_pipeline
        get_pipeline().recover_interrupted()
    except Exception as e:
        print(f"[startup] ad job recovery failed: {type(e).__name__}: {e}")

# ── Serve outputs as static files ────────────────────────────────────────────
OUTPUTS_DIR = os.path.join(os.path.dirname(__file__), "outputs")
os.makedirs(OUTPUTS_DIR, exist_ok=True)
app.mount("/outputs", StaticFiles(directory=OUTPUTS_DIR), name="outputs")

# ── Advertisement scene presets (thumbnails / backgrounds) ───────────────────
from scenes import SCENE_DIR, load_presets
load_presets()  # draws placeholders for any missing scene photo
app.mount("/scenes", StaticFiles(directory=SCENE_DIR), name="scenes")

# ── COLAB_URL (also kept here for /update-colab-url runtime override) ─────────
def get_colab_url() -> str:
    return os.environ.get("COLAB_URL", "").rstrip("/")

# ── User store (users.json) ───────────────────────────────────────────────────
USERS_FILE = Path(__file__).parent / "users.json"

def read_users() -> list[dict]:
    if not USERS_FILE.exists():
        return []
    return json.loads(USERS_FILE.read_text())

def write_users(users: list[dict]):
    USERS_FILE.write_text(json.dumps(users, indent=2))

def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()

def find_user(email: str) -> Optional[dict]:
    email = normalize_email(email)
    return next((u for u in read_users() if normalize_email(u["email"]) == email), None)

def require_email(value: str) -> str:
    """The address in its normal form, or a 400 error when it is not an e-mail address."""
    if not is_valid_email(value):
        raise HTTPException(400, INVALID_EMAIL)
    return normalize_email(value)

def require_new_email(value: str) -> str:
    email = require_email(value)
    if email == ADMIN_EMAIL or find_user(email):
        raise HTTPException(400, "An account with this email already exists.")
    return email

def _safe(u: dict) -> dict:
    return {k: v for k, v in u.items() if k != "password"}

def read_users_safe() -> list[dict]:
    return [_safe(u) for u in read_users()]

# ── Auth models ───────────────────────────────────────────────────────────────
class RegisterBody(BaseModel):
    name: str
    email: str
    password: str

class EmailBody(BaseModel):
    email: str

class LoginBody(BaseModel):
    email: str
    password: str

class UpdateProfileBody(BaseModel):
    id: str
    name: str

class ChangePasswordBody(BaseModel):
    email: str
    new_password: str

ADMIN_EMAIL = "admin@restylemotion.com"

# ── Auth endpoints ────────────────────────────────────────────────────────────
@app.post("/auth/check-email")
async def check_email(body: EmailBody):
    """Called before a signup code is sent: is this a usable, not yet registered address?"""
    require_new_email(body.email)
    return {"ok": True}

@app.post("/auth/register")
async def register(body: RegisterBody):
    email = require_new_email(body.email)
    users = read_users()
    new_user = {
        "id": f"user-{uuid.uuid4().hex[:12]}",
        "name": body.name,
        "email": email,
        "password": hash_password(body.password),
        "role": "user",
        "blocked": False,
        "createdAt": datetime.utcnow().isoformat(),
    }
    users.append(new_user)
    write_users(users)
    print(f"[register] New user: {new_user['id']}")
    return _safe(new_user)

@app.post("/auth/login")
async def login(body: LoginBody):
    email = require_email(body.email)
    if email == ADMIN_EMAIL:
        if body.password == "admin123":
            return {
                "id": "admin-1", "name": "Admin", "email": ADMIN_EMAIL,
                "role": "admin", "blocked": False,
                "createdAt": "2024-01-01T00:00:00",
            }
        raise HTTPException(401, "Invalid email or password.")
    user = find_user(email)
    if not user or user["password"] != hash_password(body.password):
        raise HTTPException(401, "Invalid email or password.")
    if user.get("blocked"):
        raise HTTPException(403, "Your account has been blocked. Contact admin.")
    print(f"[login] {user['id']}")
    return _safe(user)

@app.get("/auth/users")
async def get_users():
    return read_users_safe()

@app.post("/auth/update-profile")
async def update_profile(body: UpdateProfileBody):
    users = read_users()
    updated = None
    for u in users:
        if u["id"] == body.id:
            u["name"] = body.name
            updated = u
            break
    if not updated:
        raise HTTPException(404, "User not found.")
    write_users(users)
    return _safe(updated)

@app.post("/auth/change-password")
async def change_password(body: ChangePasswordBody):
    email = normalize_email(body.email)
    users = read_users()
    for u in users:
        if normalize_email(u["email"]) == email:
            u["password"] = hash_password(body.new_password)
            write_users(users)
            return {"success": True}
    raise HTTPException(404, "User not found.")

@app.post("/auth/block/{user_id}")
async def block_user(user_id: str, blocked: bool = True):
    users = read_users()
    for u in users:
        if u["id"] == user_id:
            u["blocked"] = blocked
            write_users(users)
            return _safe(u)
    raise HTTPException(404, "User not found.")

@app.delete("/auth/delete/{user_id}")
async def delete_user(user_id: str):
    users = read_users()
    new_list = [u for u in users if u["id"] != user_id]
    if len(new_list) == len(users):
        raise HTTPException(404, "User not found.")
    write_users(new_list)
    return {"success": True}

# ── Core endpoints ────────────────────────────────────────────────────────────
@app.get("/")
async def root():
    return {"status": "running", "project": "ReStyleMotion", "colab_url": get_colab_url()}

@app.get("/health")
async def health():
    colab_url = get_colab_url()
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.get(f"{colab_url}/", headers={"ngrok-skip-browser-warning": "true"})
        return {"fastapi": "ok", "colab": r.json()}
    except Exception as e:
        return {"fastapi": "ok", "colab": f"unreachable – {str(e)}"}

# Legacy endpoint kept for backward compatibility — new one is POST /api/preprocess
@app.post("/process-image")
async def process_image(
    person: UploadFile = File(...),
    outfit: UploadFile = File(...),
    bg_prompt: str = "",
):
    colab_url = get_colab_url()
    person_bytes = await person.read()
    outfit_bytes = await outfit.read()
    try:
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(
                f"{colab_url}/preprocess",
                files={
                    "person": (person.filename, person_bytes, person.content_type),
                    "outfit": (outfit.filename, outfit_bytes, outfit.content_type),
                },
                data={"bg_prompt": bg_prompt},
                headers={"ngrok-skip-browser-warning": "true"},
            )
        response.raise_for_status()
        return response.json()
    except httpx.TimeoutException:
        raise HTTPException(504, "Colab timed out.")
    except httpx.HTTPStatusError as e:
        raise HTTPException(e.response.status_code, f"Colab error: {e.response.text}")
    except Exception as e:
        raise HTTPException(502, f"Could not reach Colab: {str(e)}")

@app.post("/update-colab-url")
async def update_colab_url(url: str):
    os.environ["COLAB_URL"] = url.rstrip("/")
    print(f"[update-colab-url] Updated to: {url}")
    return {"message": "Colab URL updated", "colab_url": url.rstrip("/")}
