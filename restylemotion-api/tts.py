"""
tts.py – optional voice-over for adverts: edge-tts (free online text-to-speech), mixed in with ffmpeg.
Nothing runs locally.
"""
import os, uuid, asyncio, time
from typing import Optional

from media import mux_audio

OUT_DIR = os.path.join(os.path.dirname(__file__), "outputs")

LANGS = ("en", "ur")
VOICES = {
    ("en", "woman"): "en-US-JennyNeural", ("en", "man"): "en-US-GuyNeural", ("en", "person"): "en-US-JennyNeural",
    ("ur", "woman"): "ur-PK-UzmaNeural",  ("ur", "man"): "ur-PK-AsadNeural", ("ur", "person"): "ur-PK-UzmaNeural",
}


def synthesize(text: str, lang: str = "en", subject: str = "person") -> str:
    """Returns the mp3 path. Raises on failure."""
    import edge_tts
    lang = lang if lang in LANGS else "en"
    voice = VOICES.get((lang, subject), VOICES[(lang, "person")])
    os.makedirs(OUT_DIR, exist_ok=True)
    out = os.path.join(OUT_DIR, f"voice_{uuid.uuid4().hex[:8]}.mp3")
    for attempt in range(3):          # the free service sometimes answers without any audio
        try:
            asyncio.run(edge_tts.Communicate(text, voice).save(out))
            break
        except Exception:
            if os.path.exists(out):
                os.remove(out)
            if attempt == 2:
                raise
            time.sleep(1.5 * (attempt + 1))
    if not os.path.exists(out) or os.path.getsize(out) == 0:
        raise RuntimeError("edge-tts returned empty audio")
    return out


def add_voiceover(video: str, text: str, lang: str = "en", subject: str = "person") -> tuple[Optional[str], Optional[str]]:
    """Returns (new video path or None, notice or None). On failure the silent video is kept."""
    try:
        audio = synthesize(text, lang, subject)
    except Exception as e:
        return None, f"The voice-over could not be made, so the video is silent. ({type(e).__name__}: {str(e)[:200]})"
    out = os.path.join(OUT_DIR, f"advoice_{uuid.uuid4().hex[:8]}.mp4")
    ok, cut = mux_audio(video, audio, out)
    if not ok:
        return None, "The voice-over could not be mixed into the video, so the video is silent."
    return out, ("The ad script was longer than the video and was cut." if cut else None)
