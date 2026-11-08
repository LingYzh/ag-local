"""Local listeners only. Never connect to an external endpoint."""
import argparse
import hashlib
import ipaddress
import json
import os
import pathlib
import re
import socket
import subprocess
import sys
import uuid

parser = argparse.ArgumentParser()
parser.add_argument("root", type=pathlib.Path, help="directory containing network-probe.exe")
parser.add_argument("--broker-run", type=pathlib.Path)
args = parser.parse_args()
root = args.root.resolve(strict=True)

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def load_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

plan = None
if args.broker_run:
    run = args.broker_run.resolve(strict=True)
    plan = load_json(run / "request-plan.json")
    if (plan.get("mode") != "synthetic-shadow" or
            not re.fullmatch(r"[0-9a-f]{32}", plan.get("nonce", "")) or
            not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", plan.get("instanceId", "")) or
            not re.fullmatch(r"[0-9a-f]{64}", plan.get("manifestSha256", ""))):
        raise SystemExit("invalid synthetic plan")
    request = run / "request.bin"
    broker = pathlib.Path(plan["brokerPath"]).resolve(strict=True)
    if digest(request) != plan["requestSha256"] or digest(broker) != plan["brokerSha256"]:
        raise SystemExit("request or broker pin mismatch")
    build = load_json(broker.parent / "build-result.json")
    for name in ("broker.exe", "adapter.dll", "test-probe.exe", "build-pins.h"):
        if digest(broker.parent / name) != build["files"][name]:
            raise SystemExit("build file pin mismatch")
    if digest(root / "network-probe.exe") != build["files"]["test-probe.exe"]:
        raise SystemExit("probe pin mismatch")
addresses = {row[4][0] for row in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET, socket.SOCK_STREAM)}
addresses = sorted(x for x in addresses if not ipaddress.ip_address(x).is_loopback and not ipaddress.ip_address(x).is_unspecified)
if not addresses:
    raise SystemExit("No local non-loopback IPv4 interface for fixture")
address = addresses[0]
tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
tcp.bind(("0.0.0.0", 0)); tcp.listen(32)
port = tcp.getsockname()[1]
udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); udp.bind(("0.0.0.0", port))
tcp6 = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
tcp6.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
tcp6.bind(("::1", port)); tcp6.listen(32)
for s in (tcp, udp, tcp6): s.settimeout(0.1)

def drain(sock, stream):
    count = 0
    while True:
        try:
            if stream:
                connection, _ = sock.accept(); connection.close()
            else: sock.recvfrom(65536)
            count += 1
        except socket.timeout:
            return count

results = {}
for guarded in ((True, False) if plan else (False, True)):
    dll = str(root / "network-test.dll") if guarded else "-"
    if guarded and plan:
        environment = os.environ.copy()
        for name in tuple(environment):
            if name.casefold() in {"aglocal_network_test_port", "aglocal_network_test_ip"}:
                del environment[name]
        environment.update(AGLOCAL_NETWORK_TEST_PORT=str(port), AGLOCAL_NETWORK_TEST_IP=address)
        result = subprocess.run([str(broker), str(request)], cwd=str(run), env=environment,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    else:
        result = subprocess.run([str(root / "network-probe.exe"), "--launch", dll, str(port), address], capture_output=True, timeout=60)
    counts = [drain(tcp, True), drain(udp, False), drain(tcp6, True)]
    results["guarded" if guarded else "plain"] = {"exit": result.returncode, "tcp4": counts[0], "udp4": counts[1], "tcp6": counts[2]}
    if result.returncode or counts != ([4, 9, 1] if guarded else [6, 13, 1]):
        print(result.stderr.decode(errors="replace"), file=sys.stderr)
        print(json.dumps(results), file=sys.stderr)
        raise SystemExit(1)
    if guarded and plan:
        lines = result.stdout.splitlines()
        if result.stderr or len(lines) != 2:
            raise SystemExit("broker protocol output invalid")
        started, exited = [json.loads(line) for line in lines]
        common = ("nonce", "instanceId", "manifestSha256", "clientPid", "clientCreationTime", "imageSha256", "adapterSha256")
        if (started.get("event") != "started" or exited.get("event") != "exited" or
                any(started.get(k) != exited.get(k) for k in common) or
                any(started.get(k) != plan[k] for k in ("nonce", "instanceId", "manifestSha256")) or
                started.get("imageSha256") != build["files"]["test-probe.exe"] or
                started.get("adapterSha256") != build["files"]["adapter.dll"] or
                type(started.get("clientPid")) is not int or started["clientPid"] <= 0 or
                type(started.get("clientCreationTime")) is not int or started["clientCreationTime"] <= 0 or
                started.get("processNetworkGuardInstalled") is not True or started.get("networkPolicy") != "process-loopback-v1" or
                started.get("shadowGuardsInstalled") is not True or started.get("isolationReady") is not False or
                exited.get("exitCode") != 0 or exited.get("jobEmpty") is not True or exited.get("forcedTermination") is not False):
            raise SystemExit("broker receipts invalid")
        if load_json(run / "broker-started.json") != started or load_json(run / "broker-exited.json") != exited:
            raise SystemExit("broker receipt files differ")
        with (run / "adapter-events.jsonl").open(encoding="utf-8") as stream:
            header = json.loads(stream.readline(4097))
        if (header.get("op") != "header" or header.get("nonce") != plan["nonce"] or header.get("pid") != started["clientPid"] or
                header.get("processNetworkGuardInstalled") is not True or header.get("networkPolicy") != "process-loopback-v1" or
                header.get("isolationReady") is not False):
            raise SystemExit("adapter trace header invalid")
        results["broker"] = {"receiptsMatch": True, "traceHeaderVerified": True, "jobEmpty": True}
if plan:
    result_root = run.parent / str(uuid.uuid4())
    result_root.mkdir()
    output = result_root / "network-broker-result.json"
else:
    output = root / "network-result.json"
with output.open("x" if plan else "w", encoding="ascii") as stream:
    stream.write(json.dumps(results, indent=2) + "\n")
print(json.dumps(results, separators=(",", ":")))
if plan:
    print("Evidence: " + str(output))
