"""Data validation, local SQLite storage, shared feature and Telegram functions."""
from pathlib import Path
from contextlib import contextmanager
from datetime import datetime, timezone
from urllib.request import Request, urlopen
from urllib.parse import urlsplit
import json
import math
import re
import sqlite3
import time

BASE = Path(__file__).resolve().parent
DB = BASE / "data" / "readings.sqlite3"
MODEL = BASE / "models" / "cable_model.joblib"
CLASSES = ("NORMAL", "CABLE BREAKDOWN", "SUPPLY FAILURE")
STATUSES = CLASSES + ("VOLTAGE DROP", "SEVERE VOLTAGE DROP", "SENSOR CHECK", "INITIALIZING")
FEATURES = ("sending_voltage", "receiving_voltage", "signed_difference", "receiving_ratio")
SCHEMA = """
CREATE TABLE IF NOT EXISTS readings(
 id INTEGER PRIMARY KEY, recorded_at TEXT NOT NULL, boot_id TEXT NOT NULL,
 sample_id INTEGER NOT NULL, uptime_ms INTEGER NOT NULL, sending REAL NOT NULL,
 receiving REAL NOT NULL, status TEXT NOT NULL, candidate TEXT NOT NULL,
 buzzer INTEGER NOT NULL, affected_end TEXT NOT NULL, voltage_loss REAL NOT NULL,
 drop_percent REAL, label TEXT, session_id TEXT,
 UNIQUE(boot_id,sample_id)
);
CREATE TABLE IF NOT EXISTS alerts(
 id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, message TEXT NOT NULL,
 sent_at TEXT, attempts INTEGER NOT NULL DEFAULT 0, next_attempt REAL NOT NULL DEFAULT 0
);
"""
def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

@contextmanager
def connect(path=DB):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=5)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    try:
        with con:
            yield con
    finally:
        con.close()

def initialize(path=DB):
    with connect(path) as con:
        con.executescript(SCHEMA)

def features(v1, v2):
    return [v1, v2, v1-v2, v2/v1 if v1 >= 1.0 else 0.0]

def validate(d):
    if not isinstance(d, dict):
        raise ValueError("Invalid response")
    for key in ("sending", "receiving"):
        v = d.get(key)
        if type(v) not in (float, int) or not math.isfinite(v) or not 0 <= v <= 18:
            raise ValueError("Invalid sensor value")
    for key in ("sample_id", "uptime_ms"):
        if type(d.get(key)) is not int or not 0 <= d[key] <= 4294967295:
            raise ValueError("Invalid sample metadata")
    if not isinstance(d.get("boot_id"), str) or not re.fullmatch(r"[0-9a-fA-F]{1,8}", d["boot_id"]):
        raise ValueError("Invalid boot ID")
    if d.get("status") not in STATUSES or d.get("candidate") not in STATUSES:
        raise ValueError("Invalid state")
    if type(d.get("buzzer")) is not bool:
        raise ValueError("Invalid buzzer state")
    if d["buzzer"] != (d["status"] not in ("NORMAL", "INITIALIZING")):
        raise ValueError("Inconsistent buzzer state")
    return d

def get_reading(base_url):
    url = urlsplit(base_url)
    if url.scheme != "http" or not url.hostname or url.username or url.password or url.query or url.fragment or url.path not in ("", "/"):
        raise ValueError("ESP32_URL must be a base address such as http://192.168.1.105")
    request = Request(base_url.rstrip("/") + "/api/live", headers={"Cache-Control": "no-cache"})
    with urlopen(request, timeout=4) as response:
        return validate(json.loads(response.read(8192)))

def affected_end(d):
    """Identify the observed affected endpoint; not proof of an exact broken wire."""
    if d["sending"] < 1.0:
        return "BOTH ENDS / ADAPTER SUPPLY" if d["receiving"] < 1.0 else "SENSOR 1 / SENDING END (GPIO34)"
    ratio = d["receiving"] / d["sending"]
    if ratio < 0.1:
        return "SENSOR 2 / RECEIVING END (GPIO35) - POSSIBLE OPEN CABLE"
    if ratio < 0.85:
        return "SENSOR 2 / RECEIVING END (GPIO35) - LOW VOLTAGE"
    if ratio > 1.15:
        return "SENSOR 1 / SENSOR 2 - INCONSISTENT VOLTAGE"
    return "NONE - VOLTAGE PRESENT AT BOTH ENDS"

