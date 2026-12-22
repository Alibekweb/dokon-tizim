"""
Qo'lda chizilgan shakllarni (aylana, kvadrat, uchburchak) matematik baholash moduli.
O'lcham, joylashuv va burilishdan qat'i nazar aniqlikni 0–100% oralig'ida hisoblaydi.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

Point = tuple[float, float]


@dataclass
class ScoreResult:
    """Shakl tekshiruvi natijasi."""
    accuracy: int
    shape: str
    feedback: str
    ideal_points: list[Point] = field(default_factory=list)
    user_points: list[Point] = field(default_factory=list)
    breakdown: dict[str, float] = field(default_factory=dict)
    too_small: bool = False
    is_closed: bool = True


def _clean_stroke(points: list[Point]) -> np.ndarray:
    """Ketma-ket takrorlangan nuqtalarni olib tashlab, numpy massivga aylantiradi."""
    if not points:
        return np.empty((0, 2), dtype=float)
    cleaned = [points[0]]
    for pt in points[1:]:
        dx = pt[0] - cleaned[-1][0]
        dy = pt[1] - cleaned[-1][1]
        if dx * dx + dy * dy >= 1.5:
            cleaned.append(pt)
    return np.asarray(cleaned, dtype=float)


def _flatten_strokes(strokes: list[list[Point]]) -> np.ndarray:
    """Bir yoki bir nechta uzluksiz chiziqlarni bitta tartibli nuqtalar massiviga yig'adi."""
    valid = [_clean_stroke(s) for s in strokes if len(s) >= 2]
    if not valid:
        return np.empty((0, 2), dtype=float)
    # Agar foydalanuvchi qo'lini ko'tarib yana chizgan bo'lsa, oxirgi nuqtaga eng yaqin bo'lganini ulaymiz
    merged = [valid[0]]
    remaining = valid[1:]
    while remaining:
        end_pt = merged[-1][-1]
        best_idx = 0
        best_rev = False
        best_dist = float("inf")
        for idx, seg in enumerate(remaining):
            d_start = float(np.linalg.norm(seg[0] - end_pt))
            d_end = float(np.linalg.norm(seg[-1] - end_pt))
            if d_start < best_dist:
                best_dist = d_start
                best_idx = idx
                best_rev = False
            if d_end < best_dist:
                best_dist = d_end
                best_idx = idx
                best_rev = True
        chosen = remaining.pop(best_idx)
        merged.append(chosen[::-1] if best_rev else chosen)
    return np.vstack(merged)


def _path_length(pts: np.ndarray) -> float:
    """Chiziqning umumiy uzunligini hisoblaydi."""
    if len(pts) < 2:
        return 0.0
    diffs = np.diff(pts, axis=0)
    return float(np.sum(np.hypot(diffs[:, 0], diffs[:, 1])))


def _resample_polyline(pts: np.ndarray, n: int = 180) -> np.ndarray:
    """Chiziq bo'ylab teng masofali `n` ta nuqtani tanlaydi."""
    if len(pts) < 2:
        return pts
    diffs = np.diff(pts, axis=0)
    seg_lens = np.hypot(diffs[:, 0], diffs[:, 1])
    cum = np.concatenate(([0.0], np.cumsum(seg_lens)))
    total = cum[-1]
    if total <= 1e-6:
        return np.repeat(pts[:1], n, axis=0)
    targets = np.linspace(0.0, total, n)
    xs = np.interp(targets, cum, pts[:, 0])
    ys = np.interp(targets, cum, pts[:, 1])
    return np.column_stack((xs, ys))


def _point_to_segment_distances(points: np.ndarray, vertices: np.ndarray) -> np.ndarray:
    """Har bir nuqtadan yopiq ko'pburchak tomonlarigacha bo'lgan eng qisqa masofani topadi."""
    v1 = vertices
    v2 = np.roll(vertices, -1, axis=0)
    seg = v2 - v1  # (K, 2)
    seg_sq = np.sum(seg * seg, axis=1)  # (K,)
    seg_sq = np.where(seg_sq < 1e-12, 1e-12, seg_sq)

    # (N, K, 2)
    diff = points[:, None, :] - v1[None, :, :]
    t = np.sum(diff * seg[None, :, :], axis=2) / seg_sq[None, :]
    t = np.clip(t, 0.0, 1.0)
    proj = v1[None, :, :] + t[:, :, None] * seg[None, :, :]
    dists = np.linalg.norm(points[:, None, :] - proj, axis=2)  # (N, K)
    return np.min(dists, axis=1)


