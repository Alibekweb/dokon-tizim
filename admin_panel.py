"""
Do'kon egasi uchun qulay va zamonaviy Admin boshqaruv paneli.
Chap menyu (sidebar) yordamida 4 ta bo'lim orasida tez o'tish:
  1) Sozlamalar      — limit, muddat, chegirma pog'onalari, shakllar va parol
  2) Chek yaratish   — tez summalar, sana tugmalari va doimiy o'lchamli QR ko'rinish
  3) Cheklar         — jonli filtr tugmalari, qidiruv va tezkor amallar
  4) Statistika      — KPI kartalar, shakllar grafik chiziqlari va oxirgi o'yinlar
"""

from __future__ import annotations

import os
import shutil
import tkinter as tk
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Callable

from PIL import Image, ImageTk

from config import (
    ALL_SHAPES,
    COLORS,
    FONT_FAMILY,
    RECEIPTS_DIR,
    SHAPE_INFO,
    format_percent,
    format_sum,
)
from database import Database, format_dt, parse_dt
from receipt_qr import generate_receipt_image
from ui_theme import (
    center_window,
    make_button,
    make_entry,
    show_qr_preview_dialog,
)

STATUS_LABELS = {
    "active": "Faol",
    "used": "Ishlatilgan",
    "expired": "Muddati o'tgan",
    "below_limit": "Limitdan kam",
    "future_date": "Noto'g'ri sana",
}


