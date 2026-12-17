"""Firebase real-time dashboard, local SQLite logger, ML and Telegram worker."""
import csv
import io
import json
import os
import secrets
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, urlencode, quote
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from dotenv import load_dotenv
import joblib
from core import (BASE, DB, MODEL, CLASSES, FEATURES, initialize, connect, features,
                  get_reading, store_reading, deliver_one, utc_now, affected_end, validate)
from train_model import train, eligible_sessions, MIN_ROWS, MIN_SESSIONS

load_dotenv(BASE / ".env")
ESP32_URL = os.getenv("ESP32_URL", "http://192.168.1.105").strip()
SOURCE = os.getenv("DATA_SOURCE", "firebase").strip().lower()
FIREBASE_URL = os.getenv("FIREBASE_URL", "").strip().rstrip("/")
FIREBASE_API_KEY = os.getenv("FIREBASE_API_KEY", "").strip()
FIREBASE_EMAIL = os.getenv("FIREBASE_EMAIL", "").strip()
FIREBASE_PASSWORD = os.getenv("FIREBASE_PASSWORD", "")
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
CHAT = os.getenv("TELEGRAM_CHAT_ID", "").strip()
PORT = int(os.getenv("PORT", "8080"))
POLL = max(.5, min(5.0, float(os.getenv("POLL_SECONDS", "1"))))
FRESH_LIMIT = max(10.0, POLL*3+4)
CSRF = secrets.token_urlsafe(32)
lock = threading.RLock()
state = {"latest": None, "last_fresh": 0.0, "error": "Waiting for Firebase" if SOURCE == "firebase" else "Waiting for ESP32",
         "session": None, "session_notice": "", "training": False,
         "training_message": "", "telegram": "Waiting" if TOKEN and CHAT else "Not configured"}
model_cache = {"mtime": None, "bundle": None, "error": ""}
model_lock = threading.Lock()

class CloudError(Exception):
    """Only report sanitized, non-secret diagnostics."""

class FirebaseReader:
    """Authenticated REST reader; no Admin SDK / service account required."""
    def __init__(self):
        self.token = ""
        self.uid = ""
        self.expiry = 0.0
        self.last_auth_attempt = -float("inf")

    @staticmethod
    def parse_json(req):
        with urlopen(req, timeout=8) as response:
            payload = response.read(65537)
        if len(payload) > 65536:
            raise CloudError("Firebase reply unexpectedly large")
        return json.loads(payload)

    def auth(self):
        if self.token and time.monotonic() < self.expiry:
            return
        url = urlsplit(FIREBASE_URL)
        if (url.scheme != "https" or not url.hostname or url.username or url.password
                or url.path or url.query or url.fragment or url.port
                or not url.hostname.endswith((".firebaseio.com", ".firebasedatabase.app"))):
            raise CloudError("Set FIREBASE_URL to the HTTPS Realtime Database root in .env")
        if not all((FIREBASE_API_KEY, FIREBASE_EMAIL, FIREBASE_PASSWORD)):
            raise CloudError("Set FIREBASE_API_KEY, FIREBASE_EMAIL and FIREBASE_PASSWORD in .env")
        now = time.monotonic()
        if now-self.last_auth_attempt < 15:
            raise CloudError("Firebase sign-in retry pending; verify credentials")
        self.last_auth_attempt = now
        body = json.dumps({"email": FIREBASE_EMAIL, "password": FIREBASE_PASSWORD,
                           "returnSecureToken": True}).encode("utf-8")
        url = "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?" + urlencode({"key":FIREBASE_API_KEY})
        req = Request(url, data=body, headers={"Content-Type":"application/json"}, method="POST")
        try:
            reply = self.parse_json(req)
            token, uid = reply["idToken"], reply["localId"]
            if not isinstance(token, str) or not token or not isinstance(uid,str) or not uid:
                raise ValueError("Invalid auth reply")
            longevity = max(30, min(2700, int(reply["expiresIn"])-60))
            self.token, self.uid = token, uid
            self.expiry = time.monotonic()+longevity
        except Exception:
            self.token = ""
            raise CloudError("Firebase sign-in failed. Check API key, Email/Password provider and device account.") from None

    def read(self):
        self.auth()
        # The same Firebase Authentication account is configured in both files.
        # The token is never printed or sent to the browser.
        url = FIREBASE_URL + "/cableguard/" + quote(self.uid, safe="") + "/current.json?" + urlencode({"auth":self.token})
        try:
            d = self.parse_json(Request(url, headers={"Cache-Control":"no-cache"}))
        except HTTPError as exc:
            if exc.code == 401:
                self.token = ""
            raise CloudError(f"Firebase read rejected (HTTP {exc.code}); check database rules and URL") from None
        except Exception:
            raise CloudError("Firebase unavailable — check Internet and database URL") from None
        if d is None:
            raise CloudError("Firebase has no current reading yet — upload the ESP32 sketch and check its configuration")
        try:
            validate(d)
            ts = d.get("timestamp_ms")
            if type(ts) is not int or ts <= 0:
                raise ValueError("Invalid cloud timestamp")
            # Firebase server time prevents a saved old value from appearing live after restart.
            age = time.time()-ts/1000
            if age > FRESH_LIMIT or age < -60:
                raise CloudError("Firebase reading is stale — check ESP32 power/Internet and laptop clock")
        except CloudError:
            raise
        except Exception:
            raise CloudError("Invalid Firebase sensor data — check the uploaded sketch") from None
        return d

