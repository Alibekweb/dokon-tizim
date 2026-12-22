"""
Interaktiv doska o'yini — asosiy dastur (main.py).
Qulay va tartibli foydalanuvchi interfeysi bilan:
  1) Asosiy ekran  — QR / rasm / USB skaner + qoidalar va chegirma jadvali
  2) Chizish ekrani — silliq doska, bekor qilish (Undo), tozalash va tekshirish
  3) Natija ekrani  — chizma vs ideal shakl solishtirmasi, tafsilotlar va promo kod

Ishga tushirish:
    python main.py
"""

from __future__ import annotations

import math
import os
import random
import tkinter as tk
from tkinter import filedialog, messagebox

import cv2
import numpy as np
from PIL import Image, ImageTk

from admin_panel import AdminPanelWindow
from config import COLORS, FONT_FAMILY, SHAPE_INFO, format_percent, format_sum
from database import Database, format_dt
from receipt_qr import (
    decode_qr_from_image,
    decode_qr_with_points,
    ensure_demo_qr_images,
)
from shape_scorer import Point, ScoreResult, evaluate_drawing
from ui_theme import (
    AdminPinDialog,
    apply_ttk_theme,
    center_window,
    make_button,
    make_entry,
)


# ======================================================================
# 1. O'RTACHA O'LCHAMLI, QULAY QR SKANER OYNASI (920 × 660)
# ======================================================================
class CameraScannerDialog(tk.Toplevel):
    """
    O'rtacha o'lchamli (920×660), silliq va qulay QR skaner oynasi.
    HD 1280×720 kameradan o'qiydi va OpenCV Aruco + CLAHE yordamida
    qog'oz hamda telefon ekranidagi chek QR kodlarini ishonchli taniydi.
    """

    WIN_W = 920
    WIN_H = 660
    PREVIEW_W = 864
    PREVIEW_H = 486  # 16:9 aniq proporsiya

    def __init__(self, parent: tk.Widget, on_detected) -> None:
        super().__init__(parent)
        self.on_detected = on_detected
        self.cap: cv2.VideoCapture | None = None
        self.running = True
        self.detected_done = False
        self.frame_count = 0
        self.after_id: str | None = None
        self.photo: ImageTk.PhotoImage | None = None

        self.title("QR kod skaneri")
        self.configure(bg=COLORS["bg"])
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        # Yuqori ixcham sarlavha
        header = tk.Frame(self, bg=COLORS["surface"], padx=24, pady=12)
        header.pack(fill="x")

        title_col = tk.Frame(header, bg=COLORS["surface"])
        title_col.pack(side="left")
        tk.Label(
            title_col,
            text="📷  QR kodni skanerlang",
            bg=COLORS["surface"],
            fg=COLORS["text"],
            font=(FONT_FAMILY, 16, "bold"),
        ).pack(anchor="w")
        tk.Label(
            title_col,
            text="Chekdagi QR kodni markaziy ramka ichiga tuting — avtomatik o'qiladi",
            bg=COLORS["surface"],
            fg=COLORS["text_muted"],
            font=(FONT_FAMILY, 9),
        ).pack(anchor="w")

        make_button(
            header,
            "✕  Yopish",
            self._close,
            bg=COLORS["card_alt"],
            hover_bg=COLORS["danger_dark"],
            font_size=10,
            padx=14,
            pady=6,
        ).pack(side="right")

        # Markaziy aniq o'lchamli 16:9 kamera maydoni (sakrab ketmaydi)
        viewport = tk.Frame(self, bg=COLORS["bg"], padx=28, pady=14)
        viewport.pack(fill="both", expand=True)

        self.cam_canvas = tk.Canvas(
            viewport,
            width=self.PREVIEW_W,
            height=self.PREVIEW_H,
            bg=COLORS["canvas_bg"],
            highlightthickness=2,
            highlightbackground=COLORS["border"],
        )
        self.cam_canvas.pack(anchor="center")
        self._draw_center_message("Kamera ochilmoqda...", COLORS["text_muted"])

        # Pastki sodda holat paneli
        footer = tk.Frame(self, bg=COLORS["surface"], padx=24, pady=12)
        footer.pack(fill="x", side="bottom")

        self.status_label = tk.Label(
            footer,
            text="🔍  QR kod qidirilmoqda... (20–40 sm uzoqlikda tuting)",
            bg=COLORS["surface"],
            fg=COLORS["primary"],
            font=(FONT_FAMILY, 11, "bold"),
        )
        self.status_label.pack(side="left")

        btns = tk.Frame(footer, bg=COLORS["surface"])
        btns.pack(side="right")
        make_button(
            btns,
            "🖼  Rasm tanlash",
            self._pick_file,
            bg=COLORS["card_alt"],
            hover_bg=COLORS["primary_dark"],
            font_size=10,
            padx=14,
            pady=7,
        ).pack(side="left", padx=(0, 8))
        make_button(
            btns,
            "Bekor qilish",
            self._close,
            bg=COLORS["card"],
            hover_bg=COLORS["danger_dark"],
            font_size=10,
            padx=14,
            pady=7,
        ).pack(side="left")

        self.protocol("WM_DELETE_WINDOW", self._close)
        self.bind("<Escape>", lambda _e: self._close())
        center_window(self, self.WIN_W, self.WIN_H)

        self.after_id = self.after(100, self._open_camera)

    def _draw_center_message(self, text: str, color: str) -> None:
        self.cam_canvas.delete("all")
        self.cam_canvas.create_text(
            self.PREVIEW_W // 2,
            self.PREVIEW_H // 2,
            text=text,
            fill=color,
            font=(FONT_FAMILY, 13, "bold"),
            justify="center",
        )

    def _pick_file(self) -> None:
        path = filedialog.askopenfilename(
            parent=self,
            title="QR kodli chek rasmini tanlang",
            filetypes=[
                ("Rasm fayllari", "*.png *.jpg *.jpeg *.webp *.bmp"),
                ("Barcha fayllar", "*.*"),
            ],
        )
        if not path:
            return
        try:
            decoded = decode_qr_from_image(path)
        except Exception as exc:
            self.status_label.configure(text=f"Xatolik: {exc}", fg=COLORS["danger"])
            return
        if not decoded:
            self.status_label.configure(
                text="⚠ Rasmda QR kod topilmadi. Aniqroq rasm tanlang.",
                fg=COLORS["warning"],
            )
            return
        self._finish_with_code(decoded)

    def _open_camera(self) -> None:
        if not self.running:
            return
        backend = cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY
        cap = cv2.VideoCapture(0, backend)
        if not cap.isOpened():
            cap = cv2.VideoCapture(0)
        if not cap.isOpened():
            self._draw_center_message(
                "Kamera topilmadi yoki boshqa dastur band qilgan.\n\n"
                "Pastdagi «Rasm tanlash» tugmasidan yoki USB skanerdan foydalaning.",
                COLORS["warning"],
            )
            self.status_label.configure(text="⛔  Kameraga ulanib bo'lmadi", fg=COLORS["danger"])
            return

        # HD sifat — chekdagi mayda QR kodlar ham aniq o'qilishi uchun
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        cap.set(cv2.CAP_PROP_AUTOFOCUS, 1)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        self.cap = cap
        self._update_frame()

    def _draw_guide_corners(self, dx: int, dy: int, dw: int, dh: int, color: str) -> None:
        box = int(min(dw, dh) * 0.68)
        x1 = dx + (dw - box) // 2
        y1 = dy + (dh - box) // 2
        x2 = x1 + box
        y2 = y1 + box
        cl = max(28, box // 7)

        self.cam_canvas.create_rectangle(
            x1, y1, x2, y2, outline="#1E3A5F", width=2, dash=(8, 8)
        )
        for seg in (
            (x1, y1 + cl, x1, y1, x1 + cl, y1),
            (x2 - cl, y1, x2, y1, x2, y1 + cl),
            (x1, y2 - cl, x1, y2, x1 + cl, y2),
            (x2 - cl, y2, x2, y2, x2, y2 - cl),
        ):
            self.cam_canvas.create_line(
                *seg, fill=color, width=5, capstyle="round", joinstyle="round"
            )

    def _update_frame(self) -> None:
        if not self.running or self.detected_done or self.cap is None:
            return
        ok, frame = self.cap.read()
        if not ok or frame is None:
            self.after_id = self.after(55, self._update_frame)
            return

        self.frame_count += 1
        fh, fw = frame.shape[:2]

        # Har 4-kadrda chuqur (multi-scale + CLAHE + burilgan) qidiruv
        deep_pass = (self.frame_count % 4 == 0)
        decoded, quad = decode_qr_with_points(frame, fast_mode=not deep_pass)

        # Canvasga aniq proporsional joylash
        scale = min(self.PREVIEW_W / fw, self.PREVIEW_H / fh)
        dw = max(1, int(fw * scale))
        dh = max(1, int(fh * scale))
        dx = (self.PREVIEW_W - dw) // 2
        dy = (self.PREVIEW_H - dh) // 2

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        resized = cv2.resize(rgb, (dw, dh), interpolation=cv2.INTER_LINEAR)
        self.photo = ImageTk.PhotoImage(Image.fromarray(resized))

        self.cam_canvas.delete("all")
        self.cam_canvas.create_image(dx, dy, anchor="nw", image=self.photo)

        if decoded:
            self.detected_done = True
            self.cam_canvas.configure(highlightbackground=COLORS["success"])
            if quad is not None and len(quad) == 4:
                sx, sy = dw / fw, dh / fh
                pts = []
                for px, py in quad:
                    pts.extend([dx + px * sx, dy + py * sy])
                self.cam_canvas.create_polygon(pts, outline=COLORS["success"], fill="", width=5)
            else:
                self._draw_guide_corners(dx, dy, dw, dh, COLORS["success"])
            self.status_label.configure(text="✅  QR kod topildi! Tekshirilmoqda...", fg=COLORS["success"])
            self.after_id = self.after(350, lambda d=decoded: self._finish_with_code(d))
            return

        self._draw_guide_corners(dx, dy, dw, dh, COLORS["primary"])
        self.after_id = self.after(35, self._update_frame)

    def _finish_with_code(self, decoded: str) -> None:
        self._close()
        self.on_detected(decoded)

    def _close(self) -> None:
        self.running = False
        if self.after_id is not None:
            try:
                self.after_cancel(self.after_id)
            except tk.TclError:
                pass
            self.after_id = None
        if self.cap is not None:
            self.cap.release()
            self.cap = None
        self.destroy()


# ======================================================================
# 2. ASOSIY INTERAKTIV DO'KON O'YINI ILOVASI
# ======================================================================
class InteractiveStoreGame(tk.Tk):
    """Qulay, tartibli va sensor ekran hamda sichqonchaga mos interaktiv o'yin."""

    def __init__(self) -> None:
        super().__init__()
        self.db = Database(seed_demo=True)
        ensure_demo_qr_images(self.db)

        self.title("Interaktiv Do'kon O'yini — Shakl Chizish")
        self.configure(bg=COLORS["bg"])
        self.minsize(980, 640)
        self.is_fullscreen = False

        apply_ttk_theme(self)

        # Joriy o'yin holati
        self.screen_name = "home"
        self.current_receipt: dict | None = None
        self.current_shape: str = "aylana"
        self.strokes: list[list[Point]] = []
        self.active_stroke: list[Point] | None = None
        self.stroke_canvas_ids: list[list[int]] = []
        self.active_canvas_ids: list[int] | None = None
        self.auto_return_job: str | None = None
        self.auto_return_seconds = 0
        self.is_submitting = False

        self.container = tk.Frame(self, bg=COLORS["bg"])
        self.container.pack(fill="both", expand=True)

        self.bind("<F11>", lambda _e: self._toggle_fullscreen())
        self.bind("<Escape>", self._handle_escape)

        # 1366×768 noutbukda ham, katta doskada ham chiroyli sig'adigan boshlang'ich o'lcham
        center_window(self, 1120, 720)
        self.show_home_screen()

    def _clear_container(self) -> None:
        self._cancel_auto_return()
        self._unbind_game_keys()
        for widget in self.container.winfo_children():
            widget.destroy()

    def _cancel_auto_return(self) -> None:
        if self.auto_return_job is not None:
            try:
                self.after_cancel(self.auto_return_job)
            except tk.TclError:
                pass
            self.auto_return_job = None

    def _unbind_game_keys(self) -> None:
        self.unbind("<Return>")
        self.unbind("<Control-z>")

    def _toggle_fullscreen(self) -> None:
        self.is_fullscreen = not self.is_fullscreen
        self.attributes("-fullscreen", self.is_fullscreen)

    def _handle_escape(self, _event) -> None:
        if self.is_fullscreen:
            self.is_fullscreen = False
            self.attributes("-fullscreen", False)

    def _open_admin_panel(self) -> None:
        dialog = AdminPinDialog(self, verify_fn=self.db.check_admin_password)
        if dialog.authenticated:
            AdminPanelWindow(self, self.db, on_settings_changed=self._on_settings_updated)

    def _on_settings_updated(self) -> None:
        if self.screen_name == "home":
            self.show_home_screen()

    def _build_step_strip(self, parent: tk.Widget, active_step: int) -> None:
        """Foydalanuvchiga jarayonni bir qarashda ko'rsatuvchi 3 bosqichli chiziq."""
        strip = tk.Frame(parent, bg=COLORS["bg"], pady=10)
        strip.pack(fill="x", padx=28)

        steps = [
            (1, "Chekni skanerlang"),
            (2, "Shaklni chizing"),
            (3, "Chegirma oling"),
        ]
        inner = tk.Frame(strip, bg=COLORS["bg"])
        inner.pack(anchor="center")

        for idx, (num, label) in enumerate(steps):
            if num < active_step:
                badge_bg, badge_fg, text_fg = COLORS["success_dark"], "#FFFFFF", COLORS["success"]
                icon = "✓"
            elif num == active_step:
                badge_bg, badge_fg, text_fg = COLORS["primary_dark"], "#FFFFFF", COLORS["text"]
                icon = str(num)
            else:
                badge_bg, badge_fg, text_fg = COLORS["card"], COLORS["text_muted"], COLORS["text_muted"]
                icon = str(num)

            item = tk.Frame(inner, bg=COLORS["bg"])
            item.pack(side="left")

            tk.Label(
                item,
                text=icon,
                bg=badge_bg,
                fg=badge_fg,
                font=(FONT_FAMILY, 10, "bold"),
                width=3,
                pady=3,
            ).pack(side="left", padx=(0, 8))
            tk.Label(
                item,
                text=label,
                bg=COLORS["bg"],
                fg=text_fg,
                font=(FONT_FAMILY, 10, "bold" if num == active_step else "normal"),
            ).pack(side="left")

            if idx < len(steps) - 1:
                tk.Label(
                    inner,
                    text="  ────  ",
                    bg=COLORS["bg"],
                    fg=COLORS["border"],
                    font=(FONT_FAMILY, 10),
                ).pack(side="left")

    # ==================================================================
    # 1-EKRAN: QULAY ASOSIY / SKANER EKRANI
    # ==================================================================
    def show_home_screen(self, banner_text: str = "", banner_color: str = COLORS["danger"]) -> None:
        self._clear_container()
        self.screen_name = "home"
        self.current_receipt = None
        settings = self.db.get_settings()
        tiers = self.db.get_discount_tiers()
        op_txt = "dan ortiq" if settings["strict_greater_than"] else "va undan ko'p"

        # Yuqori ixcham sarlavha
        top = tk.Frame(self.container, bg=COLORS["surface"], padx=26, pady=12)
        top.pack(fill="x")

        brand = tk.Frame(top, bg=COLORS["surface"])
        brand.pack(side="left")
        tk.Label(
            brand,
            text=f"🛍  {settings['store_name'].upper()}",
            bg=COLORS["surface"],
            fg=COLORS["text"],
            font=(FONT_FAMILY, 19, "bold"),
        ).pack(anchor="w")
        tk.Label(
            brand,
            text="Interaktiv chegirma o'yini",
            bg=COLORS["surface"],
            fg=COLORS["text_muted"],
            font=(FONT_FAMILY, 10),
        ).pack(anchor="w")

        top_btns = tk.Frame(top, bg=COLORS["surface"])
        top_btns.pack(side="right")
        make_button(
            top_btns,
            "⛶ To'liq ekran",
            self._toggle_fullscreen,
            bg=COLORS["card"],
            hover_bg=COLORS["card_alt"],
            font_size=10,
            padx=12,
            pady=7,
        ).pack(side="left", padx=(0, 8))
        make_button(
            top_btns,
            "⚙ Admin panel",
            self._open_admin_panel,
            bg=COLORS["purple_dark"],
            hover_bg=COLORS["purple"],
            font_size=10,
            padx=14,
            pady=7,
        ).pack(side="left")

        # 3 bosqichli ko'rsatkich
        self._build_step_strip(self.container, active_step=1)

        # Markaziy 2 ustunli qulay ish maydoni
        body = tk.Frame(self.container, bg=COLORS["bg"], padx=28, pady=6)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=2)
        body.rowconfigure(0, weight=1)

        # ---- CHAP: Chekni skanerlash kartasi ----
        left_card = tk.Frame(
            body,
            bg=COLORS["card"],
            padx=28,
            pady=24,
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        left_card.grid(row=0, column=0, sticky="nsew", padx=(0, 12), pady=(0, 20))

        tk.Label(
            left_card,
            text="Chekni skanerlang",
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=(FONT_FAMILY, 22, "bold"),
        ).pack(anchor="w")

        tk.Label(
            left_card,
            text=(
                f"{format_sum(settings['min_purchase_amount'])} {op_txt}  •  "
                f"Amal qilish: {settings['max_validity_days']} kun  •  Faqat 1 marta"
            ),
            bg=COLORS["card"],
            fg=COLORS["primary"],
            font=(FONT_FAMILY, 10, "bold"),
        ).pack(anchor="w", pady=(4, 18))

        # Skaner tugmalari — qulay, me'yoriy o'lchamda
        btn_row = tk.Frame(left_card, bg=COLORS["card"])
        btn_row.pack(fill="x", pady=(0, 18))
        btn_row.columnconfigure(0, weight=1)
        btn_row.columnconfigure(1, weight=1)

        make_button(
            btn_row,
            "📷  Kameradan skanerlash",
            self._scan_from_camera,
            bg=COLORS["primary_dark"],
            hover_bg=COLORS["primary"],
            font_size=12,
            padx=16,
            pady=15,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 6))

        make_button(
            btn_row,
            "🖼  QR rasm tanlash",
            self._scan_from_file,
            bg=COLORS["card_alt"],
            hover_bg=COLORS["border"],
            font_size=12,
            padx=16,
            pady=15,
        ).grid(row=0, column=1, sticky="ew", padx=(6, 0))

        # Chiziqli ajratgich
        div = tk.Frame(left_card, bg=COLORS["card"])
        div.pack(fill="x", pady=(2, 14))
        tk.Frame(div, bg=COLORS["border"], height=1).pack(side="left", fill="x", expand=True)
        tk.Label(
            div,
            text="  yoki chek kodini kiriting / USB skaner  ",
            bg=COLORS["card"],
            fg=COLORS["text_muted"],
            font=(FONT_FAMILY, 9),
        ).pack(side="left")
        tk.Frame(div, bg=COLORS["border"], height=1).pack(side="left", fill="x", expand=True)

        # Kod kiritish qatori
        entry_row = tk.Frame(left_card, bg=COLORS["card"])
        entry_row.pack(fill="x", pady=(0, 12))

        self.code_var = tk.StringVar()
        self.code_entry = make_entry(entry_row, self.code_var, font_size=14, justify="center")
        self.code_entry.pack(side="left", fill="x", expand=True, ipady=9, padx=(0, 10))
        self.code_entry.bind("<Return>", lambda _e: self._handle_receipt_input(self.code_var.get()))
        self.code_entry.focus_set()

        make_button(
            entry_row,
            "Tekshirish  ➜",
            lambda: self._handle_receipt_input(self.code_var.get()),
            bg=COLORS["success_dark"],
            hover_bg=COLORS["success"],
            font_size=12,
            padx=20,
            pady=11,
        ).pack(side="right")

        # Xatolik / holat xabari (bo'sh bo'lganda ko'zga tashlanmaydi)
        self.status_banner = tk.Frame(
            left_card,
            bg=COLORS["surface"],
            padx=16,
            pady=12,
            highlightthickness=2 if banner_text else 1,
            highlightbackground=banner_color if banner_text else COLORS["border"],
        )
        self.status_banner.pack(fill="x", pady=(4, 14))

        self.status_banner_label = tk.Label(
            self.status_banner,
            text=banner_text or "Chek kodi kiritilgach yoki QR skanerlangach, natija shu yerda chiqadi.",
            bg=COLORS["surface"],
            fg=banner_color if banner_text else COLORS["text_muted"],
            font=(FONT_FAMILY, 10, "bold" if banner_text else "normal"),
            justify="left",
            wraplength=520,
        )
        self.status_banner_label.pack(anchor="w")

        # Tezkor test tugmachalari (pastki qator — 1 bosishda sinash)
        demo_row = tk.Frame(left_card, bg=COLORS["card"])
        demo_row.pack(side="bottom", fill="x")
        tk.Label(
            demo_row,
            text="Sinov cheklar:",
            bg=COLORS["card"],
            fg=COLORS["text_muted"],
            font=(FONT_FAMILY, 9),
        ).pack(side="left", padx=(0, 8))

        for label, code, col in (
            ("Yaroqli (150k)", "CHK-DEMO-150K", COLORS["success"]),
            ("Kam (65k)", "CHK-DEMO-065K", COLORS["warning"]),
            ("Muddati o'tgan", "CHK-DEMO-ESKI", COLORS["danger"]),
        ):
            chip = tk.Button(
                demo_row,
                text=label,
                command=lambda c=code: self._fill_and_focus_code(c),
                bg=COLORS["surface"],
                fg=col,
                activebackground=COLORS["card_alt"],
                activeforeground=col,
                relief="flat",
                bd=0,
                cursor="hand2",
                font=(FONT_FAMILY, 9, "bold"),
                padx=10,
                pady=5,
                highlightthickness=1,
                highlightbackground=COLORS["border"],
            )
            chip.pack(side="left", padx=(0, 6))

        # ---- O'NG: Chegirma jadvali + qisqa qoidalar ----
        right_col = tk.Frame(body, bg=COLORS["bg"])
        right_col.grid(row=0, column=1, sticky="nsew", padx=(12, 0), pady=(0, 20))

        tiers_card = tk.Frame(
            right_col,
            bg=COLORS["card"],
            padx=22,
            pady=20,
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        tiers_card.pack(fill="x", pady=(0, 14))

        tk.Label(
            tiers_card,
            text="🏆  Chegirma jadvali",
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=(FONT_FAMILY, 15, "bold"),
        ).pack(anchor="w", pady=(0, 12))

        tier_colors = [COLORS["success"], COLORS["primary"], COLORS["warning"], COLORS["purple"]]
        for i, tier in enumerate(tiers):
            c = tier_colors[i % len(tier_colors)]
            row = tk.Frame(tiers_card, bg=COLORS["surface"], padx=14, pady=10)
            row.pack(fill="x", pady=4)
            tk.Label(
                row,
                text=f"Aniqlik  ≥  {int(tier['min_accuracy'])}%",
                bg=COLORS["surface"],
                fg=COLORS["text"],
                font=(FONT_FAMILY, 12, "bold"),
            ).pack(side="left")
            tk.Label(
                row,
                text=f"{format_percent(tier['discount_percent'])} chegirma",
                bg=COLORS["surface"],
                fg=c,
                font=(FONT_FAMILY, 12, "bold"),
            ).pack(side="right")

        lowest = int(tiers[-1]["min_accuracy"]) if tiers else 80
        tk.Label(
            tiers_card,
            text=f"{lowest}% dan kam — chegirma berilmaydi",
            bg=COLORS["card"],
            fg=COLORS["text_muted"],
            font=(FONT_FAMILY, 9),
        ).pack(anchor="w", pady=(8, 0))

        # Qisqa va tushunarli qoidalar kartasi
        rules_card = tk.Frame(
            right_col,
            bg=COLORS["card"],
            padx=22,
            pady=18,
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        rules_card.pack(fill="both", expand=True)

        tk.Label(
            rules_card,
            text="📌  Qoidalar",
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=(FONT_FAMILY, 14, "bold"),
        ).pack(anchor="w", pady=(0, 10))

        shapes_text = ", ".join(SHAPE_INFO[s]["name"] for s in settings["enabled_shapes"])
        rules = [
            ("💰", f"Xarid summasi: {format_sum(settings['min_purchase_amount'])} {op_txt}"),
            ("📅", f"Chek muddati: ko'pi bilan {settings['max_validity_days']} kun"),
            ("🔒", "Har bir chek faqat 1 marta ishlatiladi"),
            ("✏️", f"Shakllar: {shapes_text}"),
        ]
        for icon, txt in rules:
            r = tk.Frame(rules_card, bg=COLORS["card"])
            r.pack(fill="x", pady=5)
            tk.Label(r, text=icon, bg=COLORS["card"], fg=COLORS["primary"], font=(FONT_FAMILY, 11), width=3).pack(side="left")
            tk.Label(
                r,
                text=txt,
                bg=COLORS["card"],
                fg=COLORS["text"],
                font=(FONT_FAMILY, 10),
                justify="left",
                wraplength=310,
            ).pack(side="left", anchor="w")

    def _fill_and_focus_code(self, code: str) -> None:
        self.code_var.set(code)
        self.code_entry.focus_set()
        self.code_entry.icursor("end")
        self._show_banner(f"Tanlandi: {code}. Tekshirish tugmasini bosing.", COLORS["primary"])

    def _show_banner(self, message: str, color: str) -> None:
        self.status_banner.configure(highlightbackground=color, highlightthickness=2)
        self.status_banner_label.configure(text=message, fg=color, font=(FONT_FAMILY, 10, "bold"))

    def _scan_from_camera(self) -> None:
        dlg = CameraScannerDialog(self, on_detected=self._handle_receipt_input)
        self.wait_window(dlg)
        if self.screen_name == "home" and hasattr(self, "code_entry") and self.code_entry.winfo_exists():
            self.code_entry.focus_set()

    def _scan_from_file(self) -> None:
        path = filedialog.askopenfilename(
            parent=self,
            title="QR kodli chek rasmini tanlang",
            filetypes=[
                ("Rasm fayllari", "*.png *.jpg *.jpeg *.webp *.bmp"),
                ("Barcha fayllar", "*.*"),
            ],
        )
        if not path:
            return
        try:
            decoded = decode_qr_from_image(path)
        except Exception as exc:
            self._show_banner(f"Rasmni o'qishda xatolik: {exc}", COLORS["danger"])
            return

        if not decoded:
            self._show_banner(
                "⚠  Tanlangan rasmda QR kod topilmadi! Aniqroq rasm tanlang.",
                COLORS["warning"],
            )
            return
        self._handle_receipt_input(decoded)

    def _handle_receipt_input(self, raw_text: str) -> None:
        result = self.db.validate_receipt(raw_text)
        if not result["ok"]:
            self.code_var.set("")
            self.code_entry.focus_set()
            self._show_banner(f"⛔  {result['message']}", COLORS["danger"])
            return

        receipt = result["receipt"]
        settings = result["settings"]
        chosen_shape = random.choice(settings["enabled_shapes"])

        # Atomar ravishda chekni band qilamiz — 1 chek = 1 o'yin!
        locked = self.db.start_game_for_receipt(receipt["code"], chosen_shape)
        if not locked:
            self._show_banner(
                "⛔  Bu chek hozirgina ishlatilgan! Har bir chek faqat 1 marta ishlaydi.",
                COLORS["danger"],
            )
            return

        self.current_receipt = receipt
        self.current_shape = chosen_shape
        self.show_game_screen()

    # ==================================================================
    # 2-EKRAN: QULAY CHIZISH DOSKASI
    # ==================================================================
    def show_game_screen(self) -> None:
        self._clear_container()
        self.screen_name = "game"
        self.strokes = []
        self.active_stroke = None
        self.stroke_canvas_ids = []
        self.active_canvas_ids = None
        self.is_submitting = False

        settings = self.db.get_settings()
        info = SHAPE_INFO[self.current_shape]
        receipt = self.current_receipt or {}

        # Yuqori vazifa paneli
        top = tk.Frame(self.container, bg=COLORS["surface"], padx=26, pady=12)
        top.pack(fill="x")

        thumb = tk.Canvas(
            top, width=58, height=58, bg=COLORS["card"],
            highlightthickness=2, highlightbackground=info["color"],
        )
        thumb.pack(side="left", padx=(0, 16))
        self._draw_shape_icon(thumb, self.current_shape, 29, 29, 19, info["color"])

        mid = tk.Frame(top, bg=COLORS["surface"])
        mid.pack(side="left")
        tk.Label(
            mid,
            text=f"VAZIFA:  {info['title']}",
            bg=COLORS["surface"],
            fg=info["color"],
            font=(FONT_FAMILY, 22, "bold"),
        ).pack(anchor="w")
        tk.Label(
            mid,
            text=info["hint"],
            bg=COLORS["surface"],
            fg=COLORS["text_muted"],
            font=(FONT_FAMILY, 10),
        ).pack(anchor="w")

        right_info = tk.Frame(top, bg=COLORS["surface"])
        right_info.pack(side="right")
        tk.Label(
            right_info,
            text=f"Chek: {receipt.get('code', '')}",
            bg=COLORS["surface"],
            fg=COLORS["text"],
            font=(FONT_FAMILY, 10, "bold"),
        ).pack(anchor="e")
        tk.Label(
            right_info,
            text=f"Xarid: {format_sum(receipt.get('amount', 0))}",
            bg=COLORS["surface"],
            fg=COLORS["success"],
            font=(FONT_FAMILY, 11, "bold"),
        ).pack(anchor="e")

        # 3 bosqichli ko'rsatkich
        self._build_step_strip(self.container, active_step=2)

        # Markaziy chizish doskasi
        board_wrap = tk.Frame(self.container, bg=COLORS["bg"], padx=26, pady=4)
        board_wrap.pack(fill="both", expand=True)

        self.canvas = tk.Canvas(
            board_wrap,
            bg=COLORS["canvas_bg"],
            highlightthickness=2,
            highlightbackground=COLORS["border"],
            cursor="pencil",
        )
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _e: self._redraw_board_background(settings["show_hint_outline"]))
        self.canvas.bind("<ButtonPress-1>", self._on_draw_start)
        self.canvas.bind("<B1-Motion>", self._on_draw_move)
        self.canvas.bind("<ButtonRelease-1>", self._on_draw_end)

        # Pastki boshqaruv tugmalari
        bottom = tk.Frame(self.container, bg=COLORS["surface"], padx=26, pady=12)
        bottom.pack(fill="x", pady=(10, 0))

        self.game_msg_var = tk.StringVar(
            value="Shaklni qo'l yoki sichqoncha bilan chizing va «Tekshirish» tugmasini bosing."
        )
        tk.Label(
            bottom,
            textvariable=self.game_msg_var,
            bg=COLORS["surface"],
            fg=COLORS["text_muted"],
            font=(FONT_FAMILY, 10),
        ).pack(side="left")

        btns = tk.Frame(bottom, bg=COLORS["surface"])
        btns.pack(side="right")

        make_button(
            btns,
            "↩  Orqaga",
            self._undo_last_stroke,
            bg=COLORS["card"],
            hover_bg=COLORS["card_alt"],
            font_size=11,
            padx=16,
            pady=10,
        ).pack(side="left", padx=(0, 8))

        make_button(
            btns,
            "🗑  Tozalash",
            self._clear_canvas,
            bg=COLORS["card_alt"],
            hover_bg=COLORS["warning_dark"],
            font_size=11,
            padx=18,
            pady=10,
        ).pack(side="left", padx=(0, 10))

        self.submit_btn = make_button(
            btns,
            "✅  Tekshirish",
            self._submit_drawing,
            bg=COLORS["success_dark"],
            hover_bg=COLORS["success"],
            font_size=12,
            padx=26,
            pady=10,
        )
        self.submit_btn.pack(side="left")

        self.bind("<Return>", lambda _e: self._submit_drawing() if self.screen_name == "game" else None)
        self.bind("<Control-z>", lambda _e: self._undo_last_stroke() if self.screen_name == "game" else None)

    def _draw_shape_icon(self, canvas: tk.Canvas, shape: str, cx: float, cy: float, r: float, color: str) -> None:
        if shape == "aylana":
            canvas.create_oval(cx - r, cy - r, cx + r, cy + r, outline=color, width=3)
        elif shape == "kvadrat":
            s = r * 0.88
            canvas.create_rectangle(cx - s, cy - s, cx + s, cy + s, outline=color, width=3)
        else:
            pts = []
            for k in range(3):
                ang = -math.pi / 2 + k * 2 * math.pi / 3
                pts.extend([cx + r * 1.1 * math.cos(ang), cy + r * 1.1 * math.sin(ang) + 3])
            canvas.create_polygon(pts, outline=color, fill="", width=3)

    def _redraw_board_background(self, show_hint: bool) -> None:
        self.canvas.delete("bg_item")
        w = self.canvas.winfo_width()
        h = self.canvas.winfo_height()
        if w < 100 or h < 100:
            return

        step = 48
        for x in range(step, w, step):
            self.canvas.create_line(x, 0, x, h, fill=COLORS["canvas_grid"], width=1, tags="bg_item")
        for y in range(step, h, step):
            self.canvas.create_line(0, y, w, y, fill=COLORS["canvas_grid"], width=1, tags="bg_item")

        if show_hint:
            cx, cy = w / 2, h / 2
            r = min(w, h) * 0.33
            if self.current_shape == "aylana":
                self.canvas.create_oval(
                    cx - r, cy - r, cx + r, cy + r,
                    outline=COLORS["hint"], width=4, dash=(12, 10), tags="bg_item",
                )
            elif self.current_shape == "kvadrat":
                s = r * 0.90
                self.canvas.create_rectangle(
                    cx - s, cy - s, cx + s, cy + s,
                    outline=COLORS["hint"], width=4, dash=(12, 10), tags="bg_item",
                )
            else:
                pts = []
                for k in range(3):
                    ang = -math.pi / 2 + k * 2 * math.pi / 3
                    pts.extend([cx + r * 1.12 * math.cos(ang), cy + r * 1.12 * math.sin(ang) + r * 0.14])
                self.canvas.create_polygon(
                    pts, outline=COLORS["hint"], fill="", width=4, dash=(12, 10), tags="bg_item",
                )

        self.canvas.tag_lower("bg_item")

    def _on_draw_start(self, event: tk.Event) -> None:
        if self.is_submitting:
            return
        pt = (float(event.x), float(event.y))
        self.active_stroke = [pt]
        self.strokes.append(self.active_stroke)
        cid = self.canvas.create_oval(
            pt[0] - 4, pt[1] - 4, pt[0] + 4, pt[1] + 4,
            fill=COLORS["stroke"], outline="", tags="user_stroke",
        )
        self.active_canvas_ids = [cid]
        self.stroke_canvas_ids.append(self.active_canvas_ids)

    def _on_draw_move(self, event: tk.Event) -> None:
        if self.is_submitting or self.active_stroke is None or self.active_canvas_ids is None:
            return
        prev = self.active_stroke[-1]
        cur = (float(event.x), float(event.y))
        if (cur[0] - prev[0]) ** 2 + (cur[1] - prev[1]) ** 2 < 2.0:
            return
        self.active_stroke.append(cur)
        cid = self.canvas.create_line(
            prev[0], prev[1], cur[0], cur[1],
            fill=COLORS["stroke"], width=8, capstyle="round", joinstyle="round",
            tags="user_stroke",
        )
        self.active_canvas_ids.append(cid)

    def _on_draw_end(self, _event: tk.Event) -> None:
        self.active_stroke = None
        self.active_canvas_ids = None

    def _undo_last_stroke(self) -> None:
        if self.is_submitting or not self.strokes:
            return
        self.strokes.pop()
        if self.stroke_canvas_ids:
            ids = self.stroke_canvas_ids.pop()
            for cid in ids:
                self.canvas.delete(cid)
        self.game_msg_var.set("Oxirgi chiziq bekor qilindi.")

    def _clear_canvas(self) -> None:
        if self.is_submitting:
            return
        self.strokes = []
        self.active_stroke = None
        self.stroke_canvas_ids = []
        self.active_canvas_ids = None
        self.canvas.delete("user_stroke")
        self.game_msg_var.set("Doska tozalandi. Shaklni qaytadan chizing.")

    def _submit_drawing(self) -> None:
        if self.is_submitting or not self.current_receipt:
            return
        score = evaluate_drawing(self.current_shape, self.strokes)
        if score.too_small:
            self.game_msg_var.set(f"⚠  {score.feedback}")
            messagebox.showwarning("Chizma juda kichik", score.feedback, parent=self)
            return

        self.is_submitting = True
        self.submit_btn.configure(state="disabled")

        discount = self.db.calculate_discount(score.accuracy)
        updated_receipt = self.db.finish_game_for_receipt(
            self.current_receipt["code"],
            accuracy=score.accuracy,
            discount_percent=discount,
        )
        self.show_result_screen(score, updated_receipt)

    # ==================================================================
    # 3-EKRAN: NATIJA VA CHEGIRMA
    # ==================================================================
    def show_result_screen(self, score: ScoreResult, receipt: dict) -> None:
        self._clear_container()
        self.screen_name = "result"

        discount = float(receipt.get("discount_percent") or 0)
        won = discount > 0
        accent = COLORS["success"] if won else COLORS["warning"]
        shape_name = SHAPE_INFO[score.shape]["name"]

        # Yuqori panel
        top = tk.Frame(self.container, bg=COLORS["surface"], padx=26, pady=12)
        top.pack(fill="x")
        tk.Label(
            top,
            text=f"NATIJA  •  {shape_name.upper()}",
            bg=COLORS["surface"],
            fg=COLORS["text"],
            font=(FONT_FAMILY, 19, "bold"),
        ).pack(side="left")
        tk.Label(
            top,
            text=f"Chek: {receipt['code']}  •  {format_dt(receipt.get('used_at'))}",
            bg=COLORS["surface"],
            fg=COLORS["text_muted"],
            font=(FONT_FAMILY, 10),
        ).pack(side="right")

        # 3 bosqichli ko'rsatkich
        self._build_step_strip(self.container, active_step=3)

        body = tk.Frame(self.container, bg=COLORS["bg"], padx=28, pady=6)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=5)
        body.columnconfigure(1, weight=4)
        body.rowconfigure(0, weight=1)

        # ---- CHAP: Chizma solishtirmasi + tafsilotlar ----
        comp_card = tk.Frame(
            body,
            bg=COLORS["card"],
            padx=20,
            pady=16,
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        comp_card.grid(row=0, column=0, sticky="nsew", padx=(0, 12), pady=(0, 20))

        tk.Label(
            comp_card,
            text="Sizning chizmangiz va ideal shakl",
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=(FONT_FAMILY, 13, "bold"),
        ).pack(anchor="w", pady=(0, 8))

        comp_canvas = tk.Canvas(
            comp_card,
            bg=COLORS["canvas_bg"],
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        comp_canvas.pack(fill="both", expand=True)
        comp_canvas.bind("<Configure>", lambda _e: self._draw_comparison(comp_canvas, score))

        legend = tk.Frame(comp_card, bg=COLORS["card"])
        legend.pack(fill="x", pady=(10, 6))
        tk.Label(legend, text="━━  Sizning chizmangiz", bg=COLORS["card"], fg=COLORS["stroke"], font=(FONT_FAMILY, 9, "bold")).pack(side="left", padx=(0, 16))
        tk.Label(legend, text="╌╌  Ideal shakl", bg=COLORS["card"], fg=COLORS["ideal"], font=(FONT_FAMILY, 9, "bold")).pack(side="left")

        # Qisqa baholash ko'rsatkichlari
        if score.breakdown:
            bd_row = tk.Frame(comp_card, bg=COLORS["surface"], padx=10, pady=8)
            bd_row.pack(fill="x", pady=(4, 0))
            for key, val in score.breakdown.items():
                col = tk.Frame(bd_row, bg=COLORS["surface"])
                col.pack(side="left", expand=True, fill="x")
                tk.Label(col, text=f"{int(round(val))}%", bg=COLORS["surface"], fg=COLORS["primary"], font=(FONT_FAMILY, 11, "bold")).pack()
                tk.Label(col, text=key.capitalize(), bg=COLORS["surface"], fg=COLORS["text_muted"], font=(FONT_FAMILY, 8)).pack()

        # ---- O'NG: Ball va chegirma kartasi ----
        res_card = tk.Frame(
            body,
            bg=COLORS["card"],
            padx=26,
            pady=20,
            highlightthickness=2,
            highlightbackground=accent,
        )
        res_card.grid(row=0, column=1, sticky="nsew", padx=(12, 0), pady=(0, 20))

        tk.Label(
            res_card,
            text="ANIQLIK DARAJASI",
            bg=COLORS["card"],
            fg=COLORS["text_muted"],
            font=(FONT_FAMILY, 10, "bold"),
        ).pack(pady=(2, 0))

        score_color = (
            COLORS["success"] if score.accuracy >= 90
            else COLORS["primary"] if score.accuracy >= 80
            else COLORS["warning"] if score.accuracy >= 60
            else COLORS["danger"]
        )
        tk.Label(
            res_card,
            text=f"{score.accuracy}%",
            bg=COLORS["card"],
            fg=score_color,
            font=(FONT_FAMILY, 58, "bold"),
        ).pack()

        # Progress bar
        bar = tk.Canvas(res_card, height=16, bg=COLORS["surface"], highlightthickness=0)
        bar.pack(fill="x", pady=(4, 12))

        def _paint_bar(_e=None):
            bar.delete("all")
            bw = max(bar.winfo_width(), 1)
            bar.create_rectangle(0, 0, bw * (score.accuracy / 100.0), 16, fill=score_color, outline="")

        bar.bind("<Configure>", _paint_bar)
        self.after_idle(_paint_bar)

        tk.Label(
            res_card,
            text=score.feedback,
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=(FONT_FAMILY, 11),
            wraplength=360,
            justify="center",
        ).pack(pady=(0, 14))

        prize_box = tk.Frame(
            res_card,
            bg=COLORS["surface"],
            padx=18,
            pady=16,
            highlightthickness=2,
            highlightbackground=accent,
        )
        prize_box.pack(fill="x", pady=(0, 14))

        if won:
            tk.Label(
                prize_box,
                text="🎉  TABRIKLAYMIZ!",
                bg=COLORS["surface"],
                fg=COLORS["success"],
                font=(FONT_FAMILY, 14, "bold"),
            ).pack()
            tk.Label(
                prize_box,
                text=f"{format_percent(discount)} CHEGIRMA",
                bg=COLORS["surface"],
                fg=COLORS["text"],
                font=(FONT_FAMILY, 22, "bold"),
            ).pack(pady=(4, 8))
            tk.Label(
                prize_box,
                text=f"Promo kod:  {receipt['discount_code']}",
                bg=COLORS["card_alt"],
                fg=COLORS["warning"],
                font=(FONT_FAMILY, 15, "bold"),
                padx=16,
                pady=7,
            ).pack(pady=(0, 8))
            tk.Label(
                prize_box,
                text="Kodni kassirga ko'rsating.\nBu chek ishlatilgan deb belgilandi.",
                bg=COLORS["surface"],
                fg=COLORS["text_muted"],
                font=(FONT_FAMILY, 9),
                justify="center",
            ).pack()
        else:
            tiers = self.db.get_discount_tiers()
            min_needed = int(tiers[-1]["min_accuracy"]) if tiers else 80
            tk.Label(
                prize_box,
                text="Chegirma berilmadi",
                bg=COLORS["surface"],
                fg=COLORS["warning"],
                font=(FONT_FAMILY, 16, "bold"),
            ).pack(pady=(0, 6))
            tk.Label(
                prize_box,
                text=(
                    f"Chegirma uchun kamida {min_needed}% aniqlik kerak edi.\n"
                    f"Bu chek ishlatilgan deb belgilandi."
                ),
                bg=COLORS["surface"],
                fg=COLORS["text_muted"],
                font=(FONT_FAMILY, 10),
                justify="center",
            ).pack()

        make_button(
            res_card,
            "🏠  Asosiy ekranga qaytish",
            self.show_home_screen,
            bg=COLORS["primary_dark"],
            hover_bg=COLORS["primary"],
            font_size=12,
            padx=20,
            pady=12,
        ).pack(fill="x", pady=(2, 6))

        self.auto_return_seconds = 30
        self.countdown_label = tk.Label(
            res_card,
            text="",
            bg=COLORS["card"],
            fg=COLORS["text_muted"],
            font=(FONT_FAMILY, 9),
        )
        self.countdown_label.pack()
        self._tick_auto_return()

    def _draw_comparison(self, canvas: tk.Canvas, score: ScoreResult) -> None:
        canvas.delete("all")
        w = canvas.winfo_width()
        h = canvas.winfo_height()
        if w < 60 or h < 60:
            return

        all_pts = list(score.user_points) + list(score.ideal_points)
        if not all_pts:
            return

        xs = [p[0] for p in all_pts]
        ys = [p[1] for p in all_pts]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        span_x = max(max_x - min_x, 1.0)
        span_y = max(max_y - min_y, 1.0)
        pad = 32
        scale = min((w - 2 * pad) / span_x, (h - 2 * pad) / span_y)
        cx_src = (min_x + max_x) / 2.0
        cy_src = (min_y + max_y) / 2.0
        cx_dst = w / 2.0
        cy_dst = h / 2.0

        def map_pt(pt: Point) -> tuple[float, float]:
            return (cx_dst + (pt[0] - cx_src) * scale, cy_dst + (pt[1] - cy_src) * scale)

        if len(score.ideal_points) >= 2:
            flat_ideal = []
            for p in score.ideal_points:
                mx, my = map_pt(p)
                flat_ideal.extend([mx, my])
            canvas.create_line(
                flat_ideal,
                fill=COLORS["ideal"],
                width=4,
                dash=(10, 8),
                smooth=False,
            )

        for seg in self.strokes:
            if len(seg) < 2:
                continue
            flat_seg = []
            for p in seg:
                mx, my = map_pt(p)
                flat_seg.extend([mx, my])
            canvas.create_line(
                flat_seg,
                fill=COLORS["stroke"],
                width=6,
                capstyle="round",
                joinstyle="round",
            )

    def _tick_auto_return(self) -> None:
        if self.screen_name != "result":
            return
        if self.auto_return_seconds <= 0:
            self.show_home_screen()
            return
        self.countdown_label.configure(
            text=f"{self.auto_return_seconds} soniyadan so'ng bosh sahifaga qaytadi"
        )
        self.auto_return_seconds -= 1
        self.auto_return_job = self.after(1000, self._tick_auto_return)


def main() -> None:
    app = InteractiveStoreGame()
    app.mainloop()


if __name__ == "__main__":
    main()
