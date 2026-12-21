#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Uzum FBO timeslot boti - web-panel (server versiyasi).

Ishga tushirish:
    python server.py                 -> http://localhost:8000
    uvicorn server:app --host 0.0.0.0 --port 8000

Dostingiz ochadi:  <sizning-host>/  -> "Uzumga ulanish" -> `uzum-bot.exe token`
chiqaradigan matnni joyiga qo'yadi -> START.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import os
import time
import traceback
from typing import Any, Optional

import requests as rq
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

import bot as core

BASE_DIR = core.BASE_DIR
CONFIG_PATH = core.CONFIG_PATH
SESSION_PATH = os.path.join(BASE_DIR, "session.json")

app = FastAPI(title="Uzum FBO timeslot boti")

STATE: dict[str, Any] = {
    "running": False,
    "enabled": False,
    "last_poll": None,
    "last_status": None,
    "last_error": None,
    "booked": None,
    "slots": [],
    "log": [],
    "started_at": None,
}

_task: Optional[asyncio.Task] = None


# ---------------------------------------------------------------- utils

def log(msg: str) -> None:
    line = f"{dt.datetime.now().strftime('%H:%M:%S')} {msg}"
    STATE["log"].append(line)
    STATE["log"] = STATE["log"][-200:]
    core.out(msg)


def load_json(path: str, default: Any) -> Any:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path: str, data: Any) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def get_cfg() -> dict:
    return core.load_config()


def get_session() -> dict:
    return core.load_session()


def save_session(data: dict) -> None:
    core.save_session(data)


# ---------------------------------------------------------------- uzum api (bot.py dan)

api_post = core.http_post
refresh_token = core.refresh_access
ensure_token = core.ensure_session_token
list_slots = core.session_slots
book = core.session_book


async def poller() -> None:
    STATE["running"] = True
    STATE["started_at"] = dt.datetime.now().isoformat(timespec="seconds")
    log("Kuzatuv boshlandi.")
    while STATE.get("enabled"):
        try:
            cfg = get_cfg()
            sess = get_session()
            token = await asyncio.to_thread(ensure_token, cfg, sess)
            r = await asyncio.to_thread(list_slots, cfg, sess, token)
            STATE["last_poll"] = dt.datetime.now().isoformat(timespec="seconds")
            STATE["last_status"] = r["status"]

            slots = []
            data = r.get("data") or {}
            inner = data.get("payload") if isinstance(data, dict) else None
            if isinstance(inner, dict):
                slots = inner.get("timeSlots") or inner.get("slots") or []
            STATE["slots"] = [
                {"from": core.ts_label(s.get("timeFrom")), "to": core.ts_label(s.get("timeTo")),
                 "raw": s.get("timeFrom")}
                for s in slots if isinstance(s, dict)
            ]

            slot = core.pick_soonest({"data": data})
            if slot and not STATE.get("booked"):
                log(f"Timeslot topildi: {core.ts_label(slot.get('timeFrom'))}")
                if cfg.get("auto_book", True):
                    br = await asyncio.to_thread(book, cfg, sess, token, slot)
                    log(f"Band qilish -> HTTP {br['status']}")
                    if br["status"] in (200, 201):
                        STATE["booked"] = core.ts_label(slot.get("timeFrom"))
                        log(f"BAND QILINDI: {STATE['booked']}")
                        core.notify(cfg, f"Uzum: TIMESLOT BAND QILINDI {STATE['booked']}")
                    else:
                        core.notify(cfg, f"Uzum: band qilishda HTTP {br['status']}")
                else:
                    core.notify(cfg, f"Uzum: slot {core.ts_label(slot.get('timeFrom'))}")
            elif not slot and STATE["last_status"] == 200:
                pass

            STATE["last_error"] = None
        except Exception as e:
            STATE["last_error"] = str(e)
            log(f"Xatolik: {e}")
            log(traceback.format_exc(limit=2))

        await asyncio.sleep(int(get_cfg().get("poll_seconds", 60)))

    STATE["running"] = False
    log("Kuzatuv to'xtatildi.")


def ensure_task() -> None:
    global _task
    if STATE.get("enabled") and (_task is None or _task.done()):
        _task = asyncio.create_task(poller())


@app.on_event("startup")
async def _startup() -> None:
    if STATE.get("enabled"):
        ensure_task()


# ---------------------------------------------------------------- pages

