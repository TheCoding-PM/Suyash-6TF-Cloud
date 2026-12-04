"""Authenticated entry point. Bind only to loopback behind an HTTPS tunnel."""
import argparse
import getpass
import json
import os
from http.cookies import SimpleCookie, CookieError
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread
from urllib.parse import urlsplit

from accounts import Accounts
from dashboard import Calendar, Dashboard, Handler, ROOT


class ProtectedHandler(Handler):
    static = {**Handler.static, "/login": ("login.html", "text/html"),
              "/account": ("account.html", "text/html"), "/admin": ("admin.html", "text/html"),
              "/auth.js": ("auth.js", "text/javascript")}
    public_assets = {"/styles.css", "/auth.js"}
    private_pages = {"/", "/ledger", "/lag-review", "/history-backfill", "/exit-strategy", "/admin"}
    member_routes = {"/universe", "/app.js", "/table-tools.js", "/api/dashboard"}

    def send_content(self, status, content, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        if hasattr(self, "set_cookie"):
            self.send_header("Set-Cookie", self.set_cookie)
        self.end_headers()
        self.wfile.write(content)

    def local_host(self):
        if self.headers.get("Host") == self.server.origin.netloc:
            return True
        self.send_error(403)
        return False

    def token(self):
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get("Cookie", ""))
        except CookieError:
            return ""
        session = cookies.get("etf_session")
        return session.value if session else ""

    def cookie(self, token):
        self.set_cookie = (f"etf_session={token}; Path=/; HttpOnly; SameSite=Strict; "
                           f"Max-Age={Accounts.lifetime if token else 0}")
        if self.server.origin.scheme == "https":
            self.set_cookie += "; Secure"

    def redirect(self, location):
        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def serve_static(self):
        file, content_type = self.static[self.path]
        self.send_content(200, (ROOT / "dist" / file).read_bytes(), content_type)

    def snapshot(self):
        if self.role != "member":
            return super().snapshot()
        state = self.dashboard.load()
        expected = self.calendar.latest_due(self.server.clock())
        result = self.dashboard.snapshot({**state, "fills": [], "favourites": []}, expected)
        return {"read_only": True, **{key: result[key] for key in ("signals", "session", "etf_names", "favourites", "nav", "nav_sync")}}

    def do_GET(self):
        if self.path == "/healthz":
            return self.send_content(200, b"ok", "text/plain")
        if not self.local_host():
            return
        if self.path in self.public_assets or self.path == "/login":
            return self.serve_static()
        user = self.server.accounts.session(self.token())
        if not user:
            if self.path.startswith("/api/"):
                return self.send_json(401, {"error": "Sign in to continue."})
            return self.redirect("/login")
        self.role = user["role"]
        if self.path == "/api/account":
            return self.send_json(200, user)
        if self.path == "/account":
            return self.serve_static()
        if user["temporary"]:
            if self.path.startswith("/api/"):
                return self.send_json(403, {"error": "Set a new password first."})
            return self.redirect("/account")
        if self.role == "member" and self.path in self.private_pages:
            return self.redirect("/universe")
        if self.path == "/api/users" and self.role == "admin":
            return self.send_json(200, {"users": self.server.accounts.list()})
        if self.path == "/admin" and self.role == "admin":
            return self.serve_static()
        if self.role == "member" and self.path not in self.member_routes:
            return self.send_json(403, {"error": "This area is available to the administrator."})
        super().do_GET()

    def do_POST(self):
        if not self.local_host():
            return
        origin = self.server.origin.geturl()
        if self.headers.get("Origin") != origin:
            return self.send_json(403, {"error": "Request origin did not match the dashboard."})
        accounts = self.server.accounts
        token = self.token()
        user = accounts.session(token)
        if self.path != "/api/login" and not user:
            return self.send_json(401, {"error": "Sign in to continue."})
        if self.path in {"/api/login", "/api/logout", "/api/password", "/api/users"}:
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 4096 or self.headers.get_content_type() != "application/json":
                    raise ValueError("Invalid request.")
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict):
                    raise ValueError("Invalid request.")
                if self.path == "/api/login":
                    new_token = accounts.authenticate(data.get("name"), data.get("password"))
                    if not new_token:
                        return self.send_json(401, {"error": "Invalid username or password."})
                    self.cookie(new_token)
                    return self.send_json(200, accounts.session(new_token))
                if self.path == "/api/logout":
                    accounts.logout(token)
                    self.cookie("")
                    return self.send_json(200, {})
                if self.path == "/api/password":
                    self.cookie(accounts.change_password(user["name"], data.get("current"), data.get("password")))
                    return self.send_json(200, user)
                if user["role"] != "admin" or user["temporary"]:
                    return self.send_json(403, {"error": "An administrator must manage users."})
                if data.get("action") == "create":
                    accounts.add(data.get("name"), data.get("password"))
                elif data.get("action") == "remove":
                    accounts.remove_member(data.get("name"))
                else:
                    raise ValueError("Choose a user management action.")
                return self.send_json(200, {"users": accounts.list()})
            except (ValueError, TypeError) as error:
                return self.send_json(400, {"error": str(error)})
        if user["role"] != "admin" or user["temporary"]:
            return self.send_json(403, {"error": "This action requires the administrator."})
        self.role = user["role"]
        super().do_POST()


