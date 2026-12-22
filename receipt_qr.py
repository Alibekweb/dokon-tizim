"""
QR kodli chek yaratish va skanerlash moduli.
Cheklarni chop etishga tayyor PNG rasm ko'rinishida yaratadi va
kamera yoki rasm faylidan QR kodni yuqori aniqlik bilan o'qiydi
(OpenCV Aruco + standart QRCodeDetector + ko'p bosqichli tasvirni kuchaytirish).
"""

from __future__ import annotations

import json
import os
from datetime import timedelta
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import qrcode
from PIL import Image, ImageDraw, ImageFont

from config import RECEIPTS_DIR, format_sum
from database import format_dt, parse_dt

# Shovqinli OpenCV ogohlantirishlarini o'chirish
try:
    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
except Exception:
    pass

# Detektorlarni bir marta yaratib, qayta ishlatish (tezlik uchun)
_STD_DETECTOR = cv2.QRCodeDetector()
_ARUCO_DETECTOR = cv2.QRCodeDetectorAruco() if hasattr(cv2, "QRCodeDetectorAruco") else None


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Windows / Linux tizimlarida mavjud shriftni yuklaydi."""
    candidates = []
    if bold:
        candidates.extend([
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ])
    else:
        candidates.extend([
            "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ])
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def build_qr_payload(receipt: dict[str, Any]) -> str:
    """
    QR kod ichiga yoziladigan ixcham JSON matnni yaratadi.
    Haqiqiy tekshiruv SQLite bazada amalga oshiriladi (qalbakilashtirishdan himoya).
    """
    return json.dumps(
        {
            "code": receipt["code"],
            "amount": int(receipt["amount"]),
        },
        ensure_ascii=False,
    )


def make_qr_image(payload: str, box_size: int = 12, border: int = 4) -> Image.Image:
    """
    Berilgan matndan yuqori kontrastli, kamera oson o'qiydigan QR kod yaratadi.
    `border=4` — rasmiy QR standarti (tinch zona / quiet zone) bo'lib,
    skanerlar tez va xatosiz tanib olishi uchun juda muhim.
    """
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=box_size,
        border=border,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    return qr.make_image(fill_color="#000000", back_color="#FFFFFF").convert("RGB")


def generate_receipt_image(
    receipt: dict[str, Any],
    settings: dict[str, Any],
    output_path: str | Path | None = None,
) -> Path:
    """
    Chop etishga tayyor, katta va aniq QR kodli do'kon xarid cheki PNG rasmini yaratadi.
    """
    RECEIPTS_DIR.mkdir(parents=True, exist_ok=True)
    if output_path is None:
        safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in receipt["code"])
        target = RECEIPTS_DIR / f"chek_{safe_name}.png"
    else:
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)

    width = 600
    height = 960
    img = Image.new("RGB", (width, height), "#FFFFFF")
    draw = ImageDraw.Draw(img)

    # Shriftlar
    f_store = _load_font(36, bold=True)
    f_sub = _load_font(18, bold=False)
    f_title = _load_font(22, bold=True)
    f_label = _load_font(19, bold=False)
    f_val = _load_font(20, bold=True)
    f_amount = _load_font(32, bold=True)
    f_code = _load_font(26, bold=True)
    f_small = _load_font(16, bold=False)

    ink = "#0F172A"
    muted = "#475569"
    accent = "#0284C7"
    line_color = "#CBD5E1"

    # Tashqi yumshoq ramka
    draw.rounded_rectangle([14, 14, width - 14, height - 14], radius=18, outline="#CBD5E1", width=2)

    # Do'kon sarlavhasi
    store_name = str(settings.get("store_name", "SUPER DO'KON")).upper()
    draw.text((width // 2, 56), store_name, fill=ink, font=f_store, anchor="mm")
    draw.text((width // 2, 92), "XARID CHEKI • INTERAKTIV O'YIN", fill=accent, font=f_sub, anchor="mm")
    draw.line([(40, 118), (width - 40, 118)], fill=line_color, width=2)

    # Ma'lumot qatorlari
    created_dt = parse_dt(receipt["created_at"])
    valid_days = int(settings.get("max_validity_days", 30))
    valid_until = created_dt + timedelta(days=valid_days)
    min_amount = int(settings.get("min_purchase_amount", 100000))
    op_txt = "dan ortiq" if settings.get("strict_greater_than", True) else "va undan ko'p"

    y = 152
    rows = [
        ("Chek raqami:", receipt["code"], f_val, ink),
        ("Xarid sanasi:", format_dt(created_dt), f_val, ink),
        ("Amal qilish:", f"{valid_until.strftime('%d.%m.%Y')} gacha", f_val, "#0369A1"),
    ]
    note = (receipt.get("note") or "").strip()
    if note:
        short_note = note if len(note) <= 32 else note[:31] + "…"
        rows.append(("Izoh:", short_note, f_label, muted))

    for label, value, font_v, color_v in rows:
        draw.text((44, y), label, fill=muted, font=f_label, anchor="lm")
        draw.text((width - 44, y), value, fill=color_v, font=font_v, anchor="rm")
        y += 38

    # Jami summa bloki
    y += 10
    draw.rounded_rectangle([40, y, width - 40, y + 76], radius=12, fill="#F1F5F9", outline="#CBD5E1", width=1)
    draw.text((62, y + 38), "JAMI SUMMA:", fill=muted, font=f_title, anchor="lm")
    draw.text((width - 62, y + 38), format_sum(receipt["amount"]), fill=ink, font=f_amount, anchor="rm")
    y += 98

    # Katta QR kod rasmi — to'liq quiet zone (border=4) bilan, kamera oson o'qiydi
    payload = build_qr_payload(receipt)
    qr_img = make_qr_image(payload, box_size=12, border=4)
    qr_size = 360
    qr_img = qr_img.resize((qr_size, qr_size), Image.Resampling.NEAREST)
    qr_x = (width - qr_size) // 2

    # Quiet zone atrofida hech qanday qalin rangli chiziq QR ni chalg'itmasligi uchun
    # keng oq maydon qoldiramiz
    draw.rounded_rectangle(
        [qr_x - 16, y - 6, qr_x + qr_size + 16, y + qr_size + 10],
        radius=16,
        fill="#FFFFFF",
        outline="#E2E8F0",
        width=2,
    )
    img.paste(qr_img, (qr_x, y + 2))
    y += qr_size + 36

    draw.text((width // 2, y), receipt["code"], fill=ink, font=f_code, anchor="mm")
    y += 38

    # Qoidalar eslatmasi
    draw.line([(40, y), (width - 40, y)], fill=line_color, width=2)
    y += 30
    draw.text(
        (width // 2, y),
        "Keyingi tashrifingizda ushbu QR kodni doskada skanerlang!",
        fill=ink,
        font=f_small,
        anchor="mm",
    )
    y += 28
    draw.text(
        (width // 2, y),
        f"• Minimal xarid: {format_sum(min_amount)} {op_txt}",
        fill=muted,
        font=f_small,
        anchor="mm",
    )
    y += 26
    draw.text(
        (width // 2, y),
        f"• Chek muddati: {valid_days} kun  •  Faqat 1 marta ishlatiladi",
        fill=muted,
        font=f_small,
        anchor="mm",
    )

    img.save(str(target), format="PNG")
    return target


def ensure_demo_qr_images(db) -> None:
    """Namuna cheklar uchun QR PNG fayllarini yaratib qo'yadi (mavjud bo'lmasa)."""
    settings = db.get_settings()
    for code in ("CHK-DEMO-150K", "CHK-DEMO-065K", "CHK-DEMO-ESKI"):
        receipt = db.get_receipt(code)
        if not receipt:
            continue
        out_path = RECEIPTS_DIR / f"chek_{code}.png"
        if not out_path.exists():
            try:
                generate_receipt_image(receipt, settings, out_path)
            except OSError:
                pass


# ----------------------------------------------------------------------
# Kuchaytirilgan QR kod aniqlash dvigateli
# ----------------------------------------------------------------------
def _try_detect(img: np.ndarray, use_aruco: bool = True, use_curved: bool = False) -> tuple[str | None, np.ndarray | None]:
    """Bitta tayyorlangan tasvirda QR kodni qidiradi."""
    detectors = []
    if use_aruco and _ARUCO_DETECTOR is not None:
        detectors.append(_ARUCO_DETECTOR)
    detectors.append(_STD_DETECTOR)

    for det in detectors:
        try:
            data, pts, _ = det.detectAndDecode(img)
            if data and data.strip():
                quad = pts.reshape(-1, 2) if pts is not None else None
                return data.strip(), quad
        except cv2.error:
            pass

        # Bir nechta kod yoki murakkab fon uchun multi usuli
        try:
            ok, decoded_list, pts_list, _ = det.detectAndDecodeMulti(img)
            if ok and decoded_list:
                for idx, val in enumerate(decoded_list):
                    if val and val.strip():
                        quad = pts_list[idx].reshape(-1, 2) if pts_list is not None else None
                        return val.strip(), quad
        except cv2.error:
            pass

    if use_curved:
        try:
            data, pts, _ = _STD_DETECTOR.detectAndDecodeCurved(img)
            if data and data.strip():
                quad = pts.reshape(-1, 2) if pts is not None else None
                return data.strip(), quad
        except cv2.error:
            pass

    return None, None


def _enhance_clahe(gray: np.ndarray) -> np.ndarray:
    """Xira yorug'lik va porloq telefon ekranlari uchun lokal kontrastni kuchaytiradi."""
    clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
    return clahe.apply(gray)


