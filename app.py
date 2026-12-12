#!/usr/bin/env python3
"""Máy chủ cho web Ghi chú. Chỉ dùng thư viện chuẩn của Python (>= 3.9).

Chạy:   python app.py
Mở:     http://localhost:8000

Tùy chọn:
  --app                 mở thành cửa sổ ứng dụng (cần Chrome hoặc Edge), dùng chung dữ liệu với bản web
  --own-profile         (cùng --app) dùng hồ sơ riêng thay vì hồ sơ trình duyệt hiện tại
  --host 0.0.0.0        cho phép thiết bị khác trong cùng mạng (WiFi nhà) truy cập
  --port 8000
  GOOGLE_CLIENT_ID=...  (biến môi trường) bật nút đăng nhập Google

Máy chủ KHÔNG lưu thông tin người dùng. Nó chỉ lưu các ghi chú mà bạn
chủ động bật "Chia sẻ", theo mã nhóm gia đình, trong data/families.json.

Ở chế độ --app: đóng cửa sổ là máy chủ tự tắt sau vài giây.
"""
import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
STORE = DATA / "families.json"
MAX_BODY = 25 * 1024 * 1024
LOCK = threading.Lock()
# Dự phòng: giây không nhận được tín hiệu nào từ cửa sổ (vd. trình duyệt bị tắt đột ngột) thì tự tắt
IDLE_LIMIT = int(os.environ.get("GHICHU_IDLE", 150))
# Sau khi cửa sổ cuối cùng báo "đã đóng", chờ chừng này giây (phòng trường hợp chỉ tải lại trang) rồi tắt
CLOSE_GRACE = float(os.environ.get("GHICHU_GRACE", 6))
ROUTE = re.compile(r"/api/family/([a-z0-9_-]{6,64})")
CLIENT_ID = re.compile(r"[a-z0-9]{6,40}")
AUTO_QUIT = False  # chỉ bật khi chạy với --app

# Mã JS được chèn vào mọi trang HTML ở chế độ --app:
# báo "còn mở" định kỳ và báo "đã đóng" ngay khi cửa sổ/tab bị tắt.
GUARD_JS = """
(function () {
  var id = Math.random().toString(36).slice(2) + Date.now().toString(36);
  var q = '?id=' + id;
  function ping() {
    try { fetch('/api/ping' + q, {cache: 'no-store', keepalive: true}).catch(function () {}); } catch (e) {}
  }
  ping();
  setInterval(ping, 10000);
  window.addEventListener('pageshow', ping);
  window.addEventListener('pagehide', function () {
    try { navigator.sendBeacon('/api/bye' + q); } catch (e) {}
  });
})();
"""


class Presence:
    """Theo dõi các cửa sổ đang mở trang để biết lúc nào nên tắt máy chủ."""

    def __init__(self):
        self.lock = threading.Lock()
        self.clients = {}            # id cửa sổ -> lần cuối nhận tín hiệu
        self.last_seen = time.time()  # lần cuối nhận tín hiệu từ bất kỳ trang nào
        self.empty_since = None      # lúc cửa sổ cuối cùng báo đóng

    def ping(self, cid=None):
        now = time.time()
        with self.lock:
            self.last_seen = now
            self.empty_since = None
            if cid:
                self.clients[cid] = now

    def bye(self, cid=None):
        with self.lock:
            self.clients.pop(cid, None)
            if not self.clients:
                self.empty_since = time.time()

    def should_quit(self):
        now = time.time()
        with self.lock:
            stale = [k for k, t in self.clients.items() if now - t > IDLE_LIMIT]
            for k in stale:  # cửa sổ bị tắt đột ngột nên không kịp báo
                del self.clients[k]
            if stale and not self.clients and self.empty_since is None:
                self.empty_since = now
            if self.clients:
                return False
            if self.empty_since is not None:
                return now - self.empty_since >= CLOSE_GRACE
            return now - self.last_seen > IDLE_LIMIT  # chưa có cửa sổ nào kết nối được


PRESENCE = Presence()


def client_id(url):
    cid = (parse_qs(url.query).get("id") or [""])[0].lower()
    return cid if CLIENT_ID.fullmatch(cid) else None


