#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CI dan Uzum API ga ulanishni tekshirish (diagnostika)."""
import json
import time

import requests

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36")
BASIC = "YjJiLWZyb250OmNsaWVudFNlY3JldA=="


def show(tag, r):
    print(f"{tag}: HTTP {r.status_code}", flush=True)
    print(f"  server={r.headers.get('server')} cf={r.headers.get('cf-ray')} "
          f"ct={r.headers.get('content-type')}", flush=True)
    print(f"  body={r.text[:500]!r}", flush=True)


cfg = json.load(open("config.json", encoding="utf-8-sig"))
sess = json.load(open("session.json", encoding="utf-8-sig"))
BASE = cfg["base_url"].rstrip("/")
shop = sess.get("shop_id") or cfg.get("shop_id")
print(f"cfg.shop_id={cfg.get('shop_id')} session.shop_id={sess.get('shop_id')} "
      f"access_len={len(sess.get('access', ''))} refresh_len={len(sess.get('refresh', ''))}", flush=True)

tok = sess.get("access", "")
try:
    r = requests.post(
        BASE + "/oauth/token",
        data=("grant_type=refresh_token&refresh_token=" + sess.get("refresh", "")),
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Authorization": "Basic " + BASIC,
            "Accept": "application/json",
            "User-Agent": UA,
        },
        timeout=30,
    )
    show("REFRESH", r)
    if r.status_code == 200:
        tok = r.json().get("access_token", tok)
        print("  yangi access olindi", flush=True)
except Exception as e:
    print("REFRESH EXC:", type(e).__name__, e, flush=True)

path = cfg["list_path"].replace("{shopId}", str(shop))
body = {
    "invoiceIds": cfg.get("invoice_ids") or [],
    "poolSource": cfg.get("pool_source"),
    "timeFrom": int(time.time() * 1000) + 5000,
}
try:
    r2 = requests.post(
        BASE + path,
        json=body,
        headers={
            "Authorization": "Bearer " + tok,
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": UA,
            "Referer": "https://seller.uzum.uz/",
            "Origin": "https://seller.uzum.uz",
        },
        timeout=30,
    )
    show("SLOTS", r2)
except Exception as e:
    print("SLOTS EXC:", type(e).__name__, e, flush=True)

ipath = cfg.get("invoice_path", "/seller/shop/{shopId}/invoice?page=0&size=20")
try:
    r3 = requests.get(
        BASE + ipath.replace("{shopId}", str(shop)),
        headers={"Authorization": "Bearer " + tok, "Accept": "application/json",
                 "User-Agent": UA},
        timeout=30,
    )
    show("INVOICES", r3)
except Exception as e:
    print("INVOICES EXC:", type(e).__name__, e, flush=True)

try:
    r4 = requests.get("https://api.telegram.org/bot" +
                      cfg["telegram_bot_token"] + "/getMe",
                      timeout=20)
    show("TG getMe", r4)
except Exception as e:
    print("TG EXC:", type(e).__name__, e, flush=True)