def main():
    from market_calendar import now_ist

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, default=ROOT / ".dashboard-data")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--origin", help="Exact HTTPS public origin for a named tunnel")
    parser.add_argument("--create-admin", metavar="USERNAME")
    args = parser.parse_args()
    dsn = os.environ.get("DATABASE_URL")
    render_host = os.environ.get("RENDER_EXTERNAL_HOSTNAME")
    if render_host and not dsn:
        parser.error("DATABASE_URL must point to the persistent database.")
    if dsn:
        from postgres_store import HostedAccounts, HostedDashboard, initialize
        initialize(dsn)
        accounts = HostedAccounts(dsn)
    else:
        accounts = Accounts(args.state_dir)
    if args.create_admin:
        if any(user["role"] == "admin" for user in accounts.list()):
            parser.error("An administrator already exists.")
        password = getpass.getpass("Temporary admin password: ")
        if password != getpass.getpass("Confirm password: "):
            parser.error("Passwords did not match.")
        accounts.add(args.create_admin, password, admin=True)
        return
    if not any(user["role"] == "admin" for user in accounts.list()):
        parser.error("Create an administrator before launching.")
    public_origin = args.origin or (f"https://{render_host}" if render_host else None)
    origin = urlsplit(public_origin or f"http://127.0.0.1:{args.port}")
    if (not origin.hostname or origin.path or origin.query or origin.fragment or origin.username
            or origin.scheme not in {"http", "https"} or (public_origin and origin.scheme != "https")):
        parser.error("Use an HTTPS origin such as https://etf.example.com with no trailing slash.")
    ProtectedHandler.dashboard = HostedDashboard(args.state_dir, dsn) if dsn else Dashboard(args.state_dir)
    ProtectedHandler.dashboard.initialize_nav_comparisons()
    ProtectedHandler.calendar = Calendar(args.state_dir / "nse-cm-calendar.json")
    bind = "0.0.0.0" if render_host else "127.0.0.1"
    port = int(os.environ.get("PORT", args.port)) if render_host else args.port
    with ThreadingHTTPServer((bind, port), ProtectedHandler) as server:
        server.origin = origin
        server.accounts = accounts
        server.clock = now_ist
        print(f"Dashboard origin: {origin.geturl()}", flush=True)
        stopped = Event()
        Thread(target=ProtectedHandler.dashboard.daily_nav_sync, args=(stopped,), daemon=True).start()
        try:
            server.serve_forever()
        finally:
            stopped.set()


if __name__ == "__main__":
    main()
