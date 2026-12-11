"""Web dashboard: ./jarvis --dashboard  ->  http://127.0.0.1:8765

A small local server. The page polls it for state and events, and sends chat,
voice and approval requests back. Only this computer can reach it: it binds to
127.0.0.1, checks the Host header (blocks DNS rebinding) and requires a secret
token that only the served page knows (blocks other websites calling the API).
"""
import datetime as dt
import json
import queue
import secrets
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import psutil

import config
import voice
from brain import Brain
from tools import registry, memory, reminders, web
from tools import pc, email_tools, calendar_tools  # noqa: F401  (registers their tools)

HOST = "127.0.0.1"
PORT = config.DASHBOARD_PORT
TOKEN = secrets.token_urlsafe(24)
PAGE = config.ROOT / "dashboard" / "index.html"
BOOT_TIME = psutil.boot_time()


class Hub:
    """Shared state between the web server, the worker and the reminder thread."""

    def __init__(self, speak=True):
        self.lock = threading.Lock()
        self.events, self.next_id = [], 1
        self.status = "idle"            # idle | listening | thinking
        self.speaking = False
        self.speak = speak
        self.pending = None             # approval waiting for the user
        self._decision, self._decided = False, threading.Event()
        self.tasks = queue.Queue()
        self.brain = Brain()
        self._weather = (0.0, None)
        self._calendar = (0.0, None)
        self._net = (time.time(), psutil.net_io_counters())

    # ---- events shown in the chat feed ----
    def emit(self, kind, **data):
        with self.lock:
            self.events.append({"id": self.next_id, "kind": kind,
                                "time": dt.datetime.now().strftime("%H:%M:%S"), **data})
            self.next_id += 1
            self.events = self.events[-400:]

    def events_after(self, after):
        with self.lock:
            return [e for e in self.events if e["id"] > after]

    def say(self, text):
        self.emit("jarvis", text=text)
        if self.speak:
            self.speaking = True
            try:
                voice.speak(text)
            finally:
                self.speaking = False

    # ---- approvals (called from the worker thread, answered from the page) ----
    def confirm(self, description):
        self._decided.clear()
        self._decision = False
        self.pending = {"id": secrets.token_hex(4), "text": description}
        self.emit("confirm", text=description)
        if self.speak:
            threading.Thread(target=voice.speak, daemon=True,
                             args=("I need your approval on the dashboard.",)).start()
        answered = self._decided.wait(timeout=180)
        approved = answered and self._decision
        self.pending = None
        self.emit("system", text="Approved." if approved else
                  ("Declined." if answered else "No answer in 3 minutes: declined."))
        return approved

    def decide(self, cid, approve):
        if self.pending and self.pending["id"] == cid:
            self._decision = bool(approve)
            self._decided.set()
            return True
        return False

    # ---- one request at a time goes to the brain ----
    def worker(self):
        while True:
            kind, text = self.tasks.get()
            try:
                if kind == "listen":
                    self.status = "listening"
                    text = voice.listen()
                    if not text:
                        self.emit("system", text="I didn't hear anything.")
                        continue
                self.emit("user", text=text, voice=(kind == "listen"))
                self.status = "thinking"
                reply = self.brain.ask(text, on_tool=lambda n, a: self.emit("tool", name=n, args=a))
                self.status = "idle"
                self.say(reply)
            except Exception as e:
                self.emit("error", text=f"{type(e).__name__}: {e}")
            finally:
                self.status = "idle"

    # ---- data for the panels ----
    def stats(self):
        now, net = time.time(), psutil.net_io_counters()
        t0, net0 = self._net
        self._net = (now, net)
        dt_s = max(now - t0, 0.1)
        bat = psutil.sensors_battery()
        vm = psutil.virtual_memory()
        du = psutil.disk_usage("/")
        return {
            "cpu": psutil.cpu_percent(interval=None),
            "ram": vm.percent, "ram_used_gb": round(vm.used / 1e9, 1), "ram_total_gb": round(vm.total / 1e9, 1),
            "disk": du.percent, "disk_free_gb": round(du.free / 1e9, 1),
            "battery": round(bat.percent) if bat else None,
            "charging": bat.power_plugged if bat else None,
            "net_down_kbs": round((net.bytes_recv - net0.bytes_recv) / dt_s / 1024, 1),
            "net_up_kbs": round((net.bytes_sent - net0.bytes_sent) / dt_s / 1024, 1),
            "uptime_s": int(now - BOOT_TIME),
            "cores": psutil.cpu_count(),
        }

    def weather(self):
        t, data = self._weather
        if data is None or time.time() - t > 900:
            try:
                data = web.get_weather()
            except Exception as e:
                data = f"Weather unavailable: {e}"
            self._weather = (time.time(), data)
        return data

    def calendar(self, fresh=False):
        t, data = self._calendar
        if fresh or data is None or time.time() - t > 300:
            if not calendar_tools.is_connected():
                data = {"connected": False, "events": []}
            else:
                try:
                    data = {"connected": True, "events": calendar_tools.upcoming(days=7, limit=25)}
                except Exception as e:
                    data = {"connected": True, "events": [], "error": str(e)}
            self._calendar = (time.time(), data)
        return data

    def state(self):
        rem = reminders.list_reminders()
        todos = reminders.list_todos()
        return {
            "status": "speaking" if self.speaking and self.status == "idle" else self.status,
            "queued": self.tasks.qsize(),
            "speak": self.speak,
            "pending": self.pending,
            "model": config.LLM_MODEL,
            "user": config.USER_NAME,
            "tools": len(registry.TOOLS),
            "email_ready": bool(config.EMAIL_ADDRESS and config.EMAIL_APP_PASSWORD),
            "stats": self.stats(),
            "reminders": rem if isinstance(rem, list) else [],
            "todos": todos if isinstance(todos, list) else [],
            "memory": memory.load_facts(),
        }