def _sharpen(gray: np.ndarray) -> np.ndarray:
    """Biroz fokusdan chiqqan kamera kadrlarini tiniqlashtiradi."""
    blurred = cv2.GaussianBlur(gray, (0, 0), 2.0)
    return cv2.addWeighted(gray, 1.8, blurred, -0.8, 0)


def _map_quad(quad: np.ndarray | None, scale: float = 1.0, offset: tuple[int, int] = (0, 0)) -> np.ndarray | None:
    if quad is None:
        return None
    mapped = quad.astype(float) / max(scale, 1e-6)
    mapped[:, 0] += offset[0]
    mapped[:, 1] += offset[1]
    return mapped


def decode_qr_with_points(
    frame_bgr: np.ndarray,
    fast_mode: bool = False,
) -> tuple[str | None, np.ndarray | None]:
    """
    Tasvirdan QR kodni va uning 4 burchak koordinatalarini aniqlaydi.
    - `fast_mode=True`: jonli kamera kadrlarida tez ishlaydi (Aruco + CLAHE + markaziy kesim).
    - `fast_mode=False`: to'liq kuchaytirish (kattalashtirish, keskinlashtirish,
      adaptiv threshold, egilgan qog'oz va burilgan tasvirlar).
    """
    if frame_bgr is None or frame_bgr.size == 0:
        return None, None

    h, w = frame_bgr.shape[:2]

    # 1) Asl rangli kadr (butun rasm)
    text, quad = _try_detect(frame_bgr, use_aruco=True)
    if text:
        return text, quad

    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY) if frame_bgr.ndim == 3 else frame_bgr

    # 2) Kulrang kadr
    text, quad = _try_detect(gray, use_aruco=True)
    if text:
        return text, quad

    # 3) Lokal kontrast (CLAHE) — telefon ekrani va xira yorug'lik uchun
    clahe_img = _enhance_clahe(gray)
    text, quad = _try_detect(clahe_img, use_aruco=True)
    if text:
        return text, quad

    # 4) Katta kadrda kichik chek QR kodi uchun markaziy qismni kesib va kattalashtirib tekshirish
    if fast_mode:
        side = int(min(h, w) * 0.72)
        x1 = max(0, (w - side) // 2)
        y1 = max(0, (h - side) // 2)
        roi = gray[y1 : y1 + side, x1 : x1 + side]
        if roi.size > 0:
            roi_up = cv2.resize(roi, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_CUBIC)
            text, quad = _try_detect(roi_up, use_aruco=True)
            if text:
                return text, _map_quad(quad, scale=1.5, offset=(x1, y1))
        return None, None

    # ---- Chuqur qidiruv (rasm fayllari va davriy kamera kadrlari uchun) ----
    # 5) Agar rasm juda katta bo'lsa (4K telefon surati), kichraytirib ko'ramiz
    max_dim = max(h, w)
    if max_dim > 1500:
        down_scale = 1200.0 / max_dim
        small = cv2.resize(gray, None, fx=down_scale, fy=down_scale, interpolation=cv2.INTER_AREA)
        text, quad = _try_detect(small, use_aruco=True, use_curved=True)
        if text:
            return text, _map_quad(quad, scale=down_scale)

    # 6) Keskinlashtirilgan tasvir
    sharp = _sharpen(clahe_img)
    text, quad = _try_detect(sharp, use_aruco=True, use_curved=True)
    if text:
        return text, quad

    # 7) Kattalashtirish (to'liq chek ichida mayda ko'ringan QR kodlar uchun)
    for factor in (1.6, 2.2):
        if max(h, w) * factor > 2600:
            continue
        up = cv2.resize(clahe_img, None, fx=factor, fy=factor, interpolation=cv2.INTER_CUBIC)
        text, quad = _try_detect(up, use_aruco=True)
        if text:
            return text, _map_quad(quad, scale=factor)

    # 8) Adaptiv chegaralash (soya tushgan / g'ijimlangan qog'oz cheklar uchun)
    adapt = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 9
    )
    text, quad = _try_detect(adapt, use_aruco=True, use_curved=True)
    if text:
        return text, quad

    # 9) Otsu binar chegaralash
    _, otsu = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    text, quad = _try_detect(otsu, use_aruco=True, use_curved=True)
    if text:
        return text, quad

    # 10) Oq chekka (quiet zone) qo'shib tekshirish (qirqilgan rasm uchun)
    padded = cv2.copyMakeBorder(gray, 40, 40, 40, 40, cv2.BORDER_CONSTANT, value=255)
    text, quad = _try_detect(padded, use_aruco=True, use_curved=True)
    if text:
        return text, _map_quad(quad, scale=1.0, offset=(-40, -40))

    # 11) Burilgan cheklar (90°, 180°, 270°)
    for rot_code in (cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_180, cv2.ROTATE_90_COUNTERCLOCKWISE):
        rotated = cv2.rotate(clahe_img, rot_code)
        text, _ = _try_detect(rotated, use_aruco=True, use_curved=True)
        if text:
            return text, None

    return None, None


def decode_qr_from_frame(frame_bgr: np.ndarray) -> str | None:
    """OpenCV BGR kadridan QR kod matnini aniqlaydi."""
    text, _ = decode_qr_with_points(frame_bgr, fast_mode=False)
    return text


def decode_qr_from_image(image_path: str | Path) -> str | None:
    """
    Rasm faylidan (PNG, JPG, WEBP va h.k.) QR kodni o'qiydi.
    Windowsda apostrof/kirill harfli yo'llarni ham xatosiz ochadi.
    """
    path = Path(image_path)
    if not path.exists():
        raise FileNotFoundError(f"Rasm fayli topilmadi: {path}")

    raw_bytes = np.fromfile(str(path), dtype=np.uint8)
    frame = cv2.imdecode(raw_bytes, cv2.IMREAD_COLOR)
    if frame is None:
        pil_img = Image.open(path).convert("RGB")
        frame = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)

    return decode_qr_from_frame(frame)


def list_available_cameras(max_index: int = 4) -> list[int]:
    """Kompyuterda mavjud kameralar ro'yxatini tez tekshirib qaytaradi."""
    found: list[int] = []
    backend = cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY
    for idx in range(max_index):
        cap = cv2.VideoCapture(idx, backend)
        if cap.isOpened():
            found.append(idx)
            cap.release()
        else:
            cap.release()
    return found if found else [0]
