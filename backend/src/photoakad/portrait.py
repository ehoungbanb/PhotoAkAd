"""Retouche du visage : peau, yeux et dents, maquillage.

Peau sans effet plastique : l'image est séparée en trois bandes (texture fine, détails moyens,
basses fréquences). On n'agit que sur les détails moyens et les basses fréquences ; la texture
(pores, grain) est toujours gardée. Les flous évitent de mélanger peau et décor (flous normalisés
par le masque). Tout est proportionnel à la largeur du visage.
"""

from __future__ import annotations

import cv2
import numpy as np

from . import colormath as cm
from .faces import Analysis
from .settings import EyesTeeth, FaceAdjust, Makeup, Portrait, Skin
from .zones import FaceCrop, face_crop


def _g(img: np.ndarray, sigma: float) -> np.ndarray:
    return fast_blur(img, sigma)


def fast_blur(img: np.ndarray, sigma: float) -> np.ndarray:
    """Flou gaussien ; les grands rayons sont calculés en basse résolution (même résultat, bien plus vite)."""
    sigma = max(0.3, float(sigma))
    f = int(sigma // 3)
    if f < 2 or min(img.shape[:2]) < 8 * f:
        return cv2.GaussianBlur(img, (0, 0), sigma)
    h, w = img.shape[:2]
    small = cv2.resize(img, (max(1, w // f), max(1, h // f)), interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (0, 0), np.sqrt(max(sigma ** 2 - (0.5 * f) ** 2, 0.25)) / f)
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)


def _mblur(img: np.ndarray, w: np.ndarray, sigma: float) -> np.ndarray:
    """Flou normalisé : moyenne des seuls pixels pondérés par `w` (pas de fuite du décor)."""
    w3 = w[..., None] if img.ndim == 3 else w
    num = _g(img * w3, sigma)
    den = _g(w, sigma)
    den = den[..., None] if img.ndim == 3 else den
    return num / np.maximum(den, 1e-4)


def _y(e: np.ndarray) -> np.ndarray:
    return e @ cm.LUMA_P3.astype(np.float32)


def _hex(c: str) -> np.ndarray:
    """Couleur « #rrggbb » (sRGB) -> P3 encodé."""
    rgb = np.array([int(c[i:i + 2], 16) for i in (1, 3, 5)], np.float32) / 255.0
    return cm.encode(np.clip(cm.mat(cm.decode(rgb[None, None]), cm.SRGB_TO_P3), 0, 1))[0, 0]


def _soft_light(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return (1 - 2 * b) * a * a + 2 * b * a


def skin_active(s: Skin) -> bool:
    return any(getattr(s, k) for k in ("blemishes", "smooth", "texture", "shine", "dark_circles", "wrinkles",
                                        "folds", "neck", "glow", "even"))


def face_active(f: FaceAdjust) -> bool:
    return (skin_active(f.skin) or any((f.eyes.whites, f.eyes.iris, f.eyes.teeth))
            or any((f.makeup.lips, f.makeup.shadow, f.makeup.liner, f.makeup.blush, f.makeup.contour, f.makeup.highlight)))


def active(p: Portrait) -> bool:
    if p.per_person:
        return face_active(p.everyone) or any(face_active(f) for f in p.people.values())
    return face_active(p.everyone)


# --- peau ------------------------------------------------------------------------------------
def blemish_mask(e: np.ndarray, skin: np.ndarray, fw: float, amount: float, keep_moles: bool,
                 exclude: np.ndarray | None = None) -> np.ndarray:
    """Petits défauts : taches plus sombres ou plus rouges que la peau autour, de la taille d'un bouton."""
    skin = np.clip(skin * 1.2, 0, 1)
    sk = (skin > 0.5).astype(np.float32)
    y = _y(e)
    lab = cm.p3_to_oklab(cm.decode(np.clip(e, 0, 1)))
    small = _mblur(y, sk, 0.004 * fw)
    big = _mblur(y, sk, 0.03 * fw)
    # la peau de référence ne compte pas les reflets (sinon leur bord sombre passe pour un défaut)
    big = _mblur(y, sk * (y < 1.12 * big), 0.03 * fw)
    dog = (small - big) / np.maximum(big, 0.05)  # écart relatif de luminosité
    red = _mblur(lab[..., 1], sk, 0.004 * fw) - _mblur(lab[..., 1], sk, 0.03 * fw)
    vals = dog[sk > 0]
    if vals.size < 50:
        return np.zeros_like(y)
    spread = float(np.median(np.abs(vals - np.median(vals)))) + 1e-4
    k = 4.5 - 2.5 * amount  # plus le curseur est haut, plus on attrape de petits défauts
    score = np.maximum(-dog / spread - k, 0) + np.maximum(red / 0.012 - (k - 1.5), 0)
    cand = (score > 0) & (sk > 0)
    if exclude is not None:
        cand &= exclude < 0.3
    cand = cand.astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(cand)
    amin = (0.003 * fw) ** 2 * np.pi
    amax = (0.035 * fw) ** 2 * np.pi
    keep = np.zeros(n, bool)
    for i in range(1, n):
        a = stats[i, cv2.CC_STAT_AREA]
        if not amin <= a <= amax:
            continue
        if keep_moles:
            sel = labels == i
            depth = float(-dog[sel].min()) / spread
            round_ = a / max(1.0, stats[i, cv2.CC_STAT_WIDTH] * stats[i, cv2.CC_STAT_HEIGHT])
            redness = float(red[sel].mean())
            if depth > 9 and round_ > 0.55 and redness < 0.01:  # grain de beauté : net, rond, pas rouge
                continue
        keep[i] = True
    m = keep[labels].astype(np.float32)
    k = max(1, int(0.006 * fw))
    m = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * k + 1, 2 * k + 1)))
    return np.clip(_g(m, 0.004 * fw) * 1.5, 0, 1)


def makeup_guard(e: np.ndarray, z: FaceCrop) -> np.ndarray:
    """1 sur la peau, 0 sur les grandes plages d'une autre couleur (fard blanc, maquillage marqué,
    peinture) ; les petits reflets restent « peau » (ils relèvent du curseur Brillance)."""
    fw = z.fw
    lab = cm.p3_to_oklab(cm.decode(np.clip(_g(e, 0.004 * fw), 0, 1)))
    sk = z.skin > 0.6
    if sk.sum() < 50:
        return np.ones(e.shape[:2], np.float32)
    ref = np.median(lab[sk], axis=0)
    d = np.hypot(np.hypot(lab[..., 1] - ref[1], lab[..., 2] - ref[2]), 0.5 * np.maximum(lab[..., 0] - ref[0] - 0.12, 0))
    other = (d > 0.045).astype(np.uint8)
    k = max(3, int(0.06 * fw)) | 1
    big = cv2.morphologyEx(other, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    big = cv2.dilate(big, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k // 2 | 1, k // 2 | 1)))
    return 1 - np.clip(_g(big.astype(np.float32), 0.01 * fw), 0, 1)


def _lab_luminance(encoded: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Décompose le P3 linéaire en CIE Lab D65. a* et b* sont conservés séparément."""
    lab = cm.p3_to_lab(cm.decode(np.clip(encoded, 0, None))).astype(np.float32)
    return lab[..., 0], lab[..., 1], lab[..., 2]


def _from_lab_luminance(L: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Reconstruit l'image en ne modifiant que L* ; chroma d'origine inchangée."""
    lab = np.stack([L, a, b], axis=-1).astype(np.float64)
    return cm.encode(np.maximum(cm.lab_to_p3(lab), 0)).astype(np.float32)


def _bands(L: np.ndarray, hard: np.ndarray, fw: float):
    """Séparation L* uniquement : forme, irrégularités moyennes, pores/grain."""
    mid_base = _mblur(L, hard, max(0.8, 0.009 * fw))
    low = _mblur(L, hard, max(1.0, 0.03 * fw))
    fine = L - mid_base
    middle = mid_base - low
    return low, middle, fine


def _repair_blemishes_L(L: np.ndarray, mask: np.ndarray, hard: np.ndarray, fw: float) -> np.ndarray:
    """Répare chaque imperfection séparément par reconstruction depuis sa peau voisine."""
    binary = (mask > 0.18).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(binary)
    repaired = L.copy()
    radius = max(2.0, 0.008 * fw)
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if area < 2:
            continue
        pad = max(3, int(0.012 * fw))
        x0, y0 = max(0, x - pad), max(0, y - pad)
        x1, y1 = min(L.shape[1], x + w + pad), min(L.shape[0], y + h + pad)
        local_mask = (labels[y0:y1, x0:x1] == i).astype(np.uint8)
        # Inpainting scalaire : seules les valeurs L* sont reconstruites depuis l'anneau voisin.
        local = repaired[y0:y1, x0:x1].astype(np.float32)
        local_u8 = np.clip(local * 2.55, 0, 255).astype(np.uint8)
        healed = cv2.inpaint(local_u8, local_mask, radius, cv2.INPAINT_TELEA).astype(np.float32) / 2.55
        alpha = np.clip(mask[y0:y1, x0:x1], 0, 1)
        alpha *= (hard[y0:y1, x0:x1] > 0.2)
        repaired[y0:y1, x0:x1] = local * (1 - alpha) + healed * alpha
    return repaired


def skin_core(e: np.ndarray, skin: np.ndarray, support: np.ndarray, fw: float, s: Skin,
              exclude: np.ndarray | None = None, middle=None) -> np.ndarray:
    """Retouche de peau en CIE Lab : seules les valeurs L* changent, a*/b* restent d'origine.

    Les trois bandes sont calculées sur L* : la forme et les pores/grain sont conservés ;
    seule la bande moyenne (irrégularités) est atténuée. Les imperfections sont réparées
    individuellement sur L* à partir des pixels de peau voisins.
    """
    hard = (support > 0.4).astype(np.float32) + 1e-3
    L, a, b = _lab_luminance(e)
    original_L = L.copy()
    out_L = L.copy()

    if s.blemishes:
        m = blemish_mask(e, support, fw, s.blemishes / 100, s.keep_moles, exclude)
        out_L = _repair_blemishes_L(out_L, m, hard, fw)

    if s.smooth or s.texture:
        low, mid, fine = _bands(out_L, hard, fw)
        # Le lissage ne touche que la bande moyenne. Les pores et le grain (fine) sont intacts.
        amount = 0.85 * s.smooth / 100
        keep = np.exp(-((np.abs(mid) / 5.0) ** 2))
        out_L = low + mid * (1 - amount * keep) + fine
        # Le curseur Texture renforce légèrement la bande fine, sans la flouter.
        if s.texture:
            out_L += (s.texture / 100) * 0.25 * fine

    if middle is not None:
        # Les réglages localisés historiques opèrent sur L* seulement.
        tmp = _from_lab_luminance(out_L, a, b)
        adjusted = middle(tmp, hard)
        out_L, _, _ = _lab_luminance(adjusted)

    if s.shine:
        local = _mblur(out_L, hard, max(1.0, 0.06 * fw))
        spec = np.clip((out_L / np.maximum(local, 1e-3) - 1.05) / 0.15, 0, 1) * skin
        target = _mblur(out_L, hard * (1 - spec), max(1.0, 0.05 * fw))
        out_L += (s.shine / 100) * 0.85 * spec * (target - out_L)

    if s.glow:
        out_L += (s.glow / 100) * 0.05 * (100 - out_L) * skin

    if s.even:
        low = _mblur(out_L, hard, max(1.0, 0.04 * fw))
        mean = float(np.average(low, weights=skin + 1e-6))
        delta = mean - low
        gentle = np.exp(-((np.abs(delta) / 8.0) ** 2))
        out_L += (s.even / 100) * 0.18 * gentle * delta * skin

    # Fondu spatial doux, mais aucune modification de a* ou b*.
    alpha = np.clip(support * 1.5, 0, 1)
    final_L = original_L + alpha * (out_L - original_L)
    return _from_lab_luminance(final_L, a, b)

def apply_skin(e: np.ndarray, z: FaceCrop, s: Skin) -> np.ndarray:
    fw = z.fw
    skin = z.skin * makeup_guard(e, z)
    support = np.maximum(skin, z.neck)

    def middle(out: np.ndarray, hard: np.ndarray) -> np.ndarray:
        if s.wrinkles or s.folds or s.neck:
            wr = _g(out, 0.003 * fw) - _mblur(out, hard, 0.02 * fw)
            dark = np.clip(-_y(wr) / 0.01, 0, 1)[..., None]
            zone = (z.wrinkles * s.wrinkles / 100 + z.folds * s.folds / 100 + z.neck * s.neck / 100)
            out = out - np.clip(zone, 0, 1)[..., None] * 0.9 * dark * wr
        if s.dark_circles:
            u = z.under_eyes
            ref = _mblur(out, hard * (1 - np.clip(u * 3, 0, 1)) * skin, 0.08 * fw)
            low = _mblur(out, hard, 0.025 * fw)
            lift = np.clip(_y(ref - low) / 0.01, 0, 1)[..., None]  # éclaircir seulement, jamais assombrir
            out = out + (s.dark_circles / 100) * 0.8 * u[..., None] * lift * (ref - low)
        return out

    return skin_core(e, skin, support, fw, s, exclude=z.nostrils, middle=middle)


# --- peau du cou et du corps -----------------------------------------------------------------
def body_skin_masks(img: np.ndarray, an: Analysis) -> list[np.ndarray]:
    """Peau du corps (cou, décolleté, bras, mains), répartie entre les personnes : chaque pixel
    va au visage le plus proche horizontalement (les gens posent côte à côte)."""
    h, w = img.shape[:2]
    from .adjust import guided_filter  # import tardif : adjust importe déjà beaucoup
    m = an.mask(2, h, w)  # 2 : peau du corps
    if m.max() < 0.3:
        return [np.zeros((h, w), np.float32) for _ in an.faces]
    guide = cm.encode(np.clip(cm.luminance(img), 0, 1)).astype(np.float32)
    m = np.clip(guided_filter(guide, max(2, int(0.003 * max(h, w))), 1e-3, m), 0, 1).astype(np.float32)
    if len(an.faces) == 1:
        return [m]
    xs = np.array([f.center()[0] * w for f in an.faces], np.float32)
    owner = np.argmin(np.abs(np.arange(w, dtype=np.float32)[None] - xs[:, None]), 0)
    return [m * (owner == i)[None].astype(np.float32) for i in range(len(an.faces))]


def apply_body_skin(img: np.ndarray, an: Analysis | None, p: Portrait) -> np.ndarray:
    """Même retouche que le visage (imperfections, lissage, brillance, éclat, teint) sur la peau du
    cou et du corps, dosée par « Cou et corps » : sans ça, un visage lissé sur un cou brut se voit."""
    if an is None or not an.faces or not active(p):
        return img
    h, w = img.shape[:2]
    out = img
    masks = None
    for i, face in enumerate(an.faces):
        adj = p.for_face(i)
        k = adj.skin.body / 100
        if k <= 0 or not any(getattr(adj.skin, a) for a in ("blemishes", "smooth", "texture", "shine", "glow", "even")):
            continue
        if masks is None:
            masks = body_skin_masks(img, an)
        m = masks[i]
        ys, xs = np.nonzero(m > 0.2)
        if len(ys) < 200:
            continue
        fw = face.width(w, h)
        pad = int(0.1 * fw)
        sl = np.s_[max(0, ys.min() - pad):min(h, ys.max() + pad + 1), max(0, xs.min() - pad):min(w, xs.max() + pad + 1)]
        region = out[sl]
        sk = m[sl]
        s = adj.skin.model_copy(update={a: getattr(adj.skin, a) * k for a in
                                         ("blemishes", "smooth", "texture", "shine", "glow", "even")})
        e = cm.encode(np.maximum(region, 0)).astype(np.float32)
        r = skin_core(e, sk, sk, fw, s)
        out = out.copy() if out is img else out
        out[sl] = region + np.clip(sk * 1.5, 0, 1)[..., None] * (cm.decode(r) - region)
    return out


# --- yeux et dents ------------------------------------------------------------------------
def apply_eyes(e: np.ndarray, z: FaceCrop, s: EyesTeeth) -> np.ndarray:
    out = e
    if s.whites:
        lab = cm.p3_to_oklab(cm.decode(np.clip(out, 0, None)))
        a = s.whites / 100 * z.sclera
        lab[..., 0] += a * 0.10 * (1 - lab[..., 0])
        lab[..., 1:] *= (1 - 0.6 * a)[..., None]
        out = out + (cm.encode(np.clip(cm.oklab_to_p3(lab), 0, None)) - out)
    if s.iris:
        a = s.iris / 100 * z.iris
        detail = out - _g(out, 0.008 * z.fw)
        out = out + a[..., None] * (1.2 * detail + 0.05 * out)
    if s.teeth:
        lab = cm.p3_to_oklab(cm.decode(np.clip(out, 0, None)))
        mouth = z.mouth
        lm = lab[..., 0][mouth > 0.5]
        if lm.size > 20:
            ref = float(np.percentile(lm, 40))
            chroma = np.hypot(lab[..., 1], lab[..., 2])
            teeth = mouth * np.clip((lab[..., 0] - ref) / 0.08 + 0.5, 0, 1) * np.clip(1.4 - chroma / 0.08, 0, 1)
            teeth = _g(teeth.astype(np.float32), 0.004 * z.fw)
            a = s.teeth / 100 * teeth
            lab[..., 0] += a * 0.08 * (1 - lab[..., 0])
            lab[..., 2] -= a * 0.75 * np.maximum(lab[..., 2], 0)  # moins jaune
            lab[..., 1] *= 1 - 0.3 * a
            out = out + (cm.encode(np.clip(cm.oklab_to_p3(lab), 0, None)) - out)
    return out


# --- maquillage ------------------------------------------------------------------------------
def apply_makeup(e: np.ndarray, z: FaceCrop, s: Makeup) -> np.ndarray:
    out = e
    if s.lips:
        col = cm.p3_to_oklab(cm.decode(_hex(s.lips_color))[None, None])[0, 0]
        lab = cm.p3_to_oklab(cm.decode(np.clip(out, 0, None)))
        a = (s.lips / 100 * z.lips)[..., None]
        lab[..., 1:] += a * 0.8 * (col[1:] - lab[..., 1:])
        lab[..., :1] += a * 0.25 * (col[:1] - lab[..., :1])
        out = out + (cm.encode(np.clip(cm.oklab_to_p3(lab), 0, None)) - out)
    if s.shadow:
        out = out + (s.shadow / 100 * 0.7 * z.eyelids)[..., None] * (_soft_light(np.clip(out, 0, 1), _hex(s.shadow_color)) - out)
    if s.liner:
        out = out * (1 - (s.liner / 100 * 0.75 * z.liner)[..., None])
    if s.blush:
        out = out + (s.blush / 100 * 0.45 * z.blush)[..., None] * (_soft_light(np.clip(out, 0, 1), _hex(s.blush_color)) - out)
    if s.contour:
        shade = np.array([0.42, 0.36, 0.33], np.float32)  # ombre brune neutre
        out = out + (s.contour / 100 * 0.35 * z.contour)[..., None] * (_soft_light(np.clip(out, 0, 1), shade) - out)
    if s.highlight:
        out = out + (s.highlight / 100 * 0.10 * z.highlight)[..., None] * (1 - out)
    return out


# --- ensemble --------------------------------------------------------------------------------
def apply_portrait(img: np.ndarray, an: Analysis | None, p: Portrait) -> np.ndarray:
    """`img` : P3 linéaire, dans l'orientation de l'original."""
    if an is None or not an.faces or not active(p):
        return img
    h, w = img.shape[:2]
    out = img.copy()
    for i, face in enumerate(an.faces):
        adj = p.for_face(i)
        if not face_active(adj):
            continue
        z = face_crop(face, an, h, w)
        if min(z.shape) < 16:
            continue
        region = out[z.slice]
        e = cm.encode(np.maximum(region, 0)).astype(np.float32)
        r = e
        if skin_active(adj.skin):
            r = apply_skin(r, z, adj.skin)
        r = apply_eyes(r, z, adj.eyes)
        r = apply_makeup(r, z, adj.makeup)
        # fondu des bords du recadrage (aucune couture)
        edge = np.ones(z.shape, np.float32)
        b = max(2, int(0.04 * z.fw))
        edge[:b] *= np.linspace(0, 1, b)[:, None]
        edge[-b:] *= np.linspace(1, 0, b)[:, None]
        edge[:, :b] *= np.linspace(0, 1, b)[None]
        edge[:, -b:] *= np.linspace(1, 0, b)[None]
        new = cm.decode(r)
        out[z.slice] = region + edge[..., None] * (new - region)
    return out