PAGE = """<!doctype html>
<html lang="uz"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Uzum FBO timeslot boti</title>
<style>
:root{--bg:#0f1115;--card:#171a21;--bd:#262a33;--tx:#e6e8ec;--mut:#8b93a3;--acc:#7c5cff;--ok:#2ecc71;--bad:#ff5c5c}
*{box-sizing:border-box}
body{margin:0;font:15px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--tx)}
.wrap{max-width:960px;margin:0 auto;padding:24px 16px}
h1{font-size:22px;margin:0 0 4px}
.sub{color:var(--mut);margin-bottom:20px;font-size:13px}
.card{background:var(--card);border:1px solid var(--bd);border-radius:12px;padding:16px;margin-bottom:14px}
.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center}
label{display:block;font-size:12px;color:var(--mut);margin-bottom:4px}
input,textarea,select{width:100%;background:#0c0e12;border:1px solid var(--bd);color:var(--tx);
 border-radius:8px;padding:9px 10px;font-size:14px}
textarea{min-height:110px;font-family:ui-monospace,Consolas,monospace;font-size:12px}
button{background:var(--acc);border:0;color:#fff;border-radius:8px;padding:10px 16px;font-size:14px;cursor:pointer;font-weight:600}
button.sec{background:#2a2f3a}
button:disabled{opacity:.5;cursor:not-allowed}
.g{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px}
.k{background:#0c0e12;border:1px solid var(--bd);border-radius:8px;padding:10px}
.k .t{font-size:11px;color:var(--mut);text-transform:uppercase;letter-spacing:.06em}
.k .v{font-size:16px;font-weight:600;margin-top:4px}
.ok{color:var(--ok)}.bad{color:var(--bad)}
table{width:100%;border-collapse:collapse;font-size:14px}
td,th{padding:8px;border-bottom:1px solid var(--bd);text-align:left}
pre{background:#0c0e12;border:1px solid var(--bd);border-radius:8px;padding:10px;overflow:auto;
 max-height:260px;font-size:12px;white-space:pre-wrap;margin:0}
.hint{font-size:13px;color:var(--mut);margin-top:6px}
code{background:#0c0e12;padding:1px 5px;border-radius:4px}
</style></head><body><div class="wrap">
<h1>Uzum FBO timeslot boti</h1>
<div class="sub">Postavka (nakladnaya) uchun eng yaqin ochilgan vaqtni avtomatik band qiladi.</div>

<div class="card">
  <div class="g">
    <div class="k"><div class="t">Holat</div><div class="v" id="st">-</div></div>
    <div class="k"><div class="t">Oxirgi so'rov</div><div class="v" id="lp">-</div></div>
    <div class="k"><div class="t">HTTP</div><div class="v" id="hs">-</div></div>
    <div class="k"><div class="t">Band qilingan</div><div class="v ok" id="bk">-</div></div>
  </div>
  <div class="hint" id="err"></div>
</div>

<div class="card">
  <b>1. Uzumga ulanish</b>
  <div class="hint">Serverda brauzer ochilmaydi. Ikkita usul:</div>
  <div class="hint" style="margin-top:8px">
    <b>A.</b> Kompyuteringizda <code>uzum-bot.exe token</code> yoki <code>python bot.py token</code>
    bajariladi -> brauzer ochiladi -> kiriladi -> chiqadigan matn shu yerga tushiriladi.<br>
    <b>B.</b> O'zingizni brauzerida: <code>F12</code> -> Application -> Local Storage ->
    <code>seller.uzum.uz</code> -> <code>state</code> -> <code>user.tokens</code> nusxalash.
  </div>
  <div style="margin-top:12px">
    <label>Sesiya (JSON)</label>
    <textarea id="sess" placeholder='{"access":"eyJ...","refresh":"...","shop_id":123}'></textarea>
  </div>
  <div class="row" style="margin-top:10px">
    <button onclick="saveSession()">Saqlash</button>
    <span class="hint" id="sessmsg"></span>
  </div>
</div>

<div class="card">
  <b>2. Sozlamalar</b>
  <div class="g" style="margin-top:10px">
    <div><label>shop_id</label><input id="shop_id"></div>
    <div><label>invoice_ids (JSON array)</label><input id="invoice_ids" placeholder="[]"></div>
    <div><label>stock_id</label><input id="stock_id"></div>
    <div><label>pool_source</label><input id="pool_source"></div>
    <div><label>poll_seconds</label><input id="poll_seconds" type="number"></div>
    <div><label>auto_book</label><select id="auto_book"><option value="true">true</option><option value="false">false</option></select></div>
    <div><label>Telegram bot token</label><input id="telegram_bot_token"></div>
    <div><label>Telegram chat id</label><input id="telegram_chat_id"></div>
  </div>
  <div class="row" style="margin-top:12px">
    <button class="sec" onclick="saveCfg()">Sozlamalarni saqlash</button>
    <button id="startBtn" onclick="act('start')">START</button>
    <button id="stopBtn" class="sec" onclick="act('stop')">STOP</button>
    <span class="hint" id="cfgmsg"></span>
  </div>
</div>

<div class="card">
  <b>Hozirgi slotlar</b>
  <table id="slots"><thead><tr><th>#</th><th>Boshlanish</th><th>Tugash</th></tr></thead><tbody></tbody></table>
</div>

<div class="card"><b>Jurnal</b><pre id="log">-</pre></div>
</div>

<script>
async function j(u,o){const r=await fetch(u,Object.assign({headers:{'Content-Type':'application/json'}},o||{}));
  return r.json().catch(()=>({}));}
async function refresh(){
  const s=await j('/api/status');
  document.getElementById('st').textContent = s.enabled ? (s.running?'ISHLAYAPTID':'YOQILGAN') : 'OCHIQ';
  document.getElementById('st').className = 'v ' + (s.enabled?'ok':'');
  document.getElementById('lp').textContent = s.last_poll||'-';
  document.getElementById('hs').textContent = s.last_status==null?'-':s.last_status;
  document.getElementById('bk').textContent = s.booked||'yo\'q';
  document.getElementById('err').textContent = s.last_error||'';
  document.getElementById('err').className = s.last_error?'hint bad':'hint';
  const tb=document.querySelector('#slots tbody'); tb.innerHTML='';
  (s.slots||[]).forEach((x,i)=>{const tr=document.createElement('tr');
    tr.innerHTML='<td>'+(i+1)+'</td><td>'+x.from+'</td><td>'+x.to+'</td>';tb.appendChild(tr);});
  document.getElementById('log').textContent = (s.log||[]).join('\\n') || '-';
  if(s.session) document.getElementById('sessmsg').textContent='Sesiya ulangan: shop_id='+(s.session.shop_id||'?');
  if(s.cfg){ for(const k of ['shop_id','invoice_ids','stock_id','pool_source','poll_seconds','auto_book','telegram_bot_token','telegram_chat_id']){
      const el=document.getElementById(k); if(el && document.getElementById(k).dataset.touched!=='1'){
        let v=s.cfg[k]; if(v===undefined||v===null)v=''; if(typeof v==='object')v=JSON.stringify(v); el.value=v; } } }
}
async function saveSession(){
  let v=document.getElementById('sess').value.trim(); let o;
  try{o=JSON.parse(v);}catch(e){alert('JSON noto\'g\'ri');return;}
  const r=await j('/api/session',{method:'POST',body:JSON.stringify(o)});
  document.getElementById('sessmsg').textContent = r.ok?'Saqlandi':'XATO: '+(r.error||'');
  refresh();
}
async function saveCfg(){
  const o={};
  for(const k of ['shop_id','invoice_ids','stock_id','pool_source','poll_seconds','auto_book','telegram_bot_token','telegram_chat_id']){
    let v=document.getElementById(k).value;
    if(k==='invoice_ids'){try{v=v?JSON.parse(v):[];}catch(e){alert('invoice_ids JSON emas');return;}}
    if(k==='poll_seconds') v=parseInt(v||'60',10);
    if(k==='auto_book') v=(v==='true');
    o[k]=v;
  }
  const r=await j('/api/config',{method:'POST',body:JSON.stringify(o)});
  document.getElementById('cfgmsg').textContent = r.ok?'Saqlandi':'XATO';
  refresh();
}
async function act(a){const r=await j('/api/'+a,{method:'POST'}); if(r.error)alert(r.error); refresh();}
document.querySelectorAll('input').forEach(el=>el.addEventListener('focus',()=>el.dataset.touched='1'));
refresh(); setInterval(refresh,3000);
</script></body></html>"""


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return PAGE


