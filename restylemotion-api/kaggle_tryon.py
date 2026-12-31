import os, shutil, uuid
from gradio_client import handle_file
from kaggle_client import KaggleClient, JobTimeout, is_quota_error, is_connection_error, short

OUT_DIR = "outputs"
os.makedirs(OUT_DIR, exist_ok=True)

TRYON_LIMIT = 300  # seconds (5 min) for the whole try-on call, including the retry

_kaggle = KaggleClient("KAGGLE_URL")


def reset_client():
    _kaggle.reset()


def run_tryon(person_path: str, garment_path: str, category: str = "upper", desc: str = "a garment") -> str:
    try:
        result_path = _kaggle.call(
            handle_file(person_path), handle_file(garment_path), category, desc,
            api_name="/tryon_pipeline", limit=TRYON_LIMIT,
        )
    except JobTimeout as e:
        raise TimeoutError(
            f"The try-on took longer than {TRYON_LIMIT // 60} minutes and was cancelled. "
            f"(Details: {short(e)})"
        )
    except Exception as e:
        msg = str(e)
        if is_quota_error(msg):
            raise RuntimeError(
                "The free GPU quota is used up for now. Try again later or use demo mode. "
                f"(Details: {short(e)})"
            )
        if is_connection_error(e):
            raise RuntimeError(
                "The Kaggle server link is not reachable. Restart the Kaggle notebook and "
                f"update KAGGLE_URL. (Details: {short(e)})"
            )
        raise RuntimeError(f"Kaggle call failed. (Details: {short(e)})")

    out_path = os.path.join(OUT_DIR, f"tryon_{uuid.uuid4().hex[:8]}.png")
    shutil.copy(result_path, out_path)
    return out_path