firebase_reader = FirebaseReader()

def read_live():
    if SOURCE == "firebase":
        return firebase_reader.read()
    if SOURCE == "local":
        return get_reading(ESP32_URL)
    raise CloudError("DATA_SOURCE must be firebase or local in .env")

def load_model():
    with model_lock:
        if not MODEL.exists():
            return None, "Not trained — collect labeled sessions first"
        try:
            mtime = MODEL.stat().st_mtime_ns
            if model_cache["mtime"] != mtime:
                bundle = joblib.load(MODEL)  # load only this locally trained file
                if tuple(bundle["features"]) != FEATURES or set(bundle["model"].classes_) != set(CLASSES):
                    raise ValueError("Model schema mismatch")
                model_cache.update(mtime=mtime,bundle=bundle,error="")
            return model_cache["bundle"], ""
        except Exception:
            model_cache.update(mtime=None,bundle=None,error="Model unavailable. Train again with current dependencies.")
            return None, model_cache["error"]

def predict(latest, fresh, bundle, error):
    if not fresh or not latest:
        return {"label": None, "reason": "Waiting for fresh sensor data"}
    if bundle is None:
        return {"label": None, "reason": error}
    if latest["status"] != latest["candidate"] or latest["status"] == "INITIALIZING":
        return {"label": None, "reason": "Waiting for stable voltage"}
    if latest["status"] not in CLASSES:
        return {"label": None, "reason": "Condition not covered by the three trained classes"}
    try:
        model = bundle["model"]
        x = [features(latest["sending"],latest["receiving"])]
        probabilities = model.predict_proba(x)[0]
        best = int(probabilities.argmax())
        label = str(model.classes_[best])
        return {"label": label, "score": float(probabilities[best]),
                "reason": "Agrees with rule" if label == latest["status"] else "Disagrees with rule — inspect hardware"}
    except Exception:
        return {"label": None, "reason": "Prediction failed — retrain model"}

def live_now():
    return state["latest"] is not None and time.monotonic()-state["last_fresh"] <= FRESH_LIMIT

def stop_session(reason):
    if state["session"]:
        state["session"] = None
        state["session_notice"] = reason

def collector():
    while True:
        start = time.monotonic()
        try:
            d = read_live()
            with lock:
                old = state["latest"]
                if old and old["boot_id"] != d["boot_id"]:
                    stop_session("ESP32 restarted. Start a new labeled session.")
                if state["session"] and not live_now():
                    stop_session("Connection became stale. Start a new session.")
                s = state["session"]
                # Human-confirmed label, never generated from the classifier.
                # Skip initial/transition samples and first two seconds of the session.
                active = s and time.monotonic() >= s["ready"] and d["status"] == d["candidate"] and d["status"] != "INITIALIZING"
                inserted = store_reading(d, s["label"] if active else None,
                                           s["id"] if active else None, queue_alerts=bool(TOKEN and CHAT))
                if inserted:
                    state["latest"] = dict(d, recorded_at=utc_now(), affected_end=affected_end(d), source=SOURCE)
                    state["last_fresh"] = time.monotonic()
                    state["error"] = ""
                    if active:
                        s["count"] += 1
                elif not live_now():
                    stop_session("No new samples. Start again after reconnection.")
                    state["error"] = "No new sensor samples"
        except Exception as exc:
            with lock:
                state["error"] = str(exc) if isinstance(exc, CloudError) else "Cannot read source — check ESP32, Wi-Fi and database settings"
                if not live_now():
                    stop_session("Connection lost. Start a new session after reconnection.")
        time.sleep(max(0.05, POLL-(time.monotonic()-start)))

def alert_worker():
    if not TOKEN or not CHAT:
        return
    while True:
        try:
            result = deliver_one(TOKEN, CHAT)
            if result is not None:
                with lock:
                    state["telegram"] = ("Last message sent at " + utc_now()) if result else "Delivery failed — queued retry"
        except Exception:
            with lock:
                state["telegram"] = "Alert worker error — retrying"
        time.sleep(2)

def training_worker():
    try:
        report = train()
        message = f"Training complete. Held-out session accuracy: {report['accuracy']*100:.1f}%."
    except Exception as e:
        message = str(e) if isinstance(e, ValueError) else "Training failed. Check dependencies and data."
    with lock:
        state["training"] = False
        state["training_message"] = message

