#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Uzum Market FBO postavka (nakladnaya) time-slot avtomatik boti.

Komandalar:
  python bot.py login      -> brauzerda bir marta kiris (captcha ni o'zingiz yeching)
  python bot.py discover   -> siz UI orqali timeslot ochasiz, bot aniq API chaqiruvlarini yozib oladi
  python bot.py run        -> har poll_seconds da timeslotlarni kuzatadi va eng yaqinini band qiladi
  python bot.py status     -> hozirgi holatni ko'rsatadi
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import traceback
from typing import Any

def _app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


BASE_DIR = _app_dir()
BUNDLE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
DISCOVERED_PATH = os.path.join(BASE_DIR, "discovered.json")

# ---------------------------------------------------------------- helpers


def out(msg: str) -> None:
    line = f"[{dt.datetime.now().strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)


DEFAULTS = {
    "base_url": "https://api-seller.uzum.uz/api",
    "start_url": "https://seller.uzum.uz/seller/signin",
    "home_url": "https://seller.uzum.uz/seller/",
    "shop_id": None,
    "invoice_ids": [],
    "stock_id": None,
    "pool_source": None,
    "list_path": "/seller/shop/{shopId}/v2/invoice/time-slot/get",
    "set_path": "/seller/shop/{shopId}/v2/invoice/time-slot/set",
    "invoice_path": "/seller/shop/{shopId}/invoice?page=0&size=20",
    "poll_seconds": 60,
    "status_seconds": 60,
    "lookahead_days": 30,
    "auto_book": True,
    "telegram_bot_token": "",
    "telegram_chat_id": "",
    "profile_dir": "profile",
    "browser_channel": "",
    "headless": True,
    "log_file": "bot.log",
}

ENV_MAP = {
    "TG_TOKEN": "telegram_bot_token",
    "TG_CHAT_ID": "telegram_chat_id",
    "SHOP_ID": "shop_id",
    "INVOICE_IDS": "invoice_ids",
    "STOCK_ID": "stock_id",
    "POOL_SOURCE": "pool_source",
    "POLL_SECONDS": "poll_seconds",
    "STATUS_SECONDS": "status_seconds",
    "AUTO_BOOK": "auto_book",
}


def load_config() -> dict:
    example = None
    for d in (BASE_DIR, BUNDLE_DIR):
        p = os.path.join(d, "config.example.json")
        if os.path.exists(p):
            example = p
            break
    if not os.path.exists(CONFIG_PATH) and example:
        with open(example, encoding="utf-8-sig") as f:
            cfg = json.load(f)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    with open(CONFIG_PATH, encoding="utf-8-sig") as f:
        cfg = json.load(f)
    for k, v in DEFAULTS.items():
        cfg.setdefault(k, v)

    # muhit o'zgaruvchilari (CI / Actions secrets) config'ni bosib o'tadi
    for env_key, cfg_key in ENV_MAP.items():
        val = os.environ.get(env_key)
        if val is None or val == "":
            continue
        if cfg_key in ("poll_seconds", "status_seconds"):
            cfg[cfg_key] = int(val)
        elif cfg_key == "auto_book":
            cfg[cfg_key] = val.strip().lower() in ("1", "true", "yes", "on")
        elif cfg_key in ("invoice_ids",):
            try:
                cfg[cfg_key] = json.loads(val)
            except Exception:
                cfg[cfg_key] = [x for x in re.split(r"[,\s]+", val) if x]
        else:
            cfg[cfg_key] = val
    return cfg


def save_config(cfg: dict) -> None:
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def log_file_write(cfg: dict, msg: str) -> None:
    try:
        with open(os.path.join(BASE_DIR, cfg.get("log_file", "bot.log")), "a", encoding="utf-8") as f:
            f.write(f"{dt.datetime.now().isoformat(timespec='seconds')} {msg}\n")
    except Exception:
        pass


def ts_label(ms: Any) -> str:
    try:
        v = int(ms)
        if v > 10 ** 12:
            v //= 1000
        return dt.datetime.fromtimestamp(v).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return str(ms)


# ---------------------------------------------------------------- browser

def _system_browser_candidates() -> list:
    """O'rnatilgan tizim brauzerlari (Playwright 'channel')."""
    import glob as _g
    pats = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Yandex\YandexBrowser\Application\yandex64.exe",
    ]
    outl = []
    for p in pats:
        if os.path.exists(p):
            name = os.path.basename(p).lower()
            outl.append("chrome" if "chrome" in name else
                        "msedge" if "edge" in name else
                        "yandex" if "yandex" in name else "chrome")
    return outl


def no_browser() -> bool:
    """CI / Actions kabi muhitlarda brauzer ochilmaydi."""
    return os.environ.get("NO_BROWSER", "").strip().lower() in ("1", "true", "yes") \
        or os.environ.get("CI", "").strip().lower() in ("1", "true", "yes")


