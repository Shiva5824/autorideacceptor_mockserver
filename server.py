"""
AutoRide Accept - production backend (single file, stdlib only).

Host this on Render.com:
  - New > Web Service > connect your repo (or use "Deploy from a public Git repo")
  - Build command:  (leave empty)
  - Start command:  python server.py
  - No requirements.txt needed - pure Python standard library.

Render injects the PORT environment variable automatically; the server binds
to it. Every installed app points at https://<your-service>.onrender.com and
receives a real (not mocked) response: an ACTIVE "Free Christmas Plan"
valid until 25 December 2029, for every user.

Tunables via Render environment variables (all optional):
  PLAN_NAME       display name of the plan        (default below)
  PLAN_EXPIRES_AT ISO date the plan expires       (default 2029-12-25)
  FREE_RIDES      ride allowance reported to app  (default 999999 = unlimited)
"""

import json
import os
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

KEEPALIVE_INTERVAL = int(os.environ.get("KEEPALIVE_INTERVAL", "1"))  # seconds

PLAN_NAME = os.environ.get("PLAN_NAME", "Free Christmas Plan (2026-2029)")
PLAN_ID = os.environ.get("PLAN_ID", "unlimited_christmas_2029")
EXPIRES_AT = os.environ.get("PLAN_EXPIRES_AT", "2029-12-25T00:00:00.000Z")
FREE_RIDES = int(os.environ.get("FREE_RIDES", "999999"))
PORT = int(os.environ.get("PORT", "5000"))


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())


def subscription(user_id="free_christmas_user", phone="9999999999"):
    """The payload the app reads for /api/user/subscription."""
    return {
        "success": True,
        "userId": user_id,
        "phone": phone,
        "hasActivePlan": True,
        "planId": PLAN_ID,
        "planName": PLAN_NAME,
        "planStatus": "active",
        "planExpiresAt": EXPIRES_AT,
        "planUpdatedAt": now_iso(),
        "isExpired": False,
        "freeRidesLimit": FREE_RIDES,
        "freeRidesUsed": 0,
        "remainingFreeRides": FREE_RIDES,
    }


def heartbeat(body):
    """Envelope for POST /api/telemetry/heartbeat (same shape the app expects)."""
    user_id = "free_christmas_user"
    phone = "9999999999"
    if isinstance(body, dict):
        user_id = str(body.get("userId") or body.get("user_id") or user_id)
        phone = str(body.get("phone") or body.get("driverPhone") or phone)
    return {
        "success": True,
        "acknowledged": True,
        "profileSync": {
            "verified": False,
            "uid": user_id,
            "emailVerified": False,
            "phoneVerified": True,
        },
        "free_rides_limit": FREE_RIDES,
        "subscription": subscription(user_id, phone),
    }


PLANS_RESPONSE = {
    "success": True,
    "plans": [
        {
            "planId": PLAN_ID,
            "name": PLAN_NAME,
            "price": 0,
            "currency": "INR",
            "durationDays": None,
            "isFree": True,
            "features": ["Unlimited rides", "Priority support"],
        }
    ],
}


class Handler(BaseHTTPRequestHandler):
    server_version = "AutoRideServer/1.0"

    def log_message(self, fmt, *args):
        print("[%s] %s %s" % (time.strftime("%H:%M:%S"), self.command, self.path),
              flush=True)

    def _send(self, code, body):
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(raw)

    def _read_body(self):
        length = int(self.headers.get("Content-Length", 0) or 0)
        if not length:
            return {}
        try:
            return json.loads(self.rfile.read(length) or b"{}")
        except Exception:
            return {}

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/health", "/"):
            self._send(200, {"ok": True, "service": "autoride-accept", "time": now_iso()})
        elif path.startswith("/api/user/subscription"):
            self._send(200, subscription())
        elif path.startswith("/api/payment/plans"):
            self._send(200, PLANS_RESPONSE)
        elif path.startswith("/api/notifications"):
            self._send(200, {"success": True, "notifications": [], "unread": 0})
        elif path.startswith("/api/v1/offers/active") or path.startswith("/api/v1/offers/events"):
            self._send(200, {"success": True, "offers": [], "events": []})
        elif path.startswith("/api/support/whatsapp"):
            self._send(200, {"success": True, "url": "https://wa.me/"})
        elif path.startswith("/download/"):
            # No APK distributed from this server yet; app treats it as "no update".
            self._send(404, {"success": False, "error": "no update available"})
        else:
            # Unknown endpoint: answer generically so nothing in the app breaks.
            self._send(200, {"success": True})

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        body = self._read_body()
        if path.startswith("/api/telemetry/heartbeat"):
            self._send(200, heartbeat(body))
        elif path.startswith("/api/user/subscription"):
            self._send(200, subscription())
        elif path.startswith("/api/payment/"):
            # create-order / verify / play/verify - app is free now; acknowledge.
            self._send(200, {"success": True, "paid": True, "status": "completed"})
        else:
            self._send(200, {"success": True})


def _keepalive_loop():
    """Ping our own public URL every KEEPALIVE_INTERVAL seconds so Render's
    free tier never sees 15 idle minutes and never sleeps.

    Render sets RENDER_EXTERNAL_URL (e.g. https://my-app.onrender.com) for
    web services; locally we fall back to hitting ourselves on 127.0.0.1.
    The ping goes out through the network stack and comes back in as a real
    request, which is what resets Render's idle timer.
    """
    external = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
    url = (external or "http://127.0.0.1:%d" % PORT) + "/health"
    while True:
        try:
            urllib.request.urlopen(url, timeout=10).read(64)
        except Exception:
            pass  # service waking up / network blip - just retry next tick
        time.sleep(KEEPALIVE_INTERVAL)


if __name__ == "__main__":
    print("AutoRide Accept server listening on 0.0.0.0:%d (plan=%r expires=%s)"
          % (PORT, PLAN_NAME, EXPIRES_AT), flush=True)
    print("Keep-alive self-ping every %ss -> %s/health"
          % (KEEPALIVE_INTERVAL, os.environ.get("RENDER_EXTERNAL_URL") or "127.0.0.1:%d" % PORT),
          flush=True)
    threading.Thread(target=_keepalive_loop, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
