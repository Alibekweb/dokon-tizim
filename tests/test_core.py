"""
Asosiy modullar (database, shape_scorer, receipt_qr) uchun avtomatik testlar.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from database import Database, extract_receipt_code
from receipt_qr import decode_qr_from_image, generate_receipt_image
from shape_scorer import evaluate_drawing


# ----------------------------------------------------------------------
# Yordamchi shakl chizish funksiyalari (test uchun)
# ----------------------------------------------------------------------
def make_circle(cx=400, cy=300, r=140, n=180, wobble=0.0, arc=2 * math.pi, rx_scale=1.0):
    rng = np.random.default_rng(42)
    pts = []
    for i in range(n + 1):
        t = arc * (i / n)
        dr = rng.normal(0.0, wobble * r) if wobble > 0 else 0.0
        x = cx + (r + dr) * rx_scale * math.cos(t)
        y = cy + (r + dr) * math.sin(t)
        pts.append((float(x), float(y)))
    return [pts]


def make_polygon(sides=4, cx=400, cy=300, r=150, angle_deg=0.0, wobble=0.0, per_edge=40, close=True):
    rng = np.random.default_rng(7)
    base = math.radians(angle_deg)
    verts = [
        (cx + r * math.cos(base + k * 2 * math.pi / sides), cy + r * math.sin(base + k * 2 * math.pi / sides))
        for k in range(sides)
    ]
    pts = []
    edge_count = sides if close else sides - 1
    for i in range(edge_count):
        a = verts[i]
        b = verts[(i + 1) % sides]
        for j in range(per_edge):
            t = j / per_edge
            dx = rng.normal(0.0, wobble * r) if wobble > 0 else 0.0
            dy = rng.normal(0.0, wobble * r) if wobble > 0 else 0.0
            pts.append((float(a[0] + (b[0] - a[0]) * t + dx), float(a[1] + (b[1] - a[1]) * t + dy)))
    if close:
        pts.append(verts[0])
    return [pts]


def make_rectangle(cx=400, cy=300, w=280, h=120, per_edge=40):
    verts = [
        (cx - w / 2, cy - h / 2),
        (cx + w / 2, cy - h / 2),
        (cx + w / 2, cy + h / 2),
        (cx - w / 2, cy + h / 2),
    ]
    pts = []
    for i in range(4):
        a = verts[i]
        b = verts[(i + 1) % 4]
        for j in range(per_edge):
            t = j / per_edge
            pts.append((float(a[0] + (b[0] - a[0]) * t), float(a[1] + (b[1] - a[1]) * t)))
    pts.append(verts[0])
    return [pts]


# ----------------------------------------------------------------------
# Shakl aniqligi testlari
# ----------------------------------------------------------------------
def test_perfect_shapes_score_100():
    assert evaluate_drawing("aylana", make_circle()).accuracy == 100
    assert evaluate_drawing("kvadrat", make_polygon(sides=4, angle_deg=45)).accuracy == 100
    assert evaluate_drawing("uchburchak", make_polygon(sides=3, angle_deg=-90)).accuracy == 100


def test_rotated_shapes_score_high():
    sq = evaluate_drawing("kvadrat", make_polygon(sides=4, angle_deg=23))
    tri = evaluate_drawing("uchburchak", make_polygon(sides=3, angle_deg=17))
    assert sq.accuracy >= 96
    assert tri.accuracy >= 96


def test_human_like_wobbly_shapes_score_fairly():
    c = evaluate_drawing("aylana", make_circle(wobble=0.03))
    sq = evaluate_drawing("kvadrat", make_polygon(sides=4, angle_deg=45, wobble=0.025))
    tri = evaluate_drawing("uchburchak", make_polygon(sides=3, angle_deg=-90, wobble=0.025))
    assert 80 <= c.accuracy <= 99, f"Circle wobbly: {c}"
    assert 80 <= sq.accuracy <= 99, f"Square wobbly: {sq}"
    assert 80 <= tri.accuracy <= 99, f"Triangle wobbly: {tri}"


def test_wrong_shapes_rejected_low():
    circle_pts = make_circle()
    square_pts = make_polygon(sides=4, angle_deg=45)
    tri_pts = make_polygon(sides=3, angle_deg=-90)

    # Kvadrat/uchburchakni aylana sifatida topshirish
    assert evaluate_drawing("aylana", square_pts).accuracy < 75
    assert evaluate_drawing("aylana", tri_pts).accuracy < 65

    # Aylana/uchburchakni kvadrat sifatida topshirish
    assert evaluate_drawing("kvadrat", circle_pts).accuracy < 72
    assert evaluate_drawing("kvadrat", tri_pts).accuracy < 70

    # Aylana/kvadratni uchburchak sifatida topshirish
    assert evaluate_drawing("uchburchak", circle_pts).accuracy < 65
    assert evaluate_drawing("uchburchak", square_pts).accuracy < 70


def test_oval_and_rectangle_penalized():
    oval = evaluate_drawing("aylana", make_circle(rx_scale=1.9))
    rect = evaluate_drawing("kvadrat", make_rectangle(w=320, h=120))
    assert oval.accuracy < 70
    assert rect.accuracy < 70


def test_open_arc_and_tiny_drawing():
    half_circle = evaluate_drawing("aylana", make_circle(arc=math.pi))
    assert half_circle.accuracy < 55
    assert not half_circle.is_closed

    tiny = evaluate_drawing("aylana", [[(10, 10), (15, 15), (20, 10)]])
    assert tiny.too_small is True
    assert tiny.accuracy == 0


# ----------------------------------------------------------------------
# Ma'lumotlar bazasi va chek qoidalari testlari
# ----------------------------------------------------------------------
def test_default_settings_and_discount_tiers(tmp_path: Path):
    db = Database(tmp_path / "test.db")
    settings = db.get_settings()
    assert settings["min_purchase_amount"] == 100000
    assert settings["max_validity_days"] == 30
    assert settings["strict_greater_than"] is True

    assert db.calculate_discount(100) == 7
    assert db.calculate_discount(95) == 5
    assert db.calculate_discount(90) == 5
    assert db.calculate_discount(85) == 3
    assert db.calculate_discount(80) == 3
    assert db.calculate_discount(79) == 0


def test_receipt_validation_rules(tmp_path: Path):
    db = Database(tmp_path / "test.db")
    now = datetime(2026, 12, 22, 12, 0, 0)

    r_ok = db.create_receipt(150000, created_at=now - timedelta(days=5))
    r_exact = db.create_receipt(100000, created_at=now)
    r_low = db.create_receipt(99999, created_at=now)
    r_edge_date = db.create_receipt(120000, created_at=now - timedelta(days=30))
    r_expired = db.create_receipt(250000, created_at=now - timedelta(days=31))
    r_future = db.create_receipt(150000, created_at=now + timedelta(days=5))

    assert db.validate_receipt(r_ok["code"], now=now)["ok"] is True
    assert db.validate_receipt(r_exact["code"], now=now)["status"] == "below_limit"
    assert db.validate_receipt(r_low["code"], now=now)["status"] == "below_limit"
    assert db.validate_receipt(r_edge_date["code"], now=now)["ok"] is True
    assert db.validate_receipt(r_expired["code"], now=now)["status"] == "expired"
    assert db.validate_receipt(r_future["code"], now=now)["status"] == "future_date"
    assert db.validate_receipt("CHK-YOQ", now=now)["status"] == "not_found"
    assert db.validate_receipt("", now=now)["status"] == "invalid_format"

    # Qat'iy '>' o'chirilsa, 100 000 so'mlik chek ham qabul qilinadi
    db.update_settings(strict_greater_than=False)
    assert db.validate_receipt(r_exact["code"], now=now)["ok"] is True


def test_single_use_and_discount_redeem(tmp_path: Path):
    db = Database(tmp_path / "test.db")
    r = db.create_receipt(200000)

    assert db.start_game_for_receipt(r["code"], "aylana") is True
    # Ikkinchi marta qulflash imkonsiz bo'lishi shart
    assert db.start_game_for_receipt(r["code"], "kvadrat") is False
    # Qayta tekshirishda 'already_used' qaytarishi shart
    check = db.validate_receipt(r["code"])
    assert check["ok"] is False
    assert check["status"] == "already_used"

    finished = db.finish_game_for_receipt(r["code"], accuracy=92, discount_percent=5)
    assert finished["accuracy"] == 92
    assert finished["discount_percent"] == 5
    assert finished["discount_code"].startswith("CHEG-")

    assert db.redeem_discount(r["code"], True) is True
    assert db.get_receipt(r["code"])["discount_redeemed"] == 1


def test_admin_can_change_limits_tiers_and_password(tmp_path: Path):
    db = Database(tmp_path / "test.db")
    assert db.check_admin_password("1234") is True
    assert db.check_admin_password("0000") is False

    db.set_admin_password("9876")
    assert db.check_admin_password("1234") is False
    assert db.check_admin_password("9876") is True

    db.update_settings(min_purchase_amount=250000, max_validity_days=7, enabled_shapes=["aylana", "kvadrat"])
    db.replace_discount_tiers([
        {"min_accuracy": 95, "discount_percent": 12},
        {"min_accuracy": 85, "discount_percent": 6},
    ])

    r = db.create_receipt(200000)
    assert db.validate_receipt(r["code"])["status"] == "below_limit"
    assert db.calculate_discount(96) == 12
    assert db.calculate_discount(88) == 6
    assert db.calculate_discount(84) == 0


def test_qr_receipt_generation_and_roundtrip_decode(tmp_path: Path):
    db = Database(tmp_path / "test.db")
    receipt = db.create_receipt(175000, note="Mijoz Ali")
    out_dir = tmp_path / "do'kon cheklar"
    out_path = out_dir / "test_chek.png"

    saved = generate_receipt_image(receipt, db.get_settings(), out_path)
    assert saved.exists()

    decoded = decode_qr_from_image(saved)
    assert decoded is not None
    assert extract_receipt_code(decoded) == receipt["code"]
    assert db.validate_receipt(decoded)["ok"] is True


def test_qr_decode_real_world_webcam_conditions(tmp_path: Path):
    """Uzoqdan, qiyshiq, xira va burilgan cheklarni ham o'qiy olishini tekshiradi."""
    import cv2
    from receipt_qr import decode_qr_with_points

    db = Database(tmp_path / "test.db")
    receipt = db.create_receipt(180000, note="Kamera testi")
    saved = generate_receipt_image(receipt, db.get_settings(), tmp_path / "cam_chek.png")

    raw = np.fromfile(str(saved), dtype=np.uint8)
    rc_img = cv2.imdecode(raw, cv2.IMREAD_COLOR)

    # 1) 1280x720 keng kamera kadrida kichik chek (uzoqdan tutish)
    scene = np.full((720, 1280, 3), 45, dtype=np.uint8)
    small_h = 420
    small_w = int(rc_img.shape[1] * (small_h / rc_img.shape[0]))
    small_rc = cv2.resize(rc_img, (small_w, small_h), interpolation=cv2.INTER_AREA)
    y0, x0 = (720 - small_h) // 2, (1280 - small_w) // 2
    scene[y0 : y0 + small_h, x0 : x0 + small_w] = small_rc

    decoded, quad = decode_qr_with_points(scene, fast_mode=False)
    assert decoded is not None
    assert extract_receipt_code(decoded) == receipt["code"]
    assert quad is not None and quad.shape == (4, 2)

    # 2) Xira / qorong'iroq va biroz qiyshiq kadr
    center = (1280 / 2, 720 / 2)
    rot_m = cv2.getRotationMatrix2D(center, 14, 1.0)
    tilted = cv2.warpAffine(scene, rot_m, (1280, 720), borderValue=(40, 40, 40))
    dim_blur = cv2.GaussianBlur((tilted.astype(np.float32) * 0.55).astype(np.uint8), (3, 3), 0.7)

    decoded2, _ = decode_qr_with_points(dim_blur, fast_mode=False)
    assert decoded2 is not None
    assert extract_receipt_code(decoded2) == receipt["code"]

    # 3) 90° burilgan chek
    rot90 = cv2.rotate(small_rc, cv2.ROTATE_90_CLOCKWISE)
    decoded3, _ = decode_qr_with_points(rot90, fast_mode=False)
    assert decoded3 is not None
    assert extract_receipt_code(decoded3) == receipt["code"]