def format_alert(d):
    heading = "Cable recovered" if d["status"] == "NORMAL" else "CableGuard fault alert"
    loss = max(0.0, d["sending"]-d["receiving"])
    drop = f"{loss/d['sending']*100:.1f}%" if d["sending"] >= 1 else "N/A"
    if d["status"] == "CABLE BREAKDOWN":
        affected = "Sensor 2 (receiving end) voltage missing; possible open cable."
    elif d["status"] == "SUPPLY FAILURE":
        affected = "Both ends low; check adapter/supply."
    elif d["status"] == "SENSOR CHECK":
        affected = "Sensor 1 / Sensor 2 readings inconsistent; verify wiring."
    elif d["status"] == "NORMAL":
        affected = "Voltage present at both ends."
    else:
        affected = "Sensor 2 voltage low relative to Sensor 1."
    return (f"{heading}\nStatus: {d['status']}\nSending: {d['sending']:.2f} V\n"
            f"Receiving: {d['receiving']:.2f} V\nLoss: {loss:.2f} V ({drop})\n"
            f"Affected wire/end: {affected_end(d)}\n{affected}\n"
            f"Buzzer command: {'ON' if d['buzzer'] else 'OFF'}\n"
            f"Time (UTC): {utc_now()}\nLocation: not configured\nEducational DC prototype")

def store_reading(d, label=None, session=None, path=DB, queue_alerts=True):
    """Atomically deduplicate samples and enqueue confirmed state transitions."""
    validate(d)
    with connect(path) as con:
        con.execute("BEGIN IMMEDIATE")
        prior = con.execute("SELECT status FROM readings WHERE status != 'INITIALIZING' ORDER BY id DESC LIMIT 1").fetchone()
        cur = con.execute("""INSERT OR IGNORE INTO readings
          (recorded_at,boot_id,sample_id,uptime_ms,sending,receiving,status,candidate,buzzer,affected_end,voltage_loss,drop_percent,label,session_id)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (utc_now(),d["boot_id"],d["sample_id"],d["uptime_ms"],
            d["sending"],d["receiving"],d["status"],d["candidate"],int(d["buzzer"]),affected_end(d),
            max(0.0,d["sending"]-d["receiving"]),max(0.0,d["sending"]-d["receiving"])/d["sending"]*100 if d["sending"]>=1 else None,label,session))
        if cur.rowcount != 1:
            return False
        previous = prior["status"] if prior else None
        if (queue_alerts and d["status"] != "INITIALIZING" and d["status"] != previous
                and (previous is not None or d["status"] != "NORMAL")):
            con.execute("INSERT INTO alerts(created_at,message) VALUES(?,?)", (utc_now(),format_alert(d)))
    return True

def telegram_send(token, chat_id, message):
    if not token or not chat_id:
        raise ValueError("Telegram credentials missing")
    if not re.fullmatch(r"\d+:[A-Za-z0-9_-]+", token):
        raise ValueError("Invalid Telegram token format")
    # HTTPS with the default verified TLS context. Never log the token or URL.
    body = json.dumps({"chat_id": chat_id, "text": message}).encode()
    request = Request(f"https://api.telegram.org/bot{token}/sendMessage", data=body,
                      headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=10) as response:
        result = json.loads(response.read(65536))
    if result.get("ok") is not True:
        raise RuntimeError("Telegram rejected the message")

def deliver_one(token, chat_id, path=DB):
    """Only one alert worker should run; pending alerts survive restarts."""
    with connect(path) as con:
        row = con.execute("SELECT * FROM alerts WHERE sent_at IS NULL ORDER BY id LIMIT 1").fetchone()
    if not row or row["next_attempt"] > time.time():
        return None
    try:
        telegram_send(token, chat_id, row["message"])
    except Exception:
        attempts = row["attempts"] + 1
        with connect(path) as con:
            con.execute("UPDATE alerts SET attempts=?,next_attempt=? WHERE id=?",
                        (attempts,time.time()+min(300, 5 * 2**min(attempts,6)),row["id"]))
        return False
    with connect(path) as con:
        con.execute("UPDATE alerts SET sent_at=? WHERE id=?", (utc_now(),row["id"]))
    return True