def _sample_polygon_edges(vertices: np.ndarray, per_edge: int = 60) -> np.ndarray:
    """Ko'pburchak tomonlari bo'ylab zich nuqtalar hosil qiladi."""
    pts = []
    k = len(vertices)
    for i in range(k):
        a = vertices[i]
        b = vertices[(i + 1) % k]
        ts = np.linspace(0.0, 1.0, per_edge, endpoint=False)
        edge = a[None, :] + ts[:, None] * (b - a)[None, :]
        pts.append(edge)
    return np.vstack(pts)


def _fit_circle_kasa(pts: np.ndarray) -> tuple[float, float, float]:
    """Kåsa algebraik usuli bilan nuqtalarga eng mos doira (cx, cy, R) ni topadi."""
    x = pts[:, 0]
    y = pts[:, 1]
    xm, ym = float(np.mean(x)), float(np.mean(y))
    u = x - xm
    v = y - ym

    # Agar nuqtalar deyarli to'g'ri chiziqda bo'lsa, oddiy o'rtacha radiusga qaytamiz
    A = np.column_stack((2.0 * u, 2.0 * v, np.ones_like(u)))
    b = u * u + v * v
    try:
        sol, _, rank, _ = np.linalg.lstsq(A, b, rcond=None)
        if rank < 3:
            raise np.linalg.LinAlgError
        uc, vc, c = float(sol[0]), float(sol[1]), float(sol[2])
        r_sq = c + uc * uc + vc * vc
        if r_sq <= 1e-6 or not math.isfinite(r_sq):
            raise np.linalg.LinAlgError
        cx, cy = xm + uc, ym + vc
        r = math.sqrt(r_sq)
        # Haddan tashqari uzoqqa ketib qolgan markazni (yarim yoy / chiziq) cheklaymiz
        span = max(float(np.ptp(x)), float(np.ptp(y)), 1.0)
        if r > span * 1.4:
            raise np.linalg.LinAlgError
        return cx, cy, r
    except np.linalg.LinAlgError:
        dists = np.hypot(u, v)
        return xm, ym, float(max(np.mean(dists), 1.0))


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


def _feedback_text(accuracy: int, shape_key: str, is_closed: bool, extra: str = "") -> str:
    """Ballga mos tushunarli o'zbekcha izoh qaytaradi."""
    names = {
        "aylana": ("Aylana", "aylanangiz", "aylanaga"),
        "kvadrat": ("Kvadrat", "kvadratingiz", "kvadratga"),
        "uchburchak": ("Uchburchak", "uchburchagingiz", "uchburchakka"),
    }
    title, yours, to_shape = names.get(shape_key, ("Shakl", "shaklingiz", "shaklga"))
    if not is_closed:
        return f"Shakl oxirigacha yopilmagan. {extra}".strip()
    if accuracy >= 95:
        return f"Ajoyib! Sizning {yours} deyarli mukammal chiqdi!"
    if accuracy >= 88:
        return f"Juda yaxshi! {title} aniq va ravon chizilgan."
    if accuracy >= 80:
        return "Yaxshi natija! Biroz tekisroq chizsangiz yanada yuqori ball olasiz."
    if accuracy >= 60:
        return f"Yomon emas, lekin {title.lower()} shakli aniqroq bo'lishi kerak edi. {extra}".strip()
    return f"Chizilgan shakl {to_shape} unchalik o'xshamadi. {extra}".strip()