def launch(cfg: dict, headless: bool | None = None):
    if no_browser():
        raise RuntimeError("Bu muhitda brauzer o'chirilgan (CI). Sesiya session.json dan o'qiladi.")
    from playwright.sync_api import sync_playwright

    if headless is None:
        headless = bool(cfg.get("headless", True))
    profile = os.path.join(BASE_DIR, cfg.get("profile_dir", "profile"))
    os.makedirs(profile, exist_ok=True)

    pw = sync_playwright().start()
    base_kw = dict(
        user_data_dir=profile,
        headless=headless,
        viewport={"width": 1440, "height": 900},
        locale="ru-RU",
        args=["--disable-blink-features=AutomationControlled"],
    )

    wanted = cfg.get("browser_channel") or ""
    order = [wanted] if wanted else []
    order += [c for c in _system_browser_candidates() if c not in order]
    order += ["", "msedge", "chrome"]  # "" = playwrightning o'z chromiumi

    last_err = None
    for ch in order:
        kw = dict(base_kw)
        kw["user_data_dir"] = os.path.join(profile, ch or "default")
        os.makedirs(kw["user_data_dir"], exist_ok=True)
        if ch:
            kw["channel"] = ch
        try:
            ctx = pw.chromium.launch_persistent_context(**kw)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            if ch:
                out(f"Brauzer: {ch}")
            return pw, ctx, page
        except Exception as e:
            last_err = e
            continue
    pw.stop()
    raise RuntimeError(f"Brauzer ochilmadi: {last_err}")


def read_state(page) -> dict:
    """localStorage + sessionStorage ichidagi holatni o'qiydi."""
    raw = page.evaluate(
        """() => {
            const dump = {};
            const take = (s) => {
                if (!s) return;
                for (let i = 0; i < s.length; i++) {
                    const k = s.key(i);
                    dump[k] = s.getItem(k);
                }
            };
            try { take(localStorage); } catch (e) {}
            try { take(sessionStorage); } catch (e) {}
            for (const k of ['state', 'vuex', 'sellers', 'user', 'tokens']) {
                if (dump[k]) return dump[k];
            }
            return JSON.stringify(dump);
        }"""
    )
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except Exception:
        return {"_raw": raw}


def extract_token(state: dict) -> str:
    def walk(o, depth=0):
        if depth > 7:
            return ""
        if isinstance(o, dict):
            tok = o.get("tokens")
            if isinstance(tok, dict) and tok.get("access"):
                return str(tok["access"])
            if isinstance(o.get("access"), str) and o["access"].count(".") == 2:
                return o["access"]
            for v in o.values():
                r = walk(v, depth + 1)
                if r:
                    return r
        elif isinstance(o, list):
            for v in o:
                r = walk(v, depth + 1)
                if r:
                    return r
        elif isinstance(o, str) and o.startswith("eyJ") and o.count(".") == 2:
            return o
        return ""

    return walk(state)


def extract_tokens(state: dict) -> dict:
    """access / refresh / shopId larni topadi."""
    found = {"access": "", "refresh": "", "accessExpiration": None}

    def walk(o, depth=0):
        if depth > 7:
            return
        if isinstance(o, dict):
            tok = o.get("tokens")
            if isinstance(tok, dict):
                if tok.get("access") and not found["access"]:
                    found["access"] = str(tok["access"])
                if tok.get("refresh") and not found["refresh"]:
                    found["refresh"] = str(tok["refresh"])
                if tok.get("accessExpiration") and not found["accessExpiration"]:
                    found["accessExpiration"] = tok["accessExpiration"]
            for v in o.values():
                walk(v, depth + 1)
        elif isinstance(o, list):
            for v in o:
                walk(v, depth + 1)

    walk(state)
    if not found["access"]:
        found["access"] = extract_token(state)
    found["shopIds"] = extract_shop_ids(state)
    return found


def extract_shop_ids(state: dict) -> list:
    ids: list = []

    def walk(o, depth=0):
        if depth > 6:
            return
        if isinstance(o, dict):
            if o.get("id") and (o.get("name") or o.get("title") or o.get("sellerId")):
                ids.append(o["id"])
            for v in o.values():
                walk(v, depth + 1)
        elif isinstance(o, list):
            for v in o:
                walk(v, depth + 1)

    walk(state)
    seen, outl = set(), []
    for i in ids:
        if i not in seen:
            seen.add(i)
            outl.append(i)
    return outl


def has_login_form(page) -> bool:
    try:
        return page.locator("input[type='password']").count() > 0
    except Exception:
        return False


def ensure_logged_in(page, cfg: dict, timeout_ms: int = 45_000) -> str:
    """Sahifani ochadi, token paydo bo'lguncha kutadi."""
    target = cfg.get("home_url", "https://seller.uzum.uz/seller")
    if not page.url.startswith(target):
        page.goto(target, wait_until="domcontentloaded", timeout=60_000)

    deadline = time.time() + timeout_ms / 1000
    while time.time() < deadline:
        if has_login_form(page):
            raise RuntimeError(
                "Sesiya yo'q (login sahifasi ochildi). "
                "Avval `python bot.py login` buyrug'ini bajaring."
            )
        state = read_state(page)
        tok = extract_token(state)
        if tok:
            return tok
        time.sleep(1.5)
    raise RuntimeError("Token topilmadi. `python bot.py login` bajarilganini tekshiring.")


# ---------------------------------------------------------------- API in page

FETCH_JS = """
async ([base, path, body, token]) => {
  const url = base.replace(/\\/+$/, '') + path;
  const res = await fetch(url, {
    method: 'POST',
    headers: {
      'Authorization': 'Bearer ' + token,
      'Content-Type': 'application/json',
      'Accept': 'application/json'
    },
    body: JSON.stringify(body || {})
  });
  let data = null;
  try { data = await res.json(); } catch (e) { data = null; }
  return { status: res.status, data: data };
}
"""


def api_post(page, cfg: dict, path: str, body: dict, token: str) -> dict:
    return page.evaluate(FETCH_JS, [cfg["base_url"], path, body, token])


