"""
media.py – small ffmpeg helpers (bundled ffmpeg from imageio-ffmpeg).
"""
import re, subprocess
from typing import Optional


def ffmpeg_exe() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def run_ffmpeg(*args: str, timeout: int = 300) -> bool:
    try:
        r = subprocess.run([ffmpeg_exe(), "-y", *args], capture_output=True, timeout=timeout)
        return r.returncode == 0
    except Exception as e:
        print(f"[media] ffmpeg failed: {type(e).__name__}: {e}")
        return False


# Every step of an advertisement encodes the picture again, so each one must lose almost nothing.
H264 = ("-c:v", "libx264", "-preset", "fast", "-crf", "16")


def reencode_h264(src: str, dst: str) -> bool:
    """Re-encode to H.264 yuv420p faststart so browsers can play it."""
    return run_ffmpeg("-i", src, *H264, "-pix_fmt", "yuv420p",
                      "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-movflags", "+faststart", "-an", dst)


def probe_duration(path: str) -> Optional[float]:
    try:
        r = subprocess.run([ffmpeg_exe(), "-i", path], capture_output=True, timeout=30)
    except Exception:
        return None
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr.decode(errors="ignore"))
    if not m:
        return None
    h, mnt, s = m.groups()
    return int(h) * 3600 + int(mnt) * 60 + float(s)


def mux_audio(video: str, audio: str, dst: str, max_extend: float = 10.0) -> tuple[bool, bool]:
    """
    Put `audio` under `video`. If the audio is longer, the last frame is held (up to max_extend s).
    Returns (ok, audio_was_cut).
    """
    vdur, adur = probe_duration(video), probe_duration(audio)
    extend = 0.0
    if vdur and adur and adur > vdur:
        extend = min(adur - vdur, max_extend)
    cut = bool(vdur and adur and adur > vdur + max_extend)
    args = ["-i", video, "-i", audio, "-map", "0:v:0", "-map", "1:a:0"]
    if extend > 0:
        args += ["-vf", f"tpad=stop_mode=clone:stop_duration={extend:.2f}",
                 "-vcodec", "libx264", "-pix_fmt", "yuv420p"]
    else:
        args += ["-c:v", "copy"]
    args += ["-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", dst]
    return run_ffmpeg(*args), cut