@app.get("/api/status")
def status() -> dict:
    return {
        "enabled": STATE["enabled"],
        "running": STATE["running"],
        "last_poll": STATE["last_poll"],
        "last_status": STATE["last_status"],
        "last_error": STATE["last_error"],
        "booked": STATE["booked"],
        "slots": STATE["slots"],
        "log": STATE["log"][-60:],
        "session": {"shop_id": get_session().get("shop_id")} if get_session() else None,
        "cfg": {k: get_cfg().get(k) for k in
                ["shop_id", "invoice_ids", "stock_id", "pool_source", "poll_seconds",
                 "auto_book", "telegram_bot_token", "telegram_chat_id"]},
    }


@app.post("/api/session")
async def set_session(req: Request) -> dict:
    body = await req.json()
    if not body.get("access"):
        return JSONResponse({"ok": False, "error": "access token yo'q"}, status_code=400)
    old = get_session()
    old.update(body)
    old["saved_at"] = dt.datetime.now().isoformat(timespec="seconds")
    save_session(old)
    if old.get("shop_id"):
        cfg = get_cfg()
        if not cfg.get("shop_id"):
            cfg["shop_id"] = old["shop_id"]
            core.save_config(cfg)
    log("Sesiya saqlandi.")
    return {"ok": True}


@app.post("/api/config")
async def set_config(req: Request) -> dict:
    cfg = get_cfg()
    body = await req.json()
    for k, v in body.items():
        cfg[k] = v
    if body.get("shop_id"):
        sess = get_session()
        if sess:
            sess["shop_id"] = body["shop_id"]
            save_session(sess)
    core.save_config(cfg)
    log("Sozlamalar saqlandi.")
    return {"ok": True}


@app.post("/api/start")
async def start() -> dict:
    if not get_session().get("access"):
        return {"ok": False, "error": "Avval sessiyani ulang"}
    STATE["enabled"] = True
    STATE["booked"] = None
    ensure_task()
    return {"ok": True}


@app.post("/api/stop")
async def stop() -> dict:
    STATE["enabled"] = False
    return {"ok": True}


def main() -> None:
    import uvicorn
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