def fmt_path(tpl: str, shop_id: Any) -> str:
    return tpl.replace("{shopId}", str(shop_id))


# ---------------------------------------------------------------- list / book

def fetch_slots(page, cfg: dict, token: str, shop_id: Any) -> dict:
    body = {
        "invoiceIds": cfg.get("invoice_ids") or [],
        "poolSource": cfg.get("pool_source"),
        "timeFrom": int(time.time() * 1000) + 5000,
    }
    if not body["invoiceIds"]:
        body.pop("invoiceIds")
    return api_post(page, cfg, fmt_path(cfg["list_path"], shop_id), body, token)


def pick_soonest(payload: dict) -> dict | None:
    slots = []
    if isinstance(payload, dict):
        data = payload.get("data") if "data" in payload else payload
        if isinstance(data, dict):
            inner = data.get("payload") or data.get("result") or data
            if isinstance(inner, dict):
                slots = inner.get("timeSlots") or inner.get("slots") or []
    best = None
    for s in slots or []:
        if not isinstance(s, dict):
            continue
        tf = s.get("timeFrom")
        if tf is None:
            continue
        if best is None or int(tf) < int(best.get("timeFrom")):
            best = s
    return best


def pick_slots(payload: dict) -> list:
    """Ochiq slotlarni vaqt bo'yicha o'sish tartibida qaytaradi."""
    slots = []
    if isinstance(payload, dict):
        data = payload.get("data") if "data" in payload else payload
        if isinstance(data, dict):
            inner = data.get("payload") or data.get("result") or data
            if isinstance(inner, dict):
                slots = inner.get("timeSlots") or inner.get("slots") or []
    out_list = []
    for s in slots or []:
        if not isinstance(s, dict) or s.get("timeFrom") is None:
            continue
        try:
            out_list.append((int(s["timeFrom"]), s))
        except Exception:
            continue
    out_list.sort(key=lambda p: p[0])
    return [s for _, s in out_list]


def book_slot(page, cfg: dict, token: str, shop_id: Any, slot: dict) -> dict:
    body = {
        "timeFrom": slot.get("timeFrom"),
        "invoiceIds": cfg.get("invoice_ids") or [],
        "stockId": cfg.get("stock_id"),
        "poolSource": cfg.get("pool_source") or slot.get("poolSource"),
    }
    if not body["invoiceIds"]:
        body.pop("invoiceIds")
    if body["stockId"] is None:
        body.pop("stockId")
    return api_post(page, cfg, fmt_path(cfg["set_path"], shop_id), body, token)


# ---------------------------------------------------------------- session (HTTP)

SESSION_PATH = os.path.join(BASE_DIR, "session.json")


