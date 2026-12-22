"""
Interaktiv do'kon o'yini — umumiy sozlamalar va ranglar palitrasi.
Barcha asosiy konstantalar va standart qiymatlar shu faylda saqlanadi.
"""

from pathlib import Path

# Loyiha papkasi va ma'lumotlar bazasi yo'llari
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "dokon_tizim.db"
RECEIPTS_DIR = BASE_DIR / "cheklar"

# Shakllar ma'lumotlari
SHAPE_INFO = {
    "aylana": {
        "name": "Aylana",
        "title": "AYLANA CHIZING",
        "hint": "Yopiq va tekis doira chizishga harakat qiling",
        "color": "#38BDF8",
    },
    "kvadrat": {
        "name": "Kvadrat",
        "title": "KVADRAT CHIZING",
        "hint": "4 ta teng tomon va 4 ta to'g'ri burchakli shakl chizing",
        "color": "#A78BFA",
    },
    "uchburchak": {
        "name": "Uchburchak",
        "title": "UCHBURCHAK CHIZING",
        "hint": "3 ta tekis tomon va 3 ta burchakli yopiq shakl chizing",
        "color": "#34D399",
    },
}

ALL_SHAPES = list(SHAPE_INFO.keys())

# Ilova birinchi marta ochilganda ishlatiladigan standart sozlamalar
DEFAULT_SETTINGS = {
    "store_name": "SUPER DO'KON",
    "min_purchase_amount": 100000,   # so'm
    "strict_greater_than": True,     # True -> "> 100 000", False -> ">= 100 000"
    "max_validity_days": 30,         # 1 oy (30 kun)
    "enabled_shapes": ALL_SHAPES,
    "show_hint_outline": True,       # doskada yengil yo'naltiruvchi kontur
    "admin_pin": "1234",             # Admin panel standart paroli (ichidan o'zgartiriladi)
}

# Standart chegirma pog'onalari (kamayish tartibida tekshiriladi)
DEFAULT_DISCOUNT_TIERS = [
    {"min_accuracy": 100, "discount_percent": 7},
    {"min_accuracy": 90, "discount_percent": 5},
    {"min_accuracy": 80, "discount_percent": 3},
]

# Zamonaviy interaktiv doska uchun yuqori kontrastli qorong'i mavzu
COLORS = {
    "bg": "#0B1120",            # asosiy fon
    "surface": "#131C31",       # yordamchi panellar
    "card": "#1A2640",          # kartochkalar
    "card_alt": "#223254",      # hover / ikkinchi karta
    "canvas_bg": "#0E172A",     # chizish doskasi foni
    "canvas_grid": "#1E2D4A",   # chizish doskasi kataklari
    "border": "#2D4268",        # ramkalar
    "text": "#F8FAFC",          # asosiy oq matn
    "text_muted": "#94A3B8",    # yordamchi kulrang matn
    "primary": "#38BDF8",       # moviy asosiy urg'u
    "primary_dark": "#0284C7",  # bosilgan/hover moviy
    "success": "#10B981",       # yashil (muvaffaqiyat)
    "success_dark": "#059669",
    "warning": "#F59E0B",       # sariq-to'q sariq (ogohlantirish)
    "warning_dark": "#D97706",
    "danger": "#EF4444",        # qizil (xatolik/rad etish)
    "danger_dark": "#DC2626",
    "purple": "#8B5CF6",        # binafsha (admin)
    "purple_dark": "#7C3AED",
    "stroke": "#38BDF8",        # foydalanuvchi chizig'i
    "ideal": "#10B981",         # ideal solishtirish shakli
    "hint": "#334A70",          # yengil namuna konturi
}

# Shriftlar (Windows tizimida mavjud standart zamonaviy shrift)
FONT_FAMILY = "Segoe UI"


def format_sum(amount: int | float) -> str:
    """Pul miqdorini o'zbekcha o'qishga qulay formatga keltiradi: 100 000 so'm."""
    value = int(round(amount))
    return f"{value:,}".replace(",", " ") + " so'm"


def format_percent(value: int | float) -> str:
    """Foiz qiymatini chiroyli ko'rinishda qaytaradi (7% yoki 7.5%)."""
    if float(value).is_integer():
        return f"{int(value)}%"
    return f"{value:.1f}%"