hub: Hub = None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _host_ok(self):
        return self.headers.get("Host", "") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    def _authed(self):
        return self._host_ok() and secrets.compare_digest(self.headers.get("X-Jarvis-Token", ""), TOKEN)

    def _send(self, body, ctype="application/json", code=200):
        data = body if isinstance(body, bytes) else json.dumps(body, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/" and self._host_ok():
            html = PAGE.read_text(encoding="utf-8").replace("__JARVIS_TOKEN__", TOKEN)
            return self._send(html.encode(), "text/html; charset=utf-8")
        if not self._authed():
            return self._send({"error": "forbidden"}, code=403)
        if url.path == "/api/state":
            return self._send(hub.state())
        if url.path == "/api/events":
            try:
                after = int(parse_qs(url.query).get("after", ["0"])[0])
            except ValueError:
                after = 0
            return self._send(hub.events_after(after))
        if url.path == "/api/weather":
            return self._send({"weather": hub.weather()})
        if url.path == "/api/calendar":
            return self._send(hub.calendar(fresh="fresh=1" in (url.query or "")))
        self._send({"error": "not found"}, code=404)

    def do_POST(self):
        if not self._authed():
            return self._send({"error": "forbidden"}, code=403)
        length = int(self.headers.get("Content-Length") or 0)
        if length > 100_000:
            return self._send({"error": "too large"}, code=413)
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._send({"error": "bad json"}, code=400)
        path = urlparse(self.path).path
        text = str(data.get("text", "")).strip()

        if path == "/api/chat" and text:
            hub.tasks.put(("chat", text[:4000]))
        elif path == "/api/listen":
            hub.tasks.put(("listen", ""))
        elif path == "/api/confirm":
            return self._send({"ok": hub.decide(data.get("id"), data.get("approve") is True)})
        elif path == "/api/speak":
            hub.speak = bool(data.get("on"))
        elif path == "/api/todo/add" and text:
            reminders.add_todo(text[:300])
        elif path == "/api/todo/done":
            reminders.complete_todo(str(data.get("id", "")))
        elif path == "/api/reminder/cancel":
            reminders.cancel_reminder(str(data.get("id", "")))
        elif path == "/api/memory/forget" and text:
            memory.forget(text)
        elif path == "/api/reset":
            hub.brain.history.clear()
            hub.emit("system", text="Conversation cleared. Memory is kept.")
        else:
            return self._send({"error": "not found"}, code=404)
        self._send({"ok": True})


def run(speak=True, open_browser=True):
    global hub
    hub = Hub(speak=speak)
    registry.confirm_handler = hub.confirm
    reminders.start_scheduler(lambda text: hub.say(f"⏰ {text}"))
    threading.Thread(target=hub.worker, daemon=True).start()
    psutil.cpu_percent(interval=None)  # prime the CPU meter

    try:
        server = ThreadingHTTPServer((HOST, PORT), Handler)
    except OSError as e:
        raise SystemExit(f"Can't start the dashboard on port {PORT}: {e}. "
                         f"Is Jarvis already running? Or set DASHBOARD_PORT in .env.")
    server.daemon_threads = True
    url = f"http://127.0.0.1:{PORT}/"
    print(f"\033[96mJ.A.R.V.I.S. dashboard online:\033[0m {url}   (Ctrl+C to stop)")
    hub.emit("system", text=f"Systems online. {len(registry.TOOLS)} abilities loaded.")
    if open_browser:
        threading.Timer(0.6, webbrowser.open, args=(url,)).start()
    threading.Thread(target=hub.say, daemon=True,
                     args=(f"Online and at your service{', ' + config.USER_NAME if config.USER_NAME else ''}.",)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
    finally:
        server.server_close()