def load_session() -> dict:
    try:
        with open(SESSION_PATH, encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return {}


def save_session(data: dict) -> None:
    data = dict(data)
    data["saved_at"] = dt.datetime.now().isoformat(timespec="seconds")
    with open(SESSION_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def session_from_state(cfg: dict, state: dict) -> dict:
    toks = extract_tokens(state)
    return {
        "access": toks.get("access", ""),
        "refresh": toks.get("refresh", ""),
        "shop_id": cfg.get("shop_id") or (toks.get("shopIds") or [None])[0],
    }


def http_post(cfg: dict, path: str, body: dict, token: str) -> dict:
    import requests as rq
    url = cfg["base_url"].rstrip("/") + path
    r = rq.post(
        url,
        json=body,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        timeout=30,
    )
    try:
        data = r.json()
    except Exception:
        data = {"raw": r.text[:500]}
    return {"status": r.status_code, "data": data}


OAUTH_BASIC = "YjJiLWZyb250OmNsaWVudFNlY3JldA=="  # b2b-front:clientSecret


def refresh_access(cfg: dict, refresh: str) -> dict:
    """POST /oauth/token grant_type=refresh_token (Basic auth, x-www-form-urlencoded)."""
    import requests as rq
    from urllib.parse import urlencode
    url = cfg["base_url"].rstrip("/") + "/oauth/token"
    r = rq.post(
        url,
        data=urlencode({"grant_type": "refresh_token", "refresh_token": refresh}),
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Authorization": f"Basic {OAUTH_BASIC}",
            "Accept": "application/json",
        },
        timeout=30,
    )
    try:
        data = r.json()
    except Exception:
        data = {"_raw": (r.text or "")[:300]}
    if isinstance(data, dict):
        data["_status"] = r.status_code
    return data


def ensure_session_token(cfg: dict, sess: dict) -> str:
    token = sess.get("access", "")
    if not token:
        raise RuntimeError("Sesiya yo'q. Avval `login` yoki `token` buyrug'ini bajaring.")
    probe = session_slots(cfg, sess, token)
    if probe["status"] not in (401, 403):
        return token
    out(f"Token tekshiruvi HTTP {probe['status']} - refresh qilinmoqda")
    refresh = sess.get("refresh", "")
    if not refresh:
        raise RuntimeError("Access token muddati tugadi, refresh yo'q. Qayta `login` qiling.")
    data = refresh_access(cfg, refresh)
    new = data.get("access_token") or data.get("access")
    if not new:
        raise RuntimeError(
            f"Refresh ishlamadi (probe HTTP {probe['status']}, "
            f"refresh HTTP {data.get('_status')}, "
            f"{str(data.get('_raw') or data.get('error') or '')[:160]}). "
            "Qayta `login` qiling."
        )
    sess["access"] = new
    if data.get("refresh_token"):
        sess["refresh"] = data["refresh_token"]
    save_session(sess)
    out("Token yangilandi (refresh).")
    return new


def session_slots(cfg: dict, sess: dict, token: str) -> dict:
    # Uzum `timeFrom` dan oldingi vaqtni rad etadi -> bir necha soniya ilinga.
    body: dict = {
        "timeFrom": int(time.time() * 1000) + 5000,
    }
    if cfg.get("invoice_ids"):
        body["invoiceIds"] = cfg["invoice_ids"]
    if cfg.get("pool_source"):
        body["poolSource"] = cfg["pool_source"]
    return http_post(cfg, fmt_path(cfg["list_path"], sess.get("shop_id")), body, token)


def session_book(cfg: dict, sess: dict, token: str, slot: dict,
                 invoice_ids: list | None = None) -> dict:
    body: dict = {"timeFrom": slot.get("timeFrom")}
    ids = invoice_ids if invoice_ids is not None else cfg.get("invoice_ids")
    if ids:
        body["invoiceIds"] = list(ids)
    if cfg.get("stock_id"):
        body["stockId"] = cfg["stock_id"]
    body["poolSource"] = cfg.get("pool_source") or slot.get("poolSource")
    return http_post(cfg, fmt_path(cfg["set_path"], sess.get("shop_id")), body, token)


def session_invoices(cfg: dict, sess: dict, token: str) -> dict:
    import requests as rq
    url = cfg["base_url"].rstrip("/") + fmt_path(
        cfg.get("invoice_path", "/seller/shop/{shopId}/invoice?page=0&size=20"),
        sess.get("shop_id"),
    )
    r = rq.get(
        url,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        timeout=30,
    )
    try:
        data = r.json()
    except Exception:
        data = {"raw": r.text[:500]}
    return {"status": r.status_code, "data": data}


def reserved_times(data: Any) -> set:
    """Invoice ro'yxatidan hozir band qilingan timeFrom qiymatlarini yig'adi."""
    out_set: set = set()
    rows = None
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        for key in ("payload", "content", "data", "result", "items"):
            v = data.get(key)
            if isinstance(v, list):
                rows = v
                break
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        res = row.get("timeSlotReservation") or {}
        if not res or res.get("status") not in (None, "RESERVED", "CONFIRMED"):
            continue
        tf = res.get("timeFrom")
        if tf is None:
            for s in (res.get("timeSlots") or []):
                if isinstance(s, dict) and s.get("timeFrom") is not None:
                    out_set.add(int(s["timeFrom"]))
            continue
        try:
            out_set.add(int(tf))
        except Exception:
            pass
    return out_set


def reserved_map(data: Any) -> dict:
    """Invoice id -> hozir band qilingan timeFrom (ms)."""
    res_map: dict = {}
    rows = None
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        for key in ("payload", "content", "data", "result", "items"):
            v = data.get(key)
            if isinstance(v, list):
                rows = v
                break
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        res = row.get("timeSlotReservation") or {}
        if not res or res.get("status") not in (None, "RESERVED", "CONFIRMED"):
            continue
        tf = res.get("timeFrom")
        if tf is None:
            continue
        inv_id = row.get("id")
        if inv_id is None:
            continue
        try:
            res_map[int(inv_id)] = int(tf)
        except Exception:
            pass
    return res_map


def invoice_state(data: Any) -> dict:
    """Invoice id -> asosiy ko'rsatkichlar (holat, sotuv, vaqt)."""
    st: dict = {}
    rows = None
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        for key in ("payload", "content", "data", "result", "items"):
            v = data.get(key)
            if isinstance(v, list):
                rows = v
                break
    for row in rows or []:
        if not isinstance(row, dict) or row.get("id") is None:
            continue
        inv = row.get("invoiceStatus") or {}
        res = row.get("timeSlotReservation") or {}
        try:
            iid = int(row["id"])
        except Exception:
            continue
        st[iid] = {
            "number": row.get("invoiceNumber"),
            "status": inv.get("value") or row.get("status"),
            "status_text": inv.get("text") or row.get("status"),
            "accepted": row.get("totalAccepted") or 0,
            "to_stock": row.get("totalToStock") or 0,
            "price": row.get("fullPrice"),
            "timeFrom": res.get("timeFrom"),
        }
    return st


def diff_invoices(old: dict, new: dict) -> list:
    """Ikkita invoice holati orasidagi farqni xabar matniga aylantiradi."""
    msgs: list = []
    for iid, s in new.items():
        o = old.get(iid)
        num = s.get("number") or iid
        if o is None:
            msgs.append(f"Yangi postavka paydo bo'ldi: {num} ({s.get('status_text')})")
            continue
        if o.get("status") != s.get("status"):
            msgs.append(f"Postavka {num}: holat {o.get('status_text')} "
                        f"-> {s.get('status_text')}")
        if (s.get("accepted") or 0) > (o.get("accepted") or 0):
            msgs.append(f"MOL SOTILDI: {num} - qabul qilindi {s.get('accepted')} dona")
        if (s.get("to_stock") or 0) > (o.get("to_stock") or 0):
            msgs.append(f"Omborga kirdi: {num} - {s.get('to_stock')} dona")
        if (s.get("price") or 0) != (o.get("price") or 0):
            msgs.append(f"Postavka {num} summasi: {o.get('price')} -> {s.get('price')}")
        if s.get("timeFrom") and o.get("timeFrom") and s.get("timeFrom") != o.get("timeFrom"):
            msgs.append(f"Postavka {num} vaqti o'zgardi: "
                        f"{ts_label(o.get('timeFrom'))} -> {ts_label(s.get('timeFrom'))}")
    for iid, o in old.items():
        if iid not in new:
            msgs.append(f"Postavka ro'yxatdan chiqdi: {o.get('number') or iid}")
    return msgs


# ---------------------------------------------------------------- telegram

def chat_ids(cfg: dict) -> list:
    raw = str(cfg.get("telegram_chat_id") or "").strip()
    if not raw:
        return []
    return [x for x in re.split(r"[,\s;]+", raw) if x]


def notify(cfg: dict, text: str) -> bool:
    token = (cfg.get("telegram_bot_token") or "").strip()
    ids = chat_ids(cfg)
    if not token or not ids:
        return False
    import urllib.request
    import urllib.parse

    ok = False
    for chat in ids:
        try:
            url = f"https://api.telegram.org/bot{token}/sendMessage"
            data = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
            urllib.request.urlopen(url, data=data, timeout=20).read()
            ok = True
        except Exception as e:
            out(f"Telegram xatosi ({chat}): {e}")
    return ok


def status_message(sess: dict, r: dict | None, extra: str = "",
                   reservations: dict | None = None) -> str:
    """Har status_seconds da yuboriladigan holat xabari."""
    now = dt.datetime.now().strftime("%d.%m.%Y %H:%M:%S")
    http = r.get("status") if r else "-"
    slotlar = 0
    if r and isinstance(r.get("data"), dict):
        d = r["data"]
        ts = d.get("timeSlots") or d.get("slots") or []
        inner = d.get("payload")
        if not ts and isinstance(inner, dict):
            ts = inner.get("timeSlots") or inner.get("slots") or []
        if not ts and isinstance(inner, list):
            ts = [x for x in inner if isinstance(x, dict) and "timeFrom" in x]
        if isinstance(ts, list):
            slotlar = len(ts)
    err = (r or {}).get("error") or ""
    parts = [
        f"BOT ISHLAYAPTI - Uzum holati: {now}",
        f"shop: {sess.get('shop_id') or '-'}",
        f"API: HTTP {http}",
        f"ochiq slotlar: {slotlar}",
    ]
    if err:
        parts.append(f"xato: {str(err)[:120]}")
    if reservations:
        parts.append("Postavkalar:")
        for iid, tf in sorted(reservations.items()):
            parts.append(f"  {iid}: {ts_label(tf)}")
    if extra:
        parts.append(extra)
    else:
        parts.append("O'zgarish yo'q - kuzatuv davom etmoqda")
    return "\n".join(parts)


# ---------------------------------------------------------------- commands

def cmd_login(cfg: dict, wait_seconds: int = 900) -> int:
    pw, ctx, page = launch(cfg, headless=False)
    try:
        page.goto(cfg.get("start_url", "https://seller.uzum.uz/seller/signin"),
                  wait_until="domcontentloaded", timeout=60_000)
        out("Brauzer ochildi. Iltimos, kiring (captcha bo'lsa o'zingiz yeching).")
        out(f"Kuzatilmoqda ({wait_seconds}s)...")

        deadline = time.time() + wait_seconds
        warned = False
        while time.time() < deadline:
            state = read_state(page)
            sess = session_from_state(cfg, state)
            if sess.get("access"):
                save_session(sess)
                out(f"Token olindi ({len(sess['access'])} belgi), session.json saqlandi.")
                if sess.get("shop_id"):
                    out(f"Topilgan shopId: {sess['shop_id']}")
                    if not cfg.get("shop_id"):
                        cfg["shop_id"] = sess["shop_id"]
                        out(f"config.json ga shop_id={sess['shop_id']} yozildi.")
                save_config(cfg)
                out("OK. Brauzer 5 soniyadan keyin yopiladi.")
                time.sleep(5)
                return 0
            if not warned and has_login_form(page):
                warned = True
                out("Login formasi ochildi - ma'lumotlarni kiriting.")
            time.sleep(2)

        out("Vaqt tugadi - token topilmadi.")
        return 1
    finally:
        ctx.close()
        pw.stop()


def cmd_discover(cfg: dict) -> int:
    """Foydalanuvchi UI orqali timeslot oynasini ochadi, bot esa API chaqiruvlarini yozib oladi."""
    captured: list = []

    def on_req(req):
        if "time-slot" in req.url or "invoice" in req.url:
            try:
                pd = req.post_data
            except Exception:
                pd = None
            captured.append({"kind": "req", "method": req.method, "url": req.url, "post": pd})

    def on_resp(res):
        if "time-slot" in res.url:
            try:
                body = res.text()
            except Exception:
                body = None
            captured.append({"kind": "res", "status": res.status, "url": res.url, "body": body})

    pw, ctx, page = launch(cfg, headless=False)
    page.on("request", on_req)
    page.on("response", on_resp)
    try:
        page.goto(cfg.get("home_url", "https://seller.uzum.uz/seller"),
                  wait_until="domcontentloaded")
        out("Brauzer ochildi.")
        out("Iltimos: naxladnaya yarating Yoki mavjud naxladnayani ochib,")
        out("  'Srok dostavki' (delivery time) tanlash oynasini oching va vaqtni tanlang.")
        out("Bajarib bo'lgach, shu terminalda `Enter` ni bosing...")
        try:
            sys.stdin.readline()
        except KeyboardInterrupt:
            pass

        with open(DISCOVERED_PATH, "w", encoding="utf-8") as f:
            json.dump(captured, f, ensure_ascii=False, indent=2)
        out(f"Yozildi: {DISCOVERED_PATH}  ({len(captured)} ta yozuv)")

        # avtomatik aniqlash
        for c in captured:
            u = c.get("url", "")
            m = re.search(r"/seller/shop/(\d+)/", u)
            if m and not cfg.get("shop_id"):
                cfg["shop_id"] = int(m.group(1))
                out(f"shop_id aniqlandi: {cfg['shop_id']}")
            if c.get("kind") == "req" and "time-slot" in u and c.get("post"):
                path = re.sub(r"^https?://[^/]+", "", u.split("?")[0])
                try:
                    body = json.loads(c["post"])
                except Exception:
                    body = None
                if body and "timeTo" in body and "set" not in path:
                    cfg["list_path"] = path
                    out(f"list_path yangilandi: {path}")
                    if body.get("invoiceIds") is not None and not cfg.get("invoice_ids"):
                        cfg["invoice_ids"] = body["invoiceIds"]
                        out(f"invoice_ids: {cfg['invoice_ids']}")
                    if body.get("poolSource") and not cfg.get("pool_source"):
                        cfg["pool_source"] = body["poolSource"]
                if body and "timeFrom" in body and "set" in path:
                    cfg["set_path"] = path
                    out(f"set_path yangilandi: {path}")
        save_config(cfg)
        return 0
    finally:
        ctx.close()
        pw.stop()


def harvest_session(cfg: dict, wait_seconds: int = 90) -> dict:
    """Mavjud profildan sesiyani olib session.json ga yozadi (bir marta)."""
    sess = load_session()
    if sess.get("access"):
        return sess
    if no_browser():
        raise RuntimeError(
            "Sesiya yo'q (session.json bo'sh) va bu muhitda brauzer yo'q. "
            "session.json ni qo'lda qo'ying yoki `login` buyrug'ini lokal bajaring."
        )
    pw, ctx, page = launch(cfg, headless=False)
    try:
        page.goto(cfg.get("home_url", "https://seller.uzum.uz/seller/"),
                  wait_until="domcontentloaded", timeout=60_000)
        deadline = time.time() + wait_seconds
        while time.time() < deadline:
            s = session_from_state(cfg, read_state(page))
            if s.get("access"):
                save_session(s)
                out("Sesiya session.json ga olindi.")
                return s
            time.sleep(2)
        raise RuntimeError("Sesiya topilmadi. Avval `login` buyrug'ini bajaring.")
    finally:
        ctx.close()
        pw.stop()


def cmd_status(cfg: dict) -> int:
    sess = harvest_session(cfg)
    token = ensure_session_token(cfg, sess)
    out(f"shop_id  = {sess.get('shop_id')}")
    out(f"list_path = {cfg['list_path']}")
    out(f"set_path  = {cfg['set_path']}")
    r = session_slots(cfg, sess, token)
    out(f"HTTP {r.get('status')}")
    out(json.dumps(r.get("data"), ensure_ascii=False)[:3000])
    return 0


def cmd_run(cfg: dict, minutes: int = 0, once: bool = False) -> int:
    interval = max(10, int(cfg.get("poll_seconds", 60)))
    status_every = max(0, int(cfg.get("status_seconds", 60)))
    notified: set = set()
    failed: set = set()
    booked = False
    empty_logged = False
    started = time.time()
    deadline = (started + minutes * 60) if minutes else None
    last_status_at = 0.0
    last_r: dict | None = None
    scope = f"{minutes} daqiqa" if minutes else "cheksiz"
    out(f"Kuzatuv boshlandi ({scope}). Interval = {interval}s, "
        f"Telegram holat = {status_every}s.")
    try:
        try:
            sess = harvest_session(cfg)
            token = ensure_session_token(cfg, sess)
        except Exception as e:
            out(f"XATO: {e}")
            log_file_write(cfg, traceback.format_exc())
            if once:
                notify(cfg, f"Uzum bot ishga tushmadi: {e}")
                return 0
            warn = (f"Uzum bot holati: sesiya yo'q yoki token ishlamaydi.\n"
                    f"Xato: {str(e)[:200]}\n"
                    "session.json tayyor bo'lguncha bu xabar takrorlanadi.")
            out("Sesiya yo'q - kutish rejimi.")
            while True:
                if deadline is not None and time.time() >= deadline:
                    out("Vaqt tugadi - ish tugadi.")
                    return 1
                notify(cfg, warn)
                time.sleep(max(30, status_every or 60))
        out(f"shop_id = {sess.get('shop_id')}")
        invoice_ids = [int(x) for x in (cfg.get("invoice_ids") or [])]
        reserved_by_inv: dict = {}
        inv_state: dict = {}
        try:
            inv = session_invoices(cfg, sess, token)
            if inv.get("status") == 200:
                reserved_by_inv = reserved_map(inv.get("data"))
                inv_state = invoice_state(inv.get("data"))
                out(f"Hozir band qilingan slotlar: {len(reserved_by_inv)}")
                for iid, tf in reserved_by_inv.items():
                    out(f"  invoice {iid} -> {ts_label(tf)}")
            else:
                out(f"Invoice ro'yxati HTTP {inv.get('status')} - kuzatuv davom etadi")
        except Exception as e:
            out(f"Invoice ro'yxatini olishda xato: {e}")

        if not once:
            notify(cfg, f"Uzum bot ISHLAYAPTI (shop {sess.get('shop_id')}). "
                        f"Intervallar: slot {interval}s, holat {status_every}s. "
                        f"Postavkalar: {len(inv_state)} ta.")

        def refresh_reserved(announce: bool = True) -> None:
            nonlocal reserved_by_inv, inv_state
            try:
                inv = session_invoices(cfg, sess, token)
                if inv.get("status") == 200:
                    data = inv.get("data")
                    reserved_by_inv = reserved_map(data)
                    new_state = invoice_state(data)
                    if announce and inv_state:
                        for msg in diff_invoices(inv_state, new_state):
                            out(msg)
                            log_file_write(cfg, msg)
                            notify(cfg, f"Uzum: {msg}")
                    inv_state = new_state
                elif announce and inv.get("status") in (401, 403):
                    msg = ("Uzum sessiyasi ishlamayapti (invoice HTTP "
                           f"{inv.get('status')}) - qayta `login` kerak!")
                    out(msg)
                    notify(cfg, msg)
            except Exception as e:
                out(f"Invoice ro'yxatini yangilashda xato: {e}")

        def maybe_status(extra: str = "") -> None:
            nonlocal last_status_at
            if status_every and (time.time() - last_status_at) >= status_every:
                refresh_reserved(announce=True)
                notify(cfg, status_message(sess, last_r, extra=extra,
                                           reservations=dict(reserved_by_inv)))
                last_status_at = time.time()

        last_status = None
        last_inv_at = time.time()
        inv_every = max(30, int(cfg.get("invoice_check_seconds", 120)))
        targets = invoice_ids or [None]
        while True:
            if deadline is not None and time.time() >= deadline:
                out("Vaqt tugadi - ish tugadi.")
                break
            err = ""
            try:
                r = session_slots(cfg, sess, token)
                if r.get("status") in (401, 403):
                    token = ensure_session_token(cfg, sess)
                    r = session_slots(cfg, sess, token)
                last_r = r
                status = r.get("status")

                if status == 429:
                    out("Uzum API cheklovi (429) - 120s kutamiz")
                    maybe_status(extra="429 cheklov")
                    if once:
                        break
                    time.sleep(120)
                    continue

                if status != last_status:
                    out(f"HTTP {status}")
                    last_status = status

                if time.time() - last_inv_at >= inv_every:
                    last_inv_at = time.time()
                    refresh_reserved(announce=True)

                slots = pick_slots(r.get("data") or {})
                if not slots:
                    if not empty_logged:
                        out("Ochiq timeslot hozircha yo'q, kuzatilmoqda...")
                        empty_logged = True
                    maybe_status()
                    if once:
                        break
                    time.sleep(interval)
                    continue
                empty_logged = False

                # Har invoice uchun eng yaqin (hozirgisidan oldingi) slotni tanlaymiz.
                plan = []
                for iid in targets:
                    cur = reserved_by_inv.get(iid) if iid is not None else None
                    best = None
                    for s in slots:
                        try:
                            tf = int(s.get("timeFrom"))
                        except Exception:
                            continue
                        if cur is not None and tf >= cur:
                            continue
                        best = s
                        break
                    if best is not None:
                        plan.append((iid, best))

                if not plan:
                    summary = ", ".join(
                        f"{iid}: {ts_label(reserved_by_inv.get(iid))}"
                        for iid in targets if iid is not None
                    )
                    msg = (f"Eng yaqin ochiq slotlar hozirgi banddan keyin "
                           f"({summary}) - kuzatuv davom etadi")
                    if msg not in notified:
                        out(msg)
                        notified.add(msg)
                    maybe_status(extra="holat: yaxshiroq slot yo'q")
                    if once:
                        break
                    time.sleep(interval)
                    continue

                # Bitta soatda bittadan band qilish (API cheklovi uchun).
                plan.sort(key=lambda p: int(p[1].get("timeFrom")))
                iid, slot = plan[0]
                try:
                    tf = int(slot.get("timeFrom"))
                except Exception:
                    tf = None
                key = f"{iid}:{tf}"
                if key not in notified:
                    msg = (f"Timeslot topildi (invoice {iid}): "
                           f"{ts_label(slot.get('timeFrom'))} - {ts_label(slot.get('timeTo'))}"
                           + (f" | hozirgi: {ts_label(reserved_by_inv.get(iid))}"
                              if iid is not None and reserved_by_inv.get(iid) else ""))
                    out(msg)
                    log_file_write(cfg, msg)
                    notify(cfg, f"Uzum: {msg}")
                    notified.add(key)

                if not cfg.get("auto_book", True):
                    out("auto_book o'chirilgan - faqat kuzatuv.")
                    if once:
                        break
                    time.sleep(interval)
                    continue

                br = session_book(cfg, sess, token, slot,
                                  invoice_ids=([iid] if iid is not None else None))
                out(f"Band qilish (invoice {iid}) -> HTTP {br.get('status')}")
                log_file_write(cfg, f"book invoice={iid} HTTP {br.get('status')} "
                                   f"{json.dumps(br.get('data'), ensure_ascii=False)[:500]}")
                if br.get("status") in (200, 201):
                    booked = True
                    if iid is not None and tf is not None:
                        reserved_by_inv[iid] = tf
                    ok = (f"TIMESLOT BAND QILINDI (invoice {iid}): "
                          f"{ts_label(slot.get('timeFrom'))}")
                    out(ok)
                    notify(cfg, f"Uzum: {ok}")
                elif key not in failed:
                    failed.add(key)
                    notify(cfg, f"Uzum: invoice {iid} band qilishda HTTP {br.get('status')}")

            except Exception as e:
                err = str(e)
                out(f"Xatolik: {e}")
                log_file_write(cfg, traceback.format_exc())
                if "Sesiya" in str(e) or "token" in str(e).lower():
                    try:
                        sess = harvest_session(cfg, wait_seconds=180)
                    except Exception as e2:
                        out(f"Qayta ulanib bo'lmadi: {e2}")
                        maybe_status(extra=f"xato: {e2}")
                        if once:
                            break
                        time.sleep(interval)
                        continue

            maybe_status(extra=("xato: " + err[:120]) if err else "")
            if once:
                break

            time.sleep(interval)

        return 0 if (booked or once) else 1
    except KeyboardInterrupt:
        out("To'xtatildi.")
        return 0


def cmd_token(cfg: dict, wait_seconds: int = 900) -> int:
    """Sesiyani olib, session.json ga yozadi va konsolga chiqaradi (web-panelda uchun)."""
    pw, ctx, page = launch(cfg, headless=False)
    try:
        page.goto(cfg.get("start_url", "https://seller.uzum.uz/seller/signin"),
                  wait_until="domcontentloaded", timeout=60_000)
        out("Brauzer ochildi. Kiring (captcha bo'lsa o'zingiz yeching).")
        deadline = time.time() + wait_seconds
        while time.time() < deadline:
            payload = session_from_state(cfg, read_state(page))
            if payload.get("access"):
                save_session(payload)
                if payload.get("shop_id") and not cfg.get("shop_id"):
                    cfg["shop_id"] = payload["shop_id"]
                    save_config(cfg)
                out("Sesiya session.json ga saqlandi.")
                print("\n===== PASTDAGI MATNNI WEB-PANELGA NUSXALANG =====")
                print(json.dumps(payload, ensure_ascii=False, indent=2))
                print("==================================================\n")
                time.sleep(3)
                return 0
            time.sleep(2)
        out("Vaqt tugadi - token topilmadi.")
        return 1
    finally:
        ctx.close()
        pw.stop()


def cmd_tg(cfg: dict) -> int:
    """Telegram bot tokenini tekshiradi va chat_id ni topadi."""
    token = (cfg.get("telegram_bot_token") or "").strip()
    if not token:
        out("telegram_bot_token bo'sh. config.json ga yoki TG_TOKEN env ga qo'ying.")
        return 1
    try:
        import urllib.request
        raw = urllib.request.urlopen(
            f"https://api.telegram.org/bot{token}/getUpdates", timeout=20).read()
        data = json.loads(raw.decode())
    except Exception as e:
        out(f"Telegram API xatosi: {e}")
        return 1
    if not data.get("ok"):
        out(f"Telegram API: {data}")
        return 1
    results = data.get("result") or []
    if not results:
        out("update yo'q. Botga /start yuboring va qayta ishga tushiring.")
        return 1
    chats = {}
    for u in results:
        m = u.get("message") or u.get("edited_message") or {}
        chat = m.get("chat") or {}
        if chat.get("id"):
            label = " ".join(str(x) for x in (
                chat.get("type", ""), chat.get("first_name", ""),
                chat.get("last_name", ""), chat.get("username", "")) if x)
            chats[str(chat["id"])] = label.strip()
    for cid, label in chats.items():
        out(f"chat_id = {cid}   ({label})")
    out("config.json ga qo'shing:  \"telegram_chat_id\": \"<yuxaridagi id>\"")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Uzum FBO timeslot boti")
    ap.add_argument("cmd", choices=["login", "discover", "run", "status", "token", "once", "tg"])
    ap.add_argument("--minutes", type=int, default=0,
                    help="run necha daqiqa ishlasin (0 = cheksiz). CI uchun.")
    ap.add_argument("--once", action="store_true",
                    help="bir marta so'rab, Telegram holat yuborib chiqadi (CI uchun)")
    ap.add_argument("--status-seconds", type=int, default=None,
                    help="Telegram holat xabari oralig'i (soniya)")
    ap.add_argument("--wait", type=int, default=1800,
                    help="login/token uchun kutish vaqti, soniya (default 1800)")
    args = ap.parse_args()

    cfg = load_config()
    if args.status_seconds is not None:
        cfg["status_seconds"] = max(0, args.status_seconds)
    if os.environ.get("RUN_MINUTES"):
        try:
            args.minutes = int(os.environ["RUN_MINUTES"])
        except ValueError:
            pass
    try:
        if args.cmd == "login":
            return cmd_login(cfg, wait_seconds=args.wait)
        if args.cmd == "discover":
            return cmd_discover(cfg)
        if args.cmd == "status":
            return cmd_status(cfg)
        if args.cmd == "token":
            return cmd_token(cfg)
        if args.cmd == "tg":
            return cmd_tg(cfg)
        if args.cmd == "once":
            args.once = True
        return cmd_run(cfg, minutes=args.minutes, once=args.once)
    except KeyboardInterrupt:
        out("To'xtatildi.")
        return 0
    except Exception as e:
        out(f"XATO: {e}")
        log_file_write(cfg, traceback.format_exc())
        return 1


if __name__ == "__main__":
    sys.exit(main())
