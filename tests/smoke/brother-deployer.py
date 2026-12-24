"""Stub Brother printer: the web pages brother-cert v0.3 reads and posts to."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from cryptography.hazmat.primitives.serialization import Encoding, pkcs12

STATE = Path("/state")
CSRF = '<input type="hidden" id="CSRFToken" name="CSRFToken" value="token"/>'
certs: dict[str, bytes] = {}
printer = {"active": "0", "chosen": ""}


def page(path):
    """Return the HTML of one page."""
    if path == "/general/status.html":
        return '<input type="password" id="login" name="Bpwd" value=""/>'
    if path == "/net/net/certificate/http.html":
        return f'{CSRF}<option value="{printer["active"]}" selected="selected">Preset</option>'
    if path == "/net/security/certificate/certificate.html":
        return "".join(
            f'<td><a href="view.html?idx={idx}">View</a></td>' for idx in certs
        )
    if path == "/net/security/certificate/import.html":
        return CSRF
    return None


class Printer(BaseHTTPRequestHandler):
    """The login, certificate and HTTP settings pages."""

    def reply(self, status, body="", cookie=None):
        """Send one response."""
        self.send_response(status)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):
        """Serve a page; everything but the login page needs the cookie."""
        path = urlparse(self.path).path
        if (
            path != "/general/status.html"
            and "AuthCookie=stub" not in self.headers.get("Cookie", "")
        ):
            self.reply(403)
            return
        body = page(path)
        self.reply(404 if body is None else 200, body or "")

    def do_POST(self):
        """Log in, import a PKCS#12 file, or choose and then confirm the active certificate."""
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path == "/general/status.html":
            ok = parse_qs(body.decode()).get("Bpwd") == ["secret"]
            self.reply(301, cookie="AuthCookie=stub; Path=/" if ok else None)
            return
        if (
            "AuthCookie=stub" not in self.headers.get("Cookie", "")
            or b"token" not in body
        ):
            self.reply(403)
            return
        if self.path == "/net/security/certificate/import.html":
            boundary = self.headers["Content-Type"].split("boundary=")[1].encode()
            upload = body.split(b'filename="certkey.p12"')[1].split(b"\r\n\r\n", 1)[1]
            _, cert, _ = pkcs12.load_key_and_certificates(
                upload.split(b"\r\n--" + boundary)[0], b""
            )
            certs[str(len(certs) + 1)] = cert.public_bytes(Encoding.PEM)
        else:
            form = parse_qs(body.decode())
            if "B903" in form:
                printer["chosen"] = form["B903"][0]
            elif form.get("http_page_mode") == ["5"] and printer["chosen"] in certs:
                printer["active"] = printer["chosen"]
                (STATE / "active.pem").write_bytes(certs[printer["active"]])
        self.reply(200, CSRF)


server = ThreadingHTTPServer(("", 80), Printer)
(STATE / "ready").touch()
server.serve_forever()
