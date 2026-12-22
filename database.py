"""
Ma'lumotlar bazasi moduli (SQLite).
Cheklar, chegirma pog'onalari, do'kon sozlamalari va o'yin tarixini boshqaradi.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from config import (
    ALL_SHAPES,
    DB_PATH,
    DEFAULT_DISCOUNT_TIERS,
    DEFAULT_SETTINGS,
    format_sum,
)

ISO_FMT = "%Y-%m-%d %H:%M:%S"


def _now() -> datetime:
    """Hozirgi vaqtni sekund aniqligida qaytaradi."""
    return datetime.now().replace(microsecond=0)


def parse_dt(value: str | datetime) -> datetime:
    """Matn ko'rinishidagi sanani datetime obyektiga aylantiradi."""
    if isinstance(value, datetime):
        return value
    cleaned = str(value).strip().replace("T", " ")
    for fmt in (ISO_FMT, "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(cleaned, fmt)
        except ValueError:
            continue
    return datetime.fromisoformat(cleaned)


def format_dt(value: str | datetime | None) -> str:
    """Sanani foydalanuvchiga qulay ko'rinishda qaytaradi (DD.MM.YYYY HH:MM)."""
    if not value:
        return "—"
    dt = parse_dt(value)
    return dt.strftime("%d.%m.%Y %H:%M")


def hash_password(password: str, salt: str | None = None) -> str:
    """Parolni PBKDF2-SHA256 yordamida xavfsiz xeshlaydi."""
    if salt is None:
        salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        100_000,
    ).hex()
    return f"{salt}:{digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Kiritilgan parol bazadagi xeshga mos kelishini tekshiradi."""
    try:
        salt, _ = stored_hash.split(":", 1)
    except ValueError:
        return False
    expected = hash_password(password, salt)
    return hmac.compare_digest(expected, stored_hash)


def extract_receipt_code(raw_input: str) -> str:
    """
    Skanerdan kelgan matndan chek kodini ajratib oladi.
    Oddiy kodni (`CHK-...`) ham, JSON QR matnini ham (`{"code": "CHK-..."}`) qo'llab-quvvatlaydi.
    """
    text = (raw_input or "").strip()
    if not text:
        return ""
    if text.startswith("{") and text.endswith("}"):
        try:
            data = json.loads(text)
            if isinstance(data, dict) and data.get("code"):
                return str(data["code"]).strip().upper()
        except json.JSONDecodeError:
            pass
    # Ba'zi skanerlar oxiriga \r\n yoki boshqa belgilar qo'shadi
    first_line = text.splitlines()[0].strip()
    return first_line.upper()


