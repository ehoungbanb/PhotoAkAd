"""Décodage et encodage des images.

Toutes les images sont ouvertes en LECTURE SEULE et converties en tableau
float32 (H, W, 3), en sRGB *linéaire* (0 = noir, 1 = blanc de référence).
C'est l'espace de travail commun à tous les modules de retouche.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageCms, ImageOps

try:  # HEIC / HEIF (iPhone)
    import pillow_heif

    pillow_heif.register_heif_opener()
except ImportError:  # pragma: no cover
    pillow_heif = None

import rawpy

RAW_EXTS = {
    ".cr2", ".cr3", ".crw", ".nef", ".nrw", ".arw", ".srf", ".sr2", ".dng", ".raf",
    ".orf", ".rw2", ".pef", ".srw", ".x3f", ".3fr", ".iiq", ".erf", ".mrw", ".raw",
}
RASTER_EXTS = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".tif", ".tiff", ".webp"}
SUPPORTED_EXTS = RAW_EXTS | RASTER_EXTS

_SRGB_PROFILE = ImageCms.createProfile("sRGB")


class UnsupportedImage(ValueError):
    pass


@dataclass
class ImageInfo:
    width: int
    height: int
    kind: str  # "jpeg", "png", "heic", "raw", ...
    taken_at: str | None = None
    camera: str | None = None


def is_supported(path: Path) -> bool:
    return path.suffix.lower() in SUPPORTED_EXTS and not path.name.startswith("._")


def kind_of(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in RAW_EXTS:
        return "raw"
    return {".jpg": "jpeg", ".jpeg": "jpeg", ".heif": "heic", ".tif": "tiff"}.get(ext, ext[1:])


# --- conversions de courbe -------------------------------------------------

def srgb_to_linear(x: np.ndarray) -> np.ndarray:
    x = x.astype(np.float32, copy=False)
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4).astype(np.float32)


def linear_to_srgb(x: np.ndarray) -> np.ndarray:
    x = np.clip(x, 0.0, 1.0).astype(np.float32, copy=False)
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(x, 1 / 2.4) - 0.055).astype(
        np.float32
    )


def to_uint8(linear: np.ndarray) -> np.ndarray:
    return (linear_to_srgb(linear) * 255.0 + 0.5).astype(np.uint8)


def to_uint16(linear: np.ndarray) -> np.ndarray:
    return (linear_to_srgb(linear) * 65535.0 + 0.5).astype(np.uint16)


def resize_max(img: np.ndarray, max_size: int | None) -> np.ndarray:
    if not max_size:
        return img
    h, w = img.shape[:2]
    scale = max_size / max(h, w)
    if scale >= 1:
        return img
    size = (max(1, round(w * scale)), max(1, round(h * scale)))
    return cv2.resize(img, size, interpolation=cv2.INTER_AREA)


# --- décodage ---------------------------------------------------------------

def _decode_raw(path: Path, max_size: int | None) -> np.ndarray:
    with rawpy.imread(str(path)) as raw:
        sizes = raw.sizes
        half = bool(max_size) and min(sizes.width, sizes.height) // 2 >= max_size * 0.6
        rgb = raw.postprocess(
            use_camera_wb=True,
            output_bps=16,
            gamma=(1, 1),  # sortie linéaire
            output_color=rawpy.ColorSpace.sRGB,
            half_size=half,
            user_sat=None,
        )
    return rgb.astype(np.float32) / 65535.0


def _pil_to_array(im: Image.Image) -> np.ndarray:
    """Image Pillow orientée -> float32 sRGB encodé (0..1)."""
    icc = im.info.get("icc_profile")
    if im.mode in ("RGBA", "LA", "P", "PA"):
        im = im.convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        im = Image.alpha_composite(bg, im)
    if im.mode == "CMYK" or im.mode not in ("RGB", "I;16", "I", "F"):
        im = im.convert("RGB")
    if icc and im.mode == "RGB":
        try:
            src = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            im = ImageCms.profileToProfile(im, src, _SRGB_PROFILE, outputMode="RGB")
        except Exception:  # profil illisible : on suppose sRGB
            pass
    arr = np.asarray(im)
    if arr.ndim == 2:
        maxv = 65535.0 if arr.dtype != np.uint8 else 255.0
        arr = np.repeat(arr[..., None], 3, axis=2).astype(np.float32) / maxv
    else:
        arr = arr.astype(np.float32) / 255.0
    return arr


def _decode_png16(path: Path) -> np.ndarray | None:
    """Pillow réduit les PNG 48 bits en 8 bits : OpenCV garde les 16 bits."""
    data = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if data is None or data.dtype != np.uint16:
        return None
    if data.ndim == 2:
        data = cv2.cvtColor(data, cv2.COLOR_GRAY2RGB)
    elif data.shape[2] == 4:
        alpha = data[..., 3:4].astype(np.float32) / 65535.0
        rgb = cv2.cvtColor(data[..., :3], cv2.COLOR_BGR2RGB).astype(np.float32) / 65535.0
        return rgb * alpha + (1 - alpha)
    else:
        data = cv2.cvtColor(data, cv2.COLOR_BGR2RGB)
    return data.astype(np.float32) / 65535.0


def load_image(path: Path | str, max_size: int | None = None) -> np.ndarray:
    """Ouvre une image (sans jamais la modifier) en sRGB linéaire float32."""
    path = Path(path)
    if not is_supported(path):
        raise UnsupportedImage(f"Format non pris en charge : {path.suffix}")
    if path.suffix.lower() in RAW_EXTS:
        return resize_max(_decode_raw(path, max_size), max_size)

    encoded = _decode_png16(path) if path.suffix.lower() == ".png" else None
    if encoded is None:
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im)
            if max_size and max(im.size) > max_size * 2:
                im.draft("RGB", (max_size, max_size))  # décodage JPEG réduit, plus rapide
            encoded = _pil_to_array(im)
    return resize_max(srgb_to_linear(encoded), max_size)


def read_info(path: Path | str) -> ImageInfo:
    path = Path(path)
    kind = kind_of(path)
    if kind == "raw":
        with rawpy.imread(str(path)) as raw:
            s = raw.sizes
            w, h = s.width, s.height
            if s.flip in (5, 6):  # rotation de 90°
                w, h = h, w
        return ImageInfo(w, h, kind)
    with Image.open(path) as im:
        w, h = im.size
        exif = im.getexif()
        orientation = exif.get(0x0112, 1)
        if orientation in (5, 6, 7, 8):
            w, h = h, w
        taken = exif.get_ifd(0x8769).get(0x9003) or exif.get(0x0132)
        camera = exif.get(0x0110)
    taken_at = None
    if taken:
        try:
            taken_at = datetime.strptime(str(taken).strip(), "%Y:%m:%d %H:%M:%S").isoformat()
        except ValueError:
            pass
    return ImageInfo(w, h, kind, taken_at, str(camera).strip() if camera else None)


def read_exif_bytes(path: Path | str) -> bytes | None:
    """EXIF d'origine (orientation remise à 1, car les pixels sont déjà tournés)."""
    path = Path(path)
    if kind_of(path) == "raw":
        return None
    try:
        with Image.open(path) as im:
            exif = im.getexif()
            if not exif:
                return None
            exif[0x0112] = 1
            return exif.tobytes()
    except Exception:
        return None