def _score_circle(raw_pts: np.ndarray, resampled: np.ndarray) -> ScoreResult:
    """Aylana (doira) chizish aniqligini baholaydi."""
    cx, cy, r = _fit_circle_kasa(resampled)
    mean_cx, mean_cy = float(np.mean(resampled[:, 0])), float(np.mean(resampled[:, 1]))
    # O'rtacha radius bilan solishtirib, yaxshi doira uchun markazni barqarorlashtiramiz
    dists = np.hypot(resampled[:, 0] - cx, resampled[:, 1] - cy)
    rel_err = np.abs(dists - r) / max(r, 1e-6)
    rms_err = float(np.sqrt(np.mean(rel_err * rel_err)))
    p95_err = float(np.percentile(rel_err, 95))

    # Kvadrat/uchburchakni aylanadan farqlash uchun radial profil va PCA nisbati
    centered = resampled - np.array([mean_cx, mean_cy])
    cov = np.cov(centered.T)
    eigvals = np.linalg.eigvalsh(cov)
    aspect_ratio = math.sqrt(max(float(eigvals[0]), 0.0) / max(float(eigvals[1]), 1e-9))

    # 360° qamrab olish (36 ta 10° sektor)
    angles = (np.arctan2(resampled[:, 1] - cy, resampled[:, 0] - cx) + 2.0 * math.pi) % (2.0 * math.pi)
    bins = np.floor(angles / (2.0 * math.pi) * 36).astype(int)
    bins = np.clip(bins, 0, 35)
    coverage = len(set(bins.tolist())) / 36.0

    # Yopiqlik (boshlanish va tugash nuqtalari orasidagi masofa)
    gap = float(np.linalg.norm(raw_pts[0] - raw_pts[-1])) / max(r, 1e-6)
    is_closed = gap <= 0.60 and coverage >= 0.80

    # Har bir ko'rsatkich 0..1 oralig'ida
    # Kichik tabiiy qo'l qaltirashini (<= 2%) mukammal deb qabul qilamiz
    radial_score = _clamp01(1.0 - max(0.0, rms_err - 0.015) / 0.22)
    outlier_score = _clamp01(1.0 - max(0.0, p95_err - 0.03) / 0.35)
    aspect_score = _clamp01((aspect_ratio - 0.45) / 0.50)
    coverage_score = _clamp01((coverage - 0.25) / 0.72)
    closure_score = _clamp01(1.0 - max(0.0, gap - 0.12) / 0.90)

    # Kvadrat/uchburchakning 4/3 burchagi radial tebranish sifatida seziladi
    raw_score = (
        0.44 * radial_score
        + 0.16 * outlier_score
        + 0.16 * aspect_score
        + 0.14 * coverage_score
        + 0.10 * closure_score
    )

    # Qisqa yoki ochiq chiziq uchun keskin jarima
    if coverage < 0.75:
        raw_score *= 0.45 + 0.55 * (coverage / 0.75)

    # Kvadrat yoki uchburchak bilan adashmaslik: radial xato yuqori bo'lsa ball pasayadi
    if rms_err > 0.08:
        penalty = _clamp01(1.0 - (rms_err - 0.08) * 1.9)
        raw_score *= max(0.55, penalty)

    # Radius juda yaqin mukammal doirada 100% berish (3% tebranishli chizma ~94–97% oladi)
    accuracy = int(round(raw_score * 100))
    if accuracy >= 98 and rms_err <= 0.012 and coverage >= 0.98 and gap <= 0.12:
        accuracy = 100
    elif accuracy == 100 and rms_err > 0.012:
        accuracy = 97
    accuracy = max(0, min(100, accuracy))

    # Solishtirish uchun ideal aylana nuqtalari (ekran koordinatasida)
    theta = np.linspace(0.0, 2.0 * math.pi, 180)
    ideal_pts = [(float(cx + r * math.cos(t)), float(cy + r * math.sin(t))) for t in theta]

    extra = ""
    if coverage < 0.80:
        extra = "Aylanani to'liq 360° yopib chizing."
    elif aspect_ratio < 0.78:
        extra = "Shakl ovalga o'xshab qoldi."

    return ScoreResult(
        accuracy=accuracy,
        shape="aylana",
        feedback=_feedback_text(accuracy, "aylana", is_closed, extra),
        ideal_points=ideal_pts,
        user_points=[(float(p[0]), float(p[1])) for p in resampled],
        breakdown={
            "radial": round(radial_score * 100, 1),
            "aspect": round(aspect_score * 100, 1),
            "coverage": round(coverage_score * 100, 1),
            "closure": round(closure_score * 100, 1),
        },
        is_closed=is_closed,
    )


def _regular_polygon_vertices(sides: int, angle_rad: float, radius: float, cx: float, cy: float) -> np.ndarray:
    """Berilgan markaz, radius va burchak bo'yicha muntazam ko'pburchak uchlarini yaratadi."""
    angles = angle_rad + np.linspace(0.0, 2.0 * math.pi, sides, endpoint=False)
    xs = cx + radius * np.cos(angles)
    ys = cy + radius * np.sin(angles)
    return np.column_stack((xs, ys))


