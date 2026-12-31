import os, shutil, uuid
from gradio_client import handle_file
from kaggle_client import KaggleClient, JobTimeout, is_quota_error, is_connection_error, short

OUT_DIR = "outputs"
os.makedirs(OUT_DIR, exist_ok=True)

AI_VIDEO_LIMIT = 600  # seconds (10 min) for the whole AI video call, including the retry

_kaggle = KaggleClient("KAGGLE_VIDEO_URL")


def reset_client():
    _kaggle.reset()


def _reencode(src: str, dst: str):
    """Re-encode to H.264 yuv420p faststart so browsers can play it."""
    import imageio_ffmpeg
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    ret = os.system(
        f'"{ffmpeg}" -y -i "{src}" -vcodec libx264 -pix_fmt yuv420p '
        f'-movflags +faststart "{dst}" 2>nul'
    )
    return ret == 0


def run_ai_video(image_path: str, prompt: str, duration: float = 3.0) -> str:
    try:
        result = _kaggle.call(
            handle_file(image_path), prompt, float(duration),
            api_name="/make_video", limit=AI_VIDEO_LIMIT,
        )
    except JobTimeout as e:
        raise TimeoutError(
            f"The AI video took longer than {AI_VIDEO_LIMIT // 60} minutes and was cancelled. "
            f"(Details: {short(e)})"
        )
    except Exception as e:
        if is_quota_error(str(e)):
            raise RuntimeError(
                "The free GPU quota for AI video is used up. Please try again later. "
                f"(Details: {short(e)})"
            )
        if is_connection_error(e):
            raise RuntimeError(
                "The AI video server is not reachable. Restart the Kaggle video notebook "
                f"and update KAGGLE_VIDEO_URL. (Details: {short(e)})"
            )
        raise RuntimeError(f"AI video failed. (Details: {short(e)})")

    raw_path = str(result)
    out_path = os.path.join(OUT_DIR, f"aivideo_{uuid.uuid4().hex[:8]}.mp4")

    # Try to re-encode; if ffmpeg fails just copy as-is
    if not _reencode(raw_path, out_path):
        shutil.copy(raw_path, out_path)

    return out_path
