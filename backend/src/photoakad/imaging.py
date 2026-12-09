"""Décodage et encodage des images.

Toutes les images sont ouvertes en LECTURE SEULE et converties en tableau
float32 (H, W, 3), en Display P3 *linéaire* (0 = noir, 1 = blanc de référence SDR).
C'est l'espace de travail commun à tous les modules de retouche (voir colormath).
Sur macOS, le décodage passe par Core Image (moteur de Photos), qui lit aussi la
carte de gain HDR des iPhone.
"""

from __future__ import annotations

import io
import struct
import zlib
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

from . import apple
from . import colormath as cm

RAW_EXTS = {
    ".cr2", ".cr3", ".crw", ".nef", ".nrw", ".arw", ".srf", ".sr2", ".dng", ".raf",
    ".orf", ".rw2", ".pef", ".srw", ".x3f", ".3fr", ".iiq", ".erf", ".mrw", ".raw",
}
RASTER_EXTS = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".tif", ".tiff", ".webp"}
SUPPORTED_EXTS = RAW_EXTS | RASTER_EXTS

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


# --- conversions de courbe (compatibilité) ---------------------------------------

def srgb_to_linear(x: np.ndarray) -> np.ndarray:
    return cm.decode(x)


def linear_to_srgb(x: np.ndarray) -> np.ndarray:
    return cm.encode(np.clip(x, 0.0, 1.0))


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

@dataclass
class Decoded:
    """Image décodée : SDR en P3 linéaire + rapport HDR (carte de gain) éventuel."""

    image: np.ndarray
    gain: np.ndarray | None = None
    kind: str = "jpeg"


def _pil_to_p3(im: Image.Image) -> np.ndarray:
    """Image Pillow orientée -> P3 linéaire (profil ICC respecté, sRGB par défaut)."""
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
            dst = ImageCms.ImageCmsProfile(io.BytesIO(cm.icc_profile("p3")))
            im = ImageCms.profileToProfile(im, src, dst, outputMode="RGB")
            return cm.decode(np.asarray(im).astype(np.float32) / 255.0)
        except Exception:  # profil illisible : on suppose sRGB
            pass
    arr = np.asarray(im)
    if arr.ndim == 2:
        maxv = 65535.0 if arr.dtype != np.uint8 else 255.0
        arr = np.repeat(arr[..., None], 3, axis=2).astype(np.float32) / maxv
    else:
        arr = arr.astype(np.float32) / 255.0
    return cm.mat(cm.decode(arr), cm.SRGB_TO_P3)


def _decode_png16(path: Path) -> np.ndarray | None:
    """Pillow réduit les PNG 48 bits en 8 bits : OpenCV garde les 16 bits (supposés sRGB)."""
    data = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if data is None or data.dtype != np.uint16:
        return None
    if data.ndim == 2:
        data = cv2.cvtColor(data, cv2.COLOR_GRAY2RGB)
    elif data.shape[2] == 4:
        alpha = data[..., 3:4].astype(np.float32) / 65535.0
        rgb = cv2.cvtColor(data[..., :3], cv2.COLOR_BGR2RGB).astype(np.float32) / 65535.0
        data = None
        enc = rgb * alpha + (1 - alpha)
        return cm.mat(cm.decode(enc), cm.SRGB_TO_P3)
    else:
        data = cv2.cvtColor(data, cv2.COLOR_BGR2RGB)
    return cm.mat(cm.decode(data.astype(np.float32) / 65535.0), cm.SRGB_TO_P3)


def decode_image(path: Path | str, max_size: int | None = None, want_hdr: bool = True) -> Decoded:
    """Ouvre une image (sans jamais la modifier) : P3 linéaire + carte de gain HDR."""
    path = Path(path)
    if not is_supported(path):
        raise UnsupportedImage(f"Format non pris en charge : {path.suffix}")
    kind = kind_of(path)
    if kind == "raw":
        from .rawprofile import decode_raw

        return Decoded(resize_max(decode_raw(path, max_size), max_size), None, kind)
    if apple.available():
        d = apple.decode(path, max_size, want_hdr=want_hdr)
        return Decoded(d.image, d.gain, kind)
    img = _decode_png16(path) if path.suffix.lower() == ".png" else None
    if img is None:
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im)
            if max_size and max(im.size) > max_size * 2:
                im.draft("RGB", (max_size, max_size))  # décodage JPEG réduit, plus rapide
            img = _pil_to_p3(im)
    return Decoded(resize_max(img, max_size), None, kind)


def load_image(path: Path | str, max_size: int | None = None) -> np.ndarray:
    """Image SDR en P3 linéaire float32."""
    return decode_image(path, max_size, want_hdr=False).image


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

def to_output(img: np.ndarray, space: str = "p3") -> np.ndarray:
    """P3 linéaire -> espace de sortie linéaire, couleurs ramenées dans la gamme."""
    if space == "srgb":
        img = cm.mat(img, cm.P3_TO_SRGB)
    return cm.fit_gamut(img)


def to_uint8(img: np.ndarray, space: str = "p3") -> np.ndarray:
    return (cm.encode(to_output(img, space)) * 255.0 + 0.5).astype(np.uint8)