def _fit_best_polygon(pts: np.ndarray, sides: int) -> tuple[np.ndarray, float, float, float, float]:
    """
    Foydalanuvchi chizmasiga eng mos muntazam ko'pburchakni (burilish, masshtab, markaz) topadi.
    Qaytaradi: (best_vertices, d_u2i, d_i2u, d_p92, corner_hit_ratio)
    """
    centroid = np.mean(pts, axis=0)
    cx, cy = float(centroid[0]), float(centroid[1])
    # Markazdan o'rtacha kvadratik masofaga mos boshlang'ich radius
    centered = pts - centroid
    mean_r = float(np.mean(np.hypot(centered[:, 0], centered[:, 1])))
    # Muntazam ko'pburchakning o'rtacha masofa / tashqi radius nisbati
    avg_factor = 0.8116 if sides == 4 else 0.6922
    base_r = max(mean_r / avg_factor, 1.0)

    sym_deg = 360.0 / sides

    def eval_candidate(angle_deg: float, scale: float, ox: float, oy: float):
        verts = _regular_polygon_vertices(sides, math.radians(angle_deg), base_r * scale, cx + ox, cy + oy)
        d_u2i = _point_to_segment_distances(pts, verts)
        samples = _sample_polygon_edges(verts, per_edge=40)
        # Ideal ko'pburchakdan foydalanuvchi chizig'igacha eng qisqa masofa (ichki qamrov)
        diff = samples[:, None, :] - pts[None, :, :]
        d_i2u = np.sqrt(np.min(np.sum(diff * diff, axis=2), axis=1))
        norm = max(base_r * scale, 1.0)
        mean_u2i = float(np.mean(d_u2i)) / norm
        mean_i2u = float(np.mean(d_i2u)) / norm
        p92 = float(np.percentile(d_u2i, 92)) / norm
        loss = 0.50 * mean_u2i + 0.50 * mean_i2u
        return loss, verts, mean_u2i, mean_i2u, p92

    # 1-bosqich: qo'pol qidiruv (burilish va masshtab)
    best = None
    best_params = (0.0, 1.0, 0.0, 0.0)
    for angle in np.arange(0.0, sym_deg, 4.0):
        for scale in (0.92, 1.0, 1.08, 1.16):
            res = eval_candidate(float(angle), scale, 0.0, 0.0)
            if best is None or res[0] < best[0]:
                best = res
                best_params = (float(angle), scale, 0.0, 0.0)

    # 2-bosqich: burilish, masshtab va siljishni aniqlashtirish
    b_ang, b_scl, b_ox, b_oy = best_params
    for angle in np.arange(b_ang - 4.0, b_ang + 4.5, 1.0):
        for scale in (b_scl * 0.96, b_scl * 0.985, b_scl, b_scl * 1.015, b_scl * 1.04):
            res = eval_candidate(float(angle), scale, b_ox, b_oy)
            if res[0] < best[0]:
                best = res
                best_params = (float(angle), scale, b_ox, b_oy)

    # 3-bosqich: nozik markaz siljishi (agar bir tomoni sal qiyshiq bo'lsa)
    b_ang, b_scl, b_ox, b_oy = best_params
    shift = base_r * 0.06
    for dx in (-shift, 0.0, shift):
        for dy in (-shift, 0.0, shift):
            res = eval_candidate(b_ang, b_scl, dx, dy)
            if res[0] < best[0]:
                best = res
                best_params = (b_ang, b_scl, dx, dy)

    _, best_verts, mean_u2i, mean_i2u, p92 = best
    norm_r = max(base_r * best_params[1], 1.0)

    # Burchaklar yaqiniga foydalanuvchi chizig'i yetib borganmi? (aylanani keskin ajratadi!)
    corner_dists = []
    for v in best_verts:
        min_d = float(np.min(np.linalg.norm(pts - v, axis=1))) / norm_r
        corner_dists.append(min_d)
    corner_err = float(np.mean(corner_dists))

    return best_verts, mean_u2i, mean_i2u, p92, corner_err


