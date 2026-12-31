"""
pipeline.py – validation and background compositing.
No AI models run here; rembg is the only heavy import.
"""
import os, uuid
from typing import Optional
import numpy as np
from PIL import Image
import cv2

# ── rembg session (loaded once, on first use) ────────────────────────────────
_rembg_session = None


def remove(data: bytes, **kwargs) -> bytes:
    global _rembg_session
    from rembg import remove as _remove, new_session
    if _rembg_session is None:
        _rembg_session = new_session("u2net")
    return _remove(data, session=_rembg_session, **kwargs)

OUT_DIR = "outputs"
os.makedirs(OUT_DIR, exist_ok=True)

W, H = 768, 1024  # canonical size


# ── 1. Full-body validation ───────────────────────────────────────────────────

def validate_person_image(path: str):
    """Raises ValueError with a user-friendly message if the image is invalid."""
    img = Image.open(path).convert("RGB")
    iw, ih = img.size
    if iw < 300 or ih < 400:
        raise ValueError("Image is too small. Please upload at least a 300×400 photo.")

    # rembg to get foreground mask
    with open(path, "rb") as f:
        raw = f.read()
    out = remove(raw, only_mask=True)
    mask = np.array(Image.open(__import__("io").BytesIO(out)).convert("L"))

    rows = np.any(mask > 30, axis=1)
    if not rows.any():
        raise ValueError("Could not detect a person in the image. Please upload a clear photo.")

    top_row = int(np.argmax(rows))
    bot_row = int(len(rows) - 1 - np.argmax(rows[::-1]))

    # Relaxed: head must be in top 20% of image, feet in bottom 20%
    if top_row > ih * 0.20:
        raise ValueError("Please upload a full-body photo, head to feet (head not visible).")
    if bot_row < ih * 0.80:
        raise ValueError("Please upload a full-body photo, head to feet (feet not visible).")


# ── 2. Cleanup before try-on ──────────────────────────────────────────────────

def fit_on_white(src_path: str, out_path: str, kind: str = "person") -> str:
    """Remove the background and fit the subject on a white W×H canvas (PNG)."""
    import io
    with open(src_path, "rb") as f:
        raw = f.read()
    cut = Image.open(io.BytesIO(remove(raw))).convert("RGBA")
    bbox = cut.getchannel("A").point(lambda a: 255 if a > 20 else 0).getbbox()
    if bbox is None:  # nothing detected – use the photo as it is
        cut = Image.open(src_path).convert("RGBA")
        bbox = (0, 0, *cut.size)
    cut = cut.crop(bbox)

    # The person fills most of the height (feet near the bottom); the garment is centred.
    max_w, max_h = (W * 0.85, H * 0.90) if kind == "person" else (W * 0.85, H * 0.85)
    scale = min(max_w / cut.width, max_h / cut.height)
    cut = cut.resize((max(1, int(cut.width * scale)), max(1, int(cut.height * scale))), Image.LANCZOS)

    canvas = Image.new("RGBA", (W, H), (255, 255, 255, 255))
    x = (W - cut.width) // 2
    y = (H - cut.height) - int(H * 0.04) if kind == "person" else (H - cut.height) // 2
    canvas.alpha_composite(cut, (x, y))
    canvas.convert("RGB").save(out_path, "PNG")
    return out_path


# ── 3. Background compositing ─────────────────────────────────────────────────

def _cover_crop(img: Image.Image, tw: int, th: int) -> Image.Image:
    """Resize + center-crop to (tw, th)."""
    iw, ih = img.size
    scale = max(tw / iw, th / ih)
    nw, nh = int(iw * scale), int(ih * scale)
    img = img.resize((nw, nh), Image.LANCZOS)
    x = (nw - tw) // 2
    y = (nh - th) // 2
    return img.crop((x, y, x + tw, y + th))


def _colour_mask(img_rgb: np.ndarray) -> Optional[np.ndarray]:
    """Person mask from the colour of a plain background (sampled in the corners); None when the
    background is not plain. Cannot see white clothes on a white background."""
    h, w = img_rgb.shape[:2]

    # Sample background colour from the four corners (5x5 patches)
    corners = [
        img_rgb[:5,  :5],
        img_rgb[:5,  -5:],
        img_rgb[-5:, :5],
        img_rgb[-5:, -5:],
    ]
    bg_colour = np.median(np.vstack([c.reshape(-1, 3) for c in corners]), axis=0)

    # If corners are all similar (std < 20) the background is plain → fast path
    corner_pixels = np.vstack([c.reshape(-1, 3) for c in corners]).astype(float)
    if corner_pixels.std() < 20:
        diff = np.abs(img_rgb.astype(float) - bg_colour).max(axis=2)
        # pixels within 30 of bg colour = background
        fg_mask = (diff > 30).astype(np.uint8) * 255
        # morphological cleanup: close small holes, remove tiny specks
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
        fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_CLOSE, kernel, iterations=2)
        fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_OPEN,  kernel, iterations=1)
        # keep only the largest connected component (the person)
        num, labels, stats, _ = cv2.connectedComponentsWithStats(fg_mask, connectivity=8)
        if num > 1:
            largest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
            fg_mask = np.where(labels == largest, 255, 0).astype(np.uint8)
        return fg_mask
    return None


