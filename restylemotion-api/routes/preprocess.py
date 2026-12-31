from fastapi import APIRouter, UploadFile, File, Form, HTTPException
import httpx
import os
from dotenv import load_dotenv

load_dotenv()

router = APIRouter()
COLAB_URL = os.getenv("COLAB_URL", "").rstrip("/")

print(f"[startup] COLAB_URL = {COLAB_URL}")

# Was /health, which shadowed the main /api/health in routes/generate.py.
@router.get("/health/colab")
async def health_check():
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"{COLAB_URL}/health",
                headers={
                    "ngrok-skip-browser-warning": "true",
                    "User-Agent": "FastAPI-Client"
                }
            )
            if response.status_code == 200:
                return {
                    "fastapi": "ok",
                    "colab": "running ✅"
                }
            return {"fastapi": "ok", "colab": "error"}
    except Exception as e:
        return {"fastapi": "ok", "colab": f"unreachable – {str(e)}"}


@router.post("/preprocess")
async def preprocess_image(
    person: UploadFile = File(...),
    outfit: UploadFile = File(None),
    bg_prompt: str = Form("")
):
    print(f"[preprocess] person={person.filename}")
    print(f"[preprocess] Forwarding → {COLAB_URL}/preprocess")

    try:
        person_data = await person.read()

        # Colab "image" field expect karta hai
        files = {
            "image": (
                person.filename,
                person_data,
                person.content_type or "image/jpeg"
            )
        }

        async with httpx.AsyncClient(timeout=180.0) as client:
            response = await client.post(
                f"{COLAB_URL}/preprocess",
                files=files,
                headers={
                    "ngrok-skip-browser-warning": "true",
                    "User-Agent": "FastAPI-Client"
                }
            )

        print(f"[preprocess] Colab status: {response.status_code}")

        if response.status_code == 200:
            return response.json()
        else:
            print(f"[preprocess] Error: {response.text[:200]}")
            raise HTTPException(
                status_code=502,
                detail=f"Colab returned {response.status_code}"
            )

    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="Colab timeout!")
    except HTTPException:
        raise
    except Exception as e:
        print(f"[preprocess] Exception: {e}")
        raise HTTPException(status_code=500, detail=str(e))