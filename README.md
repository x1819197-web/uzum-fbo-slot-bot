# Uzum FBO timeslot boti

Uzum Market seller kabinetida **FBO postavka (nakladnaya)** uchun ochilgan
yetkazib berish vaqt slotlarini kuzatadi va **eng yaqinini avtomatik band qiladi**.

Telegram orqali xabar beradi. Ikkita ishlatish usuli bor:

---

## 1) Dostingizga beriladigan .exe (server kerak emas)

```bat
:: qurish (sizning kompyuteringizda)
build_exe.bat
:: natija: dist\uzum-bot.exe
```

Dostingiz `uzum-bot.exe` ni o'z kompyuterida ishga tushiradi:

```bat
uzum-bot.exe login     :: bir marta kiradi (captcha ni o'zi yechadi), sesiya saqlanadi
uzum-bot.exe run       :: kuzatuv + avtomatik band qilish (Ctrl+C bilan to'xtatadi)
uzum-bot.exe status    :: hozirgi slotlarni ko'rish
uzum-bot.exe token     :: sesiya JSON chiqaradi (server paneliga uchun)
uzum-bot.exe discover  :: endpointlarni aniqlash (bir marta)
```

> `login` / `token` / `discover` brauzer ochadi — **captcha ni dostingiz o'zi yechadi**.
> `run` va `status` brauzersiz, to'g'ridan-to'g'ri API orqali ishlaydi.

---

## 2) Server + link (24/7 ishlaydi)

```bash
git clone <repo>
cd uzum-slot-bot
pip install -r requirements.txt

# lokal
python server.py                 # http://localhost:8000

# yoki Docker
docker build -t uzum-bot .
docker run -d -p 8000:8000 -v $PWD/data:/app/data uzum-bot
```

Dostingiz **link ochadi** -> **"Uzumga ulanish"**:
`uzum-bot.exe token` (yoki `python bot.py token`) chiqaradigan JSON ni
panelga joylashtiradi -> **START**. Bot serverda 24/7 ishlaydi.

Aynan shu kod GitHub Pages yoki har qanday hostga ham qo'yilishi mumkin
(faqat `server.py` kerak).

---

## Sozlamalar (`config.json`)

| Kalit | Tavsif |
|---|---|
| `shop_id` | Do'kon ID (login avtomatik aniqlaydi) |
| `invoice_ids` | Qaysi naxladnayaga slot kerak (JSON array, bo'sh = hammasi) |
| `stock_id` / `pool_source` | Ombor / pool manbasi (discover avtomatik aniqlaydi) |
| `poll_seconds` | So'rov oralig'i (default 60) |
| `auto_book` | `true` = avtomatik band qiladi |
| `telegram_bot_token` / `telegram_chat_id` | Telegram xabar uchun |
| `browser_channel` | `chrome` / `msedge` / bo'sh (avtomatik) |

`config.json` gitga tushmaydi — namuna `config.example.json`.

---

## API (qayta topilgan)

Kabinet SPA ichki API'si — `api-seller.uzum.uz`, auth `Bearer <access token>`:

```
POST /seller/shop/{shopId}/v2/invoice/time-slot        -> slotlar ro'yxati
POST /seller/shop/{shopId}/v2/invoice/time-slot/set    -> slotni band qilish
POST /oauth/token  (grant_type=refresh_token)          -> token yangilash
```

Rasmiy Seller API'da FBO slot band qilish yo'q (faqat FBS bor), shuning uchun
kabinetning o'z API'si ishlatiladi.

---

## Xavfsizlik

- `session.json` (tokenlar) va `config.json` gitga tushmaydi.
- Telegram bot tokenini ham gitga yozmang.