class Database:
    """Do'kon interaktiv o'yin tizimining SQLite boshqaruvchisi."""

    def __init__(self, db_path: str | Path = DB_PATH, seed_demo: bool = False) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        if seed_demo:
            self._seed_demo_receipts_if_empty()

    @contextmanager
    def _connect(self):
        """Ulanishni ochadi, xato bo'lsa rollback qiladi va doim yopadi."""
        conn = sqlite3.connect(str(self.db_path), timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        """Jadvallar va standart sozlamalarni yaratadi."""
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key   TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS discount_tiers (
                    id               INTEGER PRIMARY KEY AUTOINCREMENT,
                    min_accuracy     INTEGER NOT NULL UNIQUE,
                    discount_percent REAL    NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS receipts (
                    id                INTEGER PRIMARY KEY AUTOINCREMENT,
                    code              TEXT    NOT NULL UNIQUE,
                    amount            INTEGER NOT NULL,
                    note              TEXT    DEFAULT '',
                    created_at        TEXT    NOT NULL,
                    is_used           INTEGER NOT NULL DEFAULT 0,
                    used_at           TEXT,
                    played_shape      TEXT,
                    accuracy          INTEGER,
                    discount_percent  REAL,
                    discount_code     TEXT    UNIQUE,
                    discount_redeemed INTEGER NOT NULL DEFAULT 0,
                    redeemed_at       TEXT
                )
                """
            )

            # Standart sozlamalarni faqat mavjud bo'lmasa yozish
            defaults = {
                "store_name": json.dumps(DEFAULT_SETTINGS["store_name"]),
                "min_purchase_amount": json.dumps(DEFAULT_SETTINGS["min_purchase_amount"]),
                "strict_greater_than": json.dumps(DEFAULT_SETTINGS["strict_greater_than"]),
                "max_validity_days": json.dumps(DEFAULT_SETTINGS["max_validity_days"]),
                "enabled_shapes": json.dumps(DEFAULT_SETTINGS["enabled_shapes"]),
                "show_hint_outline": json.dumps(DEFAULT_SETTINGS["show_hint_outline"]),
                "admin_password_hash": json.dumps(hash_password(DEFAULT_SETTINGS["admin_pin"])),
            }
            for key, val in defaults.items():
                conn.execute(
                    "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                    (key, val),
                )

            # Agar chegirma pog'onalari bo'sh bo'lsa, standart qiymatlarni yozamiz
            tier_count = conn.execute("SELECT COUNT(*) FROM discount_tiers").fetchone()[0]
            if tier_count == 0:
                for tier in DEFAULT_DISCOUNT_TIERS:
                    conn.execute(
                        "INSERT INTO discount_tiers (min_accuracy, discount_percent) VALUES (?, ?)",
                        (int(tier["min_accuracy"]), float(tier["discount_percent"])),
                    )

    def _seed_demo_receipts_if_empty(self) -> None:
        """
        Tizim birinchi marta ishga tushganda test qilish oson bo'lishi uchun
        3 ta namuna chek yaratadi (faqat baza mutlaqo bo'sh bo'lsa).
        """
        with self._connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM receipts").fetchone()[0]
            if count > 0:
                return

        now = _now()
        self.create_receipt(
            amount=150000,
            note="Namuna: yaroqli chek (150 000 so'm)",
            created_at=now - timedelta(days=1),
            code="CHK-DEMO-150K",
        )
        self.create_receipt(
            amount=65000,
            note="Namuna: limitdan kam chek (65 000 so'm)",
            created_at=now,
            code="CHK-DEMO-065K",
        )
        self.create_receipt(
            amount=220000,
            note="Namuna: muddati o'tgan chek (40 kun oldin)",
            created_at=now - timedelta(days=40),
            code="CHK-DEMO-ESKI",
        )

    # ------------------------------------------------------------------
    # Sozlamalar (Admin panel)
    # ------------------------------------------------------------------
    def get_settings(self) -> dict[str, Any]:
        """Joriy barcha do'kon sozlamalarini lug'at ko'rinishida qaytaradi."""
        with self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
        raw = {row["key"]: json.loads(row["value"]) for row in rows}
        shapes = [s for s in raw.get("enabled_shapes", ALL_SHAPES) if s in ALL_SHAPES]
        if not shapes:
            shapes = list(ALL_SHAPES)
        return {
            "store_name": str(raw.get("store_name", DEFAULT_SETTINGS["store_name"])),
            "min_purchase_amount": int(raw.get("min_purchase_amount", DEFAULT_SETTINGS["min_purchase_amount"])),
            "strict_greater_than": bool(raw.get("strict_greater_than", DEFAULT_SETTINGS["strict_greater_than"])),
            "max_validity_days": max(1, int(raw.get("max_validity_days", DEFAULT_SETTINGS["max_validity_days"]))),
            "enabled_shapes": shapes,
            "show_hint_outline": bool(raw.get("show_hint_outline", DEFAULT_SETTINGS["show_hint_outline"])),
        }

    def update_settings(
        self,
        store_name: str | None = None,
        min_purchase_amount: int | None = None,
        strict_greater_than: bool | None = None,
        max_validity_days: int | None = None,
        enabled_shapes: list[str] | None = None,
        show_hint_outline: bool | None = None,
    ) -> None:
        """Berilgan sozlamalarni bazada yangilaydi."""
        updates: dict[str, Any] = {}
        if store_name is not None:
            clean_name = store_name.strip() or DEFAULT_SETTINGS["store_name"]
            updates["store_name"] = clean_name
        if min_purchase_amount is not None:
            if int(min_purchase_amount) < 0:
                raise ValueError("Minimal xarid summasi manfiy bo'lishi mumkin emas.")
            updates["min_purchase_amount"] = int(min_purchase_amount)
        if strict_greater_than is not None:
            updates["strict_greater_than"] = bool(strict_greater_than)
        if max_validity_days is not None:
            if int(max_validity_days) < 1:
                raise ValueError("Chek amal qilish muddati kamida 1 kun bo'lishi kerak.")
            updates["max_validity_days"] = int(max_validity_days)
        if enabled_shapes is not None:
            valid_shapes = [s for s in enabled_shapes if s in ALL_SHAPES]
            if not valid_shapes:
                raise ValueError("Kamida bitta shakl tanlangan bo'lishi kerak.")
            updates["enabled_shapes"] = valid_shapes
        if show_hint_outline is not None:
            updates["show_hint_outline"] = bool(show_hint_outline)

        if not updates:
            return

        with self._connect() as conn:
            for key, value in updates.items():
                conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                    (key, json.dumps(value)),
                )

    def check_admin_password(self, password: str) -> bool:
        """Admin parolini tekshiradi."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM settings WHERE key = 'admin_password_hash'"
            ).fetchone()
        if not row:
            return False
        stored_hash = json.loads(row["value"])
        return verify_password(password, stored_hash)

    def set_admin_password(self, new_password: str) -> None:
        """Admin parolini yangilaydi."""
        clean = new_password.strip()
        if len(clean) < 4:
            raise ValueError("Parol kamida 4 ta belgidan iborat bo'lishi kerak.")
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                ("admin_password_hash", json.dumps(hash_password(clean))),
            )

    # ------------------------------------------------------------------
    # Chegirma pog'onalari
    # ------------------------------------------------------------------
    def get_discount_tiers(self) -> list[dict[str, Any]]:
        """Chegirma pog'onalarini aniqlik bo'yicha kamayish tartibida qaytaradi."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, min_accuracy, discount_percent FROM discount_tiers ORDER BY min_accuracy DESC"
            ).fetchall()
        return [dict(row) for row in rows]

    def replace_discount_tiers(self, tiers: list[dict[str, Any]]) -> None:
        """Barcha chegirma pog'onalarini yangi ro'yxat bilan almashtiradi."""
        cleaned: list[tuple[int, float]] = []
        seen_acc: set[int] = set()
        for item in tiers:
            acc = int(item["min_accuracy"])
            disc = float(item["discount_percent"])
            if not (1 <= acc <= 100):
                raise ValueError(f"Aniqlik foizi 1 dan 100 gacha bo'lishi kerak (kiritildi: {acc}).")
            if not (0 <= disc <= 100):
                raise ValueError(f"Chegirma foizi 0 dan 100 gacha bo'lishi kerak (kiritildi: {disc}).")
            if acc in seen_acc:
                raise ValueError(f"{acc}% aniqlik uchun ikkita qoida kiritildi.")
            seen_acc.add(acc)
            cleaned.append((acc, disc))

        if not cleaned:
            raise ValueError("Kamida bitta chegirma pog'onasi bo'lishi kerak.")

        with self._connect() as conn:
            conn.execute("DELETE FROM discount_tiers")
            conn.executemany(
                "INSERT INTO discount_tiers (min_accuracy, discount_percent) VALUES (?, ?)",
                cleaned,
            )

    def calculate_discount(self, accuracy: int | float) -> float:
        """
        Olingan aniqlik foiziga ko'ra tegishli chegirma foizini hisoblaydi.
        Eng yuqori mos kelgan pog'ona tanlanadi.
        """
        score = int(round(accuracy))
        for tier in self.get_discount_tiers():
            if score >= int(tier["min_accuracy"]):
                disc = float(tier["discount_percent"])
                return int(disc) if disc.is_integer() else disc
        return 0

    # ------------------------------------------------------------------
    # Cheklar CRUD va tekshirish
    # ------------------------------------------------------------------
    def _generate_unique_receipt_code(self, conn: sqlite3.Connection, created_at: datetime) -> str:
        date_part = created_at.strftime("%Y%m%d")
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        for _ in range(50):
            suffix = "".join(secrets.choice(alphabet) for _ in range(6))
            code = f"CHK-{date_part}-{suffix}"
            exists = conn.execute("SELECT 1 FROM receipts WHERE code = ?", (code,)).fetchone()
            if not exists:
                return code
        raise RuntimeError("Noyob chek kodi yaratib bo'lmadi.")

    def _generate_unique_discount_code(self, conn: sqlite3.Connection) -> str:
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        for _ in range(50):
            suffix = "".join(secrets.choice(alphabet) for _ in range(6))
            code = f"CHEG-{suffix}"
            exists = conn.execute(
                "SELECT 1 FROM receipts WHERE discount_code = ?", (code,)
            ).fetchone()
            if not exists:
                return code
        raise RuntimeError("Noyob promo kod yaratib bo'lmadi.")

    def create_receipt(
        self,
        amount: int,
        note: str = "",
        created_at: datetime | str | None = None,
        code: str | None = None,
    ) -> dict[str, Any]:
        """Yangi xarid chekini bazaga qo'shadi."""
        clean_amount = int(amount)
        if clean_amount <= 0:
            raise ValueError("Xarid summasi 0 dan katta bo'lishi kerak.")

        dt = parse_dt(created_at) if created_at is not None else _now()
        dt_str = dt.strftime(ISO_FMT)

        with self._connect() as conn:
            final_code = (
                code.strip().upper()
                if code and code.strip()
                else self._generate_unique_receipt_code(conn, dt)
            )
            conn.execute(
                """
                INSERT INTO receipts (code, amount, note, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (final_code, clean_amount, note.strip(), dt_str),
            )
            row = conn.execute("SELECT * FROM receipts WHERE code = ?", (final_code,)).fetchone()
        return dict(row)

    def get_receipt(self, code: str) -> dict[str, Any] | None:
        """Kod bo'yicha bitta chekni topadi."""
        clean = extract_receipt_code(code)
        if not clean:
            return None
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM receipts WHERE code = ?", (clean,)).fetchone()
        return dict(row) if row else None

    def delete_receipt(self, code: str) -> bool:
        """Chekni bazadan o'chiradi."""
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM receipts WHERE code = ?", (code.strip().upper(),))
            return cur.rowcount > 0

    def redeem_discount(self, code: str, redeemed: bool = True) -> bool:
        """Kassir chegirmani berganligini belgilaydi."""
        redeemed_at = _now().strftime(ISO_FMT) if redeemed else None
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE receipts
                SET discount_redeemed = ?, redeemed_at = ?
                WHERE code = ? AND discount_percent > 0
                """,
                (1 if redeemed else 0, redeemed_at, code.strip().upper()),
            )
            return cur.rowcount > 0

    def _compute_status(
        self,
        receipt: dict[str, Any],
        settings: dict[str, Any],
        now: datetime | None = None,
    ) -> str:
        """Chekning hozirgi dinamik holatini aniqlaydi."""
        if receipt["is_used"]:
            return "used"
        current = now or _now()
        created = parse_dt(receipt["created_at"])
        if created > current + timedelta(days=1):
            return "future_date"
        max_days = int(settings["max_validity_days"])
        if (current - created) > timedelta(days=max_days):
            return "expired"
        min_amount = int(settings["min_purchase_amount"])
        amount = int(receipt["amount"])
        if settings["strict_greater_than"]:
            if not (amount > min_amount):
                return "below_limit"
        else:
            if not (amount >= min_amount):
                return "below_limit"
        return "active"

    def validate_receipt(
        self,
        raw_input: str,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """
        Chekni barcha qoidalar bo'yicha tekshiradi:
        1. Kod formati to'g'rimi
        2. Bazada mavjudmi
        3. Avval ishlatilmaganmi (faqat 1 marta!)
        4. Muddati o'tmaganmi (standart: max 30 kun / 1 oy)
        5. Xarid summasi limitdan ortiqmi (standart: > 100 000 so'm)
        """
        settings = self.get_settings()
        code = extract_receipt_code(raw_input)
        if not code:
            return {
                "ok": False,
                "status": "invalid_format",
                "message": "Chek kodi bo'sh yoki noto'g'ri formatda. QR kodni qayta skanerlang.",
                "receipt": None,
                "settings": settings,
            }

        receipt = self.get_receipt(code)
        if not receipt:
            return {
                "ok": False,
                "status": "not_found",
                "message": f"\"{code}\" raqamli chek bazadan topilmadi! Iltimos, haqiqiy do'kon chekini skanerlang.",
                "receipt": None,
                "settings": settings,
            }

        current = now or _now()
        status = self._compute_status(receipt, settings, current)

        if status == "used":
            used_date = format_dt(receipt.get("used_at"))
            disc = receipt.get("discount_percent")
            disc_txt = f"{disc:g}%" if disc is not None else "—"
            acc_txt = f"{receipt['accuracy']}%" if receipt.get("accuracy") is not None else "—"
            return {
                "ok": False,
                "status": "already_used",
                "message": (
                    f"Bu chek allaqachon ishlatilgan!\n"
                    f"Ishlatilgan sana: {used_date} • Aniqlik: {acc_txt} • Chegirma: {disc_txt}\n"
                    f"Har bir chekdan faqat 1 marta foydalanish mumkin."
                ),
                "receipt": receipt,
                "settings": settings,
            }

        if status == "future_date":
            return {
                "ok": False,
                "status": "future_date",
                "message": (
                    f"Chek sanasi noto'g'ri ko'rsatilgan ({format_dt(receipt['created_at'])}). "
                    f"Administratorga murojaat qiling."
                ),
                "receipt": receipt,
                "settings": settings,
            }

        if status == "expired":
            created = parse_dt(receipt["created_at"])
            days_old = (current - created).days
            max_days = int(settings["max_validity_days"])
            return {
                "ok": False,
                "status": "expired",
                "message": (
                    f"Chek muddati o'tib ketgan — yaroqsiz!\n"
                    f"Xarid sanasi: {format_dt(created)} ({days_old} kun oldin). "
                    f"Maksimal amal qilish muddati: {max_days} kun."
                ),
                "receipt": receipt,
                "settings": settings,
            }

        if status == "below_limit":
            min_amount = int(settings["min_purchase_amount"])
            op_text = "ortiq" if settings["strict_greater_than"] else "kamida"
            return {
                "ok": False,
                "status": "below_limit",
                "message": (
                    f"Bu chek o'yinda qatnasha olmaydi — summa yetarli emas!\n"
                    f"Chek summasi: {format_sum(receipt['amount'])}. "
                    f"Talab qilinadi: {format_sum(min_amount)} dan {op_text}."
                ),
                "receipt": receipt,
                "settings": settings,
            }

        # Barcha tekshiruvlardan o'tdi
        created = parse_dt(receipt["created_at"])
        valid_until = created + timedelta(days=int(settings["max_validity_days"]))
        receipt["valid_until"] = valid_until.strftime(ISO_FMT)
        return {
            "ok": True,
            "status": "valid",
            "message": f"Chek tasdiqlandi! Xarid summasi: {format_sum(receipt['amount'])}.",
            "receipt": receipt,
            "settings": settings,
        }

    def start_game_for_receipt(self, code: str, shape: str) -> bool:
        """
        O'yin boshlanishi bilan chekni ATOMAR tarzda 'ishlatilgan' deb belgilaydi.
        Bu foydalanuvchi o'yinni yopib qayta skanerlab g'irromlik qilishini oldini oladi.
        """
        clean = extract_receipt_code(code)
        now_str = _now().strftime(ISO_FMT)
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE receipts
                SET is_used = 1, used_at = ?, played_shape = ?
                WHERE code = ? AND is_used = 0
                """,
                (now_str, shape, clean),
            )
            return cur.rowcount == 1

    def finish_game_for_receipt(
        self,
        code: str,
        accuracy: int,
        discount_percent: float | int,
    ) -> dict[str, Any]:
        """O'yin natijasini saqlaydi va chegirma yutsa noyob promo kod yaratadi."""
        clean = extract_receipt_code(code)
        clean_acc = max(0, min(100, int(round(accuracy))))
        clean_disc = float(discount_percent)

        with self._connect() as conn:
            promo_code = self._generate_unique_discount_code(conn) if clean_disc > 0 else None
            conn.execute(
                """
                UPDATE receipts
                SET accuracy = ?, discount_percent = ?, discount_code = ?
                WHERE code = ?
                """,
                (clean_acc, clean_disc, promo_code, clean),
            )
            row = conn.execute("SELECT * FROM receipts WHERE code = ?", (clean,)).fetchone()
        if not row:
            raise ValueError(f"Chek topilmadi: {clean}")
        return dict(row)

    def get_receipts(self, status_filter: str = "all", search: str = "") -> list[dict[str, Any]]:
        """Filtr va qidiruv bo'yicha cheklar ro'yxatini qaytaradi."""
        settings = self.get_settings()
        now = _now()
        query = "SELECT * FROM receipts"
        params: list[Any] = []
        term = search.strip()
        if term:
            like = f"%{term}%"
            query += " WHERE (UPPER(code) LIKE UPPER(?) OR note LIKE ? OR UPPER(COALESCE(discount_code, '')) LIKE UPPER(?))"
            params.extend([like, like, like])
        query += " ORDER BY id DESC"

        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()

        results: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            status = self._compute_status(item, settings, now)
            item["computed_status"] = status
            if status_filter != "all" and status != status_filter:
                continue
            results.append(item)
        return results

    def get_statistics(self) -> dict[str, Any]:
        """Admin panel uchun umumiy statistika ma'lumotlarini hisoblaydi."""
        all_receipts = self.get_receipts(status_filter="all")
        counts = {"total": len(all_receipts), "active": 0, "used": 0, "expired": 0, "below_limit": 0}
        played_with_score: list[dict[str, Any]] = []
        shape_stats: dict[str, list[int]] = {s: [] for s in ALL_SHAPES}
        discounts_given = 0
        discounts_redeemed = 0

        for item in all_receipts:
            st = item["computed_status"]
            if st in counts:
                counts[st] += 1
            if item["is_used"] and item["accuracy"] is not None:
                played_with_score.append(item)
                sh = item.get("played_shape")
                if sh in shape_stats:
                    shape_stats[sh].append(int(item["accuracy"]))
                if (item.get("discount_percent") or 0) > 0:
                    discounts_given += 1
                    if item.get("discount_redeemed"):
                        discounts_redeemed += 1

        avg_acc = (
            round(sum(x["accuracy"] for x in played_with_score) / len(played_with_score), 1)
            if played_with_score
            else 0.0
        )
        shape_summary = {}
        for sh, scores in shape_stats.items():
            shape_summary[sh] = {
                "count": len(scores),
                "avg_accuracy": round(sum(scores) / len(scores), 1) if scores else 0.0,
            }

        recent_games = sorted(
            played_with_score,
            key=lambda x: x.get("used_at") or "",
            reverse=True,
        )[:10]

        return {
            **counts,
            "avg_accuracy": avg_acc,
            "discounts_given": discounts_given,
            "discounts_redeemed": discounts_redeemed,
            "shape_summary": shape_summary,
            "recent_games": recent_games,
        }