def to_uint16(img: np.ndarray, space: str = "p3") -> np.ndarray:
    return (cm.encode(to_output(img, space)) * 65535.0 + 0.5).astype(np.uint16)


def encode_jpeg(img: np.ndarray, quality: int = 92, exif: bytes | None = None, space: str = "p3") -> bytes:
    im = Image.fromarray(to_uint8(img, space), "RGB")
    buf = io.BytesIO()
    kwargs: dict = {"quality": int(quality), "icc_profile": cm.icc_profile(space), "subsampling": 0}
    if quality < 90:
        kwargs["subsampling"] = 2
    if exif:
        kwargs["exif"] = exif
    im.save(buf, "JPEG", optimize=True, **kwargs)
    return buf.getvalue()


def encode_preview_jpeg(img: np.ndarray, quality: int = 88) -> bytes:
    """Aperçu rapide : l'image sort déjà de la chaîne de rendu, dans la gamme P3."""
    u8 = (cm.encode(np.clip(img, 0, 1)) * 255.0 + 0.5).astype(np.uint8)
    im = Image.fromarray(u8, "RGB")
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=quality, icc_profile=cm.icc_profile("p3"), subsampling=2 if quality < 90 else 0)
    return buf.getvalue()


def _png_with_icc(png: bytes, icc: bytes, name: bytes = b"ICC") -> bytes:
    """Insère un bloc iCCP (profil couleur) juste après l'en-tête IHDR."""
    data = name + b"\0\0" + zlib.compress(icc)
    chunk = struct.pack(">I", len(data)) + b"iCCP" + data
    chunk += struct.pack(">I", zlib.crc32(b"iCCP" + data) & 0xFFFFFFFF)
    ihdr_end = 8 + 8 + 13 + 4
    return png[:ihdr_end] + chunk + png[ihdr_end:]


def encode_png(img: np.ndarray, bits: int = 8, space: str = "p3") -> bytes:
    if bits == 16:
        ok, data = cv2.imencode(".png", cv2.cvtColor(to_uint16(img, space), cv2.COLOR_RGB2BGR))
        if not ok:  # pragma: no cover
            raise RuntimeError("encodage PNG impossible")
        return _png_with_icc(data.tobytes(), cm.icc_profile(space))
    im = Image.fromarray(to_uint8(img, space), "RGB")
    buf = io.BytesIO()
    im.save(buf, "PNG", icc_profile=cm.icc_profile(space), optimize=False, compress_level=6)
    return buf.getvalue()


def encode_heic(img: np.ndarray, quality: int = 92, exif: bytes | None = None, space: str = "p3") -> bytes:
    if pillow_heif is None:  # pragma: no cover
        raise RuntimeError("HEIC indisponible (pillow-heif absent)")
    im = Image.fromarray(to_uint8(img, space), "RGB")
    buf = io.BytesIO()
    kwargs: dict = {"quality": int(quality), "icc_profile": cm.icc_profile(space), "chroma": 444 if quality >= 90 else 420}
    if exif:
        kwargs["exif"] = exif
    im.save(buf, "HEIF", **kwargs)
    return buf.getvalue()


def inject_jpeg_exif(jpeg: bytes, exif: bytes | None) -> bytes:
    """Ajoute un bloc EXIF (APP1) juste après le début d'un JPEG."""
    if not exif or jpeg[:2] != b"\xff\xd8":
        return jpeg
    payload = exif if exif.startswith(b"Exif\0\0") else b"Exif\0\0" + exif
    if len(payload) + 2 > 0xFFFF:
        return jpeg
    return jpeg[:2] + b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload + jpeg[2:]


# --- cache d'aperçus : HEIC 10 bits (≈ 10× plus léger qu'un PNG 16 bits) ---------

def encode_proxy(img: np.ndarray, headroom: float = 1.0) -> bytes:
    enc = np.clip(cm.encode(np.clip(img / headroom, 0, 1)), 0, 1)
    rgb16 = np.ascontiguousarray((enc * 65535.0 + 0.5).astype(np.uint16))
    h, w = rgb16.shape[:2]
    heif = pillow_heif.from_bytes(mode="RGB;16", size=(w, h), data=rgb16.tobytes())
    buf = io.BytesIO()
    heif.save(buf, quality=90, chroma=444)
    return buf.getvalue()


def decode_proxy(data: bytes, headroom: float = 1.0) -> np.ndarray:
    heif = pillow_heif.open_heif(io.BytesIO(data), convert_hdr_to_8bit=False)
    arr = np.asarray(heif)
    maxv = 65535.0 if arr.dtype == np.uint16 else 255.0
    return (cm.decode(arr.astype(np.float32) / maxv) * np.float32(headroom)).astype(np.float32)


def encode_gain(gain: np.ndarray) -> bytes:
    """Carte de gain HDR en PNG 8 bits (log2, de -2 à +4 IL)."""
    v = np.clip((np.log2(np.maximum(gain, 1e-3)) + 2.0) / 6.0, 0, 1)
    ok, data = cv2.imencode(".png", (v * 255 + 0.5).astype(np.uint8))
    return data.tobytes()


def decode_gain(data: bytes) -> np.ndarray:
    v = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED).astype(np.float32) / 255.0
    return np.exp2(v * 6.0 - 2.0).astype(np.float32)
