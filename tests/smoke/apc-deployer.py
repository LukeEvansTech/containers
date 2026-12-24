"""Stub APC NMC3: the SSH shell, SCP upload and web UI apc-p15-tool v1.3 talks to."""

import asyncio
import ssl
from pathlib import Path

import asyncssh

STATE = Path("/state")
files: dict[str, bytes] = {}
installed: set[str] = set()


async def start_web_ui():
    """Serve the new certificate, as the card does once the key and certificate are installed."""
    (STATE / "active.pem").write_bytes(files["/ssl/nmc.crt"])
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(STATE / "active.pem", "/certs/new.key")
    await asyncio.start_server(
        lambda _reader, writer: writer.close(), "", 443, ssl=context
    )


async def receive(process, path):
    """Take one file over the SCP sink protocol."""
    process.stdout.write(b"\0")
    size = int((await process.stdin.readline()).split()[1])
    process.stdout.write(b"\0")
    files[path] = (await process.stdin.readexactly(size + 1))[:size]
    process.stdout.write(b"\0")


async def shell(process):
    """Answer commands in the card's `<echo>, <code>: <text>, prompt` form."""
    process.stdout.write(b"\r\nAmerican Power Conversion\r\n\r\napc>")
    async for line in process.stdin:
        cmd = line.decode().strip()
        code = "E000: Success"
        if cmd.startswith("ssl ") and cmd.split()[-1] in files:
            installed.add(cmd.split()[1])
            if installed == {"key", "cert"}:
                await start_web_ui()
        elif cmd != "ssl":
            code = "E102: Parameter Error"
        process.stdout.write(f"{cmd}\r\n{code}\r\n\r\napc>".encode())


async def handle(process):
    """Run an upload or the interactive shell."""
    if process.command:
        await receive(process, process.command.split()[-1])
        process.exit(0)
    else:
        await shell(process)


class Card(asyncssh.SSHServer):
    """Password login only."""

    def password_auth_supported(self):
        """Offer password login."""
        return True

    def validate_password(self, username, password):
        """Accept the one account."""
        return (username, password) == ("apc", "secret")


async def main():
    """Listen on the port the deployer cannot change."""
    server = await asyncssh.create_server(
        Card,
        "",
        22,
        server_host_keys=["/certs/ssh_host"],
        process_factory=handle,
        encoding=None,
    )
    (STATE / "ready").touch()
    await server.wait_closed()


asyncio.run(main())
