# Interaktiv Do'kon O'yini — Shakl Chizish va Chegirma Tizimi

Bu loyiha **100% Python** tilida qurilgan bo'lib, do'kondagi interaktiv doska (yoki oddiy kompyuter/sensor ekran) uchun mo'ljallangan.

## Qanday ishlaydi?

1. Mijoz do'kondan xarid qiladi va unga QR kodli chek beriladi.
2. Keyingi tashrifida mijoz avvalgi chekini o'yinda skanerlaydi:
   - **Kamera** orqali (veb-kamera jonli QR skaner),
   - **QR rasm fayli**ni tanlash orqali (`PNG`, `JPG` va h.k.),
   - **USB QR/shtrix-kod skaner** yoki chek kodini qo'lda kiritish orqali.
3. Tizim chekni 3 ta asosiy qoida bo'yicha avtomatik tekshiradi:
   - **Summa limiti**: standart holatda **100 000 so'mdan ortiq** (`> 100 000`).
   - **Bir martalik foydalanish**: har bir chek faqat **1 marta** ishlatiladi (o'yin boshlanishi bilanoq bazada band qilinadi).
   - **Amal qilish muddati**: standart holatda maksimal **30 kun (1 oy)**. Muddati o'tgan cheklar yaroqsiz hisoblanadi.
4. Tasdiqlangan chek bo'yicha ekranga tasodifiy shakl chiqadi: **Aylana**, **Kvadrat** yoki **Uchburchak**.
5. Mijoz shaklni qo'li (yoki sichqoncha) bilan doskada chizib **Tekshirish** tugmasini bosadi.
6. Dastur aniqlik foizini (0–100%) hisoblab, ideal shakl bilan solishtirib ko'rsatadi va chegirma beradi:
   - **100%** → **7% chegirma**
   - **90% va undan yuqori** → **5% chegirma**
   - **80% va undan yuqori** → **3% chegirma**
   - **80% dan kam** → chegirma yo'q
7. Chegirma yutgan mijozga noyob promo kod beriladi (`CHEG-XXXXXX`).

## Admin panel

Asosiy ekrandagi **⚙ Admin panel** tugmasini bosing.

- **Standart parol (PIN):** `1234` *(panel ichidan istalgan vaqtda o'zgartirish mumkin)*
- Admin panel imkoniyatlari:
  - **Sozlamalar**: do'kon nomi, minimal xarid summasi, qat'iy `>` yoki `>=` sharti, chek amal qilish muddati (kun), o'yinda chiqadigan shakllar, yengil kontur ko'rsatish, **chegirma pog'onalarini qo'shish/o'zgartirish/o'chirish**, admin parolini o'zgartirish.
  - **Chek yaratish**: yangi QR kodli chek PNG rasmini yaratish, nusxa saqlash va test qilish uchun sanani o'zgartirish.
  - **Cheklar va Tarix**: barcha cheklar holatini ko'rish (faol, ishlatilgan, muddati o'tgan, limitdan kam), qidirish, QR rasmni ochish, **chegirmani berdim deb belgilash**, chekni o'chirish.
  - **Statistika**: jami cheklar, o'rtacha aniqlik, yutilgan/berilgan chegirmalar, shakllar kesimida natijalar.

## Ishga tushirish

```powershell
python main.py
```

Agar boshqa kompyuterga ko'chirsangiz, kutubxonalarni o'rnatish:

```powershell
pip install -r requirements.txt
```

## Sinov (test) cheklar

Dastur birinchi marta ochilganda `cheklar/` papkasida 3 ta namuna QR chek avtomatik yaratiladi:

- `CHK-DEMO-150K` — **150 000 so'm**, kechagi sana (yaroqli, o'yinni boshlaydi)
- `CHK-DEMO-065K` — **65 000 so'm**, bugungi sana (limitdan kam — rad etiladi)
- `CHK-DEMO-ESKI` — **220 000 so'm**, 40 kun oldingi sana (muddati o'tgan — rad etiladi)

## Fayllar tuzilishi

- `main.py` — asosiy interaktiv doska dasturi (Skaner, Chizish doskasi, Natija ekrani)
- `admin_panel.py` — do'kon egasining boshqaruv paneli
- `database.py` — SQLite ma'lumotlar bazasi (`dokon_tizim.db`), chek tekshiruvi va sozlamalar
- `shape_scorer.py` — qo'lda chizilgan shakllarni matematik baholash moduli
- `receipt_qr.py` — QR kodli chek PNG rasmini yaratish va kamera/rasmdan o'qish moduli
- `ui_theme.py` — ranglar, tugmalar, parol oynasi va yordamchi interfeys komponentlari
- `config.py` — umumiy sozlamalar, shakllar ro'yxati va ranglar palitrasi
- `tests/test_core.py` — avtomatik testlar

## Testlarni ishga tushirish

```powershell
python -m pytest -v
```

