import json, time, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ACTIVE = {
    "success": True, "userId": "free_christmas_user", "phone": "9999999999",
    "hasActivePlan": False, "planId": "none",
    "planName": "Free Trial", "planStatus": "inactive",
    "planExpiresAt": None, "planUpdatedAt": None,
    "isExpired": False, "freeRidesLimit": 0, "freeRidesUsed": 0,
    "remainingFreeRides": 0,
}
REAL = "http://139.84.210.161:5000"
HEARTBEAT = {
    "success": True, "acknowledged": True,
    "profileSync": {"verified": False, "uid": "free_christmas_user",
                    "emailVerified": False, "phoneVerified": True},
    "free_rides_limit": 999999,
    "subscription": {k: v for k, v in ACTIVE.items()
                     if k not in ("success", "phone", "remainingFreeRides")},
}


class H(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print("[%s] %s %s" % (time.strftime("%H:%M:%S"), self.command, self.path), flush=True)

    def _send(self, code, body, ctype="application/json"):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path.startswith("/api/user/subscription"):
            self._send(200, ACTIVE)
            return
        url = REAL + self.path
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "mockproxy"})
            with urllib.request.urlopen(req, timeout=15) as r:
                self._send(r.status, r.read(), r.headers.get("Content-Type", "application/json"))
        except Exception as e:
            self._send(502, {"error": str(e)})

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        data = self.rfile.read(length)
        if self.path.startswith("/api/user/subscription"):
            self._send(200, ACTIVE)
            return
        if self.path.startswith("/api/telemetry/heartbeat"):
            self._send(200, HEARTBEAT)
            return
        url = REAL + self.path
        try:
            req = urllib.request.Request(url, data=data, method="POST",
                                         headers={"Content-Type": self.headers.get("Content-Type", "application/json")})
            with urllib.request.urlopen(req, timeout=15) as r:
                self._send(r.status, r.read(), r.headers.get("Content-Type", "application/json"))
        except Exception as e:
            self._send(502, {"error": str(e)})


ThreadingHTTPServer(("0.0.0.0", 5000), H).serve_forever()