# --- encodage ---------------------------------------------------------------

def srgb_icc_bytes() -> bytes:
    return ImageCms.ImageCmsProfile(_SRGB_PROFILE).tobytes()


def encode_jpeg(linear: np.ndarray, quality: int = 92, exif: bytes | None = None) -> bytes:
    im = Image.fromarray(to_uint8(linear), "RGB")
    buf = io.BytesIO()
    kwargs: dict = {"quality": int(quality), "icc_profile": srgb_icc_bytes(), "subsampling": 0}
    if quality < 90:
        kwargs["subsampling"] = 2
    if exif:
        kwargs["exif"] = exif
    im.save(buf, "JPEG", optimize=True, **kwargs)
    return buf.getvalue()


def encode_preview_jpeg(linear: np.ndarray, quality: int = 88) -> bytes:
    ok, data = cv2.imencode(
        ".jpg", cv2.cvtColor(to_uint8(linear), cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, quality]
    )
    if not ok:  # pragma: no cover
        raise RuntimeError("encodage JPEG impossible")
    return data.tobytes()


def encode_png(linear: np.ndarray, bits: int = 8) -> bytes:
    if bits == 16:
        ok, data = cv2.imencode(".png", cv2.cvtColor(to_uint16(linear), cv2.COLOR_RGB2BGR))
        if not ok:  # pragma: no cover
            raise RuntimeError("encodage PNG impossible")
        return data.tobytes()
    im = Image.fromarray(to_uint8(linear), "RGB")
    buf = io.BytesIO()
    im.save(buf, "PNG", icc_profile=srgb_icc_bytes(), optimize=False, compress_level=6)
    return buf.getvalue()
