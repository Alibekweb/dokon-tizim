"""
Tkinter interfeysi uchun zamonaviy uslublar, tugmalar va modal oynalar.
Interaktiv doskada barmoq bilan bosish oson bo'lishi uchun yirik tugmalar yaratiladi.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from config import COLORS, FONT_FAMILY


def apply_ttk_theme(root: tk.Tk | tk.Toplevel) -> None:
    """Barcha ttk vidjetlari uchun qorong'i zamonaviy uslubni o'rnatadi."""
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    style.configure(
        "Dark.TNotebook",
        background=COLORS["bg"],
        borderwidth=0,
    )
    style.configure(
        "Dark.TNotebook.Tab",
        background=COLORS["surface"],
        foreground=COLORS["text_muted"],
        padding=(18, 10),
        font=(FONT_FAMILY, 11, "bold"),
        borderwidth=0,
    )
    style.map(
        "Dark.TNotebook.Tab",
        background=[("selected", COLORS["primary_dark"]), ("active", COLORS["card_alt"])],
        foreground=[("selected", COLORS["text"]), ("active", COLORS["text"])],
    )

    style.configure(
        "Dark.Treeview",
        background=COLORS["surface"],
        foreground=COLORS["text"],
        fieldbackground=COLORS["surface"],
        rowheight=32,
        font=(FONT_FAMILY, 10),
        borderwidth=0,
    )
    style.configure(
        "Dark.Treeview.Heading",
        background=COLORS["card_alt"],
        foreground=COLORS["text"],
        font=(FONT_FAMILY, 10, "bold"),
        relief="flat",
        padding=(8, 7),
    )
    style.map(
        "Dark.Treeview",
        background=[("selected", COLORS["primary_dark"])],
        foreground=[("selected", COLORS["text"])],
    )
    style.map(
        "Dark.Treeview.Heading",
        background=[("active", COLORS["border"])],
    )

    style.configure(
        "Dark.Vertical.TScrollbar",
        background=COLORS["card_alt"],
        troughcolor=COLORS["surface"],
        borderwidth=0,
        arrowcolor=COLORS["text"],
    )


def make_button(
    parent: tk.Widget,
    text: str,
    command,
    bg: str = COLORS["primary_dark"],
    hover_bg: str = COLORS["primary"],
    fg: str = COLORS["text"],
    font_size: int = 12,
    bold: bool = True,
    padx: int = 20,
    pady: int = 12,
    width: int | None = None,
) -> tk.Button:
    """Hover effektli, sensor ekran uchun qulay yirik tugma yaratadi."""
    weight = "bold" if bold else "normal"
    kwargs = {}
    if width is not None:
        kwargs["width"] = width
    btn = tk.Button(
        parent,
        text=text,
        command=command,
        bg=bg,
        fg=fg,
        activebackground=hover_bg,
        activeforeground=fg,
        relief="flat",
        bd=0,
        cursor="hand2",
        font=(FONT_FAMILY, font_size, weight),
        padx=padx,
        pady=pady,
        highlightthickness=0,
        **kwargs,
    )

    def _on_enter(_event):
        if str(btn["state"]) != "disabled":
            btn.configure(bg=hover_bg)

    def _on_leave(_event):
        if str(btn["state"]) != "disabled":
            btn.configure(bg=bg)

    btn.bind("<Enter>", _on_enter)
    btn.bind("<Leave>", _on_leave)
    return btn


def make_entry(
    parent: tk.Widget,
    textvariable: tk.StringVar | None = None,
    font_size: int = 12,
    show: str = "",
    justify: str = "left",
    width: int = 20,
) -> tk.Entry:
    """Chiroyli ramkali matn kiritish maydoni yaratadi."""
    entry = tk.Entry(
        parent,
        textvariable=textvariable,
        bg=COLORS["surface"],
        fg=COLORS["text"],
        insertbackground=COLORS["primary"],
        relief="flat",
        bd=0,
        font=(FONT_FAMILY, font_size),
        show=show,
        justify=justify,
        width=width,
        highlightthickness=2,
        highlightbackground=COLORS["border"],
        highlightcolor=COLORS["primary"],
    )
    return entry


def center_window(win: tk.Toplevel | tk.Tk, width: int, height: int) -> None:
    """Oynani ekranning markaziga joylashtiradi."""
    win.update_idletasks()
    sw = win.winfo_screenwidth()
    sh = win.winfo_screenheight()
    x = max(0, (sw - width) // 2)
    y = max(0, (sh - height) // 2)
    win.geometry(f"{width}x{height}+{x}+{y}")


class AdminPinDialog(tk.Toplevel):
    """
    Admin panelga kirish uchun zamonaviy va qulay PIN parol oynasi.
    Sichqoncha/sensor ekran tugmachalari va oddiy klaviatura bilan ham birdek ishlaydi.
    """

    def __init__(self, parent: tk.Widget, verify_fn) -> None:
        super().__init__(parent)
        self.verify_fn = verify_fn
        self.authenticated = False
        self.show_pin = False

        self.title("Admin panelga kirish")
        self.configure(bg=COLORS["bg"])
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self.pin_var = tk.StringVar()
        self.error_var = tk.StringVar(value="")

        outer = tk.Frame(self, bg=COLORS["bg"], padx=18, pady=18)
        outer.pack(fill="both", expand=True)

        card = tk.Frame(
            outer,
            bg=COLORS["card"],
            padx=22,
            pady=20,
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        card.pack(fill="both", expand=True)

        # Yuqori qulf belgisi (chiroyli yumaloq nishon)
        badge = tk.Canvas(card, width=50, height=50, bg=COLORS["card"], highlightthickness=0)
        badge.pack(pady=(0, 8))
        badge.create_oval(2, 2, 48, 48, fill=COLORS["purple_dark"], outline=COLORS["purple"], width=2)
        badge.create_text(25, 25, text="🔒", fill="#FFFFFF", font=(FONT_FAMILY, 17))

        tk.Label(
            card,
            text="Admin panel",
            bg=COLORS["card"],
            fg=COLORS["text"],
            font=(FONT_FAMILY, 17, "bold"),
        ).pack()

        tk.Label(
            card,
            text="Kirish uchun parolni kiriting",
            bg=COLORS["card"],
            fg=COLORS["text_muted"],
            font=(FONT_FAMILY, 10),
        ).pack(pady=(2, 12))

        # Parol kiritish qatori + ko'rsatish/yashirish (👁) tugmasi
        input_box = tk.Frame(
            card,
            bg=COLORS["surface"],
            highlightthickness=2,
            highlightbackground=COLORS["border"],
        )
        input_box.pack(fill="x")
        self.input_box = input_box

        self.entry = tk.Entry(
            input_box,
            textvariable=self.pin_var,
            bg=COLORS["surface"],
            fg=COLORS["text"],
            insertbackground=COLORS["primary"],
            relief="flat",
            bd=0,
            font=(FONT_FAMILY, 18, "bold"),
            show="●",
            justify="center",
            width=10,
        )
        self.entry.pack(side="left", fill="x", expand=True, ipady=8, padx=(12, 4))
        self.entry.bind("<Return>", lambda _e: self._submit())
        self.entry.bind("<FocusIn>", lambda _e: self.input_box.configure(highlightbackground=COLORS["primary"]))
        self.entry.bind("<FocusOut>", lambda _e: self.input_box.configure(highlightbackground=COLORS["border"]))
        self.pin_var.trace_add("write", lambda *_: self._clear_error_on_type())
        self.entry.focus_set()

        self.eye_btn = tk.Button(
            input_box,
            text="👁",
            command=self._toggle_show,
            bg=COLORS["surface"],
            fg=COLORS["text_muted"],
            activebackground=COLORS["card_alt"],
            activeforeground=COLORS["text"],
            relief="flat",
            bd=0,
            cursor="hand2",
            font=(FONT_FAMILY, 13),
            padx=10,
            pady=6,
            highlightthickness=0,
        )
        self.eye_btn.pack(side="right", padx=(0, 4))

        # Xatolik xabari qatori
        self.error_lbl = tk.Label(
            card,
            textvariable=self.error_var,
            bg=COLORS["card"],
            fg=COLORS["danger"],
            font=(FONT_FAMILY, 9, "bold"),
            height=1,
        )
        self.error_lbl.pack(pady=(8, 10))

        # Keng va tartibli raqamlar paneli (3×4)
        pad = tk.Frame(card, bg=COLORS["card"])
        pad.pack(fill="x", pady=(0, 16))
        for c in range(3):
            pad.columnconfigure(c, weight=1, uniform="pad")

        keys = [
            ("1", "2", "3"),
            ("4", "5", "6"),
            ("7", "8", "9"),
            ("C", "0", "⌫"),
        ]
        for r, row_keys in enumerate(keys):
            for c, label in enumerate(row_keys):
                if label == "C":
                    cmd = self._clear_pin
                    bg_c, hv_c, fg_c = COLORS["surface"], COLORS["danger_dark"], COLORS["warning"]
                elif label == "⌫":
                    cmd = self._backspace
                    bg_c, hv_c, fg_c = COLORS["surface"], COLORS["card_alt"], COLORS["text"]
                else:
                    cmd = lambda d=label: self._append(d)
                    bg_c, hv_c, fg_c = COLORS["card_alt"], COLORS["border"], COLORS["text"]

                btn = make_button(
                    pad, label, cmd,
                    bg=bg_c, hover_bg=hv_c, fg=fg_c,
                    font_size=14, padx=0, pady=8,
                )
                btn.grid(row=r, column=c, sticky="ew", padx=4, pady=4)

        # Pastki muvozanatli tugmalar
        btn_row = tk.Frame(card, bg=COLORS["card"])
        btn_row.pack(fill="x")
        btn_row.columnconfigure(0, weight=1, uniform="act")
        btn_row.columnconfigure(1, weight=1, uniform="act")

        make_button(
            btn_row, "Bekor qilish", self.destroy,
            bg=COLORS["surface"], hover_bg=COLORS["card_alt"],
            font_size=11, padx=10, pady=10,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 5))

        make_button(
            btn_row, "Kirish  →", self._submit,
            bg=COLORS["purple_dark"], hover_bg=COLORS["purple"],
            font_size=11, padx=10, pady=10,
        ).grid(row=0, column=1, sticky="ew", padx=(5, 0))

        self.bind("<Escape>", lambda _e: self.destroy())
        self.update_idletasks()
        center_window(self, max(380, self.winfo_reqwidth() + 8), max(540, self.winfo_reqheight() + 8))
        self.wait_window()

    def _toggle_show(self) -> None:
        self.show_pin = not self.show_pin
        self.entry.configure(show="" if self.show_pin else "●")
        self.eye_btn.configure(fg=COLORS["primary"] if self.show_pin else COLORS["text_muted"])
        self.entry.focus_set()

    def _clear_error_on_type(self) -> None:
        if self.pin_var.get() and self.error_var.get():
            self.error_var.set("")
            self.input_box.configure(highlightbackground=COLORS["primary"])

    def _append(self, digit: str) -> None:
        self.pin_var.set(self.pin_var.get() + digit)
        self.entry.focus_set()
        self.entry.icursor("end")

    def _backspace(self) -> None:
        self.pin_var.set(self.pin_var.get()[:-1])
        self.entry.focus_set()

    def _clear_pin(self) -> None:
        self.pin_var.set("")
        self.error_var.set("")
        self.input_box.configure(highlightbackground=COLORS["primary"])
        self.entry.focus_set()

    def _submit(self) -> None:
        if self.verify_fn(self.pin_var.get()):
            self.authenticated = True
            self.destroy()
        else:
            self.error_var.set("Parol noto'g'ri! Qayta urinib ko'ring.")
            self.input_box.configure(highlightbackground=COLORS["danger"])
            self.pin_var.set("")
            self.entry.focus_set()


def show_qr_preview_dialog(parent: tk.Widget, image_path: str, title: str = "Chek QR ko'rinishi") -> None:
    """Yaratilgan QR chek rasmini alohida chiroyli oynada ko'rsatadi."""
    from PIL import Image, ImageTk

    win = tk.Toplevel(parent)
    win.title(title)
    win.configure(bg=COLORS["bg"])
    win.transient(parent)
    win.grab_set()

    img = Image.open(image_path)
    img.thumbnail((460, 640), Image.Resampling.LANCZOS)
    photo = ImageTk.PhotoImage(img)

    wrap = tk.Frame(win, bg=COLORS["bg"], padx=20, pady=18)
    wrap.pack(fill="both", expand=True)

    lbl = tk.Label(wrap, image=photo, bg=COLORS["bg"])
    lbl.image = photo  # havola saqlanishi shart
    lbl.pack(pady=(0, 12))

    tk.Label(
        wrap,
        text=str(image_path),
        bg=COLORS["bg"],
        fg=COLORS["text_muted"],
        font=(FONT_FAMILY, 9),
        wraplength=440,
    ).pack(pady=(0, 10))

    make_button(
        wrap, "Yopish", win.destroy,
        bg=COLORS["primary_dark"], hover_bg=COLORS["primary"],
        font_size=11, padx=24, pady=9,
    ).pack()

    win.bind("<Escape>", lambda _e: win.destroy())
    center_window(win, 500, 740)

