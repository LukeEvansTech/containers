"""Stub NVIDIA Onyx switch: form login, then the JSON command API over HTTPS."""

import json
import re
import ssl
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

STATE = Path("/state")
certs: dict[str, dict[str, str]] = {}
web = {"name": "system-self-signed"}


def serve(cert, key):
    """Serve this certificate on every connection from now on, as the switch does."""
    with tempfile.NamedTemporaryFile("w", suffix=".pem", encoding="utf-8") as pem:
        pem.write(f"{cert}\n{key}\n")
        pem.flush()
        context.load_cert_chain(pem.name)


def run(cmd):
    """Apply one CLI command and return its data, or None when the switch would reject it."""
    if cmd == "show web":
        return [
            {
                "header": "Web User Interface",
                "HTTPS certificate name": web["name"],
                "HTTPS enabled": "yes",
            }
        ]
    if cmd == "show crypto certificate":
        if web["name"] == "renewal":
            validity = {"Expires": "2030/01/01 00:00:00"}
            return [{"renewal": [{"Validity": [validity]}]}]
        return []
    if cmd == "no crypto certificate name renewal" and web["name"] == "renewal":
        del certs["renewal"]
        web["name"] = "system-self-signed"
        context.load_cert_chain("/certs/fallback.pem", "/certs/old.key")
        (STATE / "fallback").touch()
        return []
    part = re.fullmatch(
        r'crypto certificate name (\S+) (public-cert|private-key) pem "(.+)"', cmd, re.S
    )
    if part and part[1] == "rejected" and part[2] == "private-key":
        return None
    if part:
        certs.setdefault(part[1], {})[part[2]] = part[3]
        return []
    use = re.fullmatch(r"web https certificate name (\S+)", cmd)
    if use and len(certs.get(use[1], {})) == 2:
        web["name"] = use[1]
        serve(certs[use[1]]["public-cert"], certs[use[1]]["private-key"])
        return []
    if cmd == "write memory" and web["name"] in certs:
        (STATE / "active.pem").write_text(
            certs[web["name"]]["public-cert"], encoding="utf-8"
        )
        return []
    return None


class Switch(BaseHTTPRequestHandler):
    """The three endpoints the deployer uses."""

    def reply(self, status, body=b"", **headers):
        """Send one response."""
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        """Log in, redirect as the switch does, or run a command."""
        body = self.rfile.read(int(self.headers["Content-Length"]))
        action = parse_qs(urlparse(self.path).query)["action"][0]
        with (STATE / "requests").open("a", encoding="utf-8") as log:
            log.write(f"{self.headers['Host']} {action} {len(body)} bytes\n")
        user = parse_qs(body.decode()).get("f_user_id", [""])[0]
        if action == "login" and "://" in user:
            # The test picks the target of a redirect with the user name.
            self.reply(302, Location=f"{user}/admin/launch?action=login")
        elif action == "login":
            ok = parse_qs(body.decode()) == {
                "f_user_id": ["admin"],
                "f_password": ["secret"],
            }
            self.reply(200, **({"Set_Cookie": "session=stub; Path=/"} if ok else {}))
        elif "session=stub" not in self.headers.get("Cookie", ""):
            self.reply(403)
        elif action == "json-login":
            self.reply(302, Location="/admin/launch?action=internal-json-login")
        else:
            cmd = json.loads(body)["cmd"]
            if cmd.startswith("crypto certificate name reason private-key "):
                self.send_response(409, "reply-marker")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if cmd.startswith("crypto certificate name structured private-key "):
                answer = {"status": {"text": "reply-marker"}}
                self.reply(200, json.dumps(answer).encode())
                return
            data = run(cmd)
            answer = {"status": "OK", "status_message": "", "data": data}
            if data is None:
                # Repeat the command, so that the test sees what the deployer logs of it.
                answer |= {"status": "ERROR", "status_message": f"rejected: {cmd}"}
                answer["executed_command"] = cmd
            self.reply(200, json.dumps(answer).encode())


server = ThreadingHTTPServer(("", 443), Switch)
context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
context.minimum_version = ssl.TLSVersion.TLSv1_2
context.load_cert_chain("/certs/old.pem", "/certs/old.key")
server.socket = context.wrap_socket(server.socket, server_side=True)
(STATE / "requests").touch()
(STATE / "ready").touch()
server.serve_forever()