def snapshot():
    with lock:
        fresh = live_now()
        latest = state["latest"]
        s = state["session"]
        info = {"data_source": SOURCE, "online": fresh, "latest": latest, "connection_message": state["error"],
                "session": {k: s[k] for k in ("id","label","count")} if s else None,
                "session_notice": state["session_notice"], "training": state["training"],
                "training_message": state["training_message"], "telegram": state["telegram"],
                "telegram_configured": bool(TOKEN and CHAT)}
    with connect() as con:
        history = [dict(r) for r in con.execute("SELECT recorded_at,sending,receiving,status FROM readings ORDER BY id DESC LIMIT 90")]
        counts = {r["label"]: r["n"] for r in con.execute("SELECT label,count(*) n FROM readings WHERE label IS NOT NULL GROUP BY label")}
        progress = {r["label"]: r["n"] for r in con.execute(
            "SELECT label,count(*) n FROM (SELECT label,session_id FROM readings WHERE label IS NOT NULL GROUP BY label,session_id HAVING count(*)>=?) GROUP BY label", (MIN_ROWS,))}
        stats = con.execute("SELECT count(*) n FROM readings").fetchone()["n"]
        pending = con.execute("SELECT count(*) n FROM alerts WHERE sent_at IS NULL").fetchone()["n"]
        events = [dict(r) for r in con.execute("SELECT created_at,message,sent_at,attempts FROM alerts ORDER BY id DESC LIMIT 8")]
    bundle, error = load_model()
    info.update(history=history[::-1], labeled_counts=counts, eligible_sessions=progress, total=stats,
                pending_alerts=pending, events=events, model_report=bundle["report"] if bundle else None,
                prediction=predict(latest, fresh, bundle, error), min_rows=MIN_ROWS,min_sessions=MIN_SESSIONS)
    return info

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, body, content_type="application/json; charset=utf-8", status=200, filename=None):
        if not isinstance(body,bytes):
            body = json.dumps(body,allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type",content_type)
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; frame-ancestors 'none'")
        if filename:
            self.send_header("Content-Disposition",f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def safe_host(self):
        return self.headers.get("Host") in (f"127.0.0.1:{PORT}",f"localhost:{PORT}")

    def do_GET(self):
        if not self.safe_host():
            return self.reply({"error":"Invalid host"},status=403)
        path = urlsplit(self.path).path
        try:
            if path == "/api/state":
                data = snapshot()
                data["csrf"] = CSRF
                return self.reply(data)
            if path == "/api/export":
                output = io.StringIO()
                with connect() as con:
                    cur = con.execute("SELECT * FROM readings ORDER BY id")
                    writer = csv.writer(output)
                    writer.writerow([col[0] for col in cur.description])
                    writer.writerows(cur)
                return self.reply(output.getvalue().encode("utf-8"),"text/csv; charset=utf-8",filename="cable_readings.csv")
            files = {"/":("index.html","text/html"),"/style.css":("style.css","text/css"),"/dashboard.js":("dashboard.js","text/javascript")}
            if path in files:
                name,mime = files[path]
                return self.reply((BASE/"web"/name).read_bytes(),mime+"; charset=utf-8")
            return self.reply({"error":"Not found"},status=404)
        except (BrokenPipeError,ConnectionResetError):
            return
        except Exception:
            return self.reply({"error":"Dashboard request failed"},status=500)

    def do_POST(self):
        if not self.safe_host() or self.headers.get("X-CableGuard-Token") != CSRF:
            return self.reply({"error":"Unauthorized"},status=403)
        try:
            size = int(self.headers.get("Content-Length","0"))
            if size < 0 or size > 2048:
                return self.reply({"error":"Invalid data length"},status=400)
            data = json.loads(self.rfile.read(size) or b"{}")
            if not isinstance(data,dict):
                raise ValueError("Invalid request")
            with lock:
                if self.path == "/api/session/start":
                    if state["training"] or state["session"] or not live_now():
                        raise ValueError("Stop current session/training and ensure ESP32 is online.")
                    label = data.get("label")
                    if label not in CLASSES:
                        raise ValueError("Choose a verified physical condition.")
                    state["session"] = {"id":uuid.uuid4().hex,"label":label,"count":0,"ready":time.monotonic()+2}
                    state["session_notice"] = "Recording after a 2-second settling period."
                elif self.path == "/api/session/stop":
                    stop_session("Session stopped. Restore or change the physical condition before starting another.")
                elif self.path == "/api/train":
                    if state["training"] or state["session"]:
                        raise ValueError("Stop the recording session before training.")
                    state["training"] = True
                    state["training_message"] = "Training on real labeled sessions..."
                    threading.Thread(target=training_worker,daemon=True).start()
                else:
                    return self.reply({"error":"Not found"},status=404)
            return self.reply({"ok":True})
        except (ValueError,TypeError):
            return self.reply({"error":"Invalid request or action unavailable. Check the live state and stop recording before training."},status=400)

def main():
    initialize()
    server = ThreadingHTTPServer(("127.0.0.1",PORT),Handler)
    threading.Thread(target=collector,daemon=True).start()
    threading.Thread(target=alert_worker,daemon=True).start()
    print(f"CableGuard dashboard: http://127.0.0.1:{PORT}")
    print("Data source: Firebase Realtime Database" if SOURCE == "firebase" else f"ESP32 local data source: {ESP32_URL}")
    print("Telegram: " + ("configured" if TOKEN and CHAT else "not configured"))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped")
    finally:
        server.server_close()

if __name__ == "__main__":
    main()