def _score_polygon(raw_pts: np.ndarray, resampled: np.ndarray, shape: str, sides: int) -> ScoreResult:
    """Kvadrat yoki muntazam uchburchak aniqligini baholaydi."""
    best_verts, mean_u2i, mean_i2u, p92, corner_err = _fit_best_polygon(resampled, sides)

    # Ideal yopiq chiziq nuqtalari (ekran overlay uchun)
    ideal_closed = np.vstack((best_verts, best_verts[:1]))
    ideal_pts = [(float(p[0]), float(p[1])) for p in ideal_closed]

    norm_r = float(np.mean(np.linalg.norm(best_verts - np.mean(best_verts, axis=0), axis=1)))
    gap = float(np.linalg.norm(raw_pts[0] - raw_pts[-1])) / max(norm_r, 1.0)
    is_closed = gap <= 0.65 and mean_i2u <= 0.22

    # Chegaraviy aniqlik (ikkala yo'nalishda ham yaqin bo'lishi shart)
    u2i_score = _clamp01(1.0 - max(0.0, mean_u2i - 0.012) / 0.16)
    i2u_score = _clamp01(1.0 - max(0.0, mean_i2u - 0.012) / 0.18)
    outlier_score = _clamp01(1.0 - max(0.0, p92 - 0.025) / 0.28)

    # Burchaklarning aniqligi — aylanani kvadrat/uchburchakdan keskin ajratib beradi!
    # Aylanada uchlar bo'lmagani uchun corner_err ~0.22 (kvadrat) va ~0.35 (uchburchak) bo'ladi
    corner_tol = 0.035 if sides == 4 else 0.045
    corner_scale = 0.24 if sides == 4 else 0.30
    corner_score = _clamp01(1.0 - max(0.0, corner_err - corner_tol) / corner_scale)

    # Yopiqlik bahosi
    closure_score = _clamp01(1.0 - max(0.0, gap - 0.12) / 0.85)

    # Aylana chizilgan bo'lsa (burchak yo'qligi) qo'shimcha tekshiruv:
    # Ideal muntazam ko'pburchak bilan solishtirilgan radial o'zgaruvchanlik (CV)
    center = np.mean(resampled, axis=0)
    radii = np.hypot(resampled[:, 0] - center[0], resampled[:, 1] - center[1])
    user_cv = float(np.std(radii) / max(np.mean(radii), 1e-6))
    expected_cv = 0.105 if sides == 4 else 0.215
    cv_diff = abs(user_cv - expected_cv)
    shape_profile_score = _clamp01(1.0 - max(0.0, cv_diff - 0.025) / (0.14 if sides == 4 else 0.20))

    raw_score = (
        0.28 * u2i_score
        + 0.24 * i2u_score
        + 0.10 * outlier_score
        + 0.20 * corner_score
        + 0.10 * shape_profile_score
        + 0.08 * closure_score
    )

    # Ochiq yoki to'liq chizilmagan shaklga jarima
    if mean_i2u > 0.16:
        raw_score *= _clamp01(1.0 - (mean_i2u - 0.16) * 2.2)
    if corner_err > 0.16:
        raw_score *= max(0.45, _clamp01(1.0 - (corner_err - 0.16) * 2.0))

    accuracy = int(round(raw_score * 100))
    if accuracy >= 98 and mean_u2i <= 0.012 and mean_i2u <= 0.012 and corner_err <= 0.03 and gap <= 0.12:
        accuracy = 100
    elif accuracy == 100 and (mean_u2i > 0.012 or mean_i2u > 0.012):
        accuracy = 97
    accuracy = max(0, min(100, accuracy))

    extra = ""
    if corner_err > 0.18:
        extra = f"Burchaklarni aniqroq chiqarib chizing ({sides} ta burchak)."
    elif mean_i2u > 0.16:
        extra = "Barcha tomonlarni to'liq yopib chizing."

    return ScoreResult(
        accuracy=accuracy,
        shape=shape,
        feedback=_feedback_text(accuracy, shape, is_closed, extra),
        ideal_points=ideal_pts,
        user_points=[(float(p[0]), float(p[1])) for p in resampled],
        breakdown={
            "tomonlar": round(u2i_score * 100, 1),
            "qamrov": round(i2u_score * 100, 1),
            "burchaklar": round(corner_score * 100, 1),
            "profil": round(shape_profile_score * 100, 1),
            "yopiqlik": round(closure_score * 100, 1),
        },
        is_closed=is_closed,
    )


def evaluate_drawing(shape: str, strokes: list[list[Point]]) -> ScoreResult:
    """
    Foydalanuvchi chizmasini berilgan shaklga ('aylana', 'kvadrat', 'uchburchak')
    nisbatan baholab, aniqlik foizi va vizual solishtirish ma'lumotlarini qaytaradi.
    """
    if shape not in ("aylana", "kvadrat", "uchburchak"):
        raise ValueError(f"Noma'lum shakl: {shape}")

    raw_pts = _flatten_strokes(strokes)
    if len(raw_pts) < 10:
        return ScoreResult(
            accuracy=0,
            shape=shape,
            feedback="Chizma juda kichik yoki bo'sh. Iltimos, shaklni kattaroq chizing!",
            too_small=True,
            is_closed=False,
        )

    width = float(np.ptp(raw_pts[:, 0]))
    height = float(np.ptp(raw_pts[:, 1]))
    length = _path_length(raw_pts)
    if max(width, height) < 40.0 or length < 100.0:
        return ScoreResult(
            accuracy=0,
            shape=shape,
            feedback="Chizma juda kichik. Iltimos, shaklni doskaning kattaroq qismiga chizing!",
            too_small=True,
            is_closed=False,
        )

    resampled = _resample_polyline(raw_pts, n=180)
    if shape == "aylana":
        return _score_circle(raw_pts, resampled)
    if shape == "kvadrat":
        return _score_polygon(raw_pts, resampled, shape="kvadrat", sides=4)
    return _score_polygon(raw_pts, resampled, shape="uchburchak", sides=3)