def load_store():
    try:
        return json.loads(STORE.read_text("utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_store(db):
    DATA.mkdir(exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=DATA, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False)
    os.replace(tmp, STORE)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(ROOT / "static"), **k)

    def log_message(self, fmt, *args):
        # Tín hiệu "còn mở" gửi liên tục, không in ra màn hình cho đỡ rối
        if getattr(self, "path", "").startswith(("/api/ping", "/api/bye")):
            return
        super().log_message(fmt, *args)

    def send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def end_headers(self):
        # Không cho trình duyệt/ứng dụng giữ bản cũ: luôn nhận giao diện mới nhất
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def send_html_with_guard(self):
        """Gửi trang HTML kèm mã báo 'còn mở/đã đóng'. Trả False nếu không phải trang HTML."""
        p = self.translate_path(self.path)
        if os.path.isdir(p):
            if not urlsplit(self.path).path.endswith("/"):
                return False  # để lớp cha tự chuyển hướng
            p = os.path.join(p, "index.html")
        if not (p.lower().endswith((".html", ".htm")) and os.path.isfile(p)):
            return False
        try:
            html = Path(p).read_text("utf-8")
        except (OSError, UnicodeDecodeError):
            return False
        tag = f"<script>{GUARD_JS}</script>"
        i = html.lower().rfind("</body>")
        html = html + tag if i == -1 else html[:i] + tag + html[i:]
        body = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        return True

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/api/ping":
            PRESENCE.ping(client_id(url))
            return self.send_json({"ok": True})
        if url.path == "/api/config":
            return self.send_json({"google_client_id": os.environ.get("GOOGLE_CLIENT_ID", "")})
        if AUTO_QUIT and self.send_html_with_guard():
            return
        super().do_GET()

    def do_POST(self):
        url = urlsplit(self.path)
        if url.path == "/api/bye":  # cửa sổ vừa đóng (hoặc tải lại)
            PRESENCE.bye(client_id(url))
            return self.send_json({"ok": True})
        m = ROUTE.fullmatch(unquote(url.path).lower())
        if not m:
            return self.send_json({"error": "not found"}, 404)
        size = int(self.headers.get("Content-Length") or 0)
        if size > MAX_BODY:
            return self.send_json({"error": "quá lớn"}, 413)
        try:
            req = json.loads(self.rfile.read(size) or b"{}")
            since = int(req.get("since", 0))
            incoming = [n for n in req.get("notes", []) if isinstance(n, dict) and n.get("id")]
        except (ValueError, TypeError, AttributeError):
            return self.send_json({"error": "dữ liệu sai"}, 400)

        with LOCK:
            db = load_store()
            fam = db.setdefault(m.group(1), {"rev": 0, "notes": {}})
            changed = False
            for n in incoming:
                old = fam["notes"].get(n["id"])
                if old is None or n.get("updated", 0) >= old.get("updated", 0):
                    fam["rev"] += 1
                    n["_rev"] = fam["rev"]
                    if n.get("deleted"):  # xóa: bỏ nội dung nặng, giữ dấu xóa
                        n.update(media=[], drawing="", body="", title="")
                    fam["notes"][n["id"]] = n
                    changed = True
            if changed:
                save_store(db)
            fresh = [n for n in fam["notes"].values() if n.get("_rev", 0) > since]
            rev = fam["rev"]
        self.send_json({"rev": rev, "notes": fresh})


class QuietServer(ThreadingHTTPServer):
    daemon_threads = True
    # Trên Windows, SO_REUSEADDR cho phép 2 máy chủ cùng chiếm một cổng -> trang kết nối nhầm, lỗi khó hiểu
    allow_reuse_address = not sys.platform.startswith("win")

    def handle_error(self, request, client_address):
        # Trình duyệt/cửa sổ đóng giữa chừng gây ConnectionAbortedError, BrokenPipeError...
        # Đây là chuyện bình thường, không in traceback ra màn hình.
        if isinstance(sys.exc_info()[1], (ConnectionError, socket.timeout)):
            return
        super().handle_error(request, client_address)


def find_browser():
    c = []
    if sys.platform.startswith("win"):
        for env in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            base = os.environ.get(env)
            if base:
                c += [Path(base) / "Google/Chrome/Application/chrome.exe", Path(base) / "Microsoft/Edge/Application/msedge.exe"]
    elif sys.platform == "darwin":
        c += [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
              Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")]
    for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge", "chrome"):
        if shutil.which(name):
            c.append(Path(shutil.which(name)))
    return next((str(p) for p in c if p.exists()), None)


def open_window(open_url, own_profile):
    exe = find_browser()
    if exe:
        cmd = [exe, f"--app={open_url}", "--window-size=1100,760"]
        if own_profile:
            DATA.mkdir(exist_ok=True)
            cmd += [f"--user-data-dir={DATA / 'app-profile'}", "--no-first-run", "--no-default-browser-check"]
        subprocess.Popen(cmd)
    else:
        print("Không tìm thấy Chrome/Edge, mở bằng trình duyệt mặc định.")
        webbrowser.open(open_url)


def instance_running(port):
    """Đã có máy chủ Ghi chú khác đang chạy ở cổng này chưa?"""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=2) as r:
            return json.load(r).get("ok") is True
    except Exception:
        return False


def main():
    global AUTO_QUIT
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--app", action="store_true", help="mở thành cửa sổ ứng dụng")
    ap.add_argument("--own-profile", action="store_true", help="dùng hồ sơ trình duyệt riêng cho ứng dụng")
    a = ap.parse_args()
    AUTO_QUIT = a.app
    url = f"http://localhost:{a.port}"
    open_url = f"{url}/?v={int(time.time())}"  # đổi địa chỉ mỗi lần mở để luôn nhận giao diện mới nhất

    try:
        srv = QuietServer((a.host, a.port), Handler)
    except OSError as e:
        if instance_running(a.port):  # bản cũ chưa kịp tắt: dùng lại thay vì báo lỗi
            print(f"Ghi chú đang chạy sẵn tại {url}.")
            if a.app:
                open_window(open_url, a.own_profile)
            return
        sys.exit(f"Không mở được cổng {a.port}: {e}\nThử cổng khác: python app.py --port {a.port + 1}")

    print(f"Ghi chú đang chạy tại {url}")
    if not a.app:
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            print("\nĐã tắt.")
        finally:
            srv.server_close()
        return

    threading.Thread(target=srv.serve_forever, daemon=True).start()
    open_window(open_url, a.own_profile)
    # Trang báo "còn mở" định kỳ và báo "đã đóng" khi tắt cửa sổ; hết cửa sổ thì tự tắt máy chủ.
    try:
        while not PRESENCE.should_quit():
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        srv.shutdown()
        srv.server_close()
    print("Đã đóng cửa sổ, máy chủ đã tắt.")


# ===== Personal upgrade (additive) =====
from personal_api import install as install_personal_api
install_personal_api(Handler)

if __name__ == "__main__":
    main()