def _drop_background_slivers(mask: np.ndarray, img_rgb: np.ndarray) -> np.ndarray:
    """
    Remove narrow bits of the plain try-on background left at the edge of the mask, such as the gap
    between an arm and the hip: they show as white patches in the new scene and the video model
    makes them bigger. Larger areas are kept, because then the clothes themselves have that colour
    (a white shirt on white). Face, hair and shoes are not touched.
    """
    corners = np.vstack([c.reshape(-1, 3) for c in (img_rgb[:5, :5], img_rgb[:5, -5:],
                                                    img_rgb[-5:, :5], img_rgb[-5:, -5:])]).astype(float)
    person = int((mask > 0).sum())
    if corners.std() >= 20 or not person:
        return mask
    diff = np.abs(img_rgb.astype(float) - np.median(corners, axis=0)).max(axis=2)
    same = ((mask > 0) & (diff <= 25)).astype(np.uint8)
    rows = np.nonzero(mask.any(axis=1))[0]
    top, height = rows.min(), rows.max() - rows.min()
    same[:top + int(0.18 * height)] = 0
    same[top + int(0.90 * height):] = 0
    num, labels, stats, _ = cv2.connectedComponentsWithStats(same, connectivity=8)
    # A gap is long, narrow and upright, near the outline (at most an arm's width inside) and almost
    # exactly the background colour. Prints on the clothes are wider or further inside.
    columns = np.nonzero(mask.any(axis=0))[0]
    reach = 0.15 * (columns.max() - columns.min())
    depth = cv2.distanceTransform((mask > 0).astype(np.uint8), cv2.DIST_L2, 5)
    gaps = []
    for i in range(1, num):
        area, tall = stats[i, cv2.CC_STAT_AREA], stats[i, cv2.CC_STAT_HEIGHT]
        if not (12 <= area <= 0.01 * person and tall * tall >= 6 * area):
            continue
        part = labels == i
        if depth[part].min() <= reach and np.median(diff[part]) <= 12:
            gaps.append(i)
    if not gaps:
        return mask
    cut = cv2.dilate(np.isin(labels, gaps).astype(np.uint8), np.ones((5, 5), np.uint8))
    out = mask.copy()
    out[cut > 0] = 0
    return out


def _extract_person_mask(img_rgb: np.ndarray) -> np.ndarray:
    """
    0/255 mask of the person in the try-on result.
    rembg finds the person by shape, so white clothes, white prints and the gap between an arm and
    the body come out right even though the try-on background is white too. The colour method is only
    used when rembg fails or misses most of what clearly is not background.
    """
    import io
    buf = io.BytesIO()
    Image.fromarray(img_rgb).save(buf, format="PNG")
    try:
        out = remove(buf.getvalue(), only_mask=True)
        mask = (np.array(Image.open(io.BytesIO(out)).convert("L")) > 127).astype(np.uint8) * 255
    except Exception as e:
        print(f"[pipeline] rembg failed ({type(e).__name__}: {e}); using the background colour")
        mask = None
    plain = _colour_mask(img_rgb)
    if mask is None:
        if plain is None:
            raise ValueError("Could not separate the person from the background.")
        return plain
    if plain is not None and plain.any() and (mask[plain > 0] > 0).mean() < 0.6:
        return plain
    return _drop_background_slivers(mask, img_rgb)


def apply_background(tryon_path: str, bg_path: str) -> str:
    """Composite try-on result onto bg_path, return output path."""
    tryon_img = Image.open(tryon_path).convert("RGB")
    tryon_img = tryon_img.resize((W, H), Image.LANCZOS)
    img_arr = np.array(tryon_img)

    # Build person mask without re-running rembg on the face
    fg_mask = _extract_person_mask(img_arr)  # uint8 0/255

    # Feather edges by 3px
    fg_mask_f = cv2.GaussianBlur(fg_mask.astype(np.float32), (7, 7), sigmaX=3)
    alpha = (fg_mask_f / 255.0)[..., np.newaxis]  # (H, W, 1)

    bg = Image.open(bg_path).convert("RGB")
    bg = _cover_crop(bg, W, H)
    bg_arr = np.array(bg, dtype=float)
    fg_arr = img_arr.astype(float)

    # Slight brightness match toward background
    fg_mean = fg_arr[fg_mask > 127].mean() if fg_mask.max() > 0 else 128
    bg_mean = bg_arr.mean()
    adjust = float(np.clip(1.0 + 0.15 * (bg_mean - fg_mean) / max(fg_mean, 1), 0.7, 1.3))
    fg_arr = np.clip(fg_arr * adjust, 0, 255)

    # Composite
    composited = (fg_arr * alpha + bg_arr * (1 - alpha)).astype(np.uint8)
    result = Image.fromarray(composited, "RGB")

    out_path = os.path.join(OUT_DIR, f"composed_{uuid.uuid4().hex[:8]}.jpg")
    result.save(out_path, quality=92)
    return out_path