class AdminPanelWindow(tk.Toplevel):
    """Do'kon egasining zamonaviy, qulay boshqaruv paneli."""

    def __init__(
        self,
        parent: tk.Widget,
        db: Database,
        on_settings_changed: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.on_settings_changed = on_settings_changed

        self.active_page = "settings"
        self.nav_buttons: dict[str, tk.Button] = {}
        self.pages: dict[str, tk.Frame] = {}

        self.last_generated_path: Path | None = None
        self.preview_photo: ImageTk.PhotoImage | None = None
        self.tier_rows: list[dict] = []
        self.current_filter = "all"
        self.filter_buttons: dict[str, tk.Button] = {}
        self.save_msg_after: str | None = None

        self.title("Admin panel — Do'kon boshqaruvi")
        self.configure(bg=COLORS["bg"])
        self.minsize(960, 620)
        self.transient(parent)
        self.grab_set()

        # Asosiy 2 qism: chap menyu (sidebar) + o'ng ish maydoni
        shell = tk.Frame(self, bg=COLORS["bg"])
        shell.pack(fill="both", expand=True)

        self._build_sidebar(shell)

        self.content_area = tk.Frame(shell, bg=COLORS["bg"])
        self.content_area.pack(side="left", fill="both", expand=True)

        # Sahifalarni yaratish
        self.pages["settings"] = tk.Frame(self.content_area, bg=COLORS["bg"])
        self.pages["create"] = tk.Frame(self.content_area, bg=COLORS["bg"])
        self.pages["receipts"] = tk.Frame(self.content_area, bg=COLORS["bg"])
        self.pages["stats"] = tk.Frame(self.content_area, bg=COLORS["bg"])

        self._build_settings_page(self.pages["settings"])
        self._build_create_page(self.pages["create"])
        self._build_receipts_page(self.pages["receipts"])
        self._build_stats_page(self.pages["stats"])

        self.show_page("settings")
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.bind("<Escape>", lambda _e: self._close())

        center_window(self, 1080, 700)

    # ==================================================================
    # CHAP MENYU (SIDEBAR)
    # ==================================================================
    def _build_sidebar(self, parent: tk.Widget) -> None:
        side = tk.Frame(
            parent,
            bg=COLORS["surface"],
            width=225,
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        side.pack(side="left", fill="y")
        side.pack_propagate(False)

        brand = tk.Frame(side, bg=COLORS["surface"], padx=18, pady=20)
        brand.pack(fill="x")
        tk.Label(
            brand,
            text="⚙  ADMIN PANEL",
            bg=COLORS["surface"],
            fg=COLORS["text"],
            font=(FONT_FAMILY, 13, "bold"),
        ).pack(anchor="w")
        self.sidebar_store_lbl = tk.Label(
            brand,
            text=self.db.get_settings()["store_name"],
            bg=COLORS["surface"],
            fg=COLORS["primary"],
            font=(FONT_FAMILY, 9, "bold"),
        )
        self.sidebar_store_lbl.pack(anchor="w", pady=(2, 0))

        tk.Frame(side, bg=COLORS["border"], height=1).pack(fill="x", padx=14, pady=(0, 14))

        nav_items = [
            ("settings", "⚙   Sozlamalar"),
            ("create", "🧾   Chek yaratish"),
            ("receipts", "📋   Cheklar va Tarix"),
            ("stats", "📊   Statistika"),
        ]
        for key, label in nav_items:
            btn = tk.Button(
                side,
                text=label,
                command=lambda k=key: self.show_page(k),
                bg=COLORS["surface"],
                fg=COLORS["text_muted"],
                activebackground=COLORS["card_alt"],
                activeforeground=COLORS["text"],
                relief="flat",
                bd=0,
                anchor="w",
                cursor="hand2",
                font=(FONT_FAMILY, 11, "bold"),
                padx=20,
                pady=13,
                highlightthickness=0,
            )
            btn.pack(fill="x", padx=10, pady=3)
            self.nav_buttons[key] = btn

        # Pastki joriy qoida qisqacha + yopish tugmasi
        bottom = tk.Frame(side, bg=COLORS["surface"], padx=14, pady=16)
        bottom.pack(side="bottom", fill="x")

        summary_card = tk.Frame(bottom, bg=COLORS["card"], padx=12, pady=10)
        summary_card.pack(fill="x", pady=(0, 12))
        tk.Label(
            summary_card,
            text="Joriy limit:",
            bg=COLORS["card"],
            fg=COLORS["text_muted"],
            font=(FONT_FAMILY, 8),
        ).pack(anchor="w")
        self.sidebar_summary_lbl = tk.Label(
            summary_card,
            text="",
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=(FONT_FAMILY, 9, "bold"),
            justify="left",
        )
        self.sidebar_summary_lbl.pack(anchor="w", pady=(2, 0))
        self._update_sidebar_summary()

        make_button(
            bottom,
            "←  O'yinga qaytish",
            self._close,
            bg=COLORS["card_alt"],
            hover_bg=COLORS["danger_dark"],
            font_size=10,
            padx=12,
            pady=9,
        ).pack(fill="x")

    def _update_sidebar_summary(self) -> None:
        s = self.db.get_settings()
        op = ">" if s["strict_greater_than"] else "≥"
        self.sidebar_store_lbl.configure(text=s["store_name"])
        self.sidebar_summary_lbl.configure(
            text=f"{op} {format_sum(s['min_purchase_amount'])}\nMuddat: {s['max_validity_days']} kun"
        )

    def show_page(self, page_key: str) -> None:
        self.active_page = page_key
        for k, frame in self.pages.items():
            if k == page_key:
                frame.pack(fill="both", expand=True)
            else:
                frame.pack_forget()

        for k, btn in self.nav_buttons.items():
            if k == page_key:
                btn.configure(bg=COLORS["primary_dark"], fg=COLORS["text"])
            else:
                btn.configure(bg=COLORS["surface"], fg=COLORS["text_muted"])

        if page_key == "receipts":
            self._refresh_receipts_table()
        elif page_key == "stats":
            self._refresh_stats_page()

    def _page_header(self, parent: tk.Widget, title: str, subtitle: str) -> tk.Frame:
        hdr = tk.Frame(parent, bg=COLORS["bg"])
        hdr.pack(fill="x", padx=24, pady=(18, 10))
        left = tk.Frame(hdr, bg=COLORS["bg"])
        left.pack(side="left")
        tk.Label(
            left, text=title, bg=COLORS["bg"], fg=COLORS["text"],
            font=(FONT_FAMILY, 19, "bold"),
        ).pack(anchor="w")
        tk.Label(
            left, text=subtitle, bg=COLORS["bg"], fg=COLORS["text_muted"],
            font=(FONT_FAMILY, 10),
        ).pack(anchor="w", pady=(2, 0))
        return hdr

    def _close(self) -> None:
        if self.save_msg_after is not None:
            try:
                self.after_cancel(self.save_msg_after)
            except tk.TclError:
                pass
        if self.on_settings_changed:
            self.on_settings_changed()
        self.destroy()

    # ==================================================================
    # 1-SAHIFA: SOZLAMALAR
    # ==================================================================
    def _build_settings_page(self, page: tk.Frame) -> None:
        settings = self.db.get_settings()

        self._page_header(
            page,
            "Sozlamalar",
            "Xarid limiti, chek amal qilish muddati, chegirma pog'onalari va admin paroli",
        )

        # Pastki doimiy saqlash paneli (hech qachon ekrandan chiqib ketmaydi!)
        footer = tk.Frame(
            page,
            bg=COLORS["surface"],
            padx=24,
            pady=12,
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        footer.pack(side="bottom", fill="x")

        self.save_feedback_lbl = tk.Label(
            footer,
            text="O'zgarishlardan so'ng «Saqlash» tugmasini bosing.",
            bg=COLORS["surface"],
            fg=COLORS["text_muted"],
            font=(FONT_FAMILY, 10),
        )
        self.save_feedback_lbl.pack(side="left")

        make_button(
            footer,
            "💾  Sozlamalarni saqlash",
            self._save_settings,
            bg=COLORS["success_dark"],
            hover_bg=COLORS["success"],
            font_size=11,
            padx=24,
            pady=10,
        ).pack(side="right")

        # Markaziy 2 ustunli qulay forma
        grid = tk.Frame(page, bg=COLORS["bg"], padx=24, pady=6)
        grid.pack(fill="both", expand=True)
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)

        # ---- CHAP USTUN: Do'kon va chek qoidalari ----
        card_rules = tk.Frame(
            grid,
            bg=COLORS["card"],
            padx=20,
            pady=18,
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        card_rules.grid(row=0, column=0, sticky="nsew", padx=(0, 10), pady=(0, 14))

        tk.Label(
            card_rules, text="Asosiy qoidalar", bg=COLORS["card"],
            fg=COLORS["primary"], font=(FONT_FAMILY, 13, "bold"),
        ).pack(anchor="w", pady=(0, 12))

        self.store_name_var = tk.StringVar(value=settings["store_name"])
        self.min_amount_var = tk.StringVar(value=str(settings["min_purchase_amount"]))
        self.validity_days_var = tk.StringVar(value=str(settings["max_validity_days"]))
        self.strict_var = tk.BooleanVar(value=settings["strict_greater_than"])
        self.show_hint_var = tk.BooleanVar(value=settings["show_hint_outline"])

        self._form_field(card_rules, "Do'kon nomi", self.store_name_var)

        # Minimal summa + jonli format ko'rinishi
        amt_hdr = tk.Frame(card_rules, bg=COLORS["card"])
        amt_hdr.pack(fill="x", pady=(6, 3))
        tk.Label(amt_hdr, text="Minimal xarid summasi (so'm)", bg=COLORS["card"], fg=COLORS["text"], font=(FONT_FAMILY, 10, "bold")).pack(side="left")
        self.min_amt_preview = tk.Label(amt_hdr, text="", bg=COLORS["card"], fg=COLORS["success"], font=(FONT_FAMILY, 9, "bold"))
        self.min_amt_preview.pack(side="right")
        make_entry(card_rules, self.min_amount_var, font_size=11).pack(fill="x", ipady=6)
        self.min_amount_var.trace_add("write", lambda *_: self._update_min_amt_preview())
        self._update_min_amt_preview()

        self._form_field(card_rules, "Chek amal qilish muddati (kun)", self.validity_days_var)

        # Chek sharti (2 ta aniq radio variant)
        tk.Label(
            card_rules, text="Summa sharti", bg=COLORS["card"],
            fg=COLORS["text_muted"], font=(FONT_FAMILY, 9, "bold"),
        ).pack(anchor="w", pady=(10, 4))
        cond_row = tk.Frame(card_rules, bg=COLORS["card"])
        cond_row.pack(anchor="w")
        for label, val in (("Limitdan ortiq (>)", True), ("Limit va undan ko'p (≥)", False)):
            tk.Radiobutton(
                cond_row,
                text=label,
                variable=self.strict_var,
                value=val,
                bg=COLORS["card"],
                fg=COLORS["text"],
                selectcolor=COLORS["surface"],
                activebackground=COLORS["card"],
                activeforeground=COLORS["text"],
                font=(FONT_FAMILY, 10),
            ).pack(side="left", padx=(0, 14))

        tk.Checkbutton(
            card_rules,
            text="Doskada yengil yo'naltiruvchi kontur ko'rsatilsin",
            variable=self.show_hint_var,
            bg=COLORS["card"],
            fg=COLORS["text"],
            selectcolor=COLORS["surface"],
            activebackground=COLORS["card"],
            activeforeground=COLORS["text"],
            font=(FONT_FAMILY, 10),
        ).pack(anchor="w", pady=(10, 10))

        tk.Label(
            card_rules, text="O'yinda tushadigan shakllar", bg=COLORS["card"],
            fg=COLORS["text_muted"], font=(FONT_FAMILY, 9, "bold"),
        ).pack(anchor="w", pady=(4, 6))

        shape_row = tk.Frame(card_rules, bg=COLORS["card"])
        shape_row.pack(anchor="w")
        self.shape_vars: dict[str, tk.BooleanVar] = {}
        for sh in ALL_SHAPES:
            var = tk.BooleanVar(value=(sh in settings["enabled_shapes"]))
            self.shape_vars[sh] = var
            tk.Checkbutton(
                shape_row,
                text=SHAPE_INFO[sh]["name"],
                variable=var,
                bg=COLORS["card"],
                fg=SHAPE_INFO[sh]["color"],
                selectcolor=COLORS["surface"],
                activebackground=COLORS["card"],
                activeforeground=SHAPE_INFO[sh]["color"],
                font=(FONT_FAMILY, 10, "bold"),
            ).pack(side="left", padx=(0, 12))

        # ---- O'NG USTUN: Chegirma pog'onalari + Parol ----
        right_col = tk.Frame(grid, bg=COLORS["bg"])
        right_col.grid(row=0, column=1, sticky="nsew", padx=(10, 0), pady=(0, 14))

        card_tiers = tk.Frame(
            right_col,
            bg=COLORS["card"],
            padx=20,
            pady=18,
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        card_tiers.pack(fill="both", expand=True, pady=(0, 12))

        tier_top = tk.Frame(card_tiers, bg=COLORS["card"])
        tier_top.pack(fill="x", pady=(0, 6))
        tk.Label(
            tier_top, text="Chegirma pog'onalari", bg=COLORS["card"],
            fg=COLORS["success"], font=(FONT_FAMILY, 13, "bold"),
        ).pack(side="left")
        make_button(
            tier_top,
            "＋ Qo'shish",
            lambda: self._add_tier_row("", ""),
            bg=COLORS["card_alt"],
            hover_bg=COLORS["primary_dark"],
            font_size=9,
            padx=12,
            pady=5,
        ).pack(side="right")

        tk.Label(
            card_tiers,
            text="Masalan: 100% → 7%, 90% → 5%, 80% → 3%. Kam bo'lsa chegirma yo'q.",
            bg=COLORS["card"], fg=COLORS["text_muted"], font=(FONT_FAMILY, 9),
        ).pack(anchor="w", pady=(0, 10))

        hdr = tk.Frame(card_tiers, bg=COLORS["surface"], padx=10, pady=6)
        hdr.pack(fill="x", pady=(0, 6))
        tk.Label(hdr, text="Aniqlik (%)", bg=COLORS["surface"], fg=COLORS["text_muted"], font=(FONT_FAMILY, 9, "bold"), width=12, anchor="center").pack(side="left")
        tk.Label(hdr, text="", bg=COLORS["surface"], width=4).pack(side="left")
        tk.Label(hdr, text="Chegirma (%)", bg=COLORS["surface"], fg=COLORS["text_muted"], font=(FONT_FAMILY, 9, "bold"), width=12, anchor="center").pack(side="left")

        self.tiers_container = tk.Frame(card_tiers, bg=COLORS["card"])
        self.tiers_container.pack(fill="x")

        for tier in self.db.get_discount_tiers():
            disc_val = float(tier["discount_percent"])
            disc_str = str(int(disc_val)) if disc_val.is_integer() else f"{disc_val:g}"
            self._add_tier_row(str(int(tier["min_accuracy"])), disc_str)

        tk.Label(
            card_tiers,
            text="💡 Qo'lda 100% chizish qiyin bo'lsa, yuqori pog'onani 95% qiling.",
            bg=COLORS["card"], fg=COLORS["warning"], font=(FONT_FAMILY, 9),
        ).pack(anchor="w", pady=(10, 0))

        # Parol almashtirish kartasi (ixcham)
        card_pwd = tk.Frame(
            right_col,
            bg=COLORS["card"],
            padx=20,
            pady=14,
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        card_pwd.pack(fill="x")

        tk.Label(
            card_pwd, text="Admin parolini almashtirish", bg=COLORS["card"],
            fg=COLORS["purple"], font=(FONT_FAMILY, 11, "bold"),
        ).pack(anchor="w", pady=(0, 8))

        self.new_pin_var = tk.StringVar()
        self.confirm_pin_var = tk.StringVar()

        p_row = tk.Frame(card_pwd, bg=COLORS["card"])
        p_row.pack(fill="x")
        p_row.columnconfigure(0, weight=1)
        p_row.columnconfigure(1, weight=1)

        f1 = tk.Frame(p_row, bg=COLORS["card"])
        f1.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        tk.Label(f1, text="Yangi parol", bg=COLORS["card"], fg=COLORS["text_muted"], font=(FONT_FAMILY, 8)).pack(anchor="w")
        make_entry(f1, self.new_pin_var, font_size=11, show="●").pack(fill="x", ipady=5, pady=(2, 0))

        f2 = tk.Frame(p_row, bg=COLORS["card"])
        f2.grid(row=0, column=1, sticky="ew", padx=(6, 0))
        tk.Label(f2, text="Takrorlang", bg=COLORS["card"], fg=COLORS["text_muted"], font=(FONT_FAMILY, 8)).pack(anchor="w")
        make_entry(f2, self.confirm_pin_var, font_size=11, show="●").pack(fill="x", ipady=5, pady=(2, 0))

        make_button(
            card_pwd,
            "Parolni yangilash",
            self._change_password,
            bg=COLORS["purple_dark"],
            hover_bg=COLORS["purple"],
            font_size=10,
            padx=14,
            pady=6,
        ).pack(anchor="e", pady=(10, 0))

    def _form_field(self, parent: tk.Widget, label: str, var: tk.StringVar) -> tk.Entry:
        tk.Label(
            parent, text=label, bg=COLORS["card"], fg=COLORS["text"],
            font=(FONT_FAMILY, 10, "bold"),
        ).pack(anchor="w", pady=(6, 3))
        ent = make_entry(parent, var, font_size=11)
        ent.pack(fill="x", ipady=6)
        return ent

    def _update_min_amt_preview(self) -> None:
        raw = self.min_amount_var.get().replace(" ", "").replace(",", "")
        try:
            val = int(raw)
            self.min_amt_preview.configure(text=format_sum(val), fg=COLORS["success"])
        except ValueError:
            self.min_amt_preview.configure(text="Noto'g'ri son", fg=COLORS["danger"])

    def _add_tier_row(self, acc_val: str = "", disc_val: str = "") -> None:
        row = tk.Frame(self.tiers_container, bg=COLORS["card"])
        row.pack(fill="x", pady=4)

        acc_var = tk.StringVar(value=acc_val)
        disc_var = tk.StringVar(value=disc_val)

        make_entry(row, acc_var, font_size=11, justify="center", width=10).pack(side="left", ipady=4, padx=(6, 10))
        tk.Label(row, text="→", bg=COLORS["card"], fg=COLORS["primary"], font=(FONT_FAMILY, 12, "bold")).pack(side="left", padx=(0, 10))
        make_entry(row, disc_var, font_size=11, justify="center", width=10).pack(side="left", ipady=4, padx=(0, 12))

        entry_data = {"frame": row, "acc": acc_var, "disc": disc_var}
        self.tier_rows.append(entry_data)

        make_button(
            row, "✕", lambda d=entry_data: self._remove_tier_row(d),
            bg=COLORS["surface"], hover_bg=COLORS["danger_dark"],
            font_size=9, padx=9, pady=4,
        ).pack(side="left")

    def _remove_tier_row(self, entry_data: dict) -> None:
        if len(self.tier_rows) <= 1:
            messagebox.showwarning("Ogohlantirish", "Kamida bitta chegirma pog'onasi qolishi kerak.", parent=self)
            return
        entry_data["frame"].destroy()
        self.tier_rows.remove(entry_data)

    def _flash_save_feedback(self, text: str, color: str) -> None:
        self.save_feedback_lbl.configure(text=text, fg=color, font=(FONT_FAMILY, 10, "bold"))
        if self.save_msg_after is not None:
            try:
                self.after_cancel(self.save_msg_after)
            except tk.TclError:
                pass
        self.save_msg_after = self.after(
            4000,
            lambda: self.save_feedback_lbl.configure(
                text="O'zgarishlardan so'ng «Saqlash» tugmasini bosing.",
                fg=COLORS["text_muted"],
                font=(FONT_FAMILY, 10),
            ),
        )

    def _save_settings(self) -> None:
        try:
            min_amount = int(self.min_amount_var.get().replace(" ", "").replace(",", ""))
            validity_days = int(self.validity_days_var.get().strip())
        except ValueError:
            self._flash_save_feedback("⚠  Summa va muddat faqat butun son bo'lishi kerak!", COLORS["danger"])
            return

        enabled_shapes = [sh for sh, var in self.shape_vars.items() if var.get()]
        tiers = []
        try:
            for item in self.tier_rows:
                a_s = item["acc"].get().strip()
                d_s = item["disc"].get().strip().replace(",", ".")
                if not a_s and not d_s:
                    continue
                tiers.append({"min_accuracy": int(a_s), "discount_percent": float(d_s)})
        except ValueError:
            self._flash_save_feedback("⚠  Chegirma pog'onalarida faqat son kiriting!", COLORS["danger"])
            return

        try:
            self.db.update_settings(
                store_name=self.store_name_var.get(),
                min_purchase_amount=min_amount,
                strict_greater_than=self.strict_var.get(),
                max_validity_days=validity_days,
                enabled_shapes=enabled_shapes,
                show_hint_outline=self.show_hint_var.get(),
            )
            self.db.replace_discount_tiers(tiers)
        except ValueError as exc:
            self._flash_save_feedback(f"⚠  {exc}", COLORS["danger"])
            return

        self._update_sidebar_summary()
        if self.on_settings_changed:
            self.on_settings_changed()
        self._flash_save_feedback("✅  Barcha sozlamalar saqlandi!", COLORS["success"])

    def _change_password(self) -> None:
        p1 = self.new_pin_var.get().strip()
        p2 = self.confirm_pin_var.get().strip()
        if p1 != p2:
            self._flash_save_feedback("⚠  Parollar bir-biriga mos emas!", COLORS["danger"])
            return
        try:
            self.db.set_admin_password(p1)
        except ValueError as exc:
            self._flash_save_feedback(f"⚠  {exc}", COLORS["danger"])
            return
        self.new_pin_var.set("")
        self.confirm_pin_var.set("")
        self._flash_save_feedback("✅  Admin paroli muvaffaqiyatli yangilandi!", COLORS["success"])

    # ==================================================================
    # 2-SAHIFA: CHEK YARATISH VA QR KO'RINISH
    # ==================================================================
    def _build_create_page(self, page: tk.Frame) -> None:
        self._page_header(
            page,
            "Chek yaratish",
            "Xaridor uchun yangi QR kodli chek tayyorlang yoki test chek yarating",
        )

        grid = tk.Frame(page, bg=COLORS["bg"], padx=24, pady=6)
        grid.pack(fill="both", expand=True)
        grid.columnconfigure(0, weight=5)
        grid.columnconfigure(1, weight=4)
        grid.rowconfigure(0, weight=1)

        # Chap: qulay forma
        form = tk.Frame(
            grid,
            bg=COLORS["card"],
            padx=22,
            pady=20,
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        form.grid(row=0, column=0, sticky="nsew", padx=(0, 12), pady=(0, 20))

        self.rc_amount_var = tk.StringVar(value="150000")
        self.rc_note_var = tk.StringVar(value="")
        self.rc_date_var = tk.StringVar(value=datetime.now().strftime("%Y-%m-%d %H:%M"))

        # Summa + jonli format
        amt_hdr = tk.Frame(form, bg=COLORS["card"])
        amt_hdr.pack(fill="x", pady=(2, 3))
        tk.Label(amt_hdr, text="Xarid summasi (so'm)", bg=COLORS["card"], fg=COLORS["text"], font=(FONT_FAMILY, 10, "bold")).pack(side="left")
        self.rc_amt_preview = tk.Label(amt_hdr, text="", bg=COLORS["card"], fg=COLORS["success"], font=(FONT_FAMILY, 9, "bold"))
        self.rc_amt_preview.pack(side="right")
        make_entry(form, self.rc_amount_var, font_size=13).pack(fill="x", ipady=7)
        self.rc_amount_var.trace_add("write", lambda *_: self._update_rc_amt_preview())
        self._update_rc_amt_preview()

        quick_amt = tk.Frame(form, bg=COLORS["card"])
        quick_amt.pack(fill="x", pady=(8, 12))
        for val in (50000, 100000, 150000, 250000, 500000):
            make_button(
                quick_amt, f"{val // 1000}k",
                lambda v=val: self.rc_amount_var.set(str(v)),
                bg=COLORS["surface"], hover_bg=COLORS["card_alt"],
                font_size=9, padx=10, pady=4,
            ).pack(side="left", padx=(0, 5))

        self._form_field(form, "Izoh / mijoz nomi (ixtiyoriy)", self.rc_note_var)

        # Sana + 1 bosishli test tugmalari
        self._form_field(form, "Chek sanasi (test uchun o'zgartirish mumkin)", self.rc_date_var)
        quick_date = tk.Frame(form, bg=COLORS["card"])
        quick_date.pack(fill="x", pady=(8, 16))
        for label, days_ago in (("Bugun", 0), ("10 kun oldin", 10), ("40 kun oldin (eski)", 40)):
            make_button(
                quick_date, label,
                lambda d=days_ago: self.rc_date_var.set((datetime.now() - timedelta(days=d)).strftime("%Y-%m-%d %H:%M")),
                bg=COLORS["surface"], hover_bg=COLORS["card_alt"],
                font_size=9, padx=10, pady=4,
            ).pack(side="left", padx=(0, 6))

        make_button(
            form,
            "🧾  Chek va QR kod yaratish",
            self._create_receipt,
            bg=COLORS["primary_dark"],
            hover_bg=COLORS["primary"],
            font_size=12,
            padx=18,
            pady=12,
        ).pack(fill="x", pady=(4, 12))

        self.rc_status_box = tk.Frame(
            form, bg=COLORS["surface"], padx=14, pady=10,
            highlightthickness=1, highlightbackground=COLORS["border"],
        )
        self.rc_status_box.pack(fill="x", pady=(0, 14))
        self.rc_status_label = tk.Label(
            self.rc_status_box,
            text="Yaratilgan chek holati shu yerda ko'rsatiladi.",
            bg=COLORS["surface"], fg=COLORS["text_muted"],
            font=(FONT_FAMILY, 10), justify="left", wraplength=390,
        )
        self.rc_status_label.pack(anchor="w")

        act_row = tk.Frame(form, bg=COLORS["card"])
        act_row.pack(side="bottom", fill="x")
        for col, (txt, cmd) in enumerate((
            ("💾 Nusxa saqlash", self._save_generated_copy),
            ("🖼 Ochish", self._open_generated_file),
            ("📂 Papka", self._open_receipts_folder),
        )):
            act_row.columnconfigure(col, weight=1)
            make_button(
                act_row, txt, cmd,
                bg=COLORS["card_alt"], hover_bg=COLORS["border"],
                font_size=10, padx=8, pady=8,
            ).grid(row=0, column=col, sticky="ew", padx=(0 if col == 0 else 4, 0 if col == 2 else 4))

        # O'ng: qat'iy o'lchamli QR ko'rinish (sakramaydi!)
        prev_card = tk.Frame(
            grid,
            bg=COLORS["card"],
            padx=16,
            pady=16,
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        prev_card.grid(row=0, column=1, sticky="nsew", padx=(12, 0), pady=(0, 20))

        tk.Label(
            prev_card, text="QR chek ko'rinishi", bg=COLORS["card"],
            fg=COLORS["text_muted"], font=(FONT_FAMILY, 10, "bold"),
        ).pack(pady=(0, 8))

        self.preview_canvas = tk.Canvas(
            prev_card,
            width=330,
            height=495,
            bg=COLORS["surface"],
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        self.preview_canvas.pack(expand=True)
        self.preview_canvas.create_text(
            165, 247,
            text="Yangi chek yaratilgach,\nQR rasm shu yerda chiqadi",
            fill=COLORS["text_muted"],
            font=(FONT_FAMILY, 11),
            justify="center",
        )

    def _update_rc_amt_preview(self) -> None:
        raw = self.rc_amount_var.get().replace(" ", "").replace(",", "")
        try:
            self.rc_amt_preview.configure(text=format_sum(int(raw)), fg=COLORS["success"])
        except ValueError:
            self.rc_amt_preview.configure(text="Noto'g'ri son", fg=COLORS["danger"])

    def _create_receipt(self) -> None:
        try:
            amt = int(self.rc_amount_var.get().replace(" ", "").replace(",", ""))
        except ValueError:
            self.rc_status_box.configure(highlightbackground=COLORS["danger"])
            self.rc_status_label.configure(text="⚠  Summani butun son bilan kiriting!", fg=COLORS["danger"])
            return

        date_str = self.rc_date_var.get().strip()
        try:
            created_dt = parse_dt(date_str) if date_str else datetime.now()
        except ValueError:
            self.rc_status_box.configure(highlightbackground=COLORS["danger"])
            self.rc_status_label.configure(text="⚠  Sana formati noto'g'ri (masalan: 2026-12-22 10:30).", fg=COLORS["danger"])
            return

        try:
            receipt = self.db.create_receipt(amount=amt, note=self.rc_note_var.get(), created_at=created_dt)
            img_path = generate_receipt_image(receipt, self.db.get_settings())
        except Exception as exc:
            self.rc_status_box.configure(highlightbackground=COLORS["danger"])
            self.rc_status_label.configure(text=f"Xatolik: {exc}", fg=COLORS["danger"])
            return

        self.last_generated_path = img_path
        self.rc_note_var.set("")
        self.rc_date_var.set(datetime.now().strftime("%Y-%m-%d %H:%M"))

        check = self.db.validate_receipt(receipt["code"])
        if check["ok"]:
            self.rc_status_box.configure(highlightbackground=COLORS["success"])
            self.rc_status_label.configure(
                text=f"✅  {receipt['code']}  •  {format_sum(amt)} — O'yin uchun YAROQLI",
                fg=COLORS["success"],
            )
        else:
            st_lbl = STATUS_LABELS.get(check["status"], check["status"])
            self.rc_status_box.configure(highlightbackground=COLORS["warning"])
            self.rc_status_label.configure(
                text=f"⚠  {receipt['code']}  •  {format_sum(amt)} — Holati: {st_lbl}",
                fg=COLORS["warning"],
            )

        img = Image.open(img_path)
        img.thumbnail((318, 480), Image.Resampling.LANCZOS)
        self.preview_photo = ImageTk.PhotoImage(img)
        self.preview_canvas.delete("all")
        self.preview_canvas.create_image(165, 247, anchor="center", image=self.preview_photo)

    def _save_generated_copy(self) -> None:
        if not self.last_generated_path or not self.last_generated_path.exists():
            messagebox.showinfo("Ma'lumot", "Avval yangi chek yarating.", parent=self)
            return
        dest = filedialog.asksaveasfilename(
            parent=self,
            title="QR chekni saqlash",
            defaultextension=".png",
            initialfile=self.last_generated_path.name,
            filetypes=[("PNG rasm", "*.png")],
        )
        if dest:
            shutil.copy2(self.last_generated_path, dest)
            messagebox.showinfo("Saqlandi", f"Chek saqlandi:\n{dest}", parent=self)

    def _open_generated_file(self) -> None:
        if not self.last_generated_path or not self.last_generated_path.exists():
            messagebox.showinfo("Ma'lumot", "Avval yangi chek yarating.", parent=self)
            return
        try:
            os.startfile(str(self.last_generated_path))
        except Exception:
            show_qr_preview_dialog(self, str(self.last_generated_path))

    def _open_receipts_folder(self) -> None:
        RECEIPTS_DIR.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(RECEIPTS_DIR))
        except Exception:
            messagebox.showinfo("Cheklar papkasi", str(RECEIPTS_DIR), parent=self)

    # ==================================================================
    # 3-SAHIFA: CHEKLAR VA O'YIN TARIXI
    # ==================================================================
    def _build_receipts_page(self, page: tk.Frame) -> None:
        self._page_header(
            page,
            "Cheklar va o'yin tarixi",
            "Qatorni ikki marta bossangiz QR chek ochiladi • Holat bo'yicha tezkor filtr",
        )

        wrap = tk.Frame(page, bg=COLORS["bg"], padx=24, pady=4)
        wrap.pack(fill="both", expand=True)

        # Tezkor filtr tugmalari (dropdown o'rniga)
        top_bar = tk.Frame(wrap, bg=COLORS["bg"])
        top_bar.pack(fill="x", pady=(0, 10))

        pill_row = tk.Frame(top_bar, bg=COLORS["bg"])
        pill_row.pack(side="left")

        for key, label in (
            ("all", "Barchasi"),
            ("active", "Faol"),
            ("used", "Ishlatilgan"),
            ("expired", "Muddati o'tgan"),
            ("below_limit", "Limitdan kam"),
        ):
            btn = tk.Button(
                pill_row,
                text=label,
                command=lambda k=key: self._set_filter(k),
                bg=COLORS["card"],
                fg=COLORS["text_muted"],
                activebackground=COLORS["primary_dark"],
                activeforeground=COLORS["text"],
                relief="flat",
                bd=0,
                cursor="hand2",
                font=(FONT_FAMILY, 9, "bold"),
                padx=11,
                pady=6,
                highlightthickness=0,
            )
            btn.pack(side="left", padx=(0, 5))
            self.filter_buttons[key] = btn

        # Qidiruv maydoni
        search_box = tk.Frame(top_bar, bg=COLORS["bg"])
        search_box.pack(side="right")
        self.search_var = tk.StringVar()
        s_ent = make_entry(search_box, self.search_var, font_size=10, width=20)
        s_ent.pack(side="left", ipady=5, padx=(0, 5))
        s_ent.bind("<KeyRelease>", lambda _e: self._refresh_receipts_table())
        make_button(
            search_box, "✕", lambda: (self.search_var.set(""), self._refresh_receipts_table()),
            bg=COLORS["card"], hover_bg=COLORS["card_alt"],
            font_size=9, padx=8, pady=5,
        ).pack(side="left")

        # Jadval
        table_card = tk.Frame(
            wrap, bg=COLORS["surface"],
            highlightthickness=1, highlightbackground=COLORS["border"],
        )
        table_card.pack(fill="both", expand=True)

        columns = ("code", "amount", "created", "status", "shape", "accuracy", "discount", "promo", "redeemed")
        self.tree = ttk.Treeview(table_card, columns=columns, show="headings", style="Dark.Treeview")

        headings = {
            "code": ("Chek kodi", 142),
            "amount": ("Summa", 108),
            "created": ("Sana", 118),
            "status": ("Holati", 105),
            "shape": ("Shakl", 85),
            "accuracy": ("Aniqlik", 66),
            "discount": ("Chegirma", 72),
            "promo": ("Promo kod", 100),
            "redeemed": ("Berildi", 66),
        }
        for col, (title, width) in headings.items():
            self.tree.heading(col, text=title)
            self.tree.column(col, width=width, anchor="center")

        self.tree.tag_configure("active", foreground="#34D399")
        self.tree.tag_configure("used", foreground="#38BDF8")
        self.tree.tag_configure("expired", foreground="#F87171")
        self.tree.tag_configure("below_limit", foreground="#FBBF24")
        self.tree.bind("<Double-1>", lambda _e: self._preview_selected_receipt())

        scroll = ttk.Scrollbar(table_card, orient="vertical", command=self.tree.yview, style="Dark.Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        # Pastki amallar paneli
        actions = tk.Frame(wrap, bg=COLORS["bg"], pady=12)
        actions.pack(fill="x")

        make_button(
            actions, "👁  QR ko'rish", self._preview_selected_receipt,
            bg=COLORS["primary_dark"], hover_bg=COLORS["primary"],
            font_size=10, padx=14, pady=8,
        ).pack(side="left", padx=(0, 8))

        make_button(
            actions, "✅  Chegirmani berdim", lambda: self._set_selected_redeemed(True),
            bg=COLORS["success_dark"], hover_bg=COLORS["success"],
            font_size=10, padx=14, pady=8,
        ).pack(side="left", padx=(0, 8))

        make_button(
            actions, "↩  Bekor qilish", lambda: self._set_selected_redeemed(False),
            bg=COLORS["card_alt"], hover_bg=COLORS["warning_dark"],
            font_size=10, padx=12, pady=8,
        ).pack(side="left")

        make_button(
            actions, "🗑  O'chirish", self._delete_selected_receipt,
            bg=COLORS["danger_dark"], hover_bg=COLORS["danger"],
            font_size=10, padx=14, pady=8,
        ).pack(side="right")

        self._refresh_receipts_table()

    def _set_filter(self, filter_key: str) -> None:
        self.current_filter = filter_key
        self._refresh_receipts_table()

    def _get_selected_code(self) -> str | None:
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Ma'lumot", "Avval jadvaldan bitta chekni tanlang.", parent=self)
            return None
        return str(self.tree.item(sel[0], "values")[0])

    def _refresh_receipts_table(self) -> None:
        # Har bir filtr tugmasida jonli son ko'rsatish
        all_items = self.db.get_receipts(status_filter="all")
        counts = {"all": len(all_items), "active": 0, "used": 0, "expired": 0, "below_limit": 0}
        for it in all_items:
            st = it["computed_status"]
            if st in counts:
                counts[st] += 1

        names = {
            "all": "Barchasi",
            "active": "Faol",
            "used": "Ishlatilgan",
            "expired": "Muddati o'tgan",
            "below_limit": "Limitdan kam",
        }
        for k, btn in self.filter_buttons.items():
            active = (k == self.current_filter)
            btn.configure(
                text=f"{names[k]} ({counts[k]})",
                bg=COLORS["primary_dark"] if active else COLORS["card"],
                fg=COLORS["text"] if active else COLORS["text_muted"],
            )

        for row in self.tree.get_children():
            self.tree.delete(row)

        items = self.db.get_receipts(status_filter=self.current_filter, search=self.search_var.get())
        for item in items:
            st = item["computed_status"]
            sh = item.get("played_shape")
            shape_txt = SHAPE_INFO[sh]["name"] if sh in SHAPE_INFO else "—"
            acc_txt = f"{item['accuracy']}%" if item.get("accuracy") is not None else "—"
            disc_val = item.get("discount_percent")
            disc_txt = format_percent(disc_val) if disc_val is not None else "—"
            promo_txt = item.get("discount_code") or "—"
            redeemed_txt = ("Ha" if item.get("discount_redeemed") else "Yo'q") if (disc_val and disc_val > 0) else "—"

            self.tree.insert(
                "", "end",
                values=(
                    item["code"],
                    format_sum(item["amount"]),
                    format_dt(item["created_at"]),
                    STATUS_LABELS.get(st, st),
                    shape_txt,
                    acc_txt,
                    disc_txt,
                    promo_txt,
                    redeemed_txt,
                ),
                tags=(st,),
            )

    def _preview_selected_receipt(self) -> None:
        code = self._get_selected_code()
        if not code:
            return
        receipt = self.db.get_receipt(code)
        if not receipt:
            return
        path = generate_receipt_image(receipt, self.db.get_settings())
        show_qr_preview_dialog(self, str(path), title=f"Chek: {code}")

    def _set_selected_redeemed(self, redeemed: bool) -> None:
        code = self._get_selected_code()
        if not code:
            return
        if not self.db.redeem_discount(code, redeemed=redeemed):
            messagebox.showwarning("Diqqat", "Bu chek bo'yicha chegirma yutilmagan.", parent=self)
            return
        self._refresh_receipts_table()

    def _delete_selected_receipt(self) -> None:
        code = self._get_selected_code()
        if not code:
            return
        if messagebox.askyesno("Tasdiqlash", f"\"{code}\" chekini butunlay o'chirasizmi?", parent=self):
            self.db.delete_receipt(code)
            self._refresh_receipts_table()

    # ==================================================================
    # 4-SAHIFA: STATISTIKA
    # ==================================================================
    def _build_stats_page(self, page: tk.Frame) -> None:
        hdr = self._page_header(
            page,
            "Statistika",
            "Cheklar holati, o'rtacha aniqlik va yutilgan chegirmalar tahlili",
        )
        make_button(
            hdr, "🔄  Yangilash", self._refresh_stats_page,
            bg=COLORS["card_alt"], hover_bg=COLORS["border"],
            font_size=10, padx=14, pady=7,
        ).pack(side="right")

        self.stats_body = tk.Frame(page, bg=COLORS["bg"], padx=24, pady=4)
        self.stats_body.pack(fill="both", expand=True)
        self._refresh_stats_page()

    def _refresh_stats_page(self) -> None:
        for child in self.stats_body.winfo_children():
            child.destroy()

        stats = self.db.get_statistics()

        # Asosiy 4 ta KPI karta
        kpi_row = tk.Frame(self.stats_body, bg=COLORS["bg"])
        kpi_row.pack(fill="x", pady=(0, 10))
        for i in range(4):
            kpi_row.columnconfigure(i, weight=1)

        primary_kpis = [
            ("Jami cheklar", str(stats["total"]), COLORS["primary"]),
            ("O'ynalgan o'yinlar", str(stats["used"]), COLORS["purple"]),
            ("O'rtacha aniqlik", f"{stats['avg_accuracy']}%", COLORS["success"]),
            ("Yutilgan chegirmalar", str(stats["discounts_given"]), COLORS["warning"]),
        ]
        for idx, (label, val, color) in enumerate(primary_kpis):
            card = tk.Frame(
                kpi_row, bg=COLORS["card"], padx=18, pady=14,
                highlightthickness=1, highlightbackground=COLORS["border"],
            )
            card.grid(row=0, column=idx, sticky="ew", padx=(0 if idx == 0 else 6, 0 if idx == 3 else 6))
            tk.Label(card, text=val, bg=COLORS["card"], fg=color, font=(FONT_FAMILY, 26, "bold")).pack(anchor="w")
            tk.Label(card, text=label, bg=COLORS["card"], fg=COLORS["text_muted"], font=(FONT_FAMILY, 9)).pack(anchor="w")

        # Qisqa ikkinchi qator: holatlar strip
        strip = tk.Frame(
            self.stats_body, bg=COLORS["surface"], padx=18, pady=10,
            highlightthickness=1, highlightbackground=COLORS["border"],
        )
        strip.pack(fill="x", pady=(0, 14))
        for label, val, color in (
            ("Faol cheklar", stats["active"], COLORS["success"]),
            ("Muddati o'tgan", stats["expired"], COLORS["danger"]),
            ("Limitdan kam", stats["below_limit"], COLORS["warning"]),
            ("Berilgan chegirmalar", stats["discounts_redeemed"], COLORS["purple"]),
        ):
            item = tk.Frame(strip, bg=COLORS["surface"])
            item.pack(side="left", expand=True)
            tk.Label(item, text=f"{label}:  ", bg=COLORS["surface"], fg=COLORS["text_muted"], font=(FONT_FAMILY, 10)).pack(side="left")
            tk.Label(item, text=str(val), bg=COLORS["surface"], fg=color, font=(FONT_FAMILY, 11, "bold")).pack(side="left")

        # Pastki 2 ustun: shakllar chiziqli grafik + oxirgi o'yinlar
        bottom = tk.Frame(self.stats_body, bg=COLORS["bg"])
        bottom.pack(fill="both", expand=True, pady=(0, 18))
        bottom.columnconfigure(0, weight=2)
        bottom.columnconfigure(1, weight=3)
        bottom.rowconfigure(0, weight=1)

        shape_card = tk.Frame(
            bottom, bg=COLORS["card"], padx=18, pady=16,
            highlightthickness=1, highlightbackground=COLORS["border"],
        )
        shape_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        tk.Label(
            shape_card, text="Shakllar bo'yicha o'rtacha aniqlik",
            bg=COLORS["card"], fg=COLORS["text"], font=(FONT_FAMILY, 12, "bold"),
        ).pack(anchor="w", pady=(0, 14))

        for sh in ALL_SHAPES:
            info = stats["shape_summary"][sh]
            col = SHAPE_INFO[sh]["color"]
            block = tk.Frame(shape_card, bg=COLORS["card"])
            block.pack(fill="x", pady=8)

            hdr = tk.Frame(block, bg=COLORS["card"])
            hdr.pack(fill="x", pady=(0, 4))
            tk.Label(hdr, text=SHAPE_INFO[sh]["name"], bg=COLORS["card"], fg=col, font=(FONT_FAMILY, 11, "bold")).pack(side="left")
            tk.Label(
                hdr,
                text=f"{info['count']} o'yin  •  {info['avg_accuracy']}%",
                bg=COLORS["card"], fg=COLORS["text_muted"], font=(FONT_FAMILY, 9, "bold"),
            ).pack(side="right")

            bar = tk.Canvas(block, height=12, bg=COLORS["surface"], highlightthickness=0)
            bar.pack(fill="x")
            pct = max(0.0, min(100.0, float(info["avg_accuracy"])))
            bar.bind(
                "<Configure>",
                lambda _e, b=bar, p=pct, c=col: (
                    b.delete("all"),
                    b.create_rectangle(0, 0, max(1, b.winfo_width()) * (p / 100.0), 12, fill=c, outline=""),
                ),
            )

        recent_card = tk.Frame(
            bottom, bg=COLORS["card"], padx=18, pady=16,
            highlightthickness=1, highlightbackground=COLORS["border"],
        )
        recent_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        tk.Label(
            recent_card, text="So'nggi o'ynalgan o'yinlar",
            bg=COLORS["card"], fg=COLORS["text"], font=(FONT_FAMILY, 12, "bold"),
        ).pack(anchor="w", pady=(0, 10))

        cols = ("code", "shape", "acc", "disc", "promo")
        r_tree = ttk.Treeview(recent_card, columns=cols, show="headings", style="Dark.Treeview", height=8)
        for col, title, w in (
            ("code", "Chek", 132),
            ("shape", "Shakl", 88),
            ("acc", "Aniqlik", 66),
            ("disc", "Chegirma", 72),
            ("promo", "Promo kod", 102),
        ):
            r_tree.heading(col, text=title)
            r_tree.column(col, width=w, anchor="center")

        for g in stats["recent_games"]:
            sh = g.get("played_shape")
            r_tree.insert(
                "", "end",
                values=(
                    g["code"],
                    SHAPE_INFO[sh]["name"] if sh in SHAPE_INFO else "—",
                    f"{g['accuracy']}%",
                    format_percent(g["discount_percent"] or 0),
                    g.get("discount_code") or "—",
                ),
            )
        r_tree.pack(fill="both", expand=True)
