"""Tiny threaded fake SMTP server for tests and load benchmarks.

Behaviour per recipient domain (``domains`` mapping):
  {"mailboxes": {"alice", ...}}       -> 250 for listed, 550 5.1.1 otherwise
  {"catch_all": True}                  -> 250 for every recipient
  {"greylist": True}                   -> 450 for every recipient
  {"exists_ratio": 0.7}                -> deterministic ~70% of local parts exist
  {"reject": "550 ..."}                -> that reply instead of 550 5.1.1
Unknown domains -> 550 5.1.1.

``smtputf8=True`` advertises SMTPUTF8, so non-ASCII mailbox names (josé@...) can be sent.

``blackhole=True`` accepts TCP connections but never sends a banner, which
reproduces a firewall that silently drops port 25 (the worst case: a full
timeout per connection attempt).
"""

from __future__ import annotations

import socket
import socketserver
import threading
import time
import zlib


class _Handler(socketserver.StreamRequestHandler):
    def handle(self) -> None:  # noqa: C901
        srv: FakeSmtpServer = self.server.owner  # type: ignore[attr-defined]
        with srv.lock:
            srv.connections += 1
            srv.active += 1
            srv.max_active = max(srv.max_active, srv.active)
        try:
            self._serve(srv)
        finally:
            with srv.lock:
                srv.active -= 1

    def _serve(self, srv) -> None:  # noqa: C901
        if srv.blackhole:
            time.sleep(srv.blackhole_hold)
            return
        delay = srv.latency

        def send(line: str) -> None:
            if delay:
                time.sleep(delay)
            self.wfile.write((line + "\r\n").encode())
            self.wfile.flush()

        send("220 fake.smtp ESMTP ready")
        asked = 0
        while True:
            raw = self.rfile.readline(4096)
            if not raw:
                return
            line = raw.decode(errors="ignore").strip()
            cmd = line[:4].upper()
            if cmd in ("EHLO", "HELO"):
                send("250-fake.smtp\r\n250 SMTPUTF8" if srv.smtputf8 and cmd == "EHLO" else "250 fake.smtp")
            elif cmd == "MAIL":
                send("250 2.1.0 OK")
            elif cmd == "RCPT":
                asked += 1
                if srv.rcpts_per_connection and asked > srv.rcpts_per_connection:
                    return
                with srv.lock:
                    srv.rcpts += 1
                addr = line.split(":", 1)[-1].strip().strip("<>").lower()
                local, _, domain = addr.partition("@")
                conf = srv.domains.get(domain, {})
                if conf.get("greylist"):
                    send("450 4.2.0 greylisted, try again later")
                elif conf.get("greylist_once") and addr not in srv.seen:
                    srv.seen.add(addr)
                    send("450 4.2.0 greylisted, try again later")
                elif conf.get("catch_all") or local in conf.get("mailboxes", set()):
                    send("250 2.1.5 OK")
                elif "exists_ratio" in conf and not local.startswith("no-mailbox-") and (
                    zlib.crc32(local.encode()) % 100 < conf["exists_ratio"] * 100
                ):
                    send("250 2.1.5 OK")
                else:
                    send(conf.get("reject", "550 5.1.1 user unknown"))
            elif cmd == "RSET":
                send("250 OK")
            elif cmd == "NOOP":
                send("250 OK")
            elif cmd == "QUIT":
                send("221 bye")
                return
            else:
                send("502 command not implemented")


class _TCPServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 512


class FakeSmtpServer:
    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 0,
        *,
        domains: dict | None = None,
        latency: float = 0.0,
        blackhole: bool = False,
        blackhole_hold: float = 30.0,
        smtputf8: bool = False,
        rcpts_per_connection: int = 0,
    ) -> None:
        self.domains = domains or {}
        self.latency = latency
        self.blackhole = blackhole
        self.blackhole_hold = blackhole_hold
        self.rcpts_per_connection = rcpts_per_connection  # hang up after this many (0 = never)
        self.smtputf8 = smtputf8  # advertise SMTPUTF8 (RFC 6531) in the EHLO reply
        self.connections = 0
        self.rcpts = 0
        self.lock = threading.Lock()
        self.active = 0
        self.max_active = 0
        self.seen: set[str] = set()
        self._server = _TCPServer((host, port), _Handler)
        self._server.owner = self  # type: ignore[attr-defined]
        self.host, self.port = self._server.server_address[:2]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def __enter__(self) -> "FakeSmtpServer":
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._server.shutdown()
        self._server.server_close()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
