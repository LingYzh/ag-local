"""Bounded loopback-only test proxy: refuse one local Mix login route.

No upstream internet connection, payload logging, trust installation or live
service mutation. The existing local proxy still handles every other request.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import select
import socket
import socketserver
import ssl
import threading
import time
from urllib.parse import urlsplit

HOST = "open.ys4fun.com"
AUTHORITY = (HOST + ":443").encode("ascii")
REFUSAL = b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
MAX_HEADER = 32768
MAX_BODY = 1024 * 1024


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def plain(path: Path) -> Path:
    path = path.absolute()
    if str(path).startswith("\\\\") or ".." in path.parts:
        raise ValueError("path-scope")
    for item in (path, *path.parents):
        if item.lstat().st_file_attributes & 0x400:
            raise ValueError("reparse-path")
    return path


def header(sock: socket.socket) -> bytes:
    data = bytearray()
    # No read-ahead: TLS ClientHello may follow a CONNECT header immediately.
    while not data.endswith(b"\r\n\r\n"):
        if len(data) >= MAX_HEADER:
            raise ValueError("header-bound")
        char = sock.recv(1)
        if not char:
            raise EOFError
        data.extend(char)
    return bytes(data)


def relay(left: socket.socket, right: socket.socket) -> None:
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        ready, _, _ = select.select([left, right], [], [], 1)
        for source in ready:
            data = source.recv(65536)
            if not data:
                return
            (right if source is left else left).sendall(data)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, type=Path)
    parser.add_argument("--runtime", required=True, type=Path)
    args = parser.parse_args()
    run = plain(args.run)
    if run.parent != Path(r"D:\ag-local\qa\h08-login-adapter-real-20261107"):
        raise ValueError("test-run-scope")
    plan = read_json(run / "request-plan.json")
    if plan["mode"] not in ("legacy", "legacy-shadow", "current-user") or (plan["mode"] == "current-user" and not plan["currentUserGameAdmitted"]):
        raise ValueError("lab-only")
    runtime = read_json(plain(args.runtime))
    profile_path = plain(Path(runtime["profilePath"]))
    if sha(profile_path) != runtime["profileSha256"]:
        raise ValueError("profile-pin")
    profile = read_json(profile_path)
    manifest_path = plain(Path(profile["approved_manifest"]["path"]))
    if sha(manifest_path) != profile["approved_manifest"]["sha256"]:
        raise ValueError("manifest-pin")
    manifest = read_json(manifest_path)
    layout_path = plain(Path(profile["deployment_instance"]["path"]))
    if sha(layout_path) != profile["deployment_instance"]["sha256"]:
        raise ValueError("deployment-pin")
    layout = read_json(layout_path)
    if layout["strategy"] != "legacy-account":
        raise ValueError("legacy-only")
    owner = read_json(Path(layout["control_root"]) / "manual-service-current.json")
    if (owner["status"] != "running" or owner["instance"] != plan["instanceId"]
            or owner["manifest_sha256"] != plan["manifestSha256"]
            or owner["profile_sha256"] != runtime["profileSha256"]):
        raise ValueError("service-binding")
    route = read_json(Path(layout["data_root"]) / "sdk-initialization-login.json")
    if route["instance_id"] != plan["instanceId"] or route["manifest_sha256"] != plan["manifestSha256"]:
        raise ValueError("route-binding")
    certs = []
    for role in ("open_tls_certificate_pem", "open_tls_private_key_pem"):
        item = manifest["artifacts"][role]
        path = plain(Path(item["path"]))
        if sha(path) != item["sha256"]:
            raise ValueError("certificate-pin")
        certs.append(path)
    server_tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_tls.load_cert_chain(*map(str, certs))
    server_tls.sni_callback = lambda _s, name, _c: None if name == HOST else ssl.ALERT_DESCRIPTION_UNRECOGNIZED_NAME
    client_tls = ssl.create_default_context(cafile=str(certs[0]))
    stopped = threading.Event()
    counts = {"mixRefused": 0, "forwardedTls": 0, "tunnels": 0, "errors": 0}
    lock = threading.Lock()

    def count(key: str) -> None:
        with lock:
            counts[key] += 1

    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            try:
                self.request.settimeout(15)
                first = header(self.request)
                line = first.split(b"\r\n", 1)[0]
                if line == ("POST /__fault/stop/" + plan["nonce"] + " HTTP/1.1").encode("ascii"):
                    self.request.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                    stopped.set()
                    return
                if line == b"GET /__fault/status HTTP/1.1":
                    body = json.dumps({"nonce": plan["nonce"], "instanceId": plan["instanceId"]}).encode()
                    self.request.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: " + str(len(body)).encode() + b"\r\nConnection: close\r\n\r\n" + body)
                    return
                with socket.create_connection(("127.0.0.1", route["port"]), timeout=15) as upstream:
                    if line != b"CONNECT " + AUTHORITY + b" HTTP/1.1":
                        upstream.sendall(first)
                        count("tunnels")
                        relay(self.request, upstream)
                        return
                    self.request.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                    with server_tls.wrap_socket(self.request, server_side=True) as incoming:
                        request = header(incoming)
                        fields = request.split(b"\r\n")
                        method, target, _version = fields[0].split(b" ", 2)
                        lengths = [item.split(b":", 1)[1].strip() for item in fields[1:] if item.lower().startswith(b"content-length:")]
                        if len(lengths) > 1 or any(item.lower().startswith(b"transfer-encoding:") for item in fields[1:]):
                            raise ValueError("body-framing")
                        size = int(lengths[0]) if lengths else 0
                        if not 0 <= size <= MAX_BODY:
                            raise ValueError("body-bound")
                        body = bytearray()
                        while len(body) < size:
                            data = incoming.recv(min(size - len(body), 65536))
                            if not data:
                                raise EOFError
                            body.extend(data)
                        if method == b"POST" and urlsplit(target.decode("ascii")).path == "/mix-sdk-api/pass/user/login":
                            count("mixRefused")
                            incoming.sendall(REFUSAL)
                            return
                        upstream.sendall(first)
                        if not header(upstream).startswith(b"HTTP/1.1 200 "):
                            raise ValueError("upstream-connect")
                        with client_tls.wrap_socket(upstream, server_hostname=HOST) as outgoing:
                            outgoing.sendall(request + body)
                            count("forwardedTls")
                            total = 0
                            while True:
                                data = outgoing.recv(65536)
                                if not data:
                                    break
                                total += len(data)
                                if total > 16 * 1024 * 1024:
                                    raise ValueError("response-bound")
                                incoming.sendall(data)
            except (OSError, ValueError, EOFError):
                count("errors")

    class Server(socketserver.ThreadingTCPServer):
        daemon_threads = True
        block_on_close = False

    with Server(("127.0.0.1", 0), Handler) as server:
        server.timeout = 0.25
        ready = {"nonce": plan["nonce"], "instanceId": plan["instanceId"], "manifestSha256": plan["manifestSha256"],
                 "upstreamPort": route["port"], "port": server.server_address[1], "scriptSha256": sha(Path(__file__)),
                 "testOnly": True, "maxSeconds": 300}
        with (run / "fault-proxy-ready.json").open("x", encoding="utf-8") as stream:
            json.dump(ready, stream, indent=2)
        print(json.dumps({"event": "fault-proxy-ready", "port": ready["port"]}), flush=True)
        deadline = time.monotonic() + 300
        while not stopped.is_set() and time.monotonic() < deadline:
            server.handle_request()
    with (run / "fault-proxy-exited.json").open("x", encoding="utf-8") as stream:
        json.dump({"nonce": plan["nonce"], "stoppedByNonce": stopped.is_set(), "counts": counts, "payloadsLogged": False}, stream, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
