import os
import numpy as np
from PIL import Image

PRESET_DIR = os.path.join(os.path.dirname(__file__), "presets")
os.makedirs(PRESET_DIR, exist_ok=True)

W, H = 768, 1024

_GRADIENTS = {
    "studio":  ((30, 30, 40),   (80, 80, 100)),
    "sunset":  ((255, 100, 50), (180, 60, 120)),
    "garden":  ((60, 160, 80),  (30, 80, 40)),
    "city":    ((10, 20, 60),   (60, 80, 160)),
}


def _make_gradient(top_rgb, bot_rgb) -> Image.Image:
    arr = np.zeros((H, W, 3), dtype=np.uint8)
    for i in range(H):
        t = i / (H - 1)
        arr[i, :] = [int(top_rgb[c] + (bot_rgb[c] - top_rgb[c]) * t) for c in range(3)]
    return Image.fromarray(arr, "RGB")


def get_preset_path(preset_id: str) -> str:
    path = os.path.join(PRESET_DIR, f"{preset_id}.png")
    if not os.path.exists(path):
        if preset_id not in _GRADIENTS:
            raise ValueError(f"Unknown preset '{preset_id}'. Choose from: {list(_GRADIENTS)}")
        img = _make_gradient(*_GRADIENTS[preset_id])
        img.save(path)
    return path


def generate_all_presets():
    for pid in _GRADIENTS:
        get_preset_path(pid)


# Generate on import so thumbnails are ready immediately
generate_all_presets()
