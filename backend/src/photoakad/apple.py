"""Pont vers Core Image (macOS) : le moteur de l'app Photos.

- Décodage HEIC / JPEG / PNG / TIFF avec gestion des profils ICC et de la
  carte de gain HDR des iPhone (ISO 21496-1 et format Apple).
- Écriture de JPEG et HEIC avec carte de gain (HDR dans Photos, sur iPhone,
  dans Safari et Chrome ; SDR ailleurs).

Hors macOS (ou si PHOTOAKAD_NO_COREIMAGE=1), `available()` renvoie False et
PhotoAKAD utilise libheif / Pillow, en SDR.
"""

from __future__ import annotations

import os
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

import numpy as np

_lock = threading.Lock()
_state: dict = {}


def available() -> bool:
    if sys.platform != "darwin" or os.environ.get("PHOTOAKAD_NO_COREIMAGE") == "1":
        return False
    return _init() is not None


def _init():
    if "Q" in _state:
        return _state["Q"]
    with _lock:
        if "Q" in _state:
            return _state["Q"]
        try:
            import objc  # noqa: F401
            import Quartz
            from Foundation import NSData, NSURL

            _state.update(
                Q=Quartz, NSData=NSData, NSURL=NSURL,
                p3lin=Quartz.CGColorSpaceCreateWithName(Quartz.kCGColorSpaceExtendedLinearDisplayP3),
                p3=Quartz.CGColorSpaceCreateWithName(Quartz.kCGColorSpaceDisplayP3),
                srgb=Quartz.CGColorSpaceCreateWithName(Quartz.kCGColorSpaceSRGB),
                ctx=Quartz.CIContext.contextWithOptions_({Quartz.kCIContextWorkingFormat: Quartz.kCIFormatRGBAh}),
            )
        except Exception:  # pragma: no cover - pyobjc absent
            _state["Q"] = None
        return _state["Q"]


def _pool():
    import objc

    return objc.autorelease_pool()


@dataclass
class Decoded:
    image: np.ndarray  # SDR, P3 linéaire
    gain: np.ndarray | None  # rapport de luminance HDR / SDR (même taille), ou None


def _load_ci(path: Path, hdr: bool):
    Q = _state["Q"]
    opts = {Q.kCIImageApplyOrientationProperty: True}
    if hdr:
        opts[Q.kCIImageExpandToHDR] = True
    url = _state["NSURL"].fileURLWithPath_(str(path))
    return Q.CIImage.imageWithContentsOfURL_options_(url, opts)


def has_gain_map(path: Path) -> bool:
    if not available():
        return False
    Q = _state["Q"]
    with _pool():
        url = _state["NSURL"].fileURLWithPath_(str(path))
        gm = Q.CIImage.imageWithContentsOfURL_options_(url, {Q.kCIImageAuxiliaryHDRGainMap: True})
        return gm is not None


def _render(img, max_size: int | None) -> np.ndarray:
    Q = _state["Q"]
    e = img.extent()
    w, h = e.size.width, e.size.height
    if max_size and max(w, h) > max_size:
        s = max_size / max(w, h)
        img = img.imageByApplyingFilter_withInputParameters_(
            "CILanczosScaleTransform", {"inputScale": s, "inputAspectRatio": 1.0}
        )
        e = img.extent()
    W, H = int(round(e.size.width)), int(round(e.size.height))
    buf = bytearray(W * H * 8)
    rect = Q.CGRectMake(e.origin.x, e.origin.y, W, H)
    _state["ctx"].render_toBitmap_rowBytes_bounds_format_colorSpace_(
        img, buf, W * 8, rect, Q.kCIFormatRGBAh, _state["p3lin"]
    )
    rgba = np.frombuffer(buf, np.float16).reshape(H, W, 4).astype(np.float32)
    alpha = np.clip(rgba[..., 3:4], 0, 1)
    rgb = rgba[..., :3] + (1 - alpha)  # alpha prémultiplié, composé sur blanc
    return np.ascontiguousarray(rgb)


def decode(path: Path | str, max_size: int | None = None, want_hdr: bool = True) -> Decoded:
    path = Path(path)
    if not available():
        raise RuntimeError("Core Image indisponible")
    with _pool():
        base = _load_ci(path, hdr=False)
        if base is None:
            raise ValueError(f"Image illisible : {path.name}")
        sdr = _render(base, max_size)
        gain = None
        if want_hdr and has_gain_map(path):
            hdr = _render(_load_ci(path, hdr=True), max_size)
            if hdr.shape == sdr.shape:
                from .colormath import luminance

                ys = np.maximum(luminance(sdr), 1e-3)
                gain = np.clip(luminance(hdr) / ys, 0.25, 16.0).astype(np.float32)
    return Decoded(sdr, gain)


def _to_ci(img: np.ndarray):
    Q = _state["Q"]
    h, w = img.shape[:2]
    rgba = np.empty((h, w, 4), np.float32)
    rgba[..., :3] = img
    rgba[..., 3] = 1.0
    data = _state["NSData"].dataWithBytes_length_(rgba.tobytes(), rgba.nbytes)
    return Q.CIImage.imageWithBitmapData_bytesPerRow_size_format_colorSpace_(
        data, w * 16, Q.CGSizeMake(w, h), Q.kCIFormatRGBAf, _state["p3lin"]
    )


def encode(sdr: np.ndarray, hdr: np.ndarray | None, fmt: str = "jpeg", quality: int = 92, space: str = "p3") -> bytes:
    """JPEG ou HEIC (8 bits) ; avec `hdr`, une carte de gain est calculée et intégrée."""
    if not available():
        raise RuntimeError("Core Image indisponible")
    Q = _state["Q"]
    cs = _state["p3"] if space == "p3" else _state["srgb"]
    with _pool():
        opts = {Q.kCGImageDestinationLossyCompressionQuality: quality / 100.0}
        if hdr is not None:
            opts[Q.kCIImageRepresentationHDRImage] = _to_ci(hdr)
        base = _to_ci(sdr)
        ctx = _state["ctx"]
        if fmt == "heic":
            data = ctx.HEIFRepresentationOfImage_format_colorSpace_options_(base, Q.kCIFormatRGBA8, cs, opts)
        else:
            data = ctx.JPEGRepresentationOfImage_colorSpace_options_(base, cs, opts)
        if data is None:
            raise RuntimeError("Encodage Core Image impossible")
        return bytes(data)
