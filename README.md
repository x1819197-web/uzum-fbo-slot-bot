# Uzum FBO timeslot boti

Uzum Market seller kabinetida **FBO postavka (nakladnaya)** uchun ochilgan
yetkazib berish vaqt slotlarini kuzatadi, **eng yaqinini avtomatik band qiladi**
va **har 1 daqiqada holatni Telegram'ga xabar qiladi**.

---

## 1) Doimiy ish (GitHub Actions — server kerak emas, bepul)

Repo ochiq bo'lgani uchun Actions bepul va cheksiz. Workflow har daqiqada
ishga tushadi, bir marta so'raydi, **Telegram'ga holat xabarini yuboradi** va
keyingi daqiqada qayta ishga tushadi.

**Bir martalik sozlash (3 qadam):**

1. **Telegram bot yarating** — [@BotFather](https://t.me/BotFather) → `/newbot`
   → token olasiz. Dostingiz shu botga **`/start`** yuboradi.
2. Token bilan chat_id ni oling:
   ```bat
   set TG_TOKEN=123456:ABC-DEF...
   python bot.py tg
   ```
   Chiqqan `chat_id` ni dostingizga bering yoki panelga qo'ying.
3. **Sesiyani oling** (bir marta, lokal, captcha o'zingiz yechiladi):
   ```bat
   python bot.py token
   ```
   Chiqqan JSON va Telegram token/chat_id ni menga yuboring —
   men shaxsiy `uzum-fbo-slot-data` repoga saqlab qo'yaman.

4. **`DATA_TOKEN` secret qo'shing** (bir martalik):
   Repo → **Settings → Secrets and variables → Actions → New repository secret**
   - Name: `DATA_TOKEN`
   - Value: GitHub PAT (menda bor edi — uni ham shu yerga qo'ying)

Shundan keyin bot **har 1 daqiqada** ishlaydi:
https://github.com/x1819197-web/uzum-fbo-slot-bot/actions

> `session.json` va `config.json` (Telegram token) **shaxsiy** `uzum-fbo-slot-data`
> repoda saqlanadi, ochiq repo tushmaydi.

---

## 2) Lokal server (ixtiyoriy)

```bash
pip install -r requirements.txt
python server.py          # http://localhost:8000  -> web-panel
```

Panel orqali sessiya qo'shish, holatni ko'rish, START/STOP.

## 3) .exe (dostingizga berish uchun)

```bat
build_exe.bat     ->  dist\uzum-bot.exe
```

```bat
uzum-bot.exe token    :: bir marta kiring (captcha o'zi yechadi)
uzum-bot.exe run      :: kuzatuv + avtomatik band qilish
uzum-bot.exe status   :: hozirgi slotlar
uzum-bot.exe tg       :: Telegram chat_id ni topish
```

---

## Telegram xabarlari

| Vaqt | Xabar |
|---|---|
| har `status_seconds` (default 60s) | `Uzum bot holati: ... shop / API HTTP / ochiq slotlar` |
| slot ochilishi | `Timeslot topildi: 05.02.2026 10:00 - 10:10` |
| muvaffaqiyatli band | `TIMESLOT BAND QILINDI: 05.02.2026 10:00` |
| xatolik | `Uzum bot ishga tushmadi: ...` |

---

## Sozlamalar (`config.json`)

| Kalit | Tavsif |
|---|---|
| `shop_id` | Do'kon ID (login avtomatik aniqlaydi) |
| `invoice_ids` | Qaysi naxladnayaga slot kerak (JSON array, bo'sh = hammasi) |
| `stock_id` / `pool_source` | Ombor / pool manbasi |
| `poll_seconds` | So'rov oralig'i (default 60) |
| `status_seconds` | Telegram holat xabari oralig'i (default 60) |
| `auto_book` | `true` = avtomatik band qiladi |
| `telegram_bot_token` / `telegram_chat_id` | Telegram xabar uchun |

Muhit o'zgaruvchilari ustunlik qiladi:
`TG_TOKEN`, `TG_CHAT_ID`, `SHOP_ID`, `INVOICE_IDS`, `POLL_SECONDS`,
`STATUS_SECONDS`, `AUTO_BOOK`, `NO_BROWSER`, `RUN_MINUTES`.

`config.json` va `session.json` gitga tushmaydi — namuna `config.example.json`.

---

## API (qayta topilgan)

Kabinet SPA ichki API'si — `api-seller.uzum.uz`, auth `Bearer <access token>`:

```
POST /seller/shop/{shopId}/v2/invoice/time-slot        -> slotlar ro'yxati
POST /seller/shop/{shopId}/v2/invoice/time-slot/set    -> slotni band qilish
POST /oauth/token  (grant_type=refresh_token)          -> token yangilash
```

Rasmiy Seller API'da FBO slot band qilish yo'q (faqat FBS bor), shuning uchun
kabinetning o'z API'si ishlatiladi. `run`/`status`/`once` brauzersiz ishlaydi.

---

## Xavfsizlik

- `session.json` (Uzum tokenlari) va `config.json` (Telegram token) gitga tushmaydi.
- Ular shaxsiy `uzum-fbo-slot-data` repoda, faqat `DATA_TOKEN` orqali o'qiladi.
- Tokenni chatga yozmang; ish tugagach GitHub PAT'ni o'chiring